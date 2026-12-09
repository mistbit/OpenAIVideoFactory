"""Unified TTS provider selection, synthesis orchestration, and audition generation."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
from scipy.signal import resample_poly

from broadcast import _level_voice_clip
from explainer.pronunciation import resolve_spoken_text
from explainer.providers.base import (
    DEFAULT_AUDIO_CACHE_DIR,
    DEFAULT_MLX_SPEAKERS,
    DEFAULT_VOLC_SPEAKERS,
    MLX_SPEAKER_CATALOG,
    VOLC_SPEAKER_CATALOG,
    clear_mlx_cache,
    collect_script_lines,
    compress_internal_pauses,
    resolve_hf_model_dir,
)
from explainer.providers.mlx import synthesize_custom_voice_lines
from explainer.providers.volc import (
    DEFAULT_VOLC_ENDPOINT,
    is_volc_configured,
    resolve_volc_resource,
    synthesize_volc_tts_lines,
)
from explainer.schema import ExplainerScript
from explainer.sfx import mix_audio_track, write_pcm16_wav_multi
from media_utils import inspect_wav_file, write_pcm16_wav
from narration import read_pcm

__all__ = [
    "DEFAULT_AUDIO_CACHE_DIR",
    "DEFAULT_MLX_SPEAKERS",
    "DEFAULT_VOLC_ENDPOINT",
    "DEFAULT_VOLC_SPEAKERS",
    "MLX_SPEAKER_CATALOG",
    "VOLC_SPEAKER_CATALOG",
    "clear_mlx_cache",
    "collect_script_lines",
    "compress_internal_pauses",
    "generate_voice_auditions",
    "is_volc_configured",
    "resolve_hf_model_dir",
    "resolve_volc_resource",
    "synthesize_custom_voice_lines",
    "synthesize_script_lines",
    "synthesize_volc_tts_lines",
]


def synthesize_script_lines(
    script: ExplainerScript,
    *,
    provider: str | None = None,
    speaker: str | None = None,
    speech_rate: int | None = None,
    tts_context: str | None = None,
    cache_dir: Path | None = None,
) -> tuple[list[Path], str, str]:
    """Synthesize all lines in `script` using configured provider ('volc' or 'mlx')."""
    eff_provider = (provider or script.tts_provider).strip().lower()
    if eff_provider not in ("volc", "mlx"):
        raise ValueError(f"不支持的配音后端：{eff_provider}（支持 volc / mlx）")

    eff_speaker = (speaker or "").strip()
    if not eff_speaker:
        eff_speaker = "Uncle_Fu" if eff_provider == "mlx" else script.default_speaker
    eff_rate = int(script.speech_rate if speech_rate is None else speech_rate)
    eff_context = script.tts_context if tts_context is None else tts_context

    tts_inputs = [
        (
            resolve_spoken_text(line.text, line.spoken, script.pronunciation_map)[0],
            line.direction,
        )
        for _, line in collect_script_lines(script)
    ]
    if eff_provider == "volc":
        wavs = synthesize_volc_tts_lines(
            tts_inputs,
            eff_speaker,
            cache_dir=cache_dir,
            speech_rate=eff_rate,
            tts_context=eff_context,
        )
    else:
        wavs = synthesize_custom_voice_lines(tts_inputs, eff_speaker, cache_dir=cache_dir)
    return wavs, eff_provider, eff_speaker


def generate_voice_auditions(
    script: ExplainerScript,
    out_dir: Path,
    speakers: list[str] | None = None,
    cache_dir: Path | None = None,
    *,
    provider: str | None = None,
    speech_rate: int | None = None,
    tts_context: str | None = None,
    with_bgm: bool = True,
) -> list[dict[str, Any]]:
    """Render audition WAVs (voice-only and optional 105 BPM BGM mix) on the first 3 lines."""
    eff_provider = (provider or script.tts_provider).strip().lower()
    if eff_provider not in ("volc", "mlx"):
        raise ValueError(f"不支持的配音后端：{eff_provider}（支持 volc / mlx）")
    target_speakers = speakers or (
        DEFAULT_VOLC_SPEAKERS if eff_provider == "volc" else DEFAULT_MLX_SPEAKERS
    )
    eff_rate = int(script.speech_rate if speech_rate is None else speech_rate)
    eff_context = script.tts_context if tts_context is None else tts_context

    flat_lines = collect_script_lines(script)[:3]
    if not flat_lines:
        raise ValueError("Script contains no lines to audition.")

    tts_inputs = [
        (
            resolve_spoken_text(line.text, line.spoken, script.pronunciation_map)[0],
            line.direction,
        )
        for _, line in flat_lines
    ]
    audition_dir = Path(out_dir).resolve()
    audition_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []

    for speaker in target_speakers:
        if eff_provider == "volc":
            wav_paths = synthesize_volc_tts_lines(
                tts_inputs,
                speaker,
                cache_dir=cache_dir,
                speech_rate=eff_rate,
                tts_context=eff_context,
            )
        else:
            wav_paths = synthesize_custom_voice_lines(
                tts_inputs, speaker, cache_dir=cache_dir
            )

        rate: int | None = None
        chunks: list[np.ndarray] = []
        total_chars = 0
        speech_sec = 0.0
        for idx, ((_, line), wav_path) in enumerate(zip(flat_lines, wav_paths, strict=True)):
            sr, raw = read_pcm(wav_path)
            samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
            if rate is None:
                rate = sr
                chunks.append(np.zeros(round(rate * 0.12), dtype=np.float32))
            elif sr != rate:
                factor = math.gcd(sr, rate)
                samples = resample_poly(samples, rate // factor, sr // factor).astype(
                    np.float32, copy=False
                )
            samples = _level_voice_clip(samples)
            speech_sec += len(samples) / rate
            total_chars += sum(1 for ch in line.text if ch.isalnum())
            chunks.append(samples)
            gap_sec = 0.28 if idx + 1 == len(flat_lines) else min(line.hold, 0.22)
            chunks.append(np.zeros(round(rate * gap_sec), dtype=np.float32))

        assert rate is not None
        merged = np.concatenate(chunks)
        slug = speaker.strip().lower()
        dest = audition_dir / f"audition_{slug}.wav"
        write_pcm16_wav(dest, merged, rate)
        info = inspect_wav_file(dest)
        rms = float(np.sqrt(np.mean(merged**2))) if len(merged) else 0.0

        mix_path_str: str | None = None
        if with_bgm:
            mixed_stereo = mix_audio_track(
                merged,
                rate,
                [],
                bgm_enabled=script.bgm_enabled,
                bgm_gain=script.bgm_gain,
                bgm_path=script.bgm_path,
                stereo=True,
            )
            mix_dest = audition_dir / f"audition_{slug}_bgm.wav"
            write_pcm16_wav_multi(mix_dest, mixed_stereo, rate)
            mix_path_str = str(mix_dest)

        results.append(
            {
                "speaker": speaker,
                "provider": eff_provider,
                "path": str(dest),
                "mix_path": mix_path_str,
                "duration_sec": info["duration_sec"],
                "chars_per_sec": round(total_chars / max(0.1, speech_sec), 2),
                "rms": round(rms, 5),
            }
        )
    return results
