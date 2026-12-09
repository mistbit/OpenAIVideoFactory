"""Local Apple Silicon Qwen3-TTS CustomVoice offline synthesis."""

from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path

import numpy as np

from explainer.providers.base import (
    DEFAULT_AUDIO_CACHE_DIR,
    clear_mlx_cache,
    compress_internal_pauses,
    resolve_hf_model_dir,
)
from media_utils import trim_and_normalize_waveform, write_pcm16_wav
from narration import CUSTOM_REVISION, CUSTOM_VOICE


def synthesize_custom_voice_lines(
    lines: list[tuple[str, str]],
    speaker: str,
    cache_dir: Path | None = None,
    *,
    seed: int = 31,
) -> list[Path]:
    """Synthesize (text, direction) tuples with Qwen3-TTS CustomVoice and cache per-line WAVs."""
    target_cache = (cache_dir or DEFAULT_AUDIO_CACHE_DIR).resolve()
    target_cache.mkdir(parents=True, exist_ok=True)
    speaker_clean = speaker.strip()
    speaker_key = speaker_clean.lower()

    paths: list[Path] = []
    missing_indices: list[int] = []
    for idx, (text, direction) in enumerate(lines):
        digest_key = "\0".join(
            ["explainer-cv-v1", CUSTOM_REVISION, speaker_key, direction, text]
        )
        wav_path = target_cache / (
            hashlib.sha256(digest_key.encode("utf-8")).hexdigest() + ".wav"
        )
        paths.append(wav_path)
        if not wav_path.is_file():
            missing_indices.append(idx)

    if not missing_indices:
        return paths

    import mlx.core as mx
    from mlx_audio.tts.utils import load_model

    model_dir = resolve_hf_model_dir(
        CUSTOM_VOICE,
        CUSTOM_REVISION,
        required_files=("model.safetensors", "speech_tokenizer/model.safetensors"),
    )
    engine = load_model(model_dir)
    try:
        for idx in missing_indices:
            text, direction = lines[idx]
            wav_path = paths[idx]
            mx.random.seed(seed)
            pieces: list[np.ndarray] = []
            rate = 24000
            for result in engine.generate(
                text=text,
                voice=speaker_clean,
                instruct=direction,
                lang_code="chinese",
                temperature=0.7,
                top_p=0.9,
                top_k=40,
                repetition_penalty=1.08,
                max_tokens=min(1200, max(110, len(text) * 7)),
                split_pattern="",
                verbose=False,
            ):
                pieces.append(np.array(result.audio, dtype=np.float32).reshape(-1))
                rate = int(result.sample_rate)
            if not pieces:
                raise RuntimeError(f"CustomVoice 未返回第 {idx + 1} 句音频：{text}")
            samples = trim_and_normalize_waveform(
                np.concatenate(pieces), rate, pad_head_ms=25, pad_tail_ms=60
            )
            samples = compress_internal_pauses(
                samples, rate, max_pause_sec=0.24, target_pause_sec=0.14
            )
            if len(samples) < 0.30 * rate or float(np.sqrt(np.mean(samples**2))) < 0.004:
                raise RuntimeError(f"第 {idx + 1} 句音频过短或近静音：{text}")
            with tempfile.TemporaryDirectory(dir=target_cache) as tmp:
                tmp_wav = Path(tmp) / "voice.wav"
                write_pcm16_wav(tmp_wav, samples, rate)
                tmp_wav.replace(wav_path)
            print(f"  [TTS:mlx/{speaker_clean}] 合成 {idx + 1}/{len(lines)}", flush=True)
    finally:
        del engine
        clear_mlx_cache()

    return paths
