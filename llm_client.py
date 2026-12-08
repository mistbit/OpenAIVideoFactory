"""Protocol-agnostic LLM client supporting OpenAI-compatible, Anthropic Claude, and Google Gemini APIs."""

from __future__ import annotations

import ipaddress
import os
import time
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from openai import BadRequestError, OpenAI

LLMProvider = Literal["openai", "anthropic", "gemini"]

DEFAULT_BASE_URLS: dict[str, str] = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com",
    "gemini": "https://generativelanguage.googleapis.com",
}

DEFAULT_MODELS: dict[str, str] = {
    "openai": "gpt-4.1-mini",
    "anthropic": "claude-sonnet-4-5",
    "gemini": "gemini-2.5-flash",
}

LLM_PRESETS: list[dict[str, Any]] = [
    {
        "id": "openai",
        "label": "OpenAI 官方",
        "provider": "openai",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4.1-mini",
        "key_required": True,
    },
    {
        "id": "anthropic",
        "label": "Anthropic Claude",
        "provider": "anthropic",
        "base_url": "https://api.anthropic.com",
        "default_model": "claude-sonnet-4-5",
        "key_required": True,
    },
    {
        "id": "gemini",
        "label": "Google Gemini",
        "provider": "gemini",
        "base_url": "https://generativelanguage.googleapis.com",
        "default_model": "gemini-2.5-flash",
        "key_required": True,
    },
    {
        "id": "deepseek",
        "label": "DeepSeek",
        "provider": "openai",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
        "key_required": True,
    },
    {
        "id": "openrouter",
        "label": "OpenRouter",
        "provider": "openai",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "openai/gpt-4.1-mini",
        "key_required": True,
    },
    {
        "id": "siliconflow",
        "label": "硅基流动",
        "provider": "openai",
        "base_url": "https://api.siliconflow.cn/v1",
        "default_model": "deepseek-ai/DeepSeek-V3",
        "key_required": True,
    },
    {
        "id": "ollama",
        "label": "Ollama 本地",
        "provider": "openai",
        "base_url": "http://127.0.0.1:11434/v1",
        "default_model": "qwen2.5:14b",
        "key_required": False,
    },
    {
        "id": "custom",
        "label": "自定义兼容网关",
        "provider": "openai",
        "base_url": "",
        "default_model": "",
        "key_required": True,
    },
]


class LLMError(RuntimeError):
    """Raised when an Anthropic/Gemini/custom LLM API call fails."""


def _sanitize(text: str, max_len: int = 240) -> str:
    from pipeline_tasks import sanitize_text

    return sanitize_text(text, max_len=max_len)


_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


def is_local_endpoint(url: str) -> bool:
    try:
        host = (urlsplit(url.strip()).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    if not host:
        return False
    if host in ("127.0.0.1", "localhost", "::1", "host.docker.internal"):
        return True
    if host.endswith(".local") or "." not in host:
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False


def _normalize_convo_messages(
    messages: list[dict[str, str]],
    *,
    assistant_role: str = "assistant",
) -> tuple[str, list[dict[str, str]]]:
    sys_parts = [
        str(m.get("content") or "")
        for m in messages
        if m.get("role") == "system" and str(m.get("content") or "").strip()
    ]
    convo: list[dict[str, str]] = []
    for m in messages:
        if m.get("role") == "system":
            continue
        role = assistant_role if m.get("role") == "assistant" else "user"
        text = str(m.get("content") or "")
        if role == assistant_role and not text.strip():
            continue
        if convo and convo[-1]["role"] == role:
            convo[-1]["content"] = f"{convo[-1]['content']}\n\n{text}".strip()
        else:
            convo.append({"role": role, "content": text})
    return "\n\n".join(sys_parts), convo


def _retry_delay(attempt: int, response: httpx.Response | None = None) -> float:
    if response is not None:
        raw = (response.headers.get("retry-after") or "").strip()
        if raw:
            try:
                return max(0.1, min(5.0, float(raw)))
            except ValueError:
                pass
    return min(4.0, 0.75 * (2**attempt))


def _post_with_retry(
    client: httpx.Client,
    url: str,
    *,
    json_payload: dict[str, Any],
    headers: dict[str, str],
    max_retries: int,
    label: str,
) -> httpx.Response:
    retries = max(0, int(max_retries))
    for attempt in range(retries + 1):
        try:
            res = client.post(url, json=json_payload, headers=headers)
        except httpx.HTTPError as exc:
            if attempt < retries:
                time.sleep(_retry_delay(attempt))
                continue
            raise LLMError(f"{label} API 连接失败：{_sanitize(str(exc))}") from exc
        if res.status_code in _RETRY_STATUSES and attempt < retries:
            time.sleep(_retry_delay(attempt, res))
            continue
        return res
    raise LLMError(f"{label} API 请求失败")


def normalize_provider(value: str | None) -> LLMProvider:
    raw = (value or "openai").strip().lower()
    if raw == "anthropic":
        return "anthropic"
    if raw == "gemini":
        return "gemini"
    return "openai"


def normalize_effort(value: str | None) -> str:
    raw = (value or "").strip().lower()
    return raw if raw in ("low", "medium", "high") else "off"


def resolve_llm_config() -> dict[str, Any]:
    """Resolve effective LLM protocol, endpoint, credentials, and generation defaults."""
    provider = normalize_provider(os.getenv("LLM_PROVIDER", "openai"))

    llm_base = os.getenv("LLM_BASE_URL", "").strip()
    if llm_base:
        base_url = llm_base
    elif provider == "anthropic":
        base_url = os.getenv("ANTHROPIC_BASE_URL", "").strip() or DEFAULT_BASE_URLS["anthropic"]
    elif provider == "gemini":
        base_url = os.getenv("GEMINI_BASE_URL", "").strip() or DEFAULT_BASE_URLS["gemini"]
    else:
        base_url = (
            os.getenv("MAGPIE_BASE_URL", "").strip()
            or os.getenv("OPENAI_BASE_URL", "").strip()
            or DEFAULT_BASE_URLS["openai"]
        )
    base_url = base_url.rstrip("/")

    llm_key = os.getenv("LLM_API_KEY", "").strip()
    if llm_key:
        api_key = llm_key
    elif provider == "anthropic":
        api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    elif provider == "gemini":
        api_key = (
            os.getenv("GEMINI_API_KEY", "").strip()
            or os.getenv("GOOGLE_API_KEY", "").strip()
        )
    else:
        api_key = (
            os.getenv("MAGPIE_API_KEY", "").strip()
            or os.getenv("OPENAI_API_KEY", "").strip()
        )

    model = (
        os.getenv("LLM_MODEL", "").strip()
        or os.getenv("MAGPIE_MODEL", "").strip()
        or DEFAULT_MODELS[provider]
    )
    effort = normalize_effort(
        os.getenv("LLM_REASONING_EFFORT", "")
        or os.getenv("MAGPIE_REASONING_EFFORT", "")
    )
    raw_max = (
        os.getenv("LLM_MAX_TOKENS", "").strip()
        or os.getenv("MAGPIE_MAX_TOKENS", "").strip()
    )
    try:
        max_tokens = max(1024, min(32768, int(raw_max))) if raw_max else 4096
    except ValueError:
        max_tokens = 4096

    is_local = is_local_endpoint(base_url)
    key_configured = bool(api_key)
    ready = bool(api_key or (provider == "openai" and is_local))

    return {
        "provider": provider,
        "base_url": base_url,
        "api_key": api_key,
        "model": model,
        "reasoning_effort": effort,
        "max_tokens": max_tokens,
        "is_local": is_local,
        "key_configured": key_configured,
        "ready": ready,
    }


def _anthropic_url(base_url: str, path: str) -> str:
    clean = base_url.strip().rstrip("/")
    rel = path.lstrip("/")
    if clean.endswith("/v1"):
        return f"{clean}/{rel}"
    return f"{clean}/v1/{rel}"


def _gemini_url(base_url: str, path: str) -> str:
    clean = base_url.strip().rstrip("/")
    rel = path.lstrip("/")
    if clean.endswith("/v1beta") or clean.endswith("/v1"):
        return f"{clean}/{rel}"
    return f"{clean}/v1beta/{rel}"


def complete_json(
    messages: list[dict[str, str]],
    *,
    max_tokens: int,
    timeout: float = 100.0,
    max_retries: int = 2,
    openai_cls: Any = None,
) -> tuple[str, str]:
    """Execute one JSON-mode chat completion across OpenAI, Anthropic, or Gemini protocols."""
    cfg = resolve_llm_config()
    if not cfg["ready"]:
        raise ValueError("请在「制作环境 → 文稿大模型」或 .env 中配置 LLM_API_KEY")

    provider = cfg["provider"]
    base_url = cfg["base_url"]
    api_key = cfg["api_key"]
    model = cfg["model"]
    effort = cfg["reasoning_effort"]

    if provider == "openai":
        cls = openai_cls or OpenAI
        req_key = api_key or "ollama"
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "response_format": {"type": "json_object"},
            "max_tokens": max_tokens,
        }
        if effort in ("low", "medium", "high"):
            kwargs["reasoning_effort"] = effort
        with cls(
            api_key=req_key,
            base_url=base_url,
            timeout=timeout,
            max_retries=max_retries,
        ) as client:
            reply = None
            for _ in range(4):
                try:
                    reply = client.chat.completions.create(**kwargs)
                    break
                except BadRequestError as exc:
                    err_low = str(exc).lower()
                    if "reasoning_effort" in kwargs and (
                        "reasoning" in err_low
                        or (
                            "max_completion_tokens" not in err_low
                            and "response_format" not in err_low
                            and "json_object" not in err_low
                        )
                    ):
                        kwargs.pop("reasoning_effort", None)
                        continue
                    if "max_tokens" in kwargs and "max_completion_tokens" in err_low:
                        kwargs["max_completion_tokens"] = kwargs.pop("max_tokens")
                        continue
                    if "response_format" in kwargs and any(
                        k in err_low for k in ("response_format", "json_object", "json mode")
                    ):
                        kwargs.pop("response_format", None)
                        continue
                    raise
            if reply is None:
                raise LLMError("OpenAI 兼容接口未返回有效响应")
        content = reply.choices[0].message.content or ""
        return content, model

    if provider == "anthropic":
        sys_text, convo = _normalize_convo_messages(messages, assistant_role="assistant")
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "messages": convo,
        }
        if sys_text:
            payload["system"] = sys_text
        if effort in ("low", "medium", "high"):
            budget = {"low": 1024, "medium": 2048, "high": 4096}[effort]
            payload["thinking"] = {"type": "enabled", "budget_tokens": budget}
            payload["max_tokens"] = max(max_tokens, budget + 1024)
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        url = _anthropic_url(base_url, "messages")
        with httpx.Client(timeout=timeout) as client:
            res = _post_with_retry(
                client,
                url,
                json_payload=payload,
                headers=headers,
                max_retries=max_retries,
                label="Anthropic",
            )
            if res.status_code == 400 and "thinking" in payload:
                payload.pop("thinking", None)
                payload["max_tokens"] = max_tokens
                res = _post_with_retry(
                    client,
                    url,
                    json_payload=payload,
                    headers=headers,
                    max_retries=max_retries,
                    label="Anthropic",
                )
        if res.status_code >= 400:
            raise LLMError(f"Anthropic API HTTP {res.status_code}: {_sanitize(res.text)}")
        try:
            data = res.json()
        except ValueError as exc:
            raise LLMError(f"Anthropic API 返回非 JSON 响应：{_sanitize(res.text)}") from exc
        blocks = data.get("content") or []
        text = "".join(
            str(b.get("text") or "")
            for b in blocks
            if isinstance(b, dict) and b.get("type") == "text"
        )
        return text, model

    # Gemini generateContent protocol
    sys_text, convo = _normalize_convo_messages(messages, assistant_role="model")
    contents = [
        {"role": m["role"], "parts": [{"text": m["content"]}]}
        for m in convo
    ]
    gen_cfg: dict[str, Any] = {
        "maxOutputTokens": max_tokens,
        "responseMimeType": "application/json",
    }
    if effort in ("low", "medium", "high"):
        budget = {"low": 1024, "medium": 2048, "high": 4096}[effort]
        gen_cfg["thinkingConfig"] = {"thinkingBudget": budget}
        gen_cfg["maxOutputTokens"] = max(max_tokens, budget + 1024)
    payload = {
        "contents": contents,
        "generationConfig": gen_cfg,
    }
    if sys_text:
        payload["systemInstruction"] = {"parts": [{"text": sys_text}]}
    headers = {
        "x-goog-api-key": api_key,
        "content-type": "application/json",
    }
    url = _gemini_url(base_url, f"models/{model}:generateContent")
    with httpx.Client(timeout=timeout) as client:
        res = _post_with_retry(
            client,
            url,
            json_payload=payload,
            headers=headers,
            max_retries=max_retries,
            label="Gemini",
        )
        if res.status_code == 400 and "thinkingConfig" in gen_cfg:
            gen_cfg.pop("thinkingConfig", None)
            gen_cfg["maxOutputTokens"] = max_tokens
            res = _post_with_retry(
                client,
                url,
                json_payload=payload,
                headers=headers,
                max_retries=max_retries,
                label="Gemini",
            )
    if res.status_code >= 400:
        raise LLMError(f"Gemini API HTTP {res.status_code}: {_sanitize(res.text)}")
    try:
        data = res.json()
    except ValueError as exc:
        raise LLMError(f"Gemini API 返回非 JSON 响应：{_sanitize(res.text)}") from exc
    cands = data.get("candidates") or []
    if not cands:
        raise LLMError("Gemini API 未返回任何候选输出（可能触发安全过滤）")
    finish_reason = str(cands[0].get("finishReason") or "")
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(
        str(p.get("text") or "")
        for p in parts
        if isinstance(p, dict) and not p.get("thought")
    )
    if not text.strip() and finish_reason in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT"):
        raise LLMError(f"Gemini 未返回有效内容（finishReason={finish_reason}）")
    return text, model


def probe_llm_models(
    *,
    provider: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    checked_model: str | None = None,
    http_client_cls: Any = None,
) -> dict[str, Any]:
    """Test endpoint connectivity, fetch available models, and verify checked_model presence."""
    cfg = resolve_llm_config()
    eff_provider = normalize_provider(provider or cfg["provider"])
    if base_url is not None and base_url.strip():
        eff_base = base_url.strip().rstrip("/")
    elif eff_provider == cfg["provider"]:
        eff_base = cfg["base_url"]
    else:
        eff_base = DEFAULT_BASE_URLS[eff_provider]

    if api_key is not None and api_key.strip():
        eff_key = api_key.strip()
    elif eff_provider == cfg["provider"] and eff_base == cfg["base_url"]:
        eff_key = cfg["api_key"]
    else:
        eff_key = ""

    target_model = (
        checked_model.strip()
        if checked_model is not None and checked_model.strip()
        else cfg["model"]
    )

    eff_local = is_local_endpoint(eff_base)
    if not eff_key and not (eff_provider == "openai" and eff_local):
        changed_endpoint = (eff_provider != cfg["provider"] or eff_base != cfg["base_url"]) and cfg["key_configured"]
        err_msg = (
            "更换网关地址或协议后，请输入对应的 API Key 再测试连通（本地免 Key 接口除外）"
            if changed_endpoint
            else "尚未配置 API Key（本地 Ollama 等接口可填写 http://127.0.0.1:11434/v1 免 Key 使用）"
        )
        return {
            "ok": False,
            "provider": eff_provider,
            "error": err_msg,
            "models": [],
            "current": cfg["model"],
            "checked_model": target_model,
            "model_available": None,
        }

    try:
        client_factory = http_client_cls or httpx.Client
        with client_factory(timeout=10) as client:
            if eff_provider == "anthropic":
                res = client.get(
                    _anthropic_url(eff_base, "models"),
                    headers={
                        "x-api-key": eff_key,
                        "anthropic-version": "2023-06-01",
                    },
                )
                res.raise_for_status()
                data = res.json().get("data") or []
                models = [
                    {
                        "id": str(item.get("id") or ""),
                        "label": str(item.get("display_name") or item.get("id") or ""),
                    }
                    for item in data
                    if isinstance(item, dict) and item.get("id")
                ]
            elif eff_provider == "gemini":
                res = client.get(
                    _gemini_url(eff_base, "models"),
                    headers={"x-goog-api-key": eff_key},
                )
                res.raise_for_status()
                data = res.json().get("models") or []
                models = []
                for item in data:
                    if not isinstance(item, dict) or not item.get("name"):
                        continue
                    methods = item.get("supportedGenerationMethods")
                    if isinstance(methods, list) and methods and "generateContent" not in methods:
                        continue
                    mid = str(item["name"]).removeprefix("models/")
                    label = str(item.get("displayName") or mid)
                    models.append({"id": mid, "label": label})
            else:
                res = client.get(
                    f"{eff_base}/models",
                    headers={"Authorization": f"Bearer {eff_key or 'ollama'}"},
                )
                res.raise_for_status()
                data = res.json().get("data") or []
                models = [
                    {
                        "id": str(item.get("id") or ""),
                        "label": str(
                            item.get("magpie_label")
                            or item.get("display_name")
                            or item.get("id")
                            or ""
                        ),
                    }
                    for item in data
                    if isinstance(item, dict) and item.get("id")
                ]
        model_ids = {m["id"] for m in models}
        model_available = (
            (target_model in model_ids) if (target_model and models) else None
        )
        return {
            "ok": True,
            "provider": eff_provider,
            "models": models,
            "current": cfg["model"],
            "checked_model": target_model,
            "model_available": model_available,
        }
    except Exception as exc:
        return {
            "ok": False,
            "provider": eff_provider,
            "error": _sanitize(f"{type(exc).__name__}: {exc}", max_len=240),
            "models": [],
            "current": cfg["model"],
            "checked_model": target_model,
            "model_available": None,
        }
