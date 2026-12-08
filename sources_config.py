"""Runtime-configurable news sources, per-channel feed overrides, and digest URL templates."""

from __future__ import annotations

import fcntl
import json
import os
import time
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, Field, field_validator

from channels import AI_DEFAULT_FEEDS, ChannelProfile, FeedSpec, get_channel
from editorial import save_json
from media_utils import ROOT, resolve_cache_dir

SHANGHAI = ZoneInfo("Asia/Shanghai")
DEFAULT_HEX2077_URL_TEMPLATE = "https://hex2077.dev/docs/{year}-{month:02d}/{date}/"


def _no_newlines(value: str) -> str:
    if any(ch in value for ch in ("\r", "\n", "\x00")):
        raise ValueError("配置项不能包含换行符")
    return value


class FeedItemConfig(BaseModel):
    url: str = Field(min_length=1, max_length=500)
    name: str = Field(min_length=1, max_length=80)
    section: str = Field(min_length=1, max_length=80)
    kind: Literal["rss", "spaceflight_api", "github_repos_api", "hn_api"] = "rss"
    tier: Literal["official", "media"] = "media"
    require_topic: bool = False
    exclude_deals: bool = False
    enabled: bool = True
    custom: bool = True

    @field_validator("url", mode="before")
    @classmethod
    def _validate_url(cls, value: Any) -> str:
        text = _no_newlines(str(value or "")).strip()
        if not text.startswith(("http://", "https://")):
            raise ValueError("订阅源地址必须以 http:// 或 https:// 开头")
        return text

    @field_validator("name", "section", mode="before")
    @classmethod
    def _validate_text(cls, value: Any) -> str:
        text = _no_newlines(str(value or "")).strip()
        if not text:
            raise ValueError("名称与栏目不能为空")
        return text


class ChannelSourceUpdate(BaseModel):
    source_kind: Literal["hex2077", "multi_source"] | None = None
    digest_url_template: str | None = Field(default=None, max_length=500)
    target_count: int | None = Field(default=None, ge=3, le=30)
    disabled_urls: list[str] = Field(default_factory=list)
    custom_feeds: list[FeedItemConfig] = Field(default_factory=list)

    @field_validator("digest_url_template", mode="before")
    @classmethod
    def _validate_template(cls, value: Any) -> str | None:
        if value is None:
            return None
        text = _no_newlines(str(value)).strip()
        if not text:
            return ""
        if not text.startswith(("http://", "https://")):
            raise ValueError("日报 URL 模板必须以 http:// 或 https:// 开头")
        try:
            _render_template(text, date(2026, 12, 8))
        except Exception as exc:
            raise ValueError(f"日报 URL 模板格式无效：{exc}") from exc
        return text


class FeedTestRequest(BaseModel):
    channel: str = "ai"
    feed: FeedItemConfig


def resolve_sources_config_path() -> Path:
    raw = os.getenv("STUDIO_SOURCES_CONFIG", "").strip()
    if raw:
        cand = Path(raw).expanduser()
        return (cand if cand.is_absolute() else (ROOT / cand)).resolve()
    return (resolve_cache_dir(ROOT) / "config" / "sources.json").resolve()


def _render_template(template: str, day: date) -> str:
    return template.format(
        date=day.isoformat(),
        year=day.year,
        month=day.month,
        day=day.day,
        ym=f"{day.year:04d}-{day.month:02d}",
    )


def load_sources_overrides() -> dict[str, Any]:
    path = resolve_sources_config_path()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_bytes())
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def _base_feeds_for(ch: ChannelProfile) -> tuple[FeedSpec, ...]:
    if ch.id == "ai":
        return AI_DEFAULT_FEEDS
    return ch.feeds


def effective_digest_url_template(channel_id: str = "ai") -> str:
    ch = get_channel(channel_id)
    ov = load_sources_overrides().get(ch.id)
    if isinstance(ov, dict) and str(ov.get("digest_url_template") or "").strip():
        return str(ov["digest_url_template"]).strip()
    env_tpl = os.getenv("HEX2077_URL_TEMPLATE", "").strip()
    if env_tpl:
        return env_tpl
    return DEFAULT_HEX2077_URL_TEMPLATE


def format_digest_url(day: date, channel_id: str = "ai") -> str:
    return _render_template(effective_digest_url_template(channel_id), day)


def effective_target_count(channel_id: str, default: int = 12) -> int:
    ch = get_channel(channel_id)
    ov = load_sources_overrides().get(ch.id)
    if isinstance(ov, dict) and isinstance(ov.get("target_count"), int):
        return max(3, min(30, ov["target_count"]))
    return default


def effective_channel_profile(channel_id: str) -> ChannelProfile:
    base = get_channel(channel_id)
    ov = load_sources_overrides().get(base.id)
    if not isinstance(ov, dict):
        return base

    raw_kind = str(ov.get("source_kind") or "").strip()
    source_kind: Literal["hex2077", "multi_source"] = (
        raw_kind
        if raw_kind in ("hex2077", "multi_source") and (base.id == "ai" or raw_kind == "multi_source")
        else base.source_kind
    )
    disabled = {
        str(u).strip()
        for u in (ov.get("disabled_urls") or [])
        if isinstance(u, str) and str(u).strip()
    }
    base_feeds = _base_feeds_for(base)
    active: list[FeedSpec] = [f for f in base_feeds if f.url not in disabled]
    seen_urls = {f.url for f in active}
    for raw in ov.get("custom_feeds") or []:
        if not isinstance(raw, dict):
            continue
        try:
            item = FeedItemConfig.model_validate(raw)
        except ValueError:
            continue
        if not item.enabled or item.url in seen_urls:
            continue
        seen_urls.add(item.url)
        active.append(
            FeedSpec(
                url=item.url,
                name=item.name,
                section=item.section,
                kind=item.kind,
                tier=item.tier,
                require_topic=item.require_topic,
                exclude_deals=item.exclude_deals,
            )
        )
    if source_kind == "hex2077" and base.id == "ai" and not ov.get("custom_feeds") and not disabled:
        return base
    return replace(base, source_kind=source_kind, feeds=tuple(active))


def list_channel_sources(channel_id: str) -> dict[str, Any]:
    base = get_channel(channel_id)
    overrides = load_sources_overrides()
    ov = overrides.get(base.id) if isinstance(overrides.get(base.id), dict) else None
    raw_kind = str((ov or {}).get("source_kind") or "").strip()
    source_kind = (
        raw_kind
        if raw_kind in ("hex2077", "multi_source") and (base.id == "ai" or raw_kind == "multi_source")
        else base.source_kind
    )
    disabled = {
        str(u).strip()
        for u in ((ov or {}).get("disabled_urls") or [])
        if isinstance(u, str) and str(u).strip()
    }

    feeds_out: list[dict[str, Any]] = []
    seen_builtin: set[str] = set()
    for spec in _base_feeds_for(base):
        seen_builtin.add(spec.url)
        feeds_out.append(
            {
                "url": spec.url,
                "name": spec.name,
                "section": spec.section,
                "kind": spec.kind,
                "tier": spec.tier,
                "require_topic": spec.require_topic,
                "exclude_deals": spec.exclude_deals,
                "enabled": spec.url not in disabled,
                "custom": False,
            }
        )
    for raw in (ov or {}).get("custom_feeds") or []:
        if not isinstance(raw, dict):
            continue
        try:
            item = FeedItemConfig.model_validate(raw)
        except ValueError:
            continue
        if item.url in seen_builtin:
            continue
        feeds_out.append({**item.model_dump(), "custom": True})

    return {
        "channel": base.id,
        "label": base.label_zh,
        "source_kind": source_kind,
        "default_source_kind": base.source_kind,
        "can_switch_mode": base.id == "ai",
        "digest_url_template": effective_digest_url_template(base.id),
        "default_digest_url_template": DEFAULT_HEX2077_URL_TEMPLATE,
        "target_count": effective_target_count(base.id, 12),
        "sections": list(base.sections),
        "feeds": feeds_out,
        "has_override": bool(ov),
        "config_path": str(resolve_sources_config_path()),
    }


def save_channel_sources(channel_id: str, update: ChannelSourceUpdate) -> dict[str, Any]:
    ch = get_channel(channel_id)
    cfg_path = resolve_sources_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = cfg_path.with_suffix(".lock")
    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        all_ov = load_sources_overrides()
        entry: dict[str, Any] = {}
        if update.source_kind is not None:
            if ch.id != "ai" and update.source_kind == "hex2077":
                raise ValueError("该频道仅支持多源采集模式")
            entry["source_kind"] = update.source_kind
        else:
            entry["source_kind"] = ch.source_kind

        if update.digest_url_template is not None and update.digest_url_template:
            entry["digest_url_template"] = update.digest_url_template
        if update.target_count is not None:
            entry["target_count"] = int(update.target_count)
        builtin_urls = {f.url for f in _base_feeds_for(ch)}
        disabled = [
            u.strip()
            for u in dict.fromkeys(update.disabled_urls)
            if isinstance(u, str) and u.strip() in builtin_urls
        ]
        if disabled:
            entry["disabled_urls"] = disabled
        custom_list = []
        seen_custom: set[str] = set()
        for item in update.custom_feeds:
            if item.url in builtin_urls or item.url in seen_custom:
                continue
            seen_custom.add(item.url)
            custom_list.append({**item.model_dump(), "custom": True})
        if custom_list:
            entry["custom_feeds"] = custom_list

        # Validate that multi-source mode keeps at least one enabled feed.
        if entry["source_kind"] == "multi_source":
            enabled_builtin = len(builtin_urls - set(disabled))
            enabled_custom = sum(1 for c in custom_list if c.get("enabled", True))
            if enabled_builtin + enabled_custom == 0:
                raise ValueError("多源采集模式下至少需要保留 1 个启用的信源")

        all_ov[ch.id] = entry
        save_json(cfg_path, all_ov)
    return list_channel_sources(ch.id)


def reset_channel_sources(channel_id: str) -> dict[str, Any]:
    ch = get_channel(channel_id)
    cfg_path = resolve_sources_config_path()
    if cfg_path.is_file():
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        with cfg_path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            all_ov = load_sources_overrides()
            if ch.id in all_ov:
                all_ov.pop(ch.id, None)
                if all_ov:
                    save_json(cfg_path, all_ov)
                else:
                    cfg_path.unlink(missing_ok=True)
    return list_channel_sources(ch.id)


def test_feed_source(feed: FeedItemConfig, channel_id: str = "ai") -> dict[str, Any]:
    from curated_news import USER_AGENT, _fetch_feed
    from pipeline_tasks import sanitize_text

    ch = get_channel(channel_id)
    spec = FeedSpec(
        url=feed.url,
        name=feed.name,
        section=feed.section,
        kind=feed.kind,
        tier=feed.tier,
        require_topic=feed.require_topic,
        exclude_deals=feed.exclude_deals,
    )
    now = datetime.now(SHANGHAI)
    since = now - timedelta(hours=72)
    t0 = time.monotonic()
    with httpx.Client(
        timeout=10,
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        rows, rec = _fetch_feed(client, spec, since, now, ch)
    elapsed_ms = int(round((time.monotonic() - t0) * 1000))
    return {
        "ok": rec.get("state") == "ok",
        "received": int(rec.get("received") or 0),
        "elapsed_ms": elapsed_ms,
        "sample_title": str(rows[0]["topic"]) if rows else "",
        "error": sanitize_text(str(rec.get("error") or ""), max_len=200),
    }
