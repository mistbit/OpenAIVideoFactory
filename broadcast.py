"""Cut an edition on actual spoken-word boundaries and render a moving picture track."""

import bisect
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from huggingface_hub import try_to_load_from_cache
from scipy.signal import resample_poly

from artwork import spaced_text
from editorial import Beat
from hexmedia import aligner_model_id, resolve_hf_cache_dir
from job_progress import report, stage
from media_utils import SubtitleCue, resolve_ffmpeg, write_srt_file
from narration import CUSTOM_REVISION, CUSTOM_VOICE, read_pcm
from studio import H, Shot, W, envelope, text_bitmap

FPS = 30


@lru_cache(maxsize=8)
def _supports_videotoolbox(ff: str) -> bool:
    if sys.platform != "darwin":
        return False
    try:
        out = subprocess.check_output(
            [ff, "-hide_banner", "-encoders"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        )
        return "h264_videotoolbox" in out
    except Exception:
        return False


def video_encoder_args(ff: str, *, crf: str = "17") -> list[str]:
    """Return FFmpeg H.264 encoder flags with explicit BT.709 HD color signaling."""
    color_flags = [
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-color_range",
        "tv",
    ]
    choice = os.getenv("STUDIO_VIDEO_ENCODER", "auto").strip().lower()
    if choice in ("auto", "videotoolbox", "h264_videotoolbox") and _supports_videotoolbox(ff):
        quality = os.getenv("STUDIO_VT_QUALITY", "76").strip() or "76"
        return [
            "-c:v",
            "h264_videotoolbox",
            "-profile:v",
            "high",
            "-q:v",
            quality,
            "-pix_fmt",
            "yuv420p",
            *color_flags,
        ]
    return [
        "-c:v",
        "libx264",
        "-profile:v",
        "high",
        "-preset",
        "veryfast",
        "-crf",
        crf,
        "-pix_fmt",
        "yuv420p",
        *color_flags,
    ]


def display_caption(text: str, lang: str = "zh") -> str:
    """Strip trailing non-expressive punctuation and add clean optical spacing."""
    s = (text or "").strip()
    if not s:
        return s
    if lang == "en":
        s = re.sub(r"[,;:\s]+$", "", s)
        return re.sub(r"\s{2,}", " ", s).strip()
    # Keep ？ and !, strip trailing commas, periods, semicolons, colons, enumeration commas.
    s = re.sub(r"[，。；：、]+$", "", s)
    s = re.sub(r"[，。；：、]+([”’」』])$", r"\1", s)
    return spaced_text(s)


def _split_long_en_clause(clause: str, limit: int = 56) -> list[str]:
    words = clause.split()
    if len(clause) <= limit or len(words) <= 2:
        return [clause]
    chunks, cur = [], ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if cur and len(cand) > limit:
            chunks.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        chunks.append(cur)
    # Rebalance last tiny fragment if possible
    if len(chunks) >= 2 and len(chunks[-1]) < 16:
        prev_words = chunks[-2].split()
        if len(prev_words) >= 4:
            moved = prev_words.pop()
            chunks[-2] = " ".join(prev_words)
            chunks[-1] = f"{moved} {chunks[-1]}"
    return chunks


def phrases(line, lang: str = "zh"):
    """Segment narration cleanly on clause boundaries."""
    text = (line or "").strip()
    if not text:
        return [text]
    if lang == "en":
        raw_clauses = [
            c.strip()
            for c in re.split(r"(?<=[.!?;])\s+|(?<=,)\s+|(?<=—)\s*", text)
            if c.strip()
        ] or [text]
        parts = []
        for clause in raw_clauses:
            parts.extend(_split_long_en_clause(clause, limit=56))
        merged = []
        for part in parts:
            if (
                merged
                and len(merged[-1]) + 1 + len(part) <= 56
                and not merged[-1].endswith((".", "!", "?", '."', '!"', '?"'))
            ):
                merged[-1] = f"{merged[-1]} {part}"
            else:
                merged.append(part)
        result = []
        for part in merged:
            if result and len(part) < 18 and len(result[-1]) + 1 + len(part) <= 66:
                result[-1] = f"{result[-1]} {part}"
            else:
                result.append(part)
        if len(result) > 1 and len(result[0]) < 18 and len(result[0]) + 1 + len(result[1]) <= 66:
            result[1] = f"{result[0]} {result[1]}"
            result.pop(0)
        return result
    matches = re.findall(r".+?(?:[。！？；，]+[”’」』]?|$)", text)
    parts = [m.strip() for m in matches if m.strip()] or [text]
    merged = []
    for part in parts:
        if (
            merged
            and len(merged[-1]) + len(part) <= 23
            and not merged[-1].endswith(("。", "？", "！", "。”", "？”", "！”"))
        ):
            merged[-1] += part
        else:
            merged.append(part)
    # Prevent awkward tiny fragments (< 8 chars) from flashing alone on screen.
    result = []
    for part in merged:
        if result and len(part) < 8 and len(result[-1]) + len(part) <= 28:
            result[-1] += part
        else:
            result.append(part)
    if len(result) > 1 and len(result[0]) < 8 and len(result[0]) + len(result[1]) <= 28:
        result[1] = result[0] + result[1]
        result.pop(0)
    return result


def _stretch_wav(ff: str, src: Path, dst: Path, speed: float) -> Path:
    subprocess.run(
        [
            ff,
            "-hide_banner",
            "-v",
            "error",
            "-y",
            "-i",
            str(src),
            "-af",
            f"atempo={speed:.4f}",
            "-c:a",
            "pcm_s16le",
            str(dst),
        ],
        check=True,
    )
    return dst


def normalized(text):
    return "".join(ch.lower() for ch in text if ch.isalnum())


def caption_offsets(line, path, sec, aligner, lang: str = "zh"):
    parts = phrases(line, lang=lang)
    if len(parts) == 1:
        return [(0.0, line)]
    # Match character offsets to model tokens. A supplied spoken override can differ.
    chars = normalized(line)
    offsets = {}
    if aligner:
        try:
            align_lang = "English" if lang == "en" else "Chinese"
            items = aligner.generate(str(path), text=line, language=align_lang).items
            cursor = 0
            for item in items:
                token = normalized(item.text)
                if not token:
                    continue
                pos = chars.find(token, cursor)
                if pos < 0:
                    continue
                offsets[pos] = item.start_time
                cursor = pos + len(token)
        except Exception:
            offsets = {}
    cursor = 0
    times = []
    for i, part in enumerate(parts):
        target = offsets.get(cursor, sec * cursor / max(1, len(chars)))
        # Leave at least a few frames for every subtitle even for unusual punctuation.
        start = (
            0
            if not i
            else min(sec - 0.12 * (len(parts) - i), max(times[-1][0] + 0.12, target))
        )
        times.append((start, part))
        cursor += len(normalized(part))
    return times


@dataclass
class Clip:
    story_index: int | None
    kind: str
    line: str
    beat: object
    path: Path | None
    samples: np.ndarray
    start: int
    stop: int
    captions: list
    section_meta: tuple[str, int, int, int] | None = None


def write_audio(path, rate, samples):
    pcm = np.clip(np.rint(samples * 32768), -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        f.writeframes(pcm.tobytes())


def chapter_sound(length, rate):
    t = np.arange(length) / rate
    # Quiet, short original two-tone ident in the gap between chapters.
    return (
        0.046
        * np.exp(-t * 18)
        * np.sin(np.pi * np.minimum(t / 0.03, 1) / 2) ** 2
        * (np.sin(2 * np.pi * 432 * t) + 0.45 * np.sin(2 * np.pi * 648 * t))
    )


def _level_voice_clip(samples: np.ndarray, target_rms: float = 0.096) -> np.ndarray:
    """Normalize per-sentence voice loudness to eliminate TTS take-to-take volume jumps."""
    if len(samples) == 0:
        return samples
    active = samples[np.abs(samples) > 0.012]
    if len(active) < 64:
        return samples
    cur_rms = float(np.sqrt(np.mean(active * active)))
    if cur_rms < 0.004:
        return samples
    gain = float(np.clip(target_rms / cur_rms, 0.42, 3.2))
    leveled = samples * gain
    peak = float(np.max(np.abs(leveled)))
    if peak > 0.89:
        leveled = np.tanh(leveled / 0.85) * 0.85
    return leveled.astype(np.float32, copy=False)


def _opening_toc_sfx(duration_samples: int, rate: int, card_count: int) -> np.ndarray:
    """Subtle crystalline UI cascade ticks + smooth zoom-through sub-whoosh for the opening TOC wall."""
    out = np.zeros(duration_samples, dtype=np.float32)
    if duration_samples < rate:
        return out
    # 1. Crystalline glass ticks during 0.06s..0.95s wave charge-in
    n_ticks = min(max(3, card_count), 8)
    tick_len = min(int(rate * 0.032), duration_samples // 4)
    if tick_len > 8:
        tt = np.arange(tick_len, dtype=np.float32) / rate
        ping = (
            0.022
            * np.exp(-tt * 135.0)
            * np.sin(np.pi * np.minimum(tt / 0.003, 1.0) / 2.0) ** 2
            * (np.sin(2 * np.pi * 2180.0 * tt) + 0.5 * np.sin(2 * np.pi * 3270.0 * tt))
        ).astype(np.float32)
        span = min(0.88, (duration_samples / rate) * 0.25)
        for i in range(n_ticks):
            pos = int((0.06 + (span * i / max(1, n_ticks - 1))) * rate)
            end = min(duration_samples, pos + tick_len)
            if end > pos:
                out[pos:end] += ping[: end - pos] * (0.72 + 0.28 * (i / max(1, n_ticks)))

    # 2. Soft low-mid transition whoosh during the final 0.55s Zoom-Through into Story #01
    whoosh_len = min(int(rate * 0.52), duration_samples // 3)
    if whoosh_len > 32:
        wt = np.arange(whoosh_len, dtype=np.float32) / rate
        dur_w = whoosh_len / rate
        env = np.sin(np.pi * (wt / dur_w)) ** 1.8
        # Smooth frequency glide 115 Hz -> 275 Hz
        phase = 2 * np.pi * (115.0 * wt + (160.0 / (2.0 * dur_w)) * (wt * wt))
        whoosh = (0.028 * env * (np.sin(phase) + 0.35 * np.sin(phase * 1.5))).astype(np.float32)
        w_start = max(0, duration_samples - whoosh_len - int(rate * 0.06))
        out[w_start : w_start + whoosh_len] += whoosh
    return out


def internal_quiet(samples, rate):
    """Longest interior low-energy run, on a 10 ms grid at about -38 dBFS."""
    step = round(rate * 0.01)
    whole = len(samples) // step
    if not whole:
        return None
    blocks = samples[: whole * step].reshape(whole, step)
    quiet = np.sqrt(np.mean(blocks**2, axis=1)) < 0.012
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False])).reshape(-1, 2)
    candidates = [(a, b) for a, b in edges if a > 20 and b < whole - 20 and b - a >= 12]
    if not candidates:
        return None
    start, end = max(candidates, key=lambda interval: interval[1] - interval[0])
    return [round(int(n) * step / rate, 3) for n in (start, end)]


def master_filter(ff, wav, *, portrait: bool = False):
    """Apply broadcast vocal polish, platform target LUFS (-14 landscape / -13 Douyin), and -1 dBTP peak limiting."""
    result = subprocess.run(
        [
            ff,
            "-nostats",
            "-i",
            str(wav),
            "-af",
            "highpass=f=70,loudnorm=print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    target_lufs = -13.2 if portrait else -14.2
    gain = 0.0
    needs_limit = False
    if "{" in result.stderr:
        try:
            measurement, _ = json.JSONDecoder().raw_decode(
                result.stderr[result.stderr.rindex("{") :]
            )
            input_i = float(measurement["input_i"])
            input_tp = float(measurement["input_tp"])
            if math.isfinite(input_i):
                gain = min(14.0, target_lufs - input_i)
            if math.isfinite(input_tp) and input_tp + gain > -1.1:
                needs_limit = True
        except (ValueError, KeyError, TypeError):
            gain = 0.0
            needs_limit = True
    chain = f"aresample=48000,highpass=f=70,equalizer=f=3200:t=q:w=1.2:g=1.2,volume={gain:.3f}dB"
    if needs_limit:
        chain += ",alimiter=limit=0.8810:attack=5:release=60:level=0:latency=1"
    return chain


def chapter_groups(brief, script, program, *, lang: str | None = None):
    effective_lang = lang or (program.language if program else "zh")
    is_en = effective_lang == "en"
    opening = (
        program.opening_text(
            script, lang=effective_lang, issue_date=brief.date, channel=brief.channel
        )
        if program
        else ""
    )
    if opening:
        yield (
            "opening",
            None,
            "Intro" if is_en else "开场白",
            None,
            [(opening, Beat(shot="title", hold=0.32))],
        )
    for index, (source, story) in enumerate(
        zip(brief.stories, script.stories, strict=True)
    ):
        pairs = list(zip(story.narration, story.production_beats(source), strict=True))
        yield ("story", index, story.headline, source, pairs)
    if program and program.closing_text(lang=effective_lang):
        yield (
            "closing",
            None,
            "Outro" if is_en else "结束语",
            None,
            [(program.closing_text(lang=effective_lang), Beat(shot="ending", hold=0.42))],
        )


@stage("render")
def export_broadcast(
    brief,
    script,
    paths,
    folder,
    materials,
    *,
    program=None,
    lang: str | None = None,
):
    from digest import (
        canonical_masthead_section,
        extract_metric_callout,
        localize_section,
        render_cover_image,
    )

    folder = folder.resolve()
    ff = resolve_ffmpeg()
    effective_lang = lang or (program.language if program else "zh")
    is_en = effective_lang == "en"
    report("render", done=0, total=len(paths), note="正在对齐字幕和配音")
    aligner = None
    aligner_repo = aligner_model_id()
    local_aligner = Path(aligner_repo).expanduser()
    if local_aligner.is_dir() and (local_aligner / "model.safetensors").is_file():
        weights: str | None = str(local_aligner.resolve() / "model.safetensors")
    else:
        weights = try_to_load_from_cache(aligner_repo, "model.safetensors")
        if not isinstance(weights, str) and (
            os.getenv("HF_HUB_CACHE", "").strip()
            or os.getenv("HUGGINGFACE_HUB_CACHE", "").strip()
            or os.getenv("HF_HOME", "").strip()
        ):
            weights = try_to_load_from_cache(
                aligner_repo,
                "model.safetensors",
                cache_dir=str(resolve_hf_cache_dir()),
            )
        if not isinstance(weights, str):
            home_hub = Path.home() / ".cache" / "huggingface" / "hub"
            if home_hub.is_dir():
                weights = try_to_load_from_cache(
                    aligner_repo,
                    "model.safetensors",
                    cache_dir=str(home_hub),
                )
    if isinstance(weights, str):
        try:
            from mlx_audio.stt import load

            aligner = load(str(Path(weights).parent))
        except ImportError:
            aligner = None
    clips, chapters, takes, cues = [], [], {}, []
    cursor = 0
    rate, _ = read_pcm(paths[0])
    frame_at = lambda sample: round(sample * FPS / rate)
    turns = []
    section_chimes = []
    turn = (
        program.turn_samples(rate)
        if program and len(brief.stories) > 1
        else np.empty(0, np.float32)
    )
    speech_rate = float(program.speech_rate) if program else 1.0
    use_tempo = abs(speech_rate - 1.0) > 1e-3

    # Build localized canonical section names aligned with story order.
    story_sections = [
        (
            canonical_masthead_section(
                getattr(st, "section", "")
                or localize_section(src.section, effective_lang, channel=brief.channel),
                effective_lang,
                channel=brief.channel,
            )
            if is_en
            else (src.section or "要闻")
        )
        for src, st in zip(brief.stories, script.stories, strict=True)
    ]
    unique_sections = list(dict.fromkeys(sec for sec in story_sections if sec))
    section_counts = {
        sec: sum(1 for s in story_sections if s == sec) for sec in unique_sections
    }
    want_section_cards = bool(
        program
        and program.section_cards
        and brief.is_daily
        and len(unique_sections) >= 2
    )
    seen_sections: set[str] = set()
    audio_idx = 0

    with tempfile.TemporaryDirectory(dir=folder) as tempo_tmp:
        tempo_dir = Path(tempo_tmp)
        for kind, si, headline, source, lines in chapter_groups(
            brief, script, program, lang=effective_lang
        ):
            cur_section = story_sections[si] if si is not None else ""
            if (
                want_section_cards
                and kind == "story"
                and source is not None
                and cur_section
                and cur_section not in seen_sections
            ):
                seen_sections.add(cur_section)
                sec_num = unique_sections.index(cur_section) + 1
                sec_samples = round(rate * 1.15)
                sec_prefix = "Section" if is_en else "板块"
                chapters.append((cursor / rate, f"{sec_prefix} · {cur_section}", None, "section"))
                section_chimes.append(cursor + round(rate * 0.12))
                clips.append(
                    Clip(
                        None,
                        "section",
                        "",
                        Beat(shot="title", hold=0.0),
                        None,
                        np.zeros(sec_samples, dtype=np.float32),
                        cursor,
                        cursor + sec_samples,
                        [],
                        section_meta=(
                            cur_section,
                            sec_num,
                            len(unique_sections),
                            section_counts[cur_section],
                        ),
                    )
                )
                cursor += sec_samples
            chapters.append((cursor / rate, headline, source, kind))
            for j, (line, beat) in enumerate(lines):
                path = paths[audio_idx]
                audio_idx += 1
                if use_tempo:
                    path = _stretch_wav(
                        ff, path, tempo_dir / f"tempo-{audio_idx:03d}.wav", speech_rate
                    )
                sr, raw = read_pcm(path)
                samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
                if sr != rate:
                    factor = math.gcd(sr, rate)
                    samples = resample_poly(
                        samples, rate // factor, sr // factor
                    ).astype(np.float32, copy=False)
                if not beat.take:
                    samples = _level_voice_clip(samples)
                sec = len(samples) / rate
                last_line = j + 1 == len(lines)
                hold = max(beat.hold, 0.48) if kind == "story" and last_line else beat.hold
                gap = round(rate * hold)
                next_same_section = (
                    kind == "story"
                    and si + 1 < len(brief.stories)
                    and (
                        not want_section_cards
                        or story_sections[si + 1] == cur_section
                    )
                )
                if len(turn) and kind == "story" and last_line and next_same_section:
                    lead, tail = round(0.09 * rate), round(0.08 * rate)
                    turns.append(cursor + len(samples) + lead)
                    gap = max(gap, lead + len(turn) + tail)
                stop = cursor + len(samples) + gap
                timings = caption_offsets(
                    line, path, sec, aligner if not beat.spoken else None, lang=effective_lang
                )
                caps = []
                for k, (time, part) in enumerate(timings):
                    shown = display_caption(part, lang=effective_lang)
                    first = frame_at(cursor + round(time * rate))
                    caps.append((first, shown))
                    last = frame_at(
                        cursor
                        + round((timings[k + 1][0] if k + 1 < len(timings) else sec) * rate)
                    )
                    if last > first:
                        cues.append(
                            SubtitleCue(len(cues) + 1, first / FPS, last / FPS, [shown])
                        )
                if beat.take:
                    takes[beat.take] = dict(
                        label=beat.reveal or beat.take,
                        seconds=sec,
                        env=envelope(samples),
                        quiet=internal_quiet(samples, rate),
                        text=beat.spoken or line,
                        direction=beat.direction,
                    )
                    shutil.copyfile(path, folder / f"take-{beat.take}.wav")
                clips.append(Clip(si, kind, line, beat, path, samples, cursor, stop, caps))
                cursor = stop
    if audio_idx != len(paths):
        raise ValueError("录音数量与节目分段不符")
    if aligner is not None:
        del aligner
        try:
            import mlx.core as mx

            mx.clear_cache()
        except Exception:
            pass
    voice = np.zeros(cursor, np.float32)
    for c in clips:
        if c.kind != "section":
            voice[c.start : c.start + len(c.samples)] = c.samples
    write_audio(folder / "narration.wav", rate, voice)
    visual_theme = getattr(program, "visual_theme", "cyber") if program else "cyber"
    use_opening_toc = bool(
        (getattr(program, "opening_toc", True) if program else True)
        and visual_theme == "cyber"
        and len(brief.stories) >= 2
    )
    mixed = voice.copy()
    if program is not None:
        if use_opening_toc and clips and clips[0].kind == "opening":
            c0 = clips[0]
            toc_len = c0.stop - c0.start
            mixed[c0.start : c0.stop] += _opening_toc_sfx(toc_len, rate, len(brief.stories))
        for start in turns:
            mixed[start : start + len(turn)] += turn
        for chime_start in section_chimes:
            chime_len = min(int(rate * 0.28), max(0, len(mixed) - chime_start))
            if chime_len > 0:
                mixed[chime_start : chime_start + chime_len] += chapter_sound(chime_len, rate) * 1.15
        bgm = program.bgm_samples(len(mixed), rate, voice)
        if len(bgm):
            mixed += bgm
    else:
        for sec, _, _, _ in chapters[1:]:
            end = round(sec * rate) - int(0.06 * rate)
            size = min(int(rate * 0.23), end)
            if size > 0:
                mixed[end - size : end] += chapter_sound(size, rate)
    write_srt_file(cues, folder / "captions.srt")
    entries = [
        f"{int(sec) // 60:02d}:{int(sec) % 60:02d}  {title}\n{source.source}  {source.url}"
        + (f"\n北京时间 {source.published_at.astimezone(ZoneInfo('Asia/Shanghai')):%Y-%m-%d %H:%M:%S}" if source.published_at else "")
        + (f"\n发布时间依据 {source.feed_url}" if source.feed_url else "")
        for sec, title, source, kind in chapters if kind == "story"
    ]
    (folder / "sources.txt").write_text("\n\n".join(entries) + "\n", encoding="utf-8")
    receipts = [
        {
            "take": k,
            "seconds": round(v["seconds"], 3),
            "longest_internal_quiet_seconds": v["quiet"],
            "text": v["text"],
            "direction": v["direction"],
            "speaker": os.getenv("STUDIO_SPEAKER", "Vivian"),
            "model": CUSTOM_VOICE,
            "revision": CUSTOM_REVISION,
            "seed": 31,
            "sample_rate": rate,
            "sha256": hashlib.sha256(
                (folder / f"take-{k}.wav").read_bytes()
            ).hexdigest(),
        }
        for k, v in takes.items()
    ]
    if receipts:
        (folder / "takes.json").write_text(
            json.dumps(receipts, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    from paper import PaperShot

    directed_comparison = any(c.beat.shot in {"listen", "compare"} for c in clips)
    light = brief.edition_style == "paper" or (brief.edition_style is None and not directed_comparison)
    shot_class = PaperShot if light else Shot
    make_caption = (
        (lambda txt: PaperShot.caption_bitmap(txt, lang=effective_lang))
        if light
        else text_bitmap
    )
    is_briefing = brief.edition_style == "briefing"
    portrait = bool(program and program.aspect == "9:16" and is_briefing)
    frame_w, frame_h = (1080, 1920) if portrait else (W, H)
    if is_briefing:
        from channels import channel_for_brief
        from digest import DigestShot, PortraitDigestShot, _section_cyber_color

        ch_prof = channel_for_brief(brief)
        if portrait:
            shot_class = PortraitDigestShot
            make_caption = lambda txt, acc="#38bdf8": PortraitDigestShot.caption_bitmap(
                txt, lang=effective_lang, theme=visual_theme, accent=acc
            )
        else:
            shot_class = DigestShot
            make_caption = lambda txt, acc="#38bdf8": DigestShot.caption_bitmap(
                txt, lang=effective_lang, theme=visual_theme, accent=acc
            )

    # Pre-compute frame-accurate story directory entries (exact MM:SS timestamps) for Opening TOC Wall
    story_first_start: dict[int, float] = {}
    for c_item in clips:
        if c_item.kind == "story" and c_item.story_index is not None and c_item.story_index not in story_first_start:
            story_first_start[c_item.story_index] = c_item.start / rate
    story_entries = []
    if is_briefing:
        from channels import channel_for_brief
        ch_for_toc = channel_for_brief(brief)
        for idx_s, (src_s, cp_s) in enumerate(zip(brief.stories, script.stories, strict=True)):
            sec_s = story_sections[idx_s]
            narr_s = cp_s.narration[0] if cp_s.narration else ""
            story_entries.append(
                {
                    "index": idx_s,
                    "id": src_s.id,
                    "headline": cp_s.headline,
                    "section": sec_s,
                    "section_short": ch_for_toc.section_short.get(sec_s, sec_s),
                    "start_sec": story_first_start.get(idx_s, 0.0),
                    "metric": extract_metric_callout(narr_s, lang=effective_lang),
                }
            )

    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        scratch = Path(scratch)
        write_audio(scratch / "mix.wav", rate, mixed)
        audio_filter = master_filter(ff, scratch / "mix.wav", portrait=portrait)
        video = scratch / "video.mp4"
        cmd = [
            ff,
            "-v",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pixel_format",
            "rgb24",
            "-video_size",
            f"{frame_w}x{frame_h}",
            "-framerate",
            str(FPS),
            "-i",
            "pipe:0",
            "-i",
            str(scratch / "mix.wav"),
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-vf",
            "scale=in_color_matrix=bt709:out_color_matrix=bt709",
            *video_encoder_args(ff, crf="17"),
            "-af",
            audio_filter,
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(video),
        ]
        if brief.is_daily:
            metadata = [";FFMETADATA1"]
            index = []
            ends = [entry[0] for entry in chapters[1:]] + [cursor / rate]
            for (start, headline, source, kind), end in zip(
                chapters, ends, strict=True
            ):
                title = re.sub(r"([\\;#=])", r"\\\1", " ".join(headline.splitlines()))
                metadata.extend(
                    [
                        "[CHAPTER]",
                        "TIMEBASE=1/1000",
                        f"START={round(start * 1000)}",
                        f"END={round(end * 1000)}",
                        "title=" + title,
                    ]
                )
                sec_name = (
                    (
                        localize_section(
                            source.section, effective_lang, channel=brief.channel
                        )
                        if is_en
                        else source.section
                    )
                    if source
                    else ("Program" if is_en else "节目")
                )
                index.append(
                    dict(
                        id=source.id if source else kind,
                        kind=kind,
                        title=headline,
                        section=sec_name,
                        start=round(start, 3),
                        end=round(end, 3),
                    )
                )
            chapter_file = scratch / "chapters.ffmeta"
            chapter_file.write_text("\n".join(metadata) + "\n", encoding="utf-8")
            pos = cmd.index("-map")
            cmd[pos:pos] = ["-f", "ffmetadata", "-i", str(chapter_file), "-map_chapters", "2"]
        if is_briefing and brief.stories and script.stories:
            render_cover_image(
                brief,
                script,
                portrait=portrait,
                lang=effective_lang,
                theme=visual_theme,
            ).save(folder / "cover.jpg", quality=95)
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
            try:
                for idx, c in enumerate(clips):
                    clip_accent = "#38bdf8"
                    if c.kind == "section" and c.section_meta:
                        from digest import PortraitSectionCardShot, SectionCardShot

                        sec_cls = PortraitSectionCardShot if portrait else SectionCardShot
                        shot = sec_cls(
                            brief,
                            *c.section_meta,
                            lang=effective_lang,
                            theme=visual_theme,
                        )
                    elif c.kind != "story" and not portrait:
                        from digest import BookendShot

                        shot = BookendShot(
                            brief,
                            c.kind,
                            lang=effective_lang,
                            theme=visual_theme,
                            story_entries=story_entries if (use_opening_toc and c.kind == "opening") else None,
                            secs=max(0.2, (c.stop - c.start) / rate),
                            samples=c.samples,
                            rate=rate,
                        )
                    else:
                        # In a short bulletin the voice opens/closes over the first/last
                        # story artwork (or vertical full-directory stack on opening).
                        story_index, beat = c.story_index, c.beat
                        if c.kind in ("opening", "closing"):
                            story_index = 0 if c.kind == "opening" else len(brief.stories) - 1
                        source = brief.stories[story_index]
                        story = script.stories[story_index]
                        if c.kind in ("opening", "closing"):
                            beat = story.production_beats(source)[0 if c.kind == "opening" else -1]
                        if is_briefing:
                            clip_accent = _section_cyber_color(story_sections[story_index], ch_prof.id)
                            shot_kwargs = {
                                "lang": effective_lang,
                                "sections_override": unique_sections,
                                "theme": visual_theme,
                                "fps": FPS,
                            }
                            if portrait:
                                shot_kwargs["clip_kind"] = c.kind
                                if use_opening_toc and c.kind == "opening":
                                    shot_kwargs["story_entries"] = story_entries
                        else:
                            shot_kwargs = {}
                        shot = shot_class(
                            brief,
                            source,
                            story,
                            beat,
                            story_index,
                            materials,
                            c.samples,
                            rate,
                            takes,
                            idx,
                            len(clips),
                            **shot_kwargs,
                        )
                    start, stop = frame_at(c.start), frame_at(c.stop)
                    times = [x[0] for x in c.captions]
                    if is_briefing:
                        layers = [make_caption(x[1], clip_accent) for x in c.captions]
                    else:
                        layers = [make_caption(x[1]) for x in c.captions]
                    if idx == 0 and not (is_briefing and brief.stories and script.stories):
                        shot.frame(1.0, None).save(folder / "cover.jpg", quality=94)
                    fast_render = getattr(shot, "frame_bytes", None)
                    for f in range(start, stop):
                        t = (f - start) / FPS
                        ix = bisect.bisect_right(times, f) - 1
                        layer = (
                            layers[ix]
                            if ix >= 0 and f < frame_at(c.start + len(c.samples))
                            else None
                        )
                        if fast_render is not None:
                            proc.stdin.write(fast_render(t, layer))
                        else:
                            proc.stdin.write(shot.frame(t, layer).tobytes())
                    report("render", done=idx + 1, total=len(clips), note="渲染镜头")
                    print(f"  动态镜头 {idx + 1}/{len(clips)}", flush=True)
            finally:
                proc.stdin.close()
            if proc.wait() != 0:
                raise RuntimeError("动态画面编码失败")
        video.replace(folder / "video.mp4")
        if brief.is_daily:
            from editorial import save_json
            save_json(folder / "chapters.json", index)
            if program is not None:
                save_json(
                    folder / "program.json",
                    {
                        "settings": program.model_dump(),
                        "opening_text": program.opening_text(
                            script,
                            lang=effective_lang,
                            issue_date=brief.date,
                            channel=brief.channel,
                        ),
                        "closing_text": program.closing_text(lang=effective_lang),
                        "render_key": program.render_key(
                            script,
                            lang=effective_lang,
                            issue_date=brief.date,
                            channel=brief.channel,
                        ),
                        "lang": effective_lang,
                        "page_turns": [
                            {"start": start / rate, "end": (start + len(turn)) / rate}
                            for start in turns
                        ],
                    },
                )
    return cursor / rate
