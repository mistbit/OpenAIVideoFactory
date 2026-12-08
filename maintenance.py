"""Disk usage reporting, log rotation, and safe cache/render cleanup."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import time
from contextlib import closing
from pathlib import Path

from channels import all_channels, channel_for_root
from editorial import Script
from hexmedia import resolve_hf_cache_dir, voice_cache_name, zh_ref_audio_path
from media_utils import resolve_cache_dir
from program_audio import load_program
from video_targets import TARGETS

DEFAULT_MAX_LOG_BYTES = 10 * 1024 * 1024  # 10 MiB


def rotate_log_if_needed(
    path: Path,
    max_bytes: int = DEFAULT_MAX_LOG_BYTES,
    backups: int = 2,
    *,
    copytruncate: bool = False,
) -> bool:
    """Rotate a log file when it exceeds max_bytes, keeping at most `backups` old files."""
    if max_bytes <= 0 or not path.is_file():
        return False
    try:
        if path.stat().st_size < max_bytes:
            return False
    except OSError:
        return False
    for idx in range(backups, 0, -1):
        src = path.with_name(f"{path.name}.{idx}")
        dst = path.with_name(f"{path.name}.{idx + 1}")
        if idx == backups and src.exists():
            src.unlink(missing_ok=True)
        elif src.exists():
            src.replace(dst)
    if not copytruncate:
        if backups >= 1:
            path.replace(path.with_name(f"{path.name}.1"))
        else:
            path.unlink(missing_ok=True)
        return True

    if backups >= 1:
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
                tmp_path = Path(tmp.name)
            shutil.copy2(path, tmp_path)
            tmp_path.replace(path.with_name(f"{path.name}.1"))
            tmp_path = None
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
    with path.open("r+b") as fh:
        fh.truncate(0)
    return True


def dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    if path.is_file():
        try:
            return path.stat().st_size
        except OSError:
            return 0
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                pass
    return total


def format_bytes(num: int) -> str:
    value = float(max(0, num))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{int(num)} B"


def _task_snapshot_versions(output_root: Path, states: tuple[str, ...]) -> set[str]:
    db_path = output_root / ".tasks" / "history.sqlite3"
    if not db_path.is_file():
        return set()
    versions: set[str] = set()
    try:
        with closing(sqlite3.connect(db_path, timeout=5)) as db:
            rows = db.execute("SELECT document FROM tasks").fetchall()
    except (sqlite3.Error, OSError):
        return set()
    for (raw_doc,) in rows:
        try:
            task = json.loads(raw_doc)
        except (ValueError, TypeError):
            continue
        if not isinstance(task, dict) or task.get("state") not in states:
            continue
        ver = task.get("version")
        if isinstance(ver, str) and ver:
            versions.add(ver)
        vers = task.get("versions")
        if isinstance(vers, dict):
            for v in vers.values():
                if isinstance(v, str) and v:
                    versions.add(v)
    return versions


def _protect_program_receipt(
    receipt_path: Path, referenced: set[str], en_voices: tuple[str, ...]
) -> tuple[str, str | None]:
    if not receipt_path.is_file():
        return "zh", None
    try:
        film = json.loads(receipt_path.read_bytes())
        lang = film.get("lang", "zh")
        voice = film.get("settings", {}).get("en_voice") if lang == "en" else None
        for key in ("opening_text", "closing_text"):
            text = film.get(key)
            if isinstance(text, str) and text:
                if lang == "en" and not voice:
                    for v in en_voices:
                        referenced.add(voice_cache_name(text, lang="en", voice=v))
                else:
                    referenced.add(voice_cache_name(text, lang=lang, voice=voice))
        return lang, voice
    except (OSError, ValueError, AttributeError, TypeError):
        return "zh", None


def _protect_script_lines(
    script_path: Path, referenced: set[str], lang: str, en_voices: tuple[str, ...], voice: str | None = None
) -> None:
    if not script_path.is_file():
        return
    try:
        script = Script.model_validate_json(script_path.read_bytes())
        for story in script.stories:
            for line in story.narration:
                if lang == "en":
                    voices = (voice,) if voice else en_voices
                    for v in voices:
                        referenced.add(voice_cache_name(line, lang="en", voice=v))
                else:
                    referenced.add(voice_cache_name(line, lang="zh"))
    except Exception:
        pass


def _referenced_audio_names(output_root: Path) -> set[str]:
    referenced: set[str] = set()
    program = load_program(output_root, channel=channel_for_root(output_root).id)
    en_voices = ("Ryan", "Aiden", "Serena", "Vivian")
    for text in (program.opening, program.closing):
        if text:
            referenced.add(voice_cache_name(text, lang="zh"))
    for text in (program.opening_en, program.closing_en):
        if text:
            for v in en_voices:
                referenced.add(voice_cache_name(text, lang="en", voice=v))

    live_versions = _task_snapshot_versions(output_root, ("queued", "running"))

    for brief_path in output_root.glob("????-??-??/*/brief.json"):
        folder = brief_path.parent
        # Protect bookends from original render if present.
        _protect_program_receipt(folder / "program.json", referenced, en_voices)
        # Protect the takes actually spoken in retained renders, including dated intros
        # and narration lines from render-local script snapshots.
        renders_dir = folder / ".editor" / "renders"
        if renders_dir.is_dir():
            for rdir in renders_dir.iterdir():
                if not rdir.is_dir():
                    continue
                r_lang, r_voice = _protect_program_receipt(
                    rdir / "program.json", referenced, en_voices
                )
                _protect_script_lines(
                    rdir / "script.json", referenced, r_lang, en_voices, voice=r_voice
                )

        for lang, script_name, draft_name in (
            ("zh", "script.json", "draft.json"),
            ("en", "script.en.json", "draft.en.json"),
        ):
            _protect_script_lines(folder / script_name, referenced, lang, en_voices)
            draft_path = folder / ".editor" / draft_name
            if draft_path.is_file():
                try:
                    edits = json.loads(draft_path.read_bytes())
                    if isinstance(edits, dict):
                        for line in edits.values():
                            if isinstance(line, str) and line.strip():
                                if lang == "en":
                                    for v in en_voices:
                                        referenced.add(voice_cache_name(line, lang="en", voice=v))
                                else:
                                    referenced.add(voice_cache_name(line, lang="zh"))
                except Exception:
                    pass

        scripts_dir = folder / ".editor" / "scripts"
        if scripts_dir.is_dir() and live_versions:
            for snap in scripts_dir.glob("*.json"):
                if snap.name.endswith(".plan.json") or snap.stem not in live_versions:
                    continue
                try:
                    script = Script.model_validate_json(snap.read_bytes())
                    for story in script.stories:
                        for line in story.narration:
                            referenced.add(voice_cache_name(line, lang="zh"))
                            for v in en_voices:
                                referenced.add(voice_cache_name(line, lang="en", voice=v))
                except Exception:
                    pass
    return referenced


def disk_summary(
    output_root: Path,
    project_root: Path,
    *,
    all_channel_roots: dict[str, Path] | None = None,
) -> dict:
    output_root = Path(output_root).resolve()
    project_root = Path(project_root).resolve()
    renders_bytes = 0
    render_versions = 0
    for renders_dir in output_root.glob("????-??-??/*/.editor/renders"):
        if renders_dir.is_dir():
            for child in renders_dir.iterdir():
                if child.is_dir():
                    render_versions += 1
                    renders_bytes += dir_size_bytes(child)
    audio_dir = output_root / ".audio"
    audio_bytes = dir_size_bytes(audio_dir)
    audio_files = len(list(audio_dir.glob("*.wav"))) if audio_dir.is_dir() else 0
    cache_dir = resolve_cache_dir(project_root)
    cache_bytes = dir_size_bytes(cache_dir)
    tmp_bytes = dir_size_bytes(cache_dir / "tmp")
    npm_cache_bytes = dir_size_bytes(cache_dir / "npm")
    hf_cache_dir = resolve_hf_cache_dir()
    hf_cache_bytes = dir_size_bytes(hf_cache_dir)
    tasks_dir = output_root / ".tasks"
    worker_logs_bytes = (
        sum(dir_size_bytes(p) for p in tasks_dir.glob("worker.log*") if p.is_file())
        if tasks_dir.is_dir()
        else 0
    )
    logs_bytes = dir_size_bytes(cache_dir / "logs") + worker_logs_bytes
    output_bytes = dir_size_bytes(output_root)
    if all_channel_roots:
        all_output_bytes = sum(
            dir_size_bytes(p)
            for p in {Path(ch_path).resolve() for ch_path in all_channel_roots.values()}
        )
    else:
        known_subdirs = {ch.storage_subdir for ch in all_channels().values()}
        if output_root.name in known_subdirs and output_root.parent.is_dir():
            all_output_bytes = sum(
                dir_size_bytes(output_root.parent / sub)
                for sub in known_subdirs
                if (output_root.parent / sub).is_dir()
            )
        else:
            all_output_bytes = output_bytes
    usage = shutil.disk_usage(output_root if output_root.exists() else project_root)
    summary = {
        "volume_free_bytes": usage.free,
        "volume_free_human": format_bytes(usage.free),
        "output_bytes": output_bytes,
        "output_human": format_bytes(output_bytes),
        "renders_bytes": renders_bytes,
        "renders_human": format_bytes(renders_bytes),
        "render_versions": render_versions,
        "audio_bytes": audio_bytes,
        "audio_human": format_bytes(audio_bytes),
        "audio_files": audio_files,
        "cache_bytes": cache_bytes,
        "cache_human": format_bytes(cache_bytes),
        "cache_dir": str(cache_dir),
        "tmp_bytes": tmp_bytes,
        "tmp_human": format_bytes(tmp_bytes),
        "npm_cache_bytes": npm_cache_bytes,
        "npm_cache_human": format_bytes(npm_cache_bytes),
        "hf_cache_path": str(hf_cache_dir),
        "hf_cache_bytes": hf_cache_bytes,
        "hf_cache_human": format_bytes(hf_cache_bytes),
        "logs_bytes": logs_bytes,
        "logs_human": format_bytes(logs_bytes),
        "all_output_bytes": all_output_bytes,
        "all_output_human": format_bytes(all_output_bytes),
    }
    if all_channel_roots:
        breakdown = []
        unique_roots: set[Path] = set()
        for cid, ch_path in all_channel_roots.items():
            resolved = Path(ch_path).resolve()
            unique_roots.add(resolved)
            b = dir_size_bytes(resolved)
            breakdown.append({"id": cid, "bytes": b, "human": format_bytes(b)})
        all_channels_bytes = sum(dir_size_bytes(p) for p in unique_roots)
        summary["all_channels_bytes"] = all_channels_bytes
        summary["all_channels_human"] = format_bytes(all_channels_bytes)
        summary["channel_breakdown"] = breakdown
    return summary


def cleanup_storage(
    output_root: Path,
    project_root: Path,
    *,
    keep_renders: int = 2,
    prune_audio: bool = True,
    max_log_mb: float = 10.0,
    clean_tmp: bool = True,
    all_channel_roots: dict[str, Path] | None = None,
) -> dict:
    """Safely prune older render revisions, dead snapshots, unreferenced audio WAVs, and oversized logs."""
    output_root = Path(output_root).resolve()
    project_root = Path(project_root).resolve()
    keep_renders = max(1, int(keep_renders))

    removed_renders = 0
    freed_render_bytes = 0
    for renders_dir in output_root.glob("????-??-??/*/.editor/renders"):
        if not renders_dir.is_dir():
            continue
        kept: set[Path] = set()
        kept_by_target: dict[str, int] = {}

        def _render_target(rdir: Path) -> str:
            qfile = rdir / "quality.json"
            if qfile.is_file():
                try:
                    raw_t = json.loads(qfile.read_bytes()).get("target")
                    if isinstance(raw_t, str) and raw_t.strip():
                        return raw_t.strip()
                except (OSError, ValueError):
                    pass
            return "unknown"

        for target in TARGETS.values():
            latest_file = renders_dir / target.pointer
            if latest_file.is_file():
                try:
                    latest_version = json.loads(latest_file.read_bytes()).get("version")
                    if latest_version and (renders_dir / latest_version).is_dir():
                        rdir = renders_dir / latest_version
                        if rdir not in kept:
                            kept.add(rdir)
                            t_key = _render_target(rdir)
                            kept_by_target[t_key] = kept_by_target.get(t_key, 0) + 1
                except Exception:
                    pass
        candidates = [d for d in renders_dir.iterdir() if d.is_dir()]
        candidates.sort(key=lambda p: p.stat().st_mtime_ns, reverse=True)
        for cand in candidates:
            if cand in kept:
                continue
            t_key = _render_target(cand)
            if kept_by_target.get(t_key, 0) < keep_renders:
                kept.add(cand)
                kept_by_target[t_key] = kept_by_target.get(t_key, 0) + 1
        for cand in candidates:
            if cand not in kept:
                size = dir_size_bytes(cand)
                shutil.rmtree(cand, ignore_errors=True)
                removed_renders += 1
                freed_render_bytes += size

    removed_snapshots = 0
    freed_snapshot_bytes = 0
    protected_snaps = _task_snapshot_versions(
        output_root, ("queued", "running", "failed", "cancelled")
    )
    for scripts_dir in output_root.glob("????-??-??/*/.editor/scripts"):
        if not scripts_dir.is_dir():
            continue
        for snap in scripts_dir.glob("*.json"):
            if snap.name.endswith(".plan.json"):
                continue
            if snap.stem in protected_snaps:
                continue
            try:
                size = snap.stat().st_size
                snap.unlink()
                freed_snapshot_bytes += size
                removed_snapshots += 1
                plan_snap = snap.with_suffix(".plan.json")
                if plan_snap.is_file():
                    psize = plan_snap.stat().st_size
                    plan_snap.unlink(missing_ok=True)
                    freed_snapshot_bytes += psize
            except OSError:
                pass

    removed_audio = 0
    freed_audio_bytes = 0
    audio_dir = output_root / ".audio"
    from tts_backends import resolve_tts_config

    if resolve_tts_config()["provider"] != "mlx":
        ref_ok = True
    elif os.getenv("STUDIO_ZH_REF_AUDIO", "").strip():
        ref_ok = zh_ref_audio_path().is_file()
    else:
        ref_ok = (Path(__file__).resolve().parent / "assets" / "serena-reference.wav").is_file()
    if prune_audio and audio_dir.is_dir() and ref_ok:
        referenced = _referenced_audio_names(output_root)
        for wav in audio_dir.glob("*.wav"):
            if wav.name not in referenced:
                try:
                    size = wav.stat().st_size
                    wav.unlink()
                    removed_audio += 1
                    freed_audio_bytes += size
                except OSError:
                    pass

    # Clean temporary scratch directories under active cache/tmp and stale QR login dirs when safe.
    cache_dir = resolve_cache_dir(project_root)
    freed_tmp_bytes = 0
    if clean_tmp:
        tmp_dir = cache_dir / "tmp"
        if tmp_dir.is_dir():
            for child in tmp_dir.iterdir():
                try:
                    size = dir_size_bytes(child)
                    if child.is_dir():
                        shutil.rmtree(child, ignore_errors=True)
                    else:
                        child.unlink(missing_ok=True)
                    freed_tmp_bytes += size
                except OSError:
                    pass
        bili_cache = cache_dir / "bilibili"
        if bili_cache.is_dir():
            cutoff = time.time() - 600
            for child in bili_cache.glob("qr-*"):
                if not child.is_dir():
                    continue
                try:
                    if child.stat().st_mtime < cutoff:
                        size = dir_size_bytes(child)
                        shutil.rmtree(child, ignore_errors=True)
                        freed_tmp_bytes += size
                except OSError:
                    pass

    rotated_logs = 0
    max_log_bytes = int(max(1.0, max_log_mb) * 1024 * 1024)
    for log_file in (
        output_root / ".tasks" / "worker.log",
        cache_dir / "logs" / "studio-ui.log",
    ):
        if rotate_log_if_needed(log_file, max_bytes=max_log_bytes, copytruncate=True):
            rotated_logs += 1

    total_freed = freed_render_bytes + freed_snapshot_bytes + freed_audio_bytes + freed_tmp_bytes
    return {
        "removed_renders": removed_renders,
        "removed_snapshots": removed_snapshots,
        "removed_audio": removed_audio,
        "rotated_logs": rotated_logs,
        "freed_tmp_bytes": freed_tmp_bytes,
        "freed_tmp_human": format_bytes(freed_tmp_bytes),
        "skipped_tmp": not clean_tmp,
        "freed_bytes": total_freed,
        "freed_human": format_bytes(total_freed),
        "summary": disk_summary(output_root, project_root, all_channel_roots=all_channel_roots),
    }
