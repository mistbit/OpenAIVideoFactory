"""Scene-level incremental Remotion renderer, audio muxer, and keyframe extractor."""

from __future__ import annotations

import hashlib
import json
import math
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from broadcast import video_encoder_args
from explainer.alignment import format_bilibili_chapters
from media_utils import resolve_ffmpeg, resolve_ffprobe

ROOT = Path(__file__).resolve().parent.parent
STUDIO_DIR = ROOT / "explainer_studio"
STUDIO_PREVIEW_AUDIO = STUDIO_DIR / "public" / "preview_audio.wav"
CHROME_APP_BIN = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


def browser_executable_args() -> list[str]:
    """Return `--browser-executable` CLI flags pointing to installed Chrome/Chromium."""
    if CHROME_APP_BIN.is_file():
        return ["--browser-executable", str(CHROME_APP_BIN)]
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return ["--browser-executable", found]
    return []


def _emit_log(msg: str, log_fn: Callable[[str], None] | None) -> None:
    if log_fn is not None:
        log_fn(msg)
    else:
        print(msg, flush=True)


def run_remotion(
    args: list[str],
    *,
    studio_dir: Path | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> None:
    """Invoke `npx remotion ...` inside `explainer_studio/`, streaming output cleanly."""
    target_studio = (studio_dir or STUDIO_DIR).resolve()
    npx = shutil.which("npx")
    if not npx:
        raise FileNotFoundError("未找到 `npx`，请先安装 Node.js。")
    if not (target_studio / "node_modules").is_dir():
        raise FileNotFoundError(
            f"未检测到 {target_studio / 'node_modules'}，请先在 explainer_studio/ 执行 npm install。"
        )
    cmd = [npx, "remotion", *args, *browser_executable_args()]
    _emit_log(f"  [Remotion] {' '.join(cmd)}", log_fn)

    proc = subprocess.Popen(
        cmd,
        cwd=target_studio,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    tail: list[str] = []
    if proc.stdout is not None:
        for raw_line in proc.stdout:
            line = raw_line.rstrip("\r\n")
            if line:
                tail.append(line)
                if len(tail) > 25:
                    tail.pop(0)
                _emit_log(f"    {line}", log_fn)
    rc = proc.wait()
    if rc != 0:
        detail = "\n".join(tail[-8:])
        raise RuntimeError(f"Remotion 命令失败（退出码 {rc}）：{detail}")


def compute_studio_source_digest(studio_dir: Path | None = None) -> str:
    """Hash all TS/TSX files in `explainer_studio/src` to auto-invalidate cache on UI edits."""
    src_root = ((studio_dir or STUDIO_DIR) / "src").resolve()
    if not src_root.is_dir():
        return "missing-studio-src"
    hasher = hashlib.sha256()
    files = sorted(
        p
        for p in src_root.rglob("*")
        if p.is_file() and p.suffix in (".ts", ".tsx", ".css", ".json")
    )
    for path in files:
        rel = path.relative_to(src_root).as_posix()
        hasher.update(rel.encode("utf-8"))
        hasher.update(b"\0")
        hasher.update(path.read_bytes())
        hasher.update(b"\0")
    return hasher.hexdigest()[:16]


def build_scene_render_props(timeline: dict[str, Any], scene_index: int) -> dict[str, Any]:
    """Build cache-invariant single-scene input props (`ExplainerSceneInputProps`).

    All frame numbers inside lines and captions are shifted relative to `scene.start_frame`,
    so changing another scene's length never alters this scene's props or cache key.
    """
    scenes = timeline.get("scenes") or []
    if not (0 <= scene_index < len(scenes)):
        raise IndexError(f"scene_index {scene_index} out of range (0..{len(scenes) - 1})")

    scene = scenes[scene_index]
    s0 = int(scene["start_frame"])
    dur = max(1, int(scene.get("duration_frames") or (int(scene["end_frame"]) - s0)))

    normalized_lines: list[dict[str, Any]] = []
    for line in scene.get("lines") or []:
        caps = [
            {
                "text": str(cap["text"]),
                "start_frame": max(0, int(cap["start_frame"]) - s0),
                "end_frame": max(1, int(cap["end_frame"]) - s0),
            }
            for cap in (line.get("captions") or [])
        ]
        normalized_lines.append(
            {
                "id": line["id"],
                "text": line["text"],
                "start_frame": max(0, int(line["start_frame"]) - s0),
                "end_frame": max(1, int(line["end_frame"]) - s0),
                "audio_start_frame": max(0, int(line["audio_start_frame"]) - s0),
                "audio_end_frame": max(1, int(line["audio_end_frame"]) - s0),
                "captions": caps,
                "cues": dict(line.get("cues") or {}),
                "cues_abs": dict(line.get("cues") or {}),
            }
        )

    cues_local = dict(scene.get("cues") or {})
    scene_local = {
        "id": scene["id"],
        "component": scene["component"],
        "chapter": scene["chapter"],
        "chapter_index": int(scene.get("chapter_index") or 0),
        "title": str(scene.get("title") or ""),
        "subtitle": str(scene.get("subtitle") or ""),
        "props": dict(scene.get("props") or {}),
        "start_frame": 0,
        "end_frame": dur,
        "duration_frames": dur,
        "cues": cues_local,
        "cues_abs": cues_local,
        "lines": normalized_lines,
    }
    return {
        "episode_id": timeline["episode_id"],
        "series_title": timeline["series_title"],
        "episode_number": timeline["episode_number"],
        "title": "" if scene.get("title") else str(timeline.get("title") or ""),
        "fps": int(timeline["fps"]),
        "width": int(timeline["width"]),
        "height": int(timeline["height"]),
        "scene_index": int(scene_index),
        "total_scenes": len(scenes),
        "total_chapters": len(timeline.get("chapters") or []) or len(scenes),
        "scene": scene_local,
    }


def scene_cache_hash(
    timeline: dict[str, Any],
    scene_index: int,
    *,
    studio_digest: str | None = None,
) -> str:
    """Compute a deterministic hash for one scene, invariant to sibling scene timings."""
    digest = studio_digest if studio_digest is not None else compute_studio_source_digest()
    payload = {
        "version": "explainer-scene-v1",
        "studio": digest,
        "scene_props": build_scene_render_props(timeline, scene_index),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def cover_cache_hash(
    timeline: dict[str, Any],
    *,
    studio_digest: str | None = None,
) -> str:
    """Compute a deterministic cache hash for `ExplainerCover` still image."""
    digest = studio_digest if studio_digest is not None else compute_studio_source_digest()
    scenes = timeline.get("scenes") or []
    token_source = next(
        (
            s.get("props")
            for s in scenes
            if s.get("component") in ("TitleRevealScene", "TokenSplitScene")
            and isinstance((s.get("props") or {}).get("tokens"), list)
            and isinstance((s.get("props") or {}).get("tokenIds"), list)
            and len((s.get("props") or {}).get("tokens") or []) > 0
        ),
        {},
    )
    scene_summaries = [
        {
            "id": s.get("id"),
            "component": s.get("component"),
            "chapter": s.get("chapter"),
            "title": s.get("title"),
            "subtitle": s.get("subtitle"),
        }
        for s in scenes
    ]
    payload = {
        "version": "explainer-cover-v2",
        "studio": digest,
        "series_title": timeline.get("series_title"),
        "episode_number": timeline.get("episode_number"),
        "title": timeline.get("title"),
        "cover_headline": timeline.get("cover_headline"),
        "cover_highlight": timeline.get("cover_highlight"),
        "cover_badge": timeline.get("cover_badge"),
        "duration_sec": timeline.get("duration_sec"),
        "chapters": timeline.get("chapters") or [],
        "scene_summaries": scene_summaries,
        "width": int(timeline.get("width") or 1920),
        "height": int(timeline.get("height") or 1080),
        "word": (token_source or {}).get("word"),
        "decimalNote": (token_source or {}).get("decimalNote"),
        "tokens": (token_source or {}).get("tokens"),
        "tokenIds": (token_source or {}).get("tokenIds"),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def concat_scene_mp4s(scene_videos: list[Path], out_mp4: Path) -> None:
    """Concatenate per-scene MP4 clips losslessly via FFmpeg concat demuxer."""
    if not scene_videos:
        raise ValueError("scene_videos must not be empty.")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    if len(scene_videos) == 1:
        shutil.copy2(scene_videos[0], out_mp4)
        return

    ff = resolve_ffmpeg()
    with tempfile.TemporaryDirectory(dir=out_mp4.parent) as tmp:
        tmp_dir = Path(tmp)
        concat_list = tmp_dir / "concat.txt"
        entries = []
        for clip in scene_videos:
            escaped = str(clip.resolve()).replace("'", "'\\''")
            entries.append(f"file '{escaped}'")
        concat_list.write_text("\n".join(entries) + "\n", encoding="utf-8")

        tmp_out = tmp_dir / "raw_concat.mp4"
        subprocess.run(
            [
                ff,
                "-hide_banner",
                "-v",
                "warning",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(tmp_out),
            ],
            check=True,
        )
        tmp_out.replace(out_mp4)


def explainer_master_filter(ff: str, wav: Path, *, target_lufs: float = -13.0) -> str:
    """Stereo-preserving broadcast mastering targeting -13 LUFS with gentle compression."""
    pre_chain = (
        "aresample=48000,"
        "highpass=f=70,"
        "equalizer=f=3400:t=q:w=1.2:g=1.4,"
        "acompressor=threshold=-18dB:ratio=2.0:attack=8:release=120:makeup=1.5"
    )
    probe = subprocess.run(
        [
            ff,
            "-nostats",
            "-i",
            str(wav),
            "-af",
            f"{pre_chain},loudnorm=print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    gain = 0.0
    if "{" in probe.stderr:
        try:
            measurement, _ = json.JSONDecoder().raw_decode(
                probe.stderr[probe.stderr.rindex("{") :]
            )
            input_i = float(measurement["input_i"])
            if math.isfinite(input_i):
                gain = max(-12.0, min(14.0, target_lufs - input_i))
        except (ValueError, KeyError, TypeError):
            gain = 0.0
    return (
        f"{pre_chain},"
        f"volume={gain:.3f}dB,"
        "alimiter=limit=0.8912:attack=5:release=60:level=0:latency=1"
    )


def mux_video_and_audio(
    raw_video: Path,
    master_wav: Path,
    final_mp4: Path,
    *,
    audio_polish: bool = True,
    audio_offset_sec: float = 0.0,
    audio_duration_sec: float | None = None,
) -> None:
    """Mux silent rendered video with mastered audio slice or full episode WAV."""
    ff = resolve_ffmpeg()
    with tempfile.TemporaryDirectory(dir=final_mp4.parent) as tmp:
        tmp_dir = Path(tmp)
        audio_input = master_wav
        if audio_duration_sec is not None or audio_offset_sec > 0.0:
            sliced_wav = tmp_dir / "slice.wav"
            trim_cmd = [ff, "-hide_banner", "-v", "warning", "-y"]
            if audio_offset_sec > 0.0:
                trim_cmd.extend(["-ss", f"{audio_offset_sec:.6f}"])
            trim_cmd.extend(["-i", str(master_wav)])
            if audio_duration_sec is not None:
                trim_cmd.extend(["-t", f"{audio_duration_sec:.6f}"])
            trim_cmd.extend(["-c", "copy", str(sliced_wav)])
            subprocess.run(trim_cmd, check=True)
            audio_input = sliced_wav

        audio_chain = (
            explainer_master_filter(ff, audio_input)
            if audio_polish
            else "aresample=48000"
        )
        v_args = video_encoder_args(ff)
        tmp_mp4 = tmp_dir / "final.mp4"
        subprocess.run(
            [
                ff,
                "-hide_banner",
                "-v",
                "warning",
                "-y",
                "-i",
                str(raw_video),
                "-i",
                str(audio_input),
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                *v_args,
                "-af",
                audio_chain,
                "-ac",
                "2",
                "-ar",
                "48000",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                "-shortest",
                str(tmp_mp4),
            ],
            check=True,
        )
        tmp_mp4.replace(final_mp4)


def extract_preview_frames(
    final_mp4: Path,
    timeline: dict[str, Any],
    frames_dir: Path,
    *,
    max_frames: int = 12,
) -> list[Path]:
    """Extract representative cue & midpoint keyframes across all scenes."""
    ff = resolve_ffmpeg()
    frames_dir.mkdir(parents=True, exist_ok=True)
    for stale in frames_dir.glob("*.png"):
        stale.unlink()

    fps = float(timeline.get("fps") or 30)
    min_gap_frames = max(8, round(fps * 0.45))
    scenes = timeline.get("scenes") or []

    sample_points: list[tuple[str, int]] = []
    for scene in scenes:
        sid = str(scene["id"])
        start_f = int(scene["start_frame"])
        end_f = int(scene["end_frame"])
        dur_f = max(2, end_f - start_f)
        mid_f = start_f + dur_f // 2
        cues_abs = sorted(
            ((k, int(v)) for k, v in (scene.get("cues_abs") or {}).items()),
            key=lambda item: item[1],
        )

        candidates: list[tuple[str, int]] = []
        if cues_abs:
            selected_cues: list[tuple[str, int]]
            if len(cues_abs) <= 2:
                selected_cues = cues_abs
            else:
                selected_cues = [cues_abs[0], cues_abs[len(cues_abs) // 2], cues_abs[-1]]
            for cue_id, cue_f in selected_cues:
                candidates.append(
                    (f"{sid}_{cue_id}", min(end_f - 3, max(start_f + 2, cue_f + 12)))
                )
        else:
            candidates.append((f"{sid}_mid", min(end_f - 3, mid_f)))

        # Keep spaced frames within the scene
        last_picked: int | None = None
        for label, f_no in candidates:
            if last_picked is None or abs(f_no - last_picked) >= min_gap_frames:
                sample_points.append((label, f_no))
                last_picked = f_no

    extracted: list[Path] = []
    for idx, (label, frame_no) in enumerate(sample_points[:max_frames], 1):
        ts = max(0.0, frame_no / fps)
        safe_label = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in label)
        out_png = frames_dir / f"{idx:02d}_{safe_label}_f{frame_no:04d}.png"
        subprocess.run(
            [
                ff,
                "-hide_banner",
                "-v",
                "error",
                "-y",
                "-ss",
                f"{ts:.3f}",
                "-i",
                str(final_mp4),
                "-frames:v",
                "1",
                str(out_png),
            ],
            check=True,
        )
        extracted.append(out_png)
    return extracted


def sync_studio_preview_audio(master_wav: Path, *, studio_dir: Path | None = None) -> Path:
    """Copy `master_audio.wav` into `explainer_studio/public/preview_audio.wav` for Remotion Studio."""
    dest = ((studio_dir or STUDIO_DIR) / "public" / "preview_audio.wav").resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        tmp_wav = Path(tmp) / "preview_audio.wav"
        shutil.copy2(master_wav, tmp_wav)
        tmp_wav.replace(dest)
    return dest


def probe_media_summary(media_path: Path) -> str:
    """Return `ffprobe` format & stream summary text for a rendered MP4."""
    ffprobe = resolve_ffprobe()
    probe = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate,channels,sample_rate",
            "-of",
            "default=noprint_wrappers=1",
            str(media_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return probe.stdout.strip()


def _render_single_scene_mp4(
    timeline: dict[str, Any],
    scene_index: int,
    dest_mp4: Path,
    *,
    studio_dir: Path | None = None,
    log_fn: Callable[[str], None] | None = None,
) -> None:
    scene_props = build_scene_render_props(timeline, scene_index)
    dest_mp4.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest_mp4.parent) as tmp:
        tmp_dir = Path(tmp)
        props_file = tmp_dir / "scene_props.json"
        props_file.write_text(
            json.dumps(scene_props, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        tmp_mp4 = tmp_dir / "scene.mp4"
        run_remotion(
            [
                "render",
                "src/index.ts",
                "ExplainerScene",
                str(tmp_mp4),
                f"--props={props_file}",
                "--pixel-format=yuv420p",
                "--codec=h264",
                "--overwrite",
            ],
            studio_dir=studio_dir,
            log_fn=log_fn,
        )
        tmp_mp4.replace(dest_mp4)


def _prune_stale_cache(cache_dir: Path, active_names: set[str], max_extra: int = 12) -> None:
    extras = sorted(
        (p for p in cache_dir.iterdir() if p.is_file() and p.name not in active_names),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for stale in extras[max_extra:]:
        stale.unlink(missing_ok=True)


def render_episode_incremental(
    timeline: dict[str, Any],
    timeline_path: Path,
    master_wav: Path,
    out_dir: Path,
    *,
    only_scenes: set[str] | None = None,
    force: bool = False,
    verify_frames: bool = False,
    audio_polish: bool = True,
    studio_dir: Path | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
    on_log: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Render an explainer episode with per-scene MP4 caching, or render only `--scene` previews."""
    target_dir = Path(out_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = target_dir / ".scene_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    scenes: list[dict[str, Any]] = list(timeline.get("scenes") or [])
    if not scenes:
        raise ValueError("timeline contains no scenes.")

    fps = float(timeline.get("fps") or 30)
    sync_studio_preview_audio(master_wav, studio_dir=studio_dir)
    studio_digest = compute_studio_source_digest(studio_dir=studio_dir)

    if only_scenes:
        known_ids = {str(s["id"]) for s in scenes}
        unknown = sorted(only_scenes - known_ids)
        if unknown:
            raise ValueError(
                f"指定的分镜 ID 不存在：{', '.join(unknown)}（可用：{', '.join(s['id'] for s in scenes)}）"
            )

        previews: list[str] = []
        rendered_ids: list[str] = []
        total_sel = len(only_scenes)
        done_sel = 0
        for idx, scene in enumerate(scenes):
            sid = str(scene["id"])
            if sid not in only_scenes:
                continue
            done_sel += 1
            if on_progress:
                on_progress(
                    {
                        "stage": "render_scene_preview",
                        "scene_id": sid,
                        "current": done_sel,
                        "total": total_sel,
                    }
                )
            s_hash = scene_cache_hash(timeline, idx, studio_digest=studio_digest)
            cached_clip = cache_dir / f"{sid}_{s_hash}.mp4"
            if force or not cached_clip.is_file() or cached_clip.stat().st_size <= 1024:
                _emit_log(f"  [ScenePreview] 渲染分镜 {sid} ({done_sel}/{total_sel})...", on_log)
                _render_single_scene_mp4(
                    timeline, idx, cached_clip, studio_dir=studio_dir, log_fn=on_log
                )
            else:
                _emit_log(f"  [ScenePreview] 命中分镜缓存 {sid} -> {cached_clip.name}", on_log)

            preview_mp4 = target_dir / f"preview_{sid}.mp4"
            start_sec = max(0.0, int(scene["start_frame"]) / fps)
            dur_sec = max(0.2, int(scene["duration_frames"]) / fps)
            mux_video_and_audio(
                cached_clip,
                master_wav,
                preview_mp4,
                audio_polish=audio_polish,
                audio_offset_sec=start_sec,
                audio_duration_sec=dur_sec,
            )
            previews.append(str(preview_mp4))
            rendered_ids.append(sid)

        return {
            "mode": "scene_preview",
            "previews": previews,
            "rendered_scenes": rendered_ids,
            "cache_hits": [],
            "final_mp4": None,
            "cover_jpg": None,
            "master_wav": str(master_wav),
            "timeline_path": str(timeline_path),
            "srt_path": str(target_dir / "captions.srt"),
            "preview_frames": [],
            "chapters_text": format_bilibili_chapters(timeline),
        }

    # Full episode incremental build
    scene_mp4s: list[Path] = []
    cache_hits: list[str] = []
    rendered_scenes: list[str] = []
    active_cache_names: set[str] = set()
    total = len(scenes)

    for idx, scene in enumerate(scenes):
        sid = str(scene["id"])
        s_hash = scene_cache_hash(timeline, idx, studio_digest=studio_digest)
        cached_clip = cache_dir / f"{sid}_{s_hash}.mp4"
        active_cache_names.add(cached_clip.name)

        hit = not force and cached_clip.is_file() and cached_clip.stat().st_size > 1024
        if on_progress:
            on_progress(
                {
                    "stage": "render_scenes",
                    "scene_id": sid,
                    "current": idx + 1,
                    "total": total,
                    "cached": hit,
                }
            )
        if hit:
            cache_hits.append(sid)
            _emit_log(f"  [Cache HIT] {sid} ({idx + 1}/{total}) <- {cached_clip.name}", on_log)
        else:
            _emit_log(f"  [Render] {sid} ({idx + 1}/{total})...", on_log)
            _render_single_scene_mp4(
                timeline, idx, cached_clip, studio_dir=studio_dir, log_fn=on_log
            )
            rendered_scenes.append(sid)
        scene_mp4s.append(cached_clip)

    raw_video = target_dir / "video_raw.mp4"
    _emit_log(
        f"  [Concat] 无损拼接 {len(scene_mp4s)} 段分镜（命中缓存 {len(cache_hits)}/{total}）...",
        on_log,
    )
    concat_scene_mp4s(scene_mp4s, raw_video)

    c_hash = cover_cache_hash(timeline, studio_digest=studio_digest)
    cached_cover = cache_dir / f"cover_{c_hash}.jpg"
    active_cache_names.add(cached_cover.name)
    cover_jpg = target_dir / "cover.jpg"
    if force or not cached_cover.is_file() or cached_cover.stat().st_size <= 1024:
        with tempfile.TemporaryDirectory(dir=cache_dir) as tmp:
            tmp_cover = Path(tmp) / "cover.jpg"
            run_remotion(
                [
                    "still",
                    "src/index.ts",
                    "ExplainerCover",
                    str(tmp_cover),
                    f"--props={timeline_path}",
                    "--image-format=jpeg",
                    "--jpeg-quality=92",
                    "--overwrite",
                ],
                studio_dir=studio_dir,
                log_fn=on_log,
            )
            tmp_cover.replace(cached_cover)
    shutil.copy2(cached_cover, cover_jpg)

    final_mp4 = target_dir / f"{timeline['episode_id']}.mp4"
    if on_progress:
        on_progress({"stage": "mux_audio", "current": total, "total": total})
    _emit_log("  [Mux] 合成最终成片与 -13 LUFS 立体声响度母带...", on_log)
    mux_video_and_audio(raw_video, master_wav, final_mp4, audio_polish=audio_polish)

    probe_text = probe_media_summary(final_mp4)
    preview_frames: list[Path] = []
    if verify_frames:
        preview_frames = extract_preview_frames(
            final_mp4, timeline, target_dir / "preview_frames"
        )

    _prune_stale_cache(cache_dir, active_cache_names)

    return {
        "mode": "full",
        "final_mp4": str(final_mp4),
        "cover_jpg": str(cover_jpg),
        "master_wav": str(master_wav),
        "timeline_path": str(timeline_path),
        "srt_path": str(target_dir / "captions.srt"),
        "cache_hits": cache_hits,
        "rendered_scenes": rendered_scenes,
        "total_scenes": total,
        "preview_frames": [str(p) for p in preview_frames],
        "probe": probe_text,
        "chapters_text": format_bilibili_chapters(timeline),
    }
