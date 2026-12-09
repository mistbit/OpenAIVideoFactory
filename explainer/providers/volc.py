"""Volcengine Doubao Seed-TTS V3 HTTP unidirectional streaming synthesis."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from dotenv import load_dotenv

from explainer.providers.base import (
    DEFAULT_AUDIO_CACHE_DIR,
    ROOT,
    compress_internal_pauses,
)
from media_utils import trim_and_normalize_waveform, write_pcm16_wav

DEFAULT_VOLC_ENDPOINT = "https://openspeech.bytedance.com/api/v3/tts/unidirectional"

load_dotenv(ROOT / ".env", override=False)


def is_volc_configured() -> bool:
    """Return True when `VOLC_TTS_API_KEY` is configured in environment or `.env`."""
    load_dotenv(ROOT / ".env", override=False)
    return bool(os.getenv("VOLC_TTS_API_KEY", "").strip())


def resolve_volc_resource(speaker: str, explicit_resource: str | None = None) -> str:
    """Select `seed-tts-2.0` for Uranus voices or `seed-tts-1.0` for Moon/Mars voices."""
    if explicit_resource and explicit_resource.strip():
        return explicit_resource.strip()
    clean = speaker.strip()
    if clean.endswith("_moon_bigtts") or clean.endswith("_mars_bigtts"):
        return "seed-tts-1.0"
    return os.getenv("VOLC_TTS_RESOURCE_ID", "seed-tts-2.0").strip() or "seed-tts-2.0"


def _synthesize_one_volc_pcm(
    client: httpx.Client,
    endpoint: str,
    api_key: str,
    resource_id: str,
    speaker: str,
    text: str,
    speech_rate: int,
    tts_context: str = "",
) -> bytes:
    req_params: dict[str, Any] = {
        "text": text,
        "speaker": speaker,
        "audio_params": {
            "format": "pcm",
            "sample_rate": 24000,
            "speech_rate": int(speech_rate),
        },
    }
    ctx = tts_context.strip()
    if ctx and resource_id == "seed-tts-2.0":
        req_params["additions"] = json.dumps({"context_texts": [ctx]}, ensure_ascii=False)
    payload = {
        "user": {"uid": "explainer_studio"},
        "req_params": req_params,
    }
    last_exc: Exception | None = None
    for attempt in range(2):
        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "X-Api-Resource-Id": resource_id,
            "X-Api-Request-Id": str(uuid.uuid4()),
        }
        try:
            with client.stream("POST", endpoint, headers=headers, json=payload) as resp:
                if resp.status_code in (429, 500, 502, 503, 504) and attempt == 0:
                    time.sleep(0.6)
                    continue
                if resp.status_code != 200:
                    err_body = resp.read().decode("utf-8", errors="replace")[:260]
                    raise RuntimeError(
                        f"豆包语音 API 返回 HTTP {resp.status_code} ({resource_id}/{speaker}): {err_body}"
                    )
                pcm_chunks = bytearray()
                for raw_line in resp.iter_lines():
                    if not raw_line:
                        continue
                    obj = json.loads(raw_line)
                    code = obj.get("code")
                    if code is not None and code not in (0, 20000000):
                        msg = str(obj.get("message") or "unknown error")
                        raise RuntimeError(
                            f"豆包语音合成失败 (code={code}, {resource_id}/{speaker}): {msg}"
                        )
                    b64 = obj.get("data")
                    if b64:
                        pcm_chunks.extend(base64.b64decode(b64))
                if not pcm_chunks:
                    raise RuntimeError(f"豆包语音未返回有效音频数据 ({speaker})：{text}")
                return bytes(pcm_chunks)
        except httpx.TransportError as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(0.5)
                continue
            raise RuntimeError(f"豆包语音网络请求失败：{type(exc).__name__}") from exc
    raise RuntimeError(f"豆包语音合成失败：{last_exc}")


def synthesize_volc_tts_lines(
    lines: list[tuple[str, str]],
    speaker: str,
    cache_dir: Path | None = None,
    *,
    speech_rate: int = 12,
    tts_context: str = "",
    resource_id: str | None = None,
) -> list[Path]:
    """Synthesize lines via Volcengine Doubao Seed-TTS V3 and cache mono 24kHz WAVs."""
    load_dotenv(ROOT / ".env", override=False)
    api_key = os.getenv("VOLC_TTS_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "未配置 VOLC_TTS_API_KEY，请在项目根目录 .env 中设置后再运行 --provider volc。"
        )
    endpoint = (
        os.getenv("VOLC_TTS_ENDPOINT", DEFAULT_VOLC_ENDPOINT).strip()
        or DEFAULT_VOLC_ENDPOINT
    )
    speaker_clean = speaker.strip()
    eff_resource = resolve_volc_resource(speaker_clean, resource_id)
    eff_ctx = tts_context.strip() if eff_resource == "seed-tts-2.0" else ""

    target_cache = (cache_dir or DEFAULT_AUDIO_CACHE_DIR).resolve()
    target_cache.mkdir(parents=True, exist_ok=True)

    paths: list[Path] = []
    missing_indices: list[int] = []
    for idx, (text, _) in enumerate(lines):
        digest_key = "\0".join(
            [
                "explainer-volc-v3",
                eff_resource,
                speaker_clean,
                str(int(speech_rate)),
                eff_ctx,
                text,
            ]
        )
        wav_path = target_cache / (
            hashlib.sha256(digest_key.encode("utf-8")).hexdigest() + ".wav"
        )
        paths.append(wav_path)
        if not wav_path.is_file():
            missing_indices.append(idx)

    if not missing_indices:
        return paths

    rate = 24000
    with httpx.Client(timeout=30.0) as client:
        for idx in missing_indices:
            text, _ = lines[idx]
            wav_path = paths[idx]
            pcm_bytes = _synthesize_one_volc_pcm(
                client,
                endpoint,
                api_key,
                eff_resource,
                speaker_clean,
                text,
                int(speech_rate),
                tts_context=eff_ctx,
            )
            samples = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32) / 32768.0
            samples = trim_and_normalize_waveform(samples, rate, pad_head_ms=20, pad_tail_ms=50)
            samples = compress_internal_pauses(
                samples, rate, max_pause_sec=0.22, target_pause_sec=0.14
            )
            if len(samples) < 0.25 * rate or float(np.sqrt(np.mean(samples**2))) < 0.004:
                raise RuntimeError(f"第 {idx + 1} 句豆包音频过短或近静音：{text}")
            with tempfile.TemporaryDirectory(dir=target_cache) as tmp:
                tmp_wav = Path(tmp) / "voice.wav"
                write_pcm16_wav(tmp_wav, samples, rate)
                tmp_wav.replace(wav_path)
            print(f"  [TTS:volc/{speaker_clean}] 合成 {idx + 1}/{len(lines)}", flush=True)

    return paths
