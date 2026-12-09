"""Forced alignment, static preflight script checker, chapter formatter, and timeline assembly."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from scipy.signal import resample_poly

from broadcast import _level_voice_clip, display_caption, normalized, phrases
from explainer.pronunciation import resolve_spoken_text
from explainer.providers.base import (
    clear_mlx_cache,
    collect_script_lines,
    resolve_hf_model_dir,
)
from explainer.providers.volc import is_volc_configured
from explainer.schema import ExplainerScript, validate_scene_props
from explainer.sfx import SUPPORTED_SFX, mix_audio_track, write_pcm16_wav_multi
from hexmedia import ALIGNER_MODEL
from media_utils import SubtitleCue, write_srt_file
from narration import read_pcm

ALIGNER_REVISION = "0e1a68e91d815300c7c9754b2a7639378b23db15"


def build_char_alignment(
    spoken_text: str,
    aligned_items: list[tuple[str, float, float]],
) -> tuple[dict[int, float], list[tuple[int, int, float, float]]]:
    """Map normalized character indices in `spoken_text` to timestamps and spans."""
    chars = normalized(spoken_text)
    offsets: dict[int, float] = {}
    spans: list[tuple[int, int, float, float]] = []
    if not chars or not aligned_items:
        return offsets, spans

    cursor = 0
    for item_text, start_t, end_t in aligned_items:
        token = normalized(item_text)
        if not token:
            continue
        pos = chars.find(token, cursor)
        if pos < 0:
            continue
        s_t = max(0.0, float(start_t))
        e_t = max(s_t, float(end_t))
        offsets[pos] = s_t
        spans.append((pos, pos + len(token), s_t, e_t))
        cursor = pos + len(token)
    return offsets, spans


def lookup_char_time(
    char_pos: int,
    total_chars: int,
    offsets: dict[int, float],
    spans: list[tuple[int, int, float, float]],
    duration_sec: float,
) -> float:
    """Resolve an exact, span-interpolated, or proportional timestamp for `char_pos`."""
    if total_chars <= 0 or duration_sec <= 0.0:
        return 0.0
    pos = max(0, min(char_pos, total_chars))
    if pos in offsets:
        return max(0.0, min(duration_sec, offsets[pos]))
    if not spans:
        return max(0.0, min(duration_sec, duration_sec * pos / max(1, total_chars)))

    prev_span: tuple[int, int, float, float] | None = None
    next_span: tuple[int, int, float, float] | None = None
    for span in spans:
        s_c, e_c, s_t, e_t = span
        if s_c <= pos < e_c:
            frac = (pos - s_c) / max(1, e_c - s_c)
            return max(0.0, min(duration_sec, s_t + (e_t - s_t) * frac))
        if e_c <= pos:
            prev_span = span
        elif s_c > pos and next_span is None:
            next_span = span
            break

    if prev_span is not None and next_span is not None:
        _, p_end_c, _, p_end_t = prev_span
        n_start_c, _, n_start_t, _ = next_span
        if n_start_c > p_end_c:
            frac = (pos - p_end_c) / (n_start_c - p_end_c)
            return max(0.0, min(duration_sec, p_end_t + (n_start_t - p_end_t) * frac))
        return max(0.0, min(duration_sec, p_end_t))

    if prev_span is not None:
        _, p_end_c, _, p_end_t = prev_span
        rem_chars = max(1, total_chars - p_end_c)
        frac = (pos - p_end_c) / rem_chars
        return max(0.0, min(duration_sec, p_end_t + max(0.0, duration_sec - p_end_t) * frac))

    assert next_span is not None
    n_start_c, _, n_start_t, _ = next_span
    frac = pos / max(1, n_start_c)
    return max(0.0, min(duration_sec, n_start_t * frac))


def resolve_cue_time(
    cue_match: str,
    spoken_text: str,
    offsets: dict[int, float],
    spans: list[tuple[int, int, float, float]],
    duration_sec: float,
    min_search_char: int = 0,
) -> tuple[float, int]:
    """Locate `cue_match` in `spoken_text` and return `(time_sec, next_search_pos)`."""
    chars = normalized(spoken_text)
    needle = normalized(cue_match)
    if not chars or not needle:
        return 0.0, min_search_char
    pos = chars.find(needle, max(0, min_search_char))
    if pos < 0:
        pos = chars.find(needle)
    if pos < 0:
        fallback_pos = min(max(0, min_search_char), len(chars))
        t = lookup_char_time(fallback_pos, len(chars), offsets, spans, duration_sec)
        return t, min_search_char
    t = lookup_char_time(pos, len(chars), offsets, spans, duration_sec)
    return t, pos + len(needle)


def align_line_captions(
    display_text: str,
    spoken_text: str,
    aligned_items: list[tuple[str, float, float]],
    duration_sec: float,
    lang: str = "zh",
) -> tuple[list[tuple[float, str]], dict[int, float], list[tuple[int, int, float, float]]]:
    """Compute caption clause start timestamps and alignment maps for a single line."""
    offsets, spans = build_char_alignment(spoken_text, aligned_items)
    display_parts = phrases(display_text, lang=lang)
    if len(display_parts) <= 1:
        return [(0.0, display_caption(display_text, lang=lang))], offsets, spans

    spoken_norm = normalized(spoken_text)
    display_norm = normalized(display_text)
    spoken_parts = (
        display_parts if spoken_norm == display_norm else phrases(spoken_text, lang=lang)
    )

    times: list[tuple[float, str]] = []
    if len(spoken_parts) == len(display_parts) and spoken_norm:
        cursor = 0
        total_chars = len(spoken_norm)
        for idx, (sp_part, disp_part) in enumerate(
            zip(spoken_parts, display_parts, strict=True)
        ):
            target = lookup_char_time(cursor, total_chars, offsets, spans, duration_sec)
            start = (
                0.0
                if idx == 0
                else min(
                    max(0.0, duration_sec - 0.12 * (len(display_parts) - idx)),
                    max(times[-1][0] + 0.12, target),
                )
            )
            times.append((start, display_caption(disp_part, lang=lang)))
            cursor += len(normalized(sp_part))
        return times, offsets, spans

    total_disp = max(1, sum(max(1, len(normalized(p))) for p in display_parts))
    acc = 0
    for idx, disp_part in enumerate(display_parts):
        target = duration_sec * acc / total_disp
        start = (
            0.0
            if idx == 0
            else min(
                max(0.0, duration_sec - 0.12 * (len(display_parts) - idx)),
                max(times[-1][0] + 0.12, target),
            )
        )
        times.append((start, display_caption(disp_part, lang=lang)))
        acc += max(1, len(normalized(disp_part)))
    return times, offsets, spans


def _load_forced_aligner() -> Any | None:
    try:
        from mlx_audio.stt import load
    except ImportError:
        return None
    try:
        model_dir = resolve_hf_model_dir(
            ALIGNER_MODEL,
            ALIGNER_REVISION,
            required_files=("model.safetensors",),
        )
        return load(model_dir)
    except Exception as exc:
        print(f"  [Aligner] 未加载强制对齐模型，回退至比例对齐：{exc}", flush=True)
        return None


def check_script(script: ExplainerScript) -> dict[str, Any]:
    """Static preflight validation for components, props, SFX names, cues, and TTS text."""
    errors: list[str] = []
    warnings: list[str] = []
    pronunciation_preview: list[dict[str, Any]] = []
    lines_checked = 0
    cues_checked = 0

    if script.bgm_path:
        bgm_file = Path(script.bgm_path).expanduser()
        if not bgm_file.is_file():
            errors.append(f"自定义 BGM 文件不存在：{bgm_file}")

    volc_ready = is_volc_configured()
    if script.tts_provider == "volc" and not volc_ready:
        warnings.append(
            "未检测到 VOLC_TTS_API_KEY（可在 .env 中配置），当前仅可检查或使用 mlx 本机配音。"
        )

    for scene in script.scenes:
        for prop_err in validate_scene_props(scene.component, scene.props):
            errors.append(f"分镜 {scene.id}: {prop_err}")

        if scene.transition_sfx and scene.transition_sfx not in SUPPORTED_SFX:
            errors.append(
                f"分镜 {scene.id} 的 transition_sfx '{scene.transition_sfx}' 不受支持，"
                f"可选：{', '.join(sorted(SUPPORTED_SFX))}"
            )

        for line in scene.lines:
            lines_checked += 1
            if line.sfx_at_start and line.sfx_at_start not in SUPPORTED_SFX:
                errors.append(
                    f"台词 {scene.id}/{line.id} 的 sfx_at_start '{line.sfx_at_start}' 不受支持。"
                )

            spoken_text, source = resolve_spoken_text(
                line.text, line.spoken, script.pronunciation_map
            )
            spoken_norm = normalized(spoken_text)
            line_char_len = len(spoken_norm)
            if line_char_len > 65:
                warnings.append(
                    f"台词 {scene.id}/{line.id} 偏长（{line_char_len} 字），建议拆成两句以提升节奏感。"
                )

            search_cursor = 0
            line_cue_ok = True
            for cue in line.cues:
                cues_checked += 1
                if cue.sfx and cue.sfx not in SUPPORTED_SFX:
                    errors.append(
                        f"节点 {scene.id}/{line.id}/{cue.id} 的音效 '{cue.sfx}' 不受支持。"
                    )
                    line_cue_ok = False
                needle = normalized(cue.match)
                if not needle:
                    errors.append(
                        f"节点 {scene.id}/{line.id}/{cue.id} 的触发词 '{cue.match}' 不含有效中英文字符。"
                    )
                    line_cue_ok = False
                    continue
                pos = spoken_norm.find(needle, search_cursor)
                if pos < 0:
                    anywhere = spoken_norm.find(needle)
                    if anywhere < 0:
                        errors.append(
                            f"节点 {scene.id}/{line.id}/{cue.id} 的触发词 '{cue.match}' "
                            f"未出现在实际读音 '{spoken_text}' 中。"
                        )
                        line_cue_ok = False
                    else:
                        warnings.append(
                            f"节点 {scene.id}/{line.id}/{cue.id} 的触发词 '{cue.match}' "
                            "顺序早于上一节点，建议使用不重叠的后置词精确对齐。"
                        )
                        search_cursor = anywhere + len(needle)
                else:
                    search_cursor = pos + len(needle)

            pronunciation_preview.append(
                {
                    "scene_id": scene.id,
                    "line_id": line.id,
                    "text": line.text,
                    "resolved_spoken": spoken_text,
                    "source": source,
                    "cues_ok": line_cue_ok,
                }
            )

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "scenes_checked": len(script.scenes),
        "lines_checked": lines_checked,
        "cues_checked": cues_checked,
        "volc_configured": volc_ready,
        "pronunciation_preview": pronunciation_preview,
    }


def format_bilibili_chapters(timeline: dict[str, Any]) -> str:
    """Format timeline chapters as Bilibili timestamp lines (MM:SS or HH:MM:SS)."""
    fps = float(timeline.get("fps") or 30)
    total_sec = float(timeline.get("duration_sec") or 0.0)
    use_hours = total_sec >= 3600.0
    lines: list[str] = []
    for chapter in timeline.get("chapters") or []:
        sec = max(0, int(float(chapter.get("start_frame") or 0) / fps))
        if use_hours:
            hh = sec // 3600
            mm = (sec % 3600) // 60
            ss = sec % 60
            stamp = f"{hh:02d}:{mm:02d}:{ss:02d}"
        else:
            mm = sec // 60
            ss = sec % 60
            stamp = f"{mm:02d}:{ss:02d}"
        title = str(chapter.get("title") or "").strip()
        if title:
            lines.append(f"{stamp} {title}")
    return "\n".join(lines)


def align_and_assemble(
    script: ExplainerScript,
    wav_paths: list[Path],
    out_dir: Path,
    speaker: str,
    *,
    bgm_path: Path | str | None = None,
) -> tuple[dict[str, Any], Path, Path]:
    """Align narration lines, resolve visual/audio cues, mix stereo track, and export artifacts."""
    flat_lines = collect_script_lines(script)
    if len(wav_paths) != len(flat_lines):
        raise ValueError(
            f"WAV count ({len(wav_paths)}) does not match script lines ({len(flat_lines)})."
        )
    if not wav_paths:
        raise ValueError("No audio lines provided.")

    target_dir = Path(out_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    fps = int(script.fps)
    rate, _ = read_pcm(wav_paths[0])

    def _frame_at(sample: int) -> int:
        return round(sample * fps / rate)

    aligner = _load_forced_aligner()
    voice_chunks: list[np.ndarray] = []
    sfx_events: list[tuple[int, str, float]] = []
    srt_cues: list[SubtitleCue] = []
    scenes_out: list[dict[str, Any]] = []
    chapters_out: list[dict[str, Any]] = []
    seen_chapters: dict[str, int] = {}

    cursor_sample = 0
    cursor_frame = 0
    wav_idx = 0

    try:
        for scene in script.scenes:
            if scene.chapter not in seen_chapters:
                seen_chapters[scene.chapter] = len(chapters_out)
                chapters_out.append(
                    {
                        "index": seen_chapters[scene.chapter],
                        "title": scene.chapter,
                        "start_frame": cursor_frame,
                    }
                )
            chapter_index = seen_chapters[scene.chapter]
            scene_start_sample = cursor_sample
            scene_start_frame = cursor_frame

            if scene.transition_sfx:
                sfx_events.append((scene_start_sample, scene.transition_sfx, 0.56))

            lead_samples = round(scene.lead_in * rate)
            if lead_samples > 0:
                voice_chunks.append(np.zeros(lead_samples, dtype=np.float32))
                cursor_sample += lead_samples

            scene_cues_local: dict[str, int] = {}
            scene_cues_abs: dict[str, int] = {}
            lines_out: list[dict[str, Any]] = []

            for line in scene.lines:
                wav_path = wav_paths[wav_idx]
                wav_idx += 1
                sr, raw = read_pcm(wav_path)
                samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
                if sr != rate:
                    factor = math.gcd(sr, rate)
                    samples = resample_poly(samples, rate // factor, sr // factor).astype(
                        np.float32, copy=False
                    )
                samples = _level_voice_clip(samples)
                dur_sec = len(samples) / rate

                line_start_sample = cursor_sample
                line_start_frame = _frame_at(line_start_sample)
                if line.sfx_at_start:
                    sfx_events.append((line_start_sample, line.sfx_at_start, 0.50))

                spoken_text, _ = resolve_spoken_text(
                    line.text, line.spoken, script.pronunciation_map
                )
                aligned_items: list[tuple[str, float, float]] = []
                if aligner is not None:
                    try:
                        res = aligner.generate(
                            str(wav_path), text=spoken_text, language="Chinese"
                        )
                        aligned_items = [
                            (item.text, float(item.start_time), float(item.end_time))
                            for item in res.items
                        ]
                    except Exception as exc:
                        print(f"  [Aligner] {line.id} 对齐回退：{exc}", flush=True)

                caption_timings, offsets, spans = align_line_captions(
                    line.text, spoken_text, aligned_items, dur_sec, lang="zh"
                )

                search_char = 0
                line_cues_local: dict[str, int] = {}
                line_cues_abs: dict[str, int] = {}
                for cue in line.cues:
                    cue_sec, search_char = resolve_cue_time(
                        cue.match,
                        spoken_text,
                        offsets,
                        spans,
                        dur_sec,
                        min_search_char=search_char,
                    )
                    cue_sample = line_start_sample + round(cue_sec * rate)
                    cue_abs_frame = _frame_at(cue_sample)
                    cue_local_frame = max(0, cue_abs_frame - scene_start_frame)
                    line_cues_local[cue.id] = cue_local_frame
                    line_cues_abs[cue.id] = cue_abs_frame
                    scene_cues_local[cue.id] = cue_local_frame
                    scene_cues_abs[cue.id] = cue_abs_frame
                    if cue.sfx:
                        sfx_events.append((cue_sample, cue.sfx, 0.48))

                audio_end_sample = line_start_sample + len(samples)
                audio_end_frame = max(line_start_frame + 1, _frame_at(audio_end_sample))

                hold_samples = round(line.hold * rate)
                voice_chunks.append(samples)
                if hold_samples > 0:
                    voice_chunks.append(np.zeros(hold_samples, dtype=np.float32))
                cursor_sample = audio_end_sample + hold_samples
                line_end_frame = max(audio_end_frame, _frame_at(cursor_sample))

                line_captions_out: list[dict[str, Any]] = []
                for idx, (t_sec, shown) in enumerate(caption_timings):
                    next_t = (
                        caption_timings[idx + 1][0]
                        if idx + 1 < len(caption_timings)
                        else dur_sec
                    )
                    c_start_f = _frame_at(line_start_sample + round(t_sec * rate))
                    c_end_f = max(
                        c_start_f + 1,
                        _frame_at(line_start_sample + round(next_t * rate)),
                    )
                    if line_captions_out and c_start_f < line_captions_out[-1]["end_frame"]:
                        c_start_f = line_captions_out[-1]["end_frame"]
                        c_end_f = max(c_start_f + 1, c_end_f)
                    line_captions_out.append(
                        {
                            "text": shown,
                            "start_frame": c_start_f,
                            "end_frame": c_end_f,
                        }
                    )
                    srt_cues.append(
                        SubtitleCue(
                            len(srt_cues) + 1,
                            c_start_f / fps,
                            c_end_f / fps,
                            [shown],
                        )
                    )

                lines_out.append(
                    {
                        "id": line.id,
                        "text": line.text,
                        "spoken": spoken_text,
                        "start_frame": line_start_frame,
                        "end_frame": line_end_frame,
                        "audio_start_frame": line_start_frame,
                        "audio_end_frame": audio_end_frame,
                        "captions": line_captions_out,
                        "cues": line_cues_local,
                        "cues_abs": line_cues_abs,
                    }
                )

            tail_samples = round(scene.tail_out * rate)
            if tail_samples > 0:
                voice_chunks.append(np.zeros(tail_samples, dtype=np.float32))
                cursor_sample += tail_samples

            scene_end_frame = max(scene_start_frame + 1, _frame_at(cursor_sample))
            cursor_frame = scene_end_frame
            scenes_out.append(
                {
                    "id": scene.id,
                    "component": scene.component,
                    "chapter": scene.chapter,
                    "chapter_index": chapter_index,
                    "title": scene.title,
                    "subtitle": scene.subtitle,
                    "props": scene.props,
                    "start_frame": scene_start_frame,
                    "end_frame": scene_end_frame,
                    "duration_frames": scene_end_frame - scene_start_frame,
                    "cues": scene_cues_local,
                    "cues_abs": scene_cues_abs,
                    "lines": lines_out,
                }
            )
    finally:
        if aligner is not None:
            del aligner
            clear_mlx_cache()

    total_frames = scenes_out[-1]["end_frame"]
    target_samples = round(total_frames * rate / fps)
    voice_track = np.concatenate(voice_chunks) if voice_chunks else np.zeros(0, dtype=np.float32)
    if len(voice_track) < target_samples:
        voice_track = np.pad(voice_track, (0, target_samples - len(voice_track)))
    elif len(voice_track) > target_samples:
        voice_track = voice_track[:target_samples]

    mixed = mix_audio_track(
        voice_track,
        rate,
        sfx_events,
        bgm_enabled=script.bgm_enabled,
        bgm_gain=script.bgm_gain,
        bgm_path=bgm_path if bgm_path is not None else script.bgm_path,
        stereo=True,
    )

    master_wav = target_dir / "master_audio.wav"
    write_pcm16_wav_multi(master_wav, mixed, rate)

    srt_path = target_dir / "captions.srt"
    write_srt_file(srt_cues, srt_path)

    timeline = {
        "episode_id": script.episode_id,
        "series_title": script.series_title,
        "episode_number": script.episode_number,
        "title": script.title,
        "cover_headline": script.cover_headline or script.title,
        "cover_highlight": script.cover_highlight,
        "cover_badge": script.cover_badge or script.series_title,
        "fps": fps,
        "width": script.width,
        "height": script.height,
        "total_frames": total_frames,
        "duration_sec": round(total_frames / fps, 3),
        "speaker": speaker,
        "chapters": chapters_out,
        "scenes": scenes_out,
    }
    timeline_path = target_dir / "timeline.json"
    timeline_path.write_text(
        json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return timeline, timeline_path, master_wav
