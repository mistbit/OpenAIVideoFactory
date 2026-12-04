"""Disk usage reporting, log rotation, and safe cache/render cleanup."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from editorial import Script
from hexmedia import voice_cache_name
from program_audio import load_program

DEFAULT_MAX_LOG_BYTES = 10 * 1024 * 1024  # 10 MiB


def rotate_log_if_needed(path: Path, max_bytes: int = DEFAULT_MAX_LOG_BYTES, backups: int = 2) -> bool:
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
    path.replace(path.with_name(f"{path.name}.1"))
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


def _referenced_audio_names(output_root: Path) -> set[str]:
    referenced: set[str] = set()
    program = load_program(output_root)
    en_voices = ("Ryan", "Aiden", "Serena", "Vivian")
    for text in (program.opening, program.closing):
        if text:
            referenced.add(voice_cache_name(text, lang="zh"))
    for text in (program.opening_en, program.closing_en):
        if text:
            for v in en_voices:
                referenced.add(voice_cache_name(text, lang="en", voice=v))

    for brief_path in output_root.glob("????-??-??/*/brief.json"):
        folder = brief_path.parent
        for lang, script_name, draft_name in (
            ("zh", "script.json", "draft.json"),
            ("en", "script.en.json", "draft.en.json"),
        ):
            script_path = folder / script_name
            if script_path.is_file():
                try:
                    script = Script.model_validate_json(script_path.read_bytes())
                    for story in script.stories:
                        for line in story.narration:
                            if lang == "en":
                                for v in en_voices:
                                    referenced.add(voice_cache_name(line, lang="en", voice=v))
                            else:
                                referenced.add(voice_cache_name(line, lang="zh"))
                except Exception:
                    pass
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
        if scripts_dir.is_dir():
            for snap in scripts_dir.glob("*.json"):
                if snap.name.endswith(".plan.json"):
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
        clips_dir = folder / ".editor" / "clips"
        if clips_dir.is_dir():
            for clip_file in clips_dir.glob("*/clip.json"):
                try:
                    doc = json.loads(clip_file.read_bytes())
                    c_lang = "en" if doc.get("lang") == "en" else "zh"
                    for beat in doc.get("beats") or []:
                        line = (beat.get("narration") or "").strip()
                        if not line:
                            continue
                        if c_lang == "en":
                            for v in en_voices:
                                referenced.add(
                                    voice_cache_name(line, lang="en", voice=v, style="clip")
                                )
                        else:
                            referenced.add(voice_cache_name(line, lang="zh", style="clip"))
                except Exception:
                    pass
    return referenced


def disk_summary(output_root: Path, project_root: Path) -> dict:
    output_root = Path(output_root).resolve()
    project_root = Path(project_root).resolve()
    renders_bytes = 0
    render_versions = 0
    for pattern in ("????-??-??/*/.editor/renders", "????-??-??/*/.editor/clips/*/renders"):
        for renders_dir in output_root.glob(pattern):
            if renders_dir.is_dir():
                for child in renders_dir.iterdir():
                    if child.is_dir():
                        render_versions += 1
                        renders_bytes += dir_size_bytes(child)
    audio_dir = output_root / ".audio"
    audio_bytes = dir_size_bytes(audio_dir)
    audio_files = len(list(audio_dir.glob("*.wav"))) if audio_dir.is_dir() else 0
    cache_bytes = dir_size_bytes(project_root / ".cache")
    logs_bytes = dir_size_bytes(project_root / ".cache" / "logs") + dir_size_bytes(
        output_root / ".tasks" / "worker.log"
    )
    output_bytes = dir_size_bytes(output_root)
    usage = shutil.disk_usage(output_root if output_root.exists() else project_root)
    return {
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
        "logs_bytes": logs_bytes,
        "logs_human": format_bytes(logs_bytes),
    }


def cleanup_storage(
    output_root: Path,
    project_root: Path,
    *,
    keep_renders: int = 2,
    prune_audio: bool = True,
    max_log_mb: float = 10.0,
) -> dict:
    """Safely prune older render revisions, unreferenced audio WAVs, and oversized logs."""
    output_root = Path(output_root).resolve()
    project_root = Path(project_root).resolve()
    keep_renders = max(1, int(keep_renders))

    removed_renders = 0
    freed_render_bytes = 0
    for pattern in ("????-??-??/*/.editor/renders", "????-??-??/*/.editor/clips/*/renders"):
        for renders_dir in output_root.glob(pattern):
            if not renders_dir.is_dir():
                continue
            kept: set[Path] = set()
            for latest_name in ("latest.json", "latest.en.json", "latest.short.json"):
                latest_file = renders_dir / latest_name
                if latest_file.is_file():
                    try:
                        latest_version = json.loads(latest_file.read_bytes()).get("version")
                        if latest_version and (renders_dir / latest_version).is_dir():
                            kept.add(renders_dir / latest_version)
                    except Exception:
                        pass
            candidates = [d for d in renders_dir.iterdir() if d.is_dir()]
            candidates.sort(key=lambda p: p.stat().st_mtime_ns, reverse=True)
            for cand in candidates:
                if len(kept) < keep_renders:
                    kept.add(cand)
            for cand in candidates:
                if cand not in kept:
                    size = dir_size_bytes(cand)
                    shutil.rmtree(cand, ignore_errors=True)
                    removed_renders += 1
                    freed_render_bytes += size

    removed_audio = 0
    freed_audio_bytes = 0
    audio_dir = output_root / ".audio"
    if prune_audio and audio_dir.is_dir():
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

    # Clean temporary scratch directories under .cache/tmp
    freed_tmp_bytes = 0
    tmp_dir = project_root / ".cache" / "tmp"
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

    rotated_logs = 0
    max_log_bytes = int(max(1.0, max_log_mb) * 1024 * 1024)
    for log_file in (
        output_root / ".tasks" / "worker.log",
        project_root / ".cache" / "logs" / "factory-ui.log",
    ):
        if rotate_log_if_needed(log_file, max_bytes=max_log_bytes):
            rotated_logs += 1

    total_freed = freed_render_bytes + freed_audio_bytes + freed_tmp_bytes
    return {
        "removed_renders": removed_renders,
        "removed_audio": removed_audio,
        "rotated_logs": rotated_logs,
        "freed_bytes": total_freed,
        "freed_human": format_bytes(total_freed),
        "summary": disk_summary(output_root, project_root),
    }
