"""Synthesize each sentence locally with OpenVividDub and keep reusable WAVs."""

import hashlib
import os
import tempfile
import wave
from pathlib import Path

import numpy as np
from huggingface_hub import snapshot_download, try_to_load_from_cache

from editorial import Beat
from media_utils import trim_and_normalize_waveform, write_pcm16_wav

CUSTOM_VOICE = "mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit"
CUSTOM_REVISION = "41d3337e8b7f2843a75841595fc14e4b9a7a4b96"


def perform(lines: list[str], beats: list[Beat], cache: Path, voice: Path | None) -> list[Path]:
    """Use the directed speaker by default; keep --voice for reference-WAV cloning."""
    words = [beat.spoken or line for beat, line in zip(beats, lines, strict=True)]
    if voice is not None:
        if any(b.take for b in beats):
            raise ValueError("A/B 表演对比需要支持情绪指令的预设音色，请省略 --voice")
        return voice_lines(words, voice, cache)

    from tts_backends import (
        resolve_external_voice,
        resolve_tts_config,
        synthesize_to_wav,
    )

    tts_cfg = resolve_tts_config()
    if tts_cfg["provider"] != "mlx":
        cache.mkdir(exist_ok=True, parents=True)
        eff_voice = resolve_external_voice(tts_cfg, "zh")
        paths = []
        for n, text in enumerate(words, 1):
            key = "\0".join(
                [
                    "performance-ext-v1",
                    tts_cfg["provider"],
                    tts_cfg["model"],
                    eff_voice,
                    tts_cfg["base_url"],
                    text,
                ]
            )
            path = cache / (hashlib.sha256(key.encode()).hexdigest() + ".wav")
            if not path.is_file():
                synthesize_to_wav(text, path, lang="zh", config_override=tts_cfg)
                print(f"  外部 TTS 配音 {n}/{len(words)}", flush=True)
            paths.append(path)
        return paths

    import mlx.core as mx
    from mlx_audio.tts.utils import load_model

    speaker = os.getenv("STUDIO_SPEAKER", "Vivian")
    cache.mkdir(exist_ok=True, parents=True)
    engine = None
    paths = []
    for n, (text, beat) in enumerate(zip(words, beats, strict=True), 1):
        key = "\0".join(["performance-v1", CUSTOM_REVISION, speaker, beat.direction, text])
        path = cache / (hashlib.sha256(key.encode()).hexdigest() + ".wav")
        paths.append(path)
        if path.is_file():
            continue
        if engine is None:
            weights = try_to_load_from_cache(CUSTOM_VOICE, "model.safetensors", revision=CUSTOM_REVISION)
            tokenizer = try_to_load_from_cache(CUSTOM_VOICE, "speech_tokenizer/model.safetensors", revision=CUSTOM_REVISION)
            location = (str(Path(weights).parent) if isinstance(weights, str) and isinstance(tokenizer, str)
                        else snapshot_download(CUSTOM_VOICE, revision=CUSTOM_REVISION))
            engine = load_model(location)
        mx.random.seed(31)
        pieces = []
        for result in engine.generate(text=text, voice=speaker, instruct=beat.direction, lang_code="chinese",
                                      temperature=.7, top_p=.9, top_k=40, repetition_penalty=1.08,
                                      max_tokens=min(1200,max(110,len(text)*7)), split_pattern="", verbose=False):
            pieces.append(np.array(result.audio, dtype=np.float32).reshape(-1))
            rate = int(result.sample_rate)
        if not pieces:
            raise RuntimeError(f"第 {n} 句未返回音频")
        samples = trim_and_normalize_waveform(np.concatenate(pieces), rate, pad_head_ms=35, pad_tail_ms=90)
        if len(samples) < .35*rate or np.sqrt(np.mean(samples**2)) < .004:
            raise RuntimeError(f"第 {n} 句音频过短或静音")
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            wav = Path(tmp) / "voice.wav"
            write_pcm16_wav(wav, samples, rate)
            wav.replace(path)
        print(f"  本地导演配音 {n}/{len(words)}", flush=True)
    return paths


def read_pcm(path):
    with wave.open(str(path), "rb") as wav:
        if wav.getsampwidth() != 2 or wav.getnchannels() != 1:
            raise ValueError(f"需要单声道 PCM16 WAV：{path.name}")
        return wav.getframerate(), wav.readframes(wav.getnframes())


def voice_lines(lines: list[str], voice: Path, cache: Path) -> list[Path]:
    import mlx.core as mx
    try:
        from open_vivid_dub.providers.dubbers import (
            DEFAULT_QWEN3_TTS_MODEL,
            Qwen3MLXDubber,
        )
        from open_vivid_dub.schemas import SpeakerRef, TranslatedDoc, TranslatedSegment
    except ImportError as exc:
        raise RuntimeError(
            "该旧版 --voice 专题流程需要 OpenVividDub 依赖；日常中文克隆配音请直接使用标准流程。"
        ) from exc

    model = os.environ.get("STUDIO_TTS_MODEL", DEFAULT_QWEN3_TTS_MODEL)
    voice_hash = hashlib.sha256(voice.read_bytes()).hexdigest()
    cache.mkdir(exist_ok=True, parents=True)
    paths = []
    missing = {}
    for text in lines:
        digest = hashlib.sha256(f"v1|{model}|{voice_hash}|{text}".encode()).hexdigest()
        path = cache / f"{digest}.wav"
        paths.append(path)
        if not path.is_file():
            missing[digest] = text
    if not missing:
        return paths

    # Use the installed local snapshot even when non-inference files like README are absent.
    weights = try_to_load_from_cache(model, "model.safetensors") if not Path(model).is_dir() else None
    model_path = str(Path(weights).parent) if isinstance(weights, str) else model
    with wave.open(str(voice), "rb") as ref:
        ref_seconds = ref.getnframes() / ref.getframerate()
    speaker = SpeakerRef(speaker_id="host", audio_path=str(voice), duration_sec=ref_seconds)
    segments = []
    for digest, text in missing.items():
        seconds = max(2.0, len(text) / 4.5)
        segments.append(TranslatedSegment(segment_id=digest, start_sec=0, end_sec=seconds,
            speaker_id="host", target_duration_sec=seconds, source_text=text, translated_text=text))
    doc = TranslatedDoc(provider="studio", model=model, source_lang="zh", target_lang="zh",
                        segments=segments, elapsed_sec=0)
    mx.random.seed(18)
    engine = Qwen3MLXDubber(model_id=model_path)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        def on_sentence(index, total, digest):
            wav = Path(tmp, "segments", digest + ".wav")
            rate, raw = read_pcm(wav)
            signal = np.frombuffer(raw, dtype="<i2").astype(np.float32)
            if len(signal) >= rate * .4 and np.sqrt(np.mean(signal ** 2)) > 100:
                wav.replace(cache / wav.name)
                print(f"  本地配音 {index}/{total}", flush=True)
        engine.progress_callback = on_sentence
        try:
            engine.dub(doc, [speaker], Path(tmp))
        finally:
            engine.release()
    if not all(p.is_file() for p in paths):
        raise RuntimeError("有句子的配音过短或无声，请重新运行以补齐语音缓存")
    return paths
