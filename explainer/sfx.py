"""Procedural stationery sound effects, 105 BPM stereo ambient tech BGM, and stereo track mixer."""

from __future__ import annotations

import math
import subprocess
import tempfile
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.signal import butter, resample_poly, sosfilt

from media_utils import resolve_ffmpeg
from narration import read_pcm

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
PAGE_TURN_WAV = ASSETS_DIR / "page-turn.wav"
TARGET_BGM_RMS = 0.096  # Matches leveled speech RMS so bgm_gain directly sets speech-to-BGM ratio
SUPPORTED_SFX = frozenset(
    {
        "page_turn",
        "pencil_circle",
        "highlighter",
        "wood_tick",
        "snip",
        "muted_thud",
        "chime",
        "whoosh",
        "type_clack",
    }
)


def _resample_if_needed(samples: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    if src_rate == dst_rate or len(samples) == 0:
        return samples.astype(np.float32, copy=False)
    factor = math.gcd(src_rate, dst_rate)
    return resample_poly(samples, dst_rate // factor, src_rate // factor).astype(
        np.float32, copy=False
    )


def _bandpass(samples: np.ndarray, rate: int, lo_hz: float, hi_hz: float, order: int = 3) -> np.ndarray:
    nyq = rate * 0.5
    lo = max(1e-3, min(0.95, lo_hz / nyq))
    hi = max(lo + 1e-3, min(0.98, hi_hz / nyq))
    sos = butter(order, [lo, hi], btype="bandpass", output="sos")
    return sosfilt(sos, samples).astype(np.float32, copy=False)


def _normalize_peak(samples: np.ndarray, peak_target: float) -> np.ndarray:
    peak = float(np.max(np.abs(samples))) if len(samples) else 0.0
    if peak <= 1e-7:
        return samples.astype(np.float32, copy=False)
    return (samples * (peak_target / peak)).astype(np.float32, copy=False)


def _add_wrapped(buf: np.ndarray, start_idx: int, note_lr: np.ndarray) -> None:
    """Add a stereo note snippet into a circular loop buffer cleanly."""
    n = len(buf)
    m = len(note_lr)
    if n == 0 or m == 0:
        return
    s = start_idx % n
    first = min(m, n - s)
    buf[s : s + first] += note_lr[:first]
    rem = m - first
    if rem > 0:
        take = min(rem, n)
        buf[:take] += note_lr[first : first + take]


def write_pcm16_wav_multi(path: Path, audio: np.ndarray, sample_rate: int) -> float:
    """Write mono (1D) or stereo (N, 2) 16-bit PCM WAV and return exact duration in seconds."""
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    arr = np.asarray(audio, dtype=np.float32)
    if arr.ndim == 1:
        channels = 1
        clipped = np.clip(arr, -1.0, 1.0)
        n_frames = len(clipped)
    elif arr.ndim == 2 and arr.shape[1] in (1, 2):
        channels = int(arr.shape[1])
        clipped = np.clip(arr, -1.0, 1.0)
        n_frames = len(clipped)
        if channels == 1:
            clipped = clipped[:, 0]
    else:
        raise ValueError(f"Unsupported audio shape for WAV export: {arr.shape}")

    pcm16 = np.rint(clipped * 32767.0).astype("<i2")
    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm16.tobytes())
    return float(n_frames / max(1, sample_rate))


@lru_cache(maxsize=32)
def get_sfx(name: str, rate: int) -> np.ndarray:
    """Return a deterministic mono float32 stationery SFX clip at `rate` Hz."""
    key = (name or "").strip().lower()
    if key not in SUPPORTED_SFX:
        raise ValueError(f"Unsupported stationery SFX '{name}'. Valid options: {sorted(SUPPORTED_SFX)}")

    if key == "page_turn" and PAGE_TURN_WAV.is_file():
        src_rate, raw = read_pcm(PAGE_TURN_WAV)
        pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        return _normalize_peak(_resample_if_needed(pcm, src_rate, rate), 0.24)

    if key in ("pencil_circle", "highlighter"):
        dur = 0.28 if key == "pencil_circle" else 0.24
        n = max(64, round(rate * dur))
        t = np.arange(n, dtype=np.float32) / rate
        rng = np.random.default_rng(104729 if key == "pencil_circle" else 104743)
        noise = rng.normal(0.0, 1.0, size=n).astype(np.float32)
        lo, hi = (850.0, 2600.0) if key == "pencil_circle" else (700.0, 2100.0)
        filtered = _bandpass(noise, rate, lo, hi, order=3)
        u = t / max(1e-5, dur)
        stroke = (u**0.65) * ((1.0 - u) ** 1.65)
        texture = 0.85 + 0.15 * np.sin(2.0 * np.pi * 24.0 * t)
        return _normalize_peak(filtered * stroke * texture, 0.18)

    if key == "wood_tick":
        dur = 0.045
        n = max(32, round(rate * dur))
        t = np.arange(n, dtype=np.float32) / rate
        attack = np.sin(np.pi * np.minimum(t / 0.0025, 1.0) * 0.5) ** 2
        decay = np.exp(-t * 95.0)
        body = (
            0.70 * np.sin(2.0 * np.pi * 760.0 * t)
            + 0.32 * np.sin(2.0 * np.pi * 1520.0 * t)
            + 0.18 * np.exp(-t * 420.0) * np.sin(2.0 * np.pi * 2900.0 * t)
        )
        return _normalize_peak(attack * decay * body, 0.21)

    if key == "type_clack":
        dur = 0.030
        n = max(32, round(rate * dur))
        t = np.arange(n, dtype=np.float32) / rate
        rng = np.random.default_rng(7717)
        click = _bandpass(rng.normal(0.0, 1.0, size=n).astype(np.float32), rate, 1800.0, 5600.0, order=2)
        env = np.sin(np.pi * np.minimum(t / 0.0015, 1.0) * 0.5) ** 2 * np.exp(-t * 160.0)
        body = 0.55 * np.sin(2.0 * np.pi * 1650.0 * t) * np.exp(-t * 125.0) + 0.65 * click * env
        return _normalize_peak(body, 0.16)

    if key == "snip":
        dur = 0.085
        n = max(48, round(rate * dur))
        t = np.arange(n, dtype=np.float32) / rate
        rng = np.random.default_rng(31337)
        noise = rng.normal(0.0, 1.0, size=n).astype(np.float32)
        crisp = _bandpass(noise, rate, 2200.0, min(6800.0, rate * 0.44), order=3)
        env1 = np.exp(-np.maximum(0.0, t - 0.002) * 180.0) * (t >= 0.002)
        env2 = np.exp(-np.maximum(0.0, t - 0.030) * 155.0) * (t >= 0.030)
        metallic = 0.28 * np.sin(2.0 * np.pi * 3400.0 * t) * (env1 + 0.7 * env2)
        return _normalize_peak(crisp * (env1 + 0.85 * env2) + metallic, 0.22)

    if key == "muted_thud":
        dur = 0.11
        n = max(48, round(rate * dur))
        t = np.arange(n, dtype=np.float32) / rate
        f0, f1 = 155.0, 82.0
        phase = 2.0 * np.pi * (f0 * t + 0.5 * (f1 - f0) * (t * t) / max(1e-5, dur))
        attack = np.sin(np.pi * np.minimum(t / 0.004, 1.0) * 0.5) ** 2
        decay = np.exp(-t * 36.0)
        body = np.sin(phase) + 0.25 * np.sin(phase * 2.0) * np.exp(-t * 60.0)
        return _normalize_peak(attack * decay * body, 0.23)

    if key == "whoosh":
        dur = 0.38
        n = max(64, round(rate * dur))
        t = np.arange(n, dtype=np.float32) / rate
        rng = np.random.default_rng(5150)
        noise = rng.normal(0.0, 1.0, size=n).astype(np.float32)
        airy_low = _bandpass(noise, rate, 240.0, 780.0, order=2)
        airy_mid = _bandpass(noise, rate, 780.0, 2200.0, order=2)
        u = t / dur
        env = np.sin(np.pi * u) ** 1.7
        sweep = (1.0 - 0.5 * u) * airy_low + np.sin(np.pi * u) * 0.85 * airy_mid
        glide = 0.14 * np.sin(2.0 * np.pi * (140.0 * t + 260.0 * t * t)) * env
        return _normalize_peak(sweep * env + glide, 0.19)

    # key == "chime"
    dur = 0.36
    n = max(64, round(rate * dur))
    t = np.arange(n, dtype=np.float32) / rate
    attack = np.sin(np.pi * np.minimum(t / 0.006, 1.0) * 0.5) ** 2
    tone1 = np.exp(-t * 11.5) * (
        0.78 * np.sin(2.0 * np.pi * 523.25 * t)
        + 0.22 * np.sin(2.0 * np.pi * 1046.50 * t) * np.exp(-t * 16.0)
    )
    t2 = np.maximum(0.0, t - 0.065)
    gate2 = (t >= 0.065).astype(np.float32)
    attack2 = np.sin(np.pi * np.minimum(t2 / 0.006, 1.0) * 0.5) ** 2
    tone2 = gate2 * attack2 * np.exp(-t2 * 10.5) * (
        0.74 * np.sin(2.0 * np.pi * 783.99 * t2)
        + 0.18 * np.sin(2.0 * np.pi * 1567.98 * t2) * np.exp(-t2 * 15.0)
    )
    return _normalize_peak(attack * tone1 + tone2, 0.20)


def synthesize_notebook_bgm_stereo(
    total_samples: int,
    rate: int,
    *,
    bpm: float = 105.0,
) -> np.ndarray:
    """Generate a 105 BPM stereo plucked-marimba + warm pad tech BGM loop (N, 2)."""
    if total_samples <= 0:
        return np.zeros((0, 2), dtype=np.float32)

    eighth_sec = 30.0 / bpm  # 0.2857s at 105 BPM
    n_eighths = 64  # 8 bars in 4/4 (4 chords x 2 bars)
    loop_len = max(rate, round(n_eighths * eighth_sec * rate))
    buf = np.zeros((loop_len, 2), dtype=np.float32)

    # Intellectual bright Dmaj9 -> Bm9 -> Gmaj9 -> A6/9 progression
    progression = [
        # (bass_hz, pad_freqs, arp_8_freqs)
        (146.83, (293.66, 369.99, 440.00, 554.37, 659.25), (293.66, 369.99, 440.00, 554.37, 659.25, 440.00, 369.99, 554.37)),
        (123.47, (246.94, 293.66, 369.99, 440.00, 554.37), (246.94, 293.66, 369.99, 440.00, 554.37, 440.00, 369.99, 293.66)),
        (98.00, (196.00, 246.94, 293.66, 369.99, 440.00), (196.00, 246.94, 293.66, 369.99, 440.00, 369.99, 293.66, 246.94)),
        (110.00, (220.00, 277.18, 329.63, 369.99, 493.88), (220.00, 277.18, 329.63, 369.99, 493.88, 369.99, 329.63, 277.18)),
    ]

    # 1. Wide stereo Rhodes/string pad swells (decorrelated L/R phases for gentle stereo halo)
    bar2_len = loop_len // 4
    pad_fade = min(bar2_len // 3, int(rate * 0.55))
    for c_idx, (_, pad_freqs, _) in enumerate(progression):
        start = c_idx * bar2_len
        end = loop_len if c_idx == 3 else (c_idx + 1) * bar2_len
        seg_n = end - start
        tt = np.arange(seg_n, dtype=np.float32) / rate
        pad_l = np.zeros(seg_n, dtype=np.float32)
        pad_r = np.zeros(seg_n, dtype=np.float32)
        for j, freq in enumerate(pad_freqs):
            w = 0.24 if j == 0 else (0.18 if j < 3 else 0.11)
            # Opposite slight detune & phase offset L vs R produces natural stereo width
            pad_l += w * np.sin(2.0 * np.pi * (freq * 0.9986) * tt + j * 0.4)
            pad_r += w * np.sin(2.0 * np.pi * (freq * 1.0014) * tt + j * 0.4 + 0.9)
        env = np.ones(seg_n, dtype=np.float32)
        if pad_fade > 0 and seg_n > 2 * pad_fade:
            env[:pad_fade] = np.sin(np.linspace(0.0, np.pi * 0.5, pad_fade, dtype=np.float32)) ** 2
            env[-pad_fade:] = np.cos(np.linspace(0.0, np.pi * 0.5, pad_fade, dtype=np.float32)) ** 2
        buf[start:end, 0] += pad_l * env * 0.34
        buf[start:end, 1] += pad_r * env * 0.34

    # 2. Stereo ping-pong marimba/kalimba 8th-note arpeggio + centered warm bass + delicate pulse
    arp_len = round(rate * 0.28)
    arp_t = np.arange(arp_len, dtype=np.float32) / rate
    arp_env = (np.sin(np.pi * np.minimum(arp_t / 0.004, 1.0) * 0.5) ** 2) * np.exp(-arp_t * 14.5)

    bass_len = round(rate * 0.42)
    bass_t = np.arange(bass_len, dtype=np.float32) / rate
    bass_env = (np.sin(np.pi * np.minimum(bass_t / 0.008, 1.0) * 0.5) ** 2) * np.exp(-bass_t * 7.8)

    rng = np.random.default_rng(2026105)
    tick_len = round(rate * 0.032)
    tick_t = np.arange(tick_len, dtype=np.float32) / rate
    tick_noise = _bandpass(rng.normal(0.0, 1.0, size=tick_len).astype(np.float32), rate, 2800.0, 6200.0, order=2)
    tick_mono = _normalize_peak(tick_noise * np.exp(-tick_t * 115.0), 0.045)

    pans = (-0.45, 0.38, -0.28, 0.46, -0.36, 0.26, -0.44, 0.40)

    for step in range(n_eighths):
        chord_idx = step // 16
        local_step = step % 16
        bass_hz, _, arp_freqs = progression[chord_idx]
        pos = round(step * eighth_sec * rate)

        # Plucked marimba/kalimba note
        freq = arp_freqs[local_step % 8]
        accent = 1.0 if (local_step % 4 == 0) else (0.82 if (local_step % 2 == 0) else 0.66)
        tone = (
            0.78 * np.sin(2.0 * np.pi * freq * arp_t)
            + 0.22 * np.sin(2.0 * np.pi * (freq * 2.0) * arp_t) * np.exp(-arp_t * 16.0)
            + 0.07 * np.sin(2.0 * np.pi * (freq * 3.0) * arp_t) * np.exp(-arp_t * 32.0)
        ) * arp_env * (0.46 * accent)
        pan = pans[local_step % len(pans)]
        gl = math.sqrt(0.5 * (1.0 - pan))
        gr = math.sqrt(0.5 * (1.0 + pan))
        _add_wrapped(buf, pos, np.column_stack((tone * gl, tone * gr)))

        # Warm centered bass pulse on beat 1 and beat 2.5 of each bar
        if (local_step % 8) in (0, 5):
            b_tone = (
                0.85 * np.sin(2.0 * np.pi * bass_hz * bass_t)
                + 0.20 * np.sin(2.0 * np.pi * (bass_hz * 2.0) * bass_t) * np.exp(-bass_t * 10.0)
            ) * bass_env * 0.34
            _add_wrapped(buf, pos, np.column_stack((b_tone, b_tone)))

        # Subtle stereo shaker tick on off-beat 8ths
        if local_step % 2 == 1:
            t_pan = 0.30 if (local_step % 4 == 1) else -0.30
            tgl = math.sqrt(0.5 * (1.0 - t_pan))
            tgr = math.sqrt(0.5 * (1.0 + t_pan))
            _add_wrapped(buf, pos, np.column_stack((tick_mono * tgl, tick_mono * tgr)))

    rms = float(np.sqrt(np.mean(buf * buf)))
    if rms > 1e-6:
        buf = (buf * (TARGET_BGM_RMS / rms)).astype(np.float32, copy=False)

    repeats = (total_samples // loop_len) + 1
    out = np.tile(buf, (repeats, 1))[:total_samples].astype(np.float32, copy=False)
    fade_out = min(total_samples, int(rate * 0.65))
    if fade_out > 8:
        out[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)[:, None]
    return out


def synthesize_notebook_bgm(total_samples: int, rate: int) -> np.ndarray:
    """Mono backward-compatible wrapper around the 105 BPM editorial tech BGM."""
    stereo = synthesize_notebook_bgm_stereo(total_samples, rate)
    if len(stereo) == 0:
        return np.zeros(0, dtype=np.float32)
    return stereo.mean(axis=1).astype(np.float32, copy=False)


def load_custom_bgm_stereo(path: Path | str, total_samples: int, rate: int) -> np.ndarray:
    """Decode any audio file via FFmpeg into a crossfade-looped stereo float32 BGM track."""
    if total_samples <= 0:
        return np.zeros((0, 2), dtype=np.float32)
    src = Path(path).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"未找到自定义 BGM 文件：{src}")
    ffmpeg = resolve_ffmpeg()
    with tempfile.TemporaryDirectory() as tmp:
        wav_path = Path(tmp) / "bgm.wav"
        subprocess.run(
            [
                ffmpeg,
                "-hide_banner",
                "-v",
                "error",
                "-y",
                "-i",
                str(src),
                "-vn",
                "-ac",
                "2",
                "-ar",
                str(int(rate)),
                "-c:a",
                "pcm_s16le",
                str(wav_path),
            ],
            check=True,
        )
        with wave.open(str(wav_path), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
    stereo = (np.frombuffer(raw, dtype="<i2").astype(np.float32).reshape(-1, 2)) / 32768.0
    if len(stereo) == 0:
        raise ValueError(f"自定义 BGM 音频为空：{src}")

    # Normalize RMS cleanly to TARGET_BGM_RMS
    rms = float(np.sqrt(np.mean(stereo * stereo)))
    if rms > 1e-6:
        stereo = (stereo * (TARGET_BGM_RMS / rms)).astype(np.float32, copy=False)

    # Loop cleanly with brief edge crossfade if shorter than target
    out = np.zeros((total_samples, 2), dtype=np.float32)
    xfade = min(len(stereo) // 8, round(rate * 0.12))
    cursor = 0
    while cursor < total_samples:
        take = min(len(stereo), total_samples - cursor)
        chunk = stereo[:take].copy()
        if cursor > 0 and xfade > 8 and take > xfade:
            fade = np.linspace(0.0, 1.0, xfade, dtype=np.float32)[:, None]
            out[cursor : cursor + xfade] *= 1.0 - fade
            chunk[:xfade] *= fade
        out[cursor : cursor + take] += chunk
        step = max(1, len(stereo) - xfade) if len(stereo) > 2 * xfade else len(stereo)
        cursor += step

    fade_out = min(total_samples, int(rate * 0.65))
    if fade_out > 8:
        out[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)[:, None]
    return out


def mix_audio_track(
    voice_samples: np.ndarray,
    rate: int,
    sfx_events: list[tuple[int, str, float]],
    *,
    bgm_enabled: bool = True,
    bgm_gain: float = 0.22,
    bgm_path: Path | str | None = None,
    stereo: bool = True,
) -> np.ndarray:
    """Mix centered narration, stationery SFX cues, and gently ducked stereo BGM."""
    voice = np.asarray(voice_samples, dtype=np.float32).reshape(-1)
    total = len(voice)
    if total == 0:
        return np.zeros((0, 2), dtype=np.float32) if stereo else voice

    mix = np.column_stack((voice, voice)).astype(np.float32) if stereo else voice.copy()

    if bgm_enabled and bgm_gain > 0.0:
        if bgm_path:
            bgm_stereo = load_custom_bgm_stereo(bgm_path, total, rate)
        else:
            bgm_stereo = synthesize_notebook_bgm_stereo(total, rate)
        hop = max(1, round(rate * 0.04))
        n_blocks = (total + hop - 1) // hop
        padded = np.pad(voice, (0, n_blocks * hop - total))
        rms_blocks = np.sqrt(np.mean(padded.reshape(n_blocks, hop) ** 2, axis=1))
        duck_blocks = np.where(rms_blocks > 0.015, 0.72, 1.0).astype(np.float32)
        kernel = np.array([0.2, 0.6, 0.2], dtype=np.float32)
        duck_blocks = np.convolve(np.pad(duck_blocks, (1, 1), mode="edge"), kernel, mode="valid")
        duck_env = np.repeat(duck_blocks, hop)[:total]
        if stereo:
            mix += bgm_stereo * float(bgm_gain) * duck_env[:, None]
        else:
            mix += bgm_stereo.mean(axis=1) * float(bgm_gain) * duck_env

    for idx, (sample_pos, sfx_name, gain) in enumerate(sfx_events):
        if not sfx_name or gain <= 0.0:
            continue
        clip = get_sfx(sfx_name, rate)
        start = int(sample_pos)
        if start >= total or start + len(clip) <= 0:
            continue
        clip_start = max(0, -start)
        dst_start = max(0, start)
        span = min(len(clip) - clip_start, total - dst_start)
        if span > 0:
            scaled = clip[clip_start : clip_start + span] * float(gain)
            if stereo:
                # Subtle stereo alternating pan (±0.18) on stationery SFX while keeping transitions centered
                pan = 0.0 if sfx_name in ("page_turn", "whoosh") else (0.18 if idx % 2 == 0 else -0.18)
                gl = math.sqrt(0.5 * (1.0 - pan))
                gr = math.sqrt(0.5 * (1.0 + pan))
                mix[dst_start : dst_start + span, 0] += scaled * gl
                mix[dst_start : dst_start + span, 1] += scaled * gr
            else:
                mix[dst_start : dst_start + span] += scaled

    peak = float(np.max(np.abs(mix)))
    if peak > 0.92:
        mix = np.tanh(mix / 0.90) * 0.90
    return mix.astype(np.float32, copy=False)
