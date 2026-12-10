"""Pluggable cross-platform TTS synthesis backends (MLX local, OpenAI speech, Edge-TTS, HTTP)."""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Literal

import httpx
import numpy as np

from llm_client import is_local_endpoint, normalize_provider
from media_utils import (
    decode_audio_to_pcm16_wav,
    inspect_wav_file,
    trim_and_normalize_waveform,
    write_pcm16_wav,
)

TTSProvider = Literal["mlx", "volc", "openai", "edge", "http"]
MLX_SPEAKER_PRESETS = frozenset({"Ryan", "Aiden", "Serena", "Vivian"})
DEFAULT_VOLC_ZH_VOICE = "zh_female_tianmeixiaoyuan_uranus_bigtts"
DEFAULT_VOLC_EN_VOICE = "zh_female_vv_uranus_bigtts"
DEFAULT_VOLC_SPEECH_RATE = 0


class TTSError(RuntimeError):
    """Raised when an external or non-MLX TTS backend fails."""


def _sanitize(text: str, max_len: int = 240) -> str:
    from pipeline_tasks import sanitize_text

    return sanitize_text(text, max_len=max_len)


def normalize_tts_provider(value: str | None) -> TTSProvider:
    raw = (value or "mlx").strip().lower()
    if raw in ("volc", "openai", "edge", "http"):
        return raw  # type: ignore[return-value]
    return "mlx"


def _has_edge_tts() -> bool:
    return bool(importlib.util.find_spec("edge_tts") or shutil.which("edge-tts"))


def resolve_tts_config() -> dict[str, Any]:
    """Resolve active TTS provider, endpoints, voices, and readiness status."""
    from explainer.providers.volc import DEFAULT_VOLC_ENDPOINT

    provider = normalize_tts_provider(os.getenv("STUDIO_TTS_PROVIDER", "mlx"))
    explicit_base = os.getenv("STUDIO_TTS_BASE_URL", "").strip().rstrip("/")
    llm_provider = normalize_provider(os.getenv("LLM_PROVIDER", "openai"))

    volc_api_key = os.getenv("VOLC_TTS_API_KEY", "").strip()
    volc_key_configured = bool(volc_api_key)
    volc_resource_id = os.getenv("VOLC_TTS_RESOURCE_ID", "").strip() or "seed-tts-2.0"
    volc_endpoint = (
        os.getenv("VOLC_TTS_ENDPOINT", "").strip().rstrip("/") or DEFAULT_VOLC_ENDPOINT
    )
    volc_zh_voice = os.getenv("STUDIO_TTS_VOLC_ZH_VOICE", "").strip() or DEFAULT_VOLC_ZH_VOICE
    volc_en_voice = os.getenv("STUDIO_TTS_VOLC_EN_VOICE", "").strip() or DEFAULT_VOLC_EN_VOICE
    try:
        volc_speech_rate = max(
            -50, min(100, int(float(os.getenv("STUDIO_TTS_VOLC_SPEECH_RATE", str(DEFAULT_VOLC_SPEECH_RATE)))))
        )
    except ValueError:
        volc_speech_rate = DEFAULT_VOLC_SPEECH_RATE
    volc_context = os.getenv("STUDIO_TTS_VOLC_CONTEXT", "").strip()

    if explicit_base:
        base_url = explicit_base
    elif provider == "volc":
        base_url = volc_endpoint
    elif provider == "openai":
        llm_base = os.getenv("LLM_BASE_URL", "").strip()
        if llm_provider == "openai" and llm_base:
            base_url = llm_base.rstrip("/")
        else:
            base_url = (
                os.getenv("OPENAI_BASE_URL", "").strip() or "https://api.openai.com/v1"
            ).rstrip("/")
    else:
        base_url = ""

    explicit_key = os.getenv("STUDIO_TTS_API_KEY", "").strip()
    if explicit_key:
        api_key = explicit_key
    elif provider == "openai" and not explicit_base:
        api_key = (
            (os.getenv("LLM_API_KEY", "").strip() if llm_provider == "openai" else "")
            or (os.getenv("MAGPIE_API_KEY", "").strip() if llm_provider == "openai" else "")
            or os.getenv("OPENAI_API_KEY", "").strip()
        )
    else:
        api_key = ""

    if provider == "volc":
        model = f"{volc_resource_id}:{volc_speech_rate}:{volc_context}"
    else:
        model = os.getenv("STUDIO_TTS_MODEL", "").strip() or "tts-1"
    zh_voice = os.getenv("STUDIO_TTS_ZH_VOICE", "").strip() or "nova"
    en_voice = os.getenv("STUDIO_TTS_EN_VOICE", "").strip() or "alloy"
    edge_zh_voice = os.getenv("STUDIO_TTS_EDGE_ZH_VOICE", "").strip() or "zh-CN-XiaoxiaoNeural"
    edge_en_voice = os.getenv("STUDIO_TTS_EDGE_EN_VOICE", "").strip() or "en-US-AndrewNeural"

    is_local = is_local_endpoint(base_url) if base_url else False
    if provider == "mlx":
        ready = True
        hint = "使用本机 Apple Silicon MLX Qwen3-TTS 推理。"
    elif provider == "volc":
        ready = bool(volc_api_key)
        hint = (
            f"使用火山引擎豆包语音（{volc_resource_id} · 中文 {volc_zh_voice}）。"
            if ready
            else "请先配置 VOLC_TTS_API_KEY（火山引擎豆包语音 API Key）。"
        )
    elif provider == "openai":
        ready = bool(base_url and (api_key or is_local))
        hint = (
            f"使用 OpenAI 兼容语音接口 {base_url}（模型 {model}）。"
            if ready
            else "请填写 STUDIO_TTS_API_KEY 或本地免 Key /v1 地址。"
        )
    elif provider == "edge":
        ready = _has_edge_tts()
        hint = (
            f"使用微软 Edge-TTS（中文 {edge_zh_voice} / 英文 {edge_en_voice}）。"
            if ready
            else "未检测到 edge-tts，请运行 uv pip install edge-tts 安装。"
        )
    else:
        ready = bool(base_url.startswith(("http://", "https://")))
        hint = (
            f"使用自定义 HTTP TTS 端点 {base_url}。"
            if ready
            else "请填写有效的 HTTP/HTTPS STUDIO_TTS_BASE_URL 地址。"
        )

    return {
        "provider": provider,
        "base_url": base_url,
        "api_key": api_key,
        "key_configured": bool(explicit_key),
        "is_local": is_local,
        "model": model,
        "zh_voice": zh_voice,
        "en_voice": en_voice,
        "edge_zh_voice": edge_zh_voice,
        "edge_en_voice": edge_en_voice,
        "volc_api_key": volc_api_key,
        "volc_key_configured": volc_key_configured,
        "volc_resource_id": volc_resource_id,
        "volc_endpoint": volc_endpoint,
        "volc_zh_voice": volc_zh_voice,
        "volc_en_voice": volc_en_voice,
        "volc_speech_rate": volc_speech_rate,
        "volc_context": volc_context,
        "ready": ready,
        "status_hint": hint,
    }


def _run_coro(coro: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def resolve_external_voice(
    cfg: dict[str, Any], lang: str, voice: str | None = None
) -> str:
    """Resolve effective voice name for non-MLX providers, ignoring MLX-only speaker names."""
    provider = normalize_tts_provider(cfg.get("provider"))
    is_en = lang == "en"
    explicit = (voice or "").strip()
    if explicit in MLX_SPEAKER_PRESETS:
        explicit = ""
    if provider == "edge":
        return str(
            (explicit if is_en and explicit else None)
            or (cfg["edge_en_voice"] if is_en else cfg["edge_zh_voice"])
        )
    if provider == "volc":
        return str(
            (explicit if is_en and explicit else None)
            or (cfg["volc_en_voice"] if is_en else cfg["volc_zh_voice"])
        )
    return str(
        (explicit if is_en and explicit else None)
        or (cfg["en_voice"] if is_en else cfg["zh_voice"])
    )


def _synthesize_edge(text: str, voice: str, dest_wav: Path) -> Path:
    has_module = bool(importlib.util.find_spec("edge_tts"))
    cli = None if has_module else shutil.which("edge-tts")
    if not has_module and not cli:
        raise TTSError("未安装 edge-tts，请先运行 pip install edge-tts。")

    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            with tempfile.TemporaryDirectory() as tmp:
                mp3_path = Path(tmp) / "edge.mp3"
                if has_module:
                    edge_tts = importlib.import_module("edge_tts")

                    async def _save(edge_mod=edge_tts, out_path=mp3_path) -> None:
                        comm = edge_mod.Communicate(text, voice)
                        await asyncio.wait_for(comm.save(str(out_path)), timeout=45.0)

                    try:
                        _run_coro(_save())
                    except Exception as exc:
                        raise TTSError(f"Edge-TTS 合成失败：{_sanitize(str(exc))}") from exc
                else:
                    assert cli is not None
                    proc = subprocess.run(
                        [cli, "--voice", voice, "--text", text, "--write-media", str(mp3_path)],
                        capture_output=True,
                        text=True,
                        timeout=45,
                        check=False,
                    )
                    if proc.returncode != 0 or not mp3_path.is_file():
                        raise TTSError(f"edge-tts CLI 失败：{_sanitize(proc.stderr or proc.stdout)}")
                if not mp3_path.is_file() or mp3_path.stat().st_size == 0:
                    raise TTSError("Edge-TTS 未返回有效音频数据")
                return decode_audio_to_pcm16_wav(mp3_path.read_bytes(), dest_wav, suffix=".mp3")
        except TTSError as exc:
            last_exc = exc
        except subprocess.TimeoutExpired as exc:
            last_exc = TTSError("Edge-TTS CLI 合成超时")
            if attempt == 1:
                raise last_exc from exc
        if attempt == 0:
            time.sleep(1.0)
    assert last_exc is not None
    raise last_exc


def _synthesize_volc(
    text: str,
    dest_wav: Path,
    *,
    cfg: dict[str, Any],
    speaker: str,
    http_client_cls: Any = None,
) -> Path:
    from explainer.providers.volc import _synthesize_one_volc_pcm, resolve_volc_resource

    api_key = str(cfg.get("volc_api_key") or "").strip()
    if not api_key:
        raise TTSError("请先填写火山引擎豆包语音 API Key（VOLC_TTS_API_KEY）。")
    endpoint = str(cfg.get("volc_endpoint") or "").strip()
    if not endpoint.startswith(("http://", "https://")):
        raise TTSError("请填写有效的 HTTP/HTTPS 火山豆包 TTS 接口地址。")
    eff_res = resolve_volc_resource(
        speaker, str(cfg.get("volc_resource_id") or "").strip() or None
    )
    rate_param = int(cfg.get("volc_speech_rate") or 0)
    tts_ctx = str(cfg.get("volc_context") or "").strip()
    client_factory = http_client_cls or httpx.Client
    try:
        with client_factory(timeout=30.0) as client:
            pcm_bytes = _synthesize_one_volc_pcm(
                client,
                endpoint,
                api_key,
                eff_res,
                speaker,
                text,
                rate_param,
                tts_context=tts_ctx,
            )
    except Exception as exc:
        raise TTSError(f"火山豆包语音合成失败：{_sanitize(str(exc))}") from exc
    rate = 24000
    samples = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32) / 32768.0
    samples = trim_and_normalize_waveform(samples, rate, pad_head_ms=20, pad_tail_ms=50)
    if len(samples) == 0:
        raise TTSError("火山豆包语音未返回有效音频片段")
    write_pcm16_wav(dest_wav, samples, rate)
    return dest_wav


def synthesize_to_wav(
    text: str,
    dest_wav: Path,
    *,
    lang: str = "zh",
    voice: str | None = None,
    config_override: dict[str, Any] | None = None,
    http_client_cls: Any = None,
) -> Path:
    """Synthesize text using configured external TTS backend into a 24kHz mono PCM16 WAV."""
    cfg = {**resolve_tts_config(), **(config_override or {})}
    provider = normalize_tts_provider(cfg["provider"])
    if provider == "mlx":
        raise TTSError("MLX 本地 TTS 应通过 hexmedia.anchor_audio 调用。")

    eff_voice = resolve_external_voice(cfg, lang, voice)
    if provider == "edge":
        return _synthesize_edge(text, eff_voice, dest_wav)
    if provider == "volc":
        return _synthesize_volc(
            text,
            dest_wav,
            cfg=cfg,
            speaker=eff_voice,
            http_client_cls=http_client_cls,
        )

    base_url = str(cfg.get("base_url") or "").strip().rstrip("/")
    api_key = str(cfg.get("api_key") or "").strip()
    if not base_url.startswith(("http://", "https://")):
        raise TTSError("请先配置有效的 TTS HTTP/HTTPS 接口地址。")

    client_factory = http_client_cls or httpx.Client
    if provider == "openai":
        url = (
            base_url
            if base_url.endswith("/audio/speech")
            else f"{base_url}/audio/speech"
        )
        payload = {
            "model": cfg.get("model") or "tts-1",
            "input": text,
            "voice": eff_voice,
            "response_format": "wav",
        }
        headers = {"Authorization": f"Bearer {api_key or 'local'}"}
        try:
            with client_factory(timeout=60) as client:
                res = client.post(url, json=payload, headers=headers)
        except httpx.HTTPError as exc:
            raise TTSError(f"OpenAI TTS 请求失败：{_sanitize(str(exc))}") from exc
        if res.status_code >= 400:
            raise TTSError(f"OpenAI TTS HTTP {res.status_code}: {_sanitize(res.text)}")
        ctype = (res.headers.get("content-type") or "").lower()
        suffix = ".mp3" if "mpeg" in ctype or "mp3" in ctype else ".wav"
        return decode_audio_to_pcm16_wav(res.content, dest_wav, suffix=suffix)

    # Custom HTTP TTS webhook: POST {text, lang, voice, model} -> audio bytes
    payload = {
        "text": text,
        "lang": lang,
        "voice": eff_voice,
        "model": cfg.get("model") or "",
    }
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        with client_factory(timeout=60) as client:
            res = client.post(base_url, json=payload, headers=headers)
    except httpx.HTTPError as exc:
        raise TTSError(f"自定义 HTTP TTS 连接失败：{_sanitize(str(exc))}") from exc
    if res.status_code >= 400:
        raise TTSError(f"自定义 HTTP TTS HTTP {res.status_code}: {_sanitize(res.text)}")
    ctype = (res.headers.get("content-type") or "").lower()
    suffix = ".mp3" if "mpeg" in ctype or "mp3" in ctype else ".wav"
    return decode_audio_to_pcm16_wav(res.content, dest_wav, suffix=suffix)


def probe_tts_backend(
    *,
    provider: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    model: str | None = None,
    zh_voice: str | None = None,
    edge_zh_voice: str | None = None,
    volc_resource_id: str | None = None,
    volc_zh_voice: str | None = None,
    volc_speech_rate: int | None = None,
    volc_context: str | None = None,
    http_client_cls: Any = None,
) -> dict[str, Any]:
    """Verify configured or candidate TTS backend without mutating .env."""
    cfg = resolve_tts_config()
    eff_provider = normalize_tts_provider(provider or cfg["provider"])
    if eff_provider == "volc":
        eff_endpoint = (
            base_url.strip().rstrip("/")
            if base_url is not None and base_url.strip()
            else cfg["volc_endpoint"]
        )
        if api_key is not None and api_key.strip():
            eff_key = api_key.strip()
        elif eff_endpoint == cfg["volc_endpoint"]:
            eff_key = cfg["volc_api_key"]
        else:
            eff_key = ""
        if not eff_key:
            changed_endpoint = (
                eff_endpoint != cfg["volc_endpoint"] and bool(cfg["volc_api_key"])
            )
            return {
                "ok": False,
                "provider": "volc",
                "error": (
                    "更换豆包 TTS 接口地址后，请输入对应的 API Key 再测试"
                    if changed_endpoint
                    else "请先填写火山引擎豆包语音 API Key（VOLC_TTS_API_KEY）"
                ),
                "detail": "",
            }
        eff_voice = (
            zh_voice.strip()
            if zh_voice is not None and zh_voice.strip()
            else (
                volc_zh_voice.strip()
                if volc_zh_voice is not None and volc_zh_voice.strip()
                else cfg["volc_zh_voice"]
            )
        )
        from explainer.providers.volc import resolve_volc_resource

        eff_res = resolve_volc_resource(
            eff_voice,
            volc_resource_id.strip()
            if volc_resource_id and volc_resource_id.strip()
            else cfg["volc_resource_id"],
        )
        eff_rate = (
            max(-50, min(100, int(volc_speech_rate)))
            if volc_speech_rate is not None
            else int(cfg["volc_speech_rate"])
        )
        eff_ctx = volc_context.strip() if volc_context is not None else cfg["volc_context"]
        volc_override: dict[str, Any] = {
            "provider": "volc",
            "volc_endpoint": eff_endpoint,
            "volc_api_key": eff_key,
            "volc_resource_id": eff_res,
            "volc_zh_voice": eff_voice,
            "volc_speech_rate": eff_rate,
            "volc_context": eff_ctx,
        }
        try:
            with tempfile.TemporaryDirectory() as tmp:
                wav = synthesize_to_wav(
                    "测试语音",
                    Path(tmp) / "probe.wav",
                    lang="zh",
                    voice=eff_voice,
                    config_override=volc_override,
                    http_client_cls=http_client_cls,
                )
                info = inspect_wav_file(wav)
            if not info["valid"]:
                return {"ok": False, "provider": "volc", "error": "合成音频校验失败", "detail": ""}
            return {
                "ok": True,
                "provider": "volc",
                "duration_sec": info["duration_sec"],
                "sample_rate": info["sample_rate"],
                "detail": (
                    f"火山豆包语音连通正常（{eff_res} / {eff_voice}"
                    f" · 试合成 {info['duration_sec']}s / {info['sample_rate']}Hz）"
                ),
                "error": "",
            }
        except Exception as exc:
            return {
                "ok": False,
                "provider": "volc",
                "error": _sanitize(str(exc), max_len=240),
                "detail": "",
            }

    if eff_provider == "mlx":
        from hexmedia import resolve_cached_hf_model, zh_ref_audio_path, zh_tts_spec

        repo, rev = zh_tts_spec()
        cached = resolve_cached_hf_model(
            repo, ("model.safetensors", "speech_tokenizer/model.safetensors"), revision=rev
        )
        ref = zh_ref_audio_path()
        ref_info = inspect_wav_file(ref)
        mlx_installed = bool(importlib.util.find_spec("mlx_audio"))
        ok = bool(cached and ref_info["valid"] and mlx_installed)
        problems = []
        if not mlx_installed:
            problems.append("未安装 mlx-audio")
        if not cached:
            problems.append("中文 TTS 模型权重未下载")
        if not ref_info["valid"]:
            problems.append(f"参考音频不可用 ({ref})")
        return {
            "ok": ok,
            "provider": "mlx",
            "detail": (
                f"MLX 本机配音就绪 · 模型 {repo} · 参考音频 {ref_info['duration_sec']}s"
                if ok
                else "；".join(problems)
            ),
            "error": "" if ok else "；".join(problems),
        }

    if base_url is not None and base_url.strip():
        eff_base = base_url.strip().rstrip("/")
    elif eff_provider == cfg["provider"]:
        eff_base = cfg["base_url"]
    elif eff_provider == "openai":
        eff_base = (
            os.getenv("OPENAI_BASE_URL", "").strip() or "https://api.openai.com/v1"
        ).rstrip("/")
    else:
        eff_base = ""

    override: dict[str, Any] = {"provider": eff_provider, "base_url": eff_base}
    if api_key is not None and api_key.strip():
        override["api_key"] = api_key.strip()
    elif eff_provider == cfg["provider"] and eff_base == cfg["base_url"]:
        override["api_key"] = cfg["api_key"]
    else:
        override["api_key"] = ""

    if (
        eff_provider == "openai"
        and not override["api_key"]
        and not is_local_endpoint(eff_base)
    ):
        changed_endpoint = (eff_provider != cfg["provider"] or eff_base != cfg["base_url"]) and bool(cfg["api_key"])
        return {
            "ok": False,
            "provider": eff_provider,
            "error": (
                "更换 TTS 接口地址后，请输入对应的 API Key 再测试（本地免 Key 接口除外）"
                if changed_endpoint
                else "请先配置 TTS API Key（本地免 Key 接口除外）"
            ),
            "detail": "",
        }
    if model is not None and model.strip():
        override["model"] = model.strip()
    if zh_voice is not None and zh_voice.strip():
        override["zh_voice"] = zh_voice.strip()
    if edge_zh_voice is not None and edge_zh_voice.strip():
        override["edge_zh_voice"] = edge_zh_voice.strip()

    try:
        with tempfile.TemporaryDirectory() as tmp:
            wav = synthesize_to_wav(
                "测试语音",
                Path(tmp) / "probe.wav",
                lang="zh",
                config_override=override,
                http_client_cls=http_client_cls,
            )
            info = inspect_wav_file(wav)
        if not info["valid"]:
            return {"ok": False, "provider": eff_provider, "error": "合成音频校验失败", "detail": ""}
        return {
            "ok": True,
            "provider": eff_provider,
            "duration_sec": info["duration_sec"],
            "sample_rate": info["sample_rate"],
            "detail": f"{eff_provider} TTS 连通正常（试合成 {info['duration_sec']}s / {info['sample_rate']}Hz）",
            "error": "",
        }
    except Exception as exc:
        return {
            "ok": False,
            "provider": eff_provider,
            "error": _sanitize(str(exc), max_len=240),
            "detail": "",
        }
