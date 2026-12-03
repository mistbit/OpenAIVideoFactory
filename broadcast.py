"""Cut an edition on actual spoken-word boundaries and render a moving picture track."""

import bisect
import hashlib
import json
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
from open_vivid_dub.atoms.render import SubtitleCue, write_srt_file
from open_vivid_dub.media_tools import resolve_ffmpeg

from artwork import spaced_text
from editorial import Beat
from job_progress import report, stage
from narration import CUSTOM_VOICE, CUSTOM_REVISION, read_pcm
from studio import W, H, Shot, envelope, text_bitmap

FPS = 25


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


def video_encoder_args(ff: str, *, crf: str = "18") -> list[str]:
    """Return FFmpeg H.264 encoder flags honoring FACTORY_VIDEO_ENCODER (auto|videotoolbox|libx264)."""
    choice = os.getenv("FACTORY_VIDEO_ENCODER", "auto").strip().lower()
    if choice in ("auto", "videotoolbox", "h264_videotoolbox") and _supports_videotoolbox(ff):
        quality = os.getenv("FACTORY_VT_QUALITY", "68").strip() or "68"
        return [
            "-c:v",
            "h264_videotoolbox",
            "-q:v",
            quality,
            "-pix_fmt",
            "yuv420p",
        ]
    return [
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        crf,
        "-pix_fmt",
        "yuv420p",
    ]


def display_caption(text: str) -> str:
    """Strip trailing non-expressive punctuation and add clean CJK/Latin optical spacing."""
    s = (text or "").strip()
    if not s:
        return s
    # Keep ？ and !, strip trailing commas, periods, semicolons, colons, enumeration commas.
    s = re.sub(r"[，。；：、]+$", "", s)
    s = re.sub(r"[，。；：、]+([”’」』])$", r"\1", s)
    return spaced_text(s)


def phrases(line):
    """Segment Chinese narration cleanly on clause boundaries (never splitting on '、' or '：')."""
    matches = re.findall(r".+?(?:[。！？；，]+[”’」』]?|$)", line)
    parts = [m.strip() for m in matches if m.strip()] or [line.strip()]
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


def caption_offsets(line, path, sec, aligner):
    parts = phrases(line)
    if len(parts) == 1:
        return [(0.0, line)]
    # Match character offsets to model tokens. A supplied spoken override can differ.
    chars = normalized(line)
    offsets = {}
    if aligner:
        items = aligner.generate(str(path), text=line, language="Chinese").items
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


def master_filter(ff, wav):
    """Apply one program gain and limit only the peaks that need extra headroom."""
    result = subprocess.run(
        [
            ff,
            "-nostats",
            "-i",
            str(wav),
            "-af",
            "loudnorm=print_format=json",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    measurement, _ = json.JSONDecoder().raw_decode(result.stderr[result.stderr.rindex("{") :])
    gain = min(12, -16 - float(measurement["input_i"]))
    chain = f"aresample=48000,volume={gain:.3f}dB"
    if float(measurement["input_tp"]) + gain > -1.5:
        chain += ",alimiter=limit=0.8414:attack=5:release=60:level=0:latency=1"
    return chain


def chapter_groups(brief, script, program):
    opening = program.opening_text(script) if program else ""
    if opening:
        yield (
            "opening",
            None,
            "开场白",
            None,
            [(opening, Beat(shot="title", hold=0.32))],
        )
    for index, (source, story) in enumerate(
        zip(brief.stories, script.stories, strict=True)
    ):
        yield (
            "story",
            index,
            story.headline,
            source,
            list(zip(story.narration, story.production_beats(source), strict=True)),
        )
    if program and program.closing:
        yield (
            "closing",
            None,
            "结束语",
            None,
            [(program.closing, Beat(shot="ending", hold=0.42))],
        )


@stage("render")
def export_broadcast(brief, script, paths, folder, materials, *, program=None):
    folder = folder.resolve()
    ff = resolve_ffmpeg()
    report("render",done=0,total=len(paths),note="正在对齐字幕和配音")
    aligner = None
    weights = try_to_load_from_cache(
        "mlx-community/Qwen3-ForcedAligner-0.6B-8bit", "model.safetensors"
    )
    if isinstance(weights, str):
        from mlx_audio.stt import load

        aligner = load(str(Path(weights).parent))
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
    unique_sections = list(dict.fromkeys(s.section for s in brief.stories if s.section))
    section_counts = {
        sec: sum(1 for s in brief.stories if s.section == sec) for sec in unique_sections
    }
    want_section_cards = bool(
        program and program.section_cards and brief.digest_url and len(unique_sections) >= 2
    )
    seen_section = None
    audio_idx = 0

    with tempfile.TemporaryDirectory(dir=folder) as tempo_tmp:
        tempo_dir = Path(tempo_tmp)
        for kind, si, headline, source, lines in chapter_groups(brief, script, program):
            if (
                want_section_cards
                and kind == "story"
                and source is not None
                and source.section
                and source.section != seen_section
            ):
                seen_section = source.section
                sec_num = unique_sections.index(source.section) + 1
                sec_samples = round(rate * 1.15)
                chapters.append((cursor / rate, f"板块 · {source.section}", None, "section"))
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
                            source.section,
                            sec_num,
                            len(unique_sections),
                            section_counts[source.section],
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
                if sr != rate:
                    raise ValueError("本期语音采样率不一致")
                samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
                sec = len(samples) / rate
                last_line = j + 1 == len(lines)
                hold = max(beat.hold, 0.48) if kind == "story" and last_line else beat.hold
                gap = round(rate * hold)
                next_same_section = (
                    kind == "story"
                    and si + 1 < len(brief.stories)
                    and (
                        not want_section_cards
                        or brief.stories[si + 1].section == source.section
                    )
                )
                if len(turn) and kind == "story" and last_line and next_same_section:
                    lead, tail = round(0.09 * rate), round(0.08 * rate)
                    turns.append(cursor + len(samples) + lead)
                    gap = max(gap, lead + len(turn) + tail)
                stop = cursor + len(samples) + gap
                timings = caption_offsets(
                    line, path, sec, aligner if not beat.spoken else None
                )
                caps = []
                for k, (time, part) in enumerate(timings):
                    shown = display_caption(part)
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
    del aligner
    import mlx.core as mx

    mx.clear_cache()
    voice = np.zeros(cursor, np.float32)
    for c in clips:
        if c.kind != "section":
            voice[c.start : c.start + len(c.samples)] = c.samples
    write_audio(folder / "narration.wav", rate, voice)
    mixed = voice.copy()
    if program is not None:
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
            "speaker": os.getenv("FACTORY_SPEAKER", "Vivian"),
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

    ff = resolve_ffmpeg()
    from paper import PaperShot

    directed_comparison = any(c.beat.shot in {"listen", "compare"} for c in clips)
    light = brief.edition_style == "paper" or (brief.edition_style is None and not directed_comparison)
    shot_class = PaperShot if light else Shot
    make_caption = PaperShot.caption_bitmap if light else text_bitmap
    portrait = bool(program and program.aspect == "9:16" and brief.edition_style == "briefing")
    frame_w, frame_h = (1080, 1920) if portrait else (W, H)
    if brief.edition_style == "briefing":
        from digest import DigestShot, PortraitDigestShot

        if portrait:
            shot_class, make_caption = PortraitDigestShot, PortraitDigestShot.caption_bitmap
        else:
            shot_class, make_caption = DigestShot, DigestShot.caption_bitmap
    with tempfile.TemporaryDirectory(dir=folder) as scratch:
        scratch = Path(scratch)
        write_audio(scratch / "mix.wav", rate, mixed)
        audio_filter = master_filter(ff, scratch / "mix.wav")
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
            *video_encoder_args(ff, crf="18"),
            "-af",
            audio_filter,
            "-ar",
            "48000",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-movflags",
            "+faststart",
            str(video),
        ]
        if brief.digest_url:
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
                index.append(dict(id=source.id if source else kind, kind=kind, title=headline, section=source.section if source else "节目",
                                  start=round(start, 3), end=round(end, 3)))
            chapter_file = scratch / "chapters.ffmeta"
            chapter_file.write_text("\n".join(metadata) + "\n", encoding="utf-8")
            pos = cmd.index("-map")
            cmd[pos:pos] = ["-f", "ffmetadata", "-i", str(chapter_file), "-map_chapters", "2"]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
            try:
                for idx, c in enumerate(clips):
                    if c.kind == "section" and c.section_meta:
                        from digest import PortraitSectionCardShot, SectionCardShot

                        sec_cls = PortraitSectionCardShot if portrait else SectionCardShot
                        shot = sec_cls(brief, *c.section_meta)
                    elif c.kind != "story":
                        from digest import BookendShot, PortraitBookendShot

                        shot = (PortraitBookendShot if portrait else BookendShot)(brief, c.kind)
                    else:
                        source = brief.stories[c.story_index]
                        story = script.stories[c.story_index]
                        shot = shot_class(
                            brief,
                            source,
                            story,
                            c.beat,
                            c.story_index,
                            materials,
                            c.samples,
                            rate,
                            takes,
                            idx,
                            len(clips),
                        )
                    start, stop = frame_at(c.start), frame_at(c.stop)
                    times = [x[0] for x in c.captions]
                    layers = [make_caption(x[1]) for x in c.captions]
                    if idx == 0:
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
                    report("render",done=idx+1,total=len(clips),note="渲染镜头")
                    print(f"  动态镜头 {idx + 1}/{len(clips)}", flush=True)
            finally:
                proc.stdin.close()
            if proc.wait() != 0:
                raise RuntimeError("动态画面编码失败")
        video.replace(folder / "video.mp4")
        if brief.digest_url:
            from editorial import save_json
            save_json(folder / "chapters.json", index)
            if program is not None:
                save_json(
                    folder / "program.json",
                    {
                        "settings": program.model_dump(),
                        "render_key": program.render_key(script),
                        "page_turns": [
                            {"start": start / rate, "end": (start + len(turn)) / rate}
                            for start in turns
                        ],
                    },
                )
    return cursor / rate
