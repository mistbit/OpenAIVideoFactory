"""Multi-source LLM benchmark and real-world API usage ingestion with weekly snapshots."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, Field

from media_utils import ROOT

SHANGHAI = ZoneInfo("Asia/Shanghai")
DEFAULT_SOURCES = ("openrouter", "aa", "lmarena", "livebench", "swebench", "hf")
DEFAULT_TIMEOUT = 25.0
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

CHINESE_LAB_AUTHORS = frozenset(
    {
        "deepseek",
        "z-ai",
        "zhipu",
        "qwen",
        "alibaba",
        "moonshotai",
        "minimax",
        "tencent",
        "bytedance",
        "bytedance-seed",
        "xiaomi",
        "baidu",
        "stepfun",
        "01-ai",
    }
)
CHINESE_LAB_NAME_PREFIXES = (
    "deepseek",
    "glm",
    "qwen",
    "qwq",
    "kimi",
    "minimax",
    "hunyuan",
    "doubao",
    "ernie",
    "step",
    "yi",
    "mimo",
)

_NEXT_F_RE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]+|\\.)*")\]\)')
_DATE_SUFFIX_RE = re.compile(
    r"[-_](?:20\d{2}[-_]?\d{2}[-_]?\d{2}|2[4-9](?:0[1-9]|1[0-2])|(?:0[1-9]|1[0-2])\d{2})$"
)


class LeaderboardEntry(BaseModel):
    """Normalized row in any benchmark or usage leaderboard."""

    rank: int
    model_id: str
    name: str
    creator: str = ""
    score: float
    metric_label: str
    is_open_weights: bool | None = None
    price_input_1m: float | None = None
    price_output_1m: float | None = None
    price_blended_1m: float | None = None
    throughput_tps: float | None = None
    latency_ms: float | None = None
    wow_change: float | None = None
    rank_delta: int | None = None
    score_delta: float | None = None
    is_new: bool = False
    extra: dict[str, Any] = Field(default_factory=dict)


class BoardSnapshot(BaseModel):
    """Single leaderboard snapshot with provenance, status, and ranked entries."""

    id: str
    title_zh: str
    title_en: str
    category: Literal["usage", "arena", "reasoning", "coding", "economics", "opensource"]
    source_name: str
    source_url: str
    attribution: str
    data_as_of: str = ""
    fetched_at: str
    status: Literal["ok", "partial", "failed", "skipped"]
    error: str = ""
    unit: str
    entries: list[LeaderboardEntry] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)


class CrossBoardInsight(BaseModel):
    """Automated narrative angle comparing models across benchmark and usage boards."""

    kind: Literal["divergence", "mover", "value_pick", "new_entrant", "ecosystem_share"]
    title_zh: str
    title_en: str
    summary_zh: str
    summary_en: str
    models: list[str] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)


class WeeklyLeaderboardSnapshot(BaseModel):
    """All boards, diffs, and cross-board insights captured for one ISO week."""

    schema_version: int = 1
    week: str
    snapshot_date: str
    previous_week: str | None = None
    fetched_at: str
    boards: dict[str, BoardSnapshot] = Field(default_factory=dict)
    insights: list[CrossBoardInsight] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)


def _now_shanghai() -> datetime:
    return datetime.now(SHANGHAI)


def _now_utc_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def iso_week_label(day: date | None = None) -> str:
    """Return ISO week label (`YYYY-Www`) using Asia/Shanghai calendar date by default."""
    target = day or _now_shanghai().date()
    iso = target.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def extract_next_f_payload(html: str) -> str:
    """Decode and concatenate Next.js App Router `self.__next_f.push` string chunks."""
    chunks: list[str] = []
    for raw_lit in _NEXT_F_RE.findall(html or ""):
        try:
            decoded = json.loads(raw_lit)
        except json.JSONDecodeError:
            continue
        if isinstance(decoded, str):
            chunks.append(decoded)
    return "".join(chunks)


def normalize_model_key(raw: str) -> str:
    """Normalize vendor prefixes, version dots, dates, and variant tags for cross-board matching."""
    text = (raw or "").strip()
    if not text:
        return ""
    if "/" in text:
        text = text.split("/", 1)[1]
    text = re.sub(r"^[a-z0-9.\s_-]{2,24}:\s+", "", text, flags=re.IGNORECASE)
    text = re.sub(r":[\w.-]+$", "", text)
    while True:
        stripped = re.sub(r"\s*\([^)]*\)\s*$", "", text)
        if stripped == text:
            break
        text = stripped
    text = text.lower().strip()
    text = _DATE_SUFFIX_RE.sub("", text)
    text = re.sub(r"[\s_.]+", "-", text)
    text = re.sub(r"-{2,}", "-", text).strip("-")
    return text


def _as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        num = float(value)
        return num if num == num else None
    text = str(value).strip().rstrip("%")
    if not text or text in {"-", "N/A", "nan", "None"}:
        return None
    try:
        num = float(text)
    except ValueError:
        return None
    return num if num == num else None


def _as_int(value: Any) -> int | None:
    num = _as_float(value)
    return int(round(num)) if num is not None else None


def _blended_price(p_in: float | None, p_out: float | None) -> float | None:
    if p_in is None and p_out is None:
        return None
    if p_in is None:
        return round(float(p_out), 4)
    if p_out is None:
        return round(float(p_in), 4)
    return round((3.0 * float(p_in) + 1.0 * float(p_out)) / 4.0, 4)


def _failure_board(
    board_id: str,
    title_zh: str,
    title_en: str,
    category: Literal["usage", "arena", "reasoning", "coding", "economics", "opensource"],
    source_name: str,
    source_url: str,
    attribution: str,
    unit: str,
    error: str,
) -> BoardSnapshot:
    return BoardSnapshot(
        id=board_id,
        title_zh=title_zh,
        title_en=title_en,
        category=category,
        source_name=source_name,
        source_url=source_url,
        attribution=attribution,
        fetched_at=_now_utc_iso(),
        status="failed",
        error=error[:240],
        unit=unit,
    )


def _save_atomic_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=path.parent,
        delete=False,
    ) as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    Path(fh.name).replace(path)


def _is_chinese_lab(author: str, slug_or_name: str) -> bool:
    auth = (author or "").strip().lower()
    if auth in CHINESE_LAB_AUTHORS:
        return True
    norm = normalize_model_key(slug_or_name)
    return any(norm.startswith(prefix) for prefix in CHINESE_LAB_NAME_PREFIXES)


def _is_open_license(license_name: str | None) -> bool | None:
    if not license_name:
        return None
    low = license_name.strip().lower()
    if not low:
        return None
    if "proprietary" in low or "commercial" == low:
        return False
    return True


def _build_openrouter_catalog(models_payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Index `/api/v1/models` safely without colon-variant entries overwriting standard slugs."""
    by_id: dict[str, dict[str, Any]] = {}
    by_canonical: dict[str, dict[str, Any]] = {}
    for item in models_payload.get("data", []) or []:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("id") or "").strip()
        canon = str(item.get("canonical_slug") or "").strip()
        if mid:
            by_id[mid] = item
        if canon:
            is_variant = ":" in mid
            existing = by_canonical.get(canon)
            if existing is None or (":" in str(existing.get("id") or "") and not is_variant):
                by_canonical[canon] = item
    merged = dict(by_canonical)
    merged.update(by_id)
    return merged


def _scan_openrouter_queries(rsc: str) -> dict[str, Any]:
    """Extract dehydrated React Query blocks from OpenRouter rankings RSC text."""
    found: dict[str, Any] = {}
    decoder = json.JSONDecoder()
    pos = 0
    while True:
        idx = rsc.find('{"dehydratedAt":', pos)
        if idx == -1:
            break
        try:
            obj, end = decoder.raw_decode(rsc, idx)
        except json.JSONDecodeError:
            pos = idx + 16
            continue
        pos = end
        qkey = obj.get("queryKey")
        data = obj.get("state", {}).get("data")
        if not isinstance(qkey, list):
            continue
        if qkey == ["rankings", "models", {"view": "week"}] and isinstance(data, list):
            found["weekly_models"] = data
        elif qkey == ["rankings", "performance"] and isinstance(data, list):
            found["performance"] = data
        elif qkey == ["rankings", "apps"] and isinstance(data, dict):
            found["apps"] = data
        elif qkey == ["rankings", "taskSpend"] and isinstance(data, dict):
            found["task_spend"] = data
        elif qkey == ["rankings", "benchmarks"] and isinstance(data, dict):
            found["benchmarks"] = data
    return found


def _summarize_openrouter_benchmarks(bench: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(bench, dict):
        return {}
    out: dict[str, Any] = {}
    vals = bench.get("valsIndex")
    if isinstance(vals, dict) and isinstance(vals.get("models"), list):
        out["vals_top5"] = [
            {
                "slug": m.get("permaslug"),
                "name": m.get("vals_model_label"),
                "score": m.get("score"),
            }
            for m in vals["models"][:5]
            if isinstance(m, dict)
        ]
    aa_data = bench.get("aaData")
    if isinstance(aa_data, dict) and isinstance(aa_data.get("intelligenceIndex"), list):
        out["aa_top5"] = [
            {
                "slug": m.get("openrouter_slug") or m.get("permaslug"),
                "name": m.get("aa_name"),
                "score": m.get("score"),
            }
            for m in aa_data["intelligenceIndex"][:5]
            if isinstance(m, dict)
        ]
    return out


def _strip_slug_date(slug: str) -> str:
    return re.sub(r"-(?:20\d{2}-\d{2}-\d{2}|20\d{6})$", "", slug)


def _entries_from_openrouter_daily_api(
    payload: Any,
    catalog: dict[str, dict[str, Any]],
) -> tuple[list[LeaderboardEntry], str]:
    """Aggregate last 7 days from `/api/v1/datasets/rankings-daily` fallback."""
    rows = payload.get("data", payload) if isinstance(payload, dict) else payload
    if not isinstance(rows, list) or not rows:
        return [], ""
    dates = sorted(
        {str(r.get("date") or "")[:10] for r in rows if isinstance(r, dict) and r.get("date")}
    )
    recent_dates = set(dates[-7:]) if dates else set()
    agg: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        slug = str(row.get("model_permaslug") or row.get("model_id") or "").strip()
        if not slug or slug.lower() == "other":
            continue
        row_date = str(row.get("date") or "")[:10]
        if recent_dates and row_date not in recent_dates:
            continue
        bucket = agg.setdefault(
            slug,
            {
                "prompt": 0.0,
                "completion": 0.0,
                "reasoning": 0.0,
                "requests": 0,
            },
        )
        bucket["prompt"] += _as_float(row.get("total_prompt_tokens")) or 0.0
        bucket["completion"] += _as_float(row.get("total_completion_tokens")) or 0.0
        bucket["reasoning"] += _as_float(row.get("total_native_tokens_reasoning")) or 0.0
        bucket["requests"] += _as_int(row.get("count")) or 0

    sorted_items = sorted(
        agg.items(),
        key=lambda kv: kv[1]["prompt"] + kv[1]["completion"] + kv[1]["reasoning"],
        reverse=True,
    )[:20]
    entries: list[LeaderboardEntry] = []
    for idx, (slug, stats) in enumerate(sorted_items, 1):
        cat = catalog.get(slug) or catalog.get(_strip_slug_date(slug)) or {}
        pricing = cat.get("pricing") or {}
        p_in = (_as_float(pricing.get("prompt")) or 0.0) * 1_000_000 if pricing.get("prompt") is not None else None
        p_out = (_as_float(pricing.get("completion")) or 0.0) * 1_000_000 if pricing.get("completion") is not None else None
        author = slug.split("/", 1)[0] if "/" in slug else ""
        total_tok = stats["prompt"] + stats["completion"] + stats["reasoning"]
        entries.append(
            LeaderboardEntry(
                rank=idx,
                model_id=slug,
                name=str(cat.get("name") or slug),
                creator=author,
                score=float(round(total_tok)),
                metric_label="tokens",
                is_open_weights=cat.get("is_open_weight"),
                price_input_1m=round(p_in, 4) if p_in is not None else None,
                price_output_1m=round(p_out, 4) if p_out is not None else None,
                price_blended_1m=_blended_price(p_in, p_out),
                extra={
                    "requests": stats["requests"],
                    "prompt_tokens": round(stats["prompt"]),
                    "completion_tokens": round(stats["completion"]),
                    "reasoning_tokens": round(stats["reasoning"]),
                    "source_mode": "datasets_api",
                },
            )
        )
    return entries, (dates[-1] if dates else "")


def fetch_openrouter(
    client: httpx.Client,
    *,
    api_key: str = "",
) -> list[BoardSnapshot]:
    """Fetch OpenRouter weekly LLM token usage and top AI app usage boards."""
    usage_url = "https://openrouter.ai/rankings"
    apps_url = "https://openrouter.ai/rankings#apps"
    attribution = "Source: OpenRouter (openrouter.ai/rankings), CC BY 4.0"

    catalog: dict[str, dict[str, Any]] = {}
    try:
        cat_resp = client.get("https://openrouter.ai/api/v1/models")
        if cat_resp.status_code == 200:
            catalog = _build_openrouter_catalog(cat_resp.json())
    except (httpx.HTTPError, ValueError):
        catalog = {}

    queries: dict[str, Any] = {}
    html_error = ""
    try:
        resp = client.get(usage_url)
        resp.raise_for_status()
        rsc = extract_next_f_payload(resp.text)
        queries = _scan_openrouter_queries(rsc)
    except (httpx.HTTPError, ValueError) as exc:
        html_error = f"{type(exc).__name__}: {exc}"

    perf_map: dict[str, dict[str, Any]] = {}
    for p in queries.get("performance") or []:
        if not isinstance(p, dict):
            continue
        for key in (p.get("slug"), p.get("id")):
            if key:
                perf_map[str(key)] = p

    usage_entries: list[LeaderboardEntry] = []
    usage_as_of = ""
    weekly_raw = queries.get("weekly_models") or []
    if weekly_raw:
        enriched: list[tuple[float, dict[str, Any]]] = []
        for item in weekly_raw:
            if not isinstance(item, dict):
                continue
            p_tok = _as_float(item.get("total_prompt_tokens")) or 0.0
            c_tok = _as_float(item.get("total_completion_tokens")) or 0.0
            r_tok = _as_float(item.get("total_native_tokens_reasoning")) or 0.0
            total_tok = p_tok + c_tok + r_tok
            enriched.append((total_tok, item))
        enriched.sort(key=lambda pair: pair[0], reverse=True)

        dates = [str(item.get("date") or "")[:10] for _, item in enriched if item.get("date")]
        usage_as_of = max(dates) if dates else ""

        for rank, (total_tok, item) in enumerate(enriched, 1):
            slug = str(item.get("model_permaslug") or "").strip()
            if not slug:
                continue
            perf = perf_map.get(slug) or perf_map.get(_strip_slug_date(slug)) or {}
            cat = catalog.get(slug) or catalog.get(_strip_slug_date(slug)) or {}
            author = str(perf.get("author") or (slug.split("/", 1)[0] if "/" in slug else ""))
            display_name = str(perf.get("name") or cat.get("name") or slug)
            pricing = cat.get("pricing") or {}
            p_in = (_as_float(pricing.get("prompt")) or 0.0) * 1_000_000 if pricing.get("prompt") is not None else None
            p_out = (_as_float(pricing.get("completion")) or 0.0) * 1_000_000 if pricing.get("completion") is not None else None
            usage_entries.append(
                LeaderboardEntry(
                    rank=rank,
                    model_id=slug,
                    name=display_name,
                    creator=author,
                    score=float(round(total_tok)),
                    metric_label="tokens",
                    is_open_weights=cat.get("is_open_weight"),
                    price_input_1m=round(p_in, 4) if p_in is not None else None,
                    price_output_1m=round(p_out, 4) if p_out is not None else None,
                    price_blended_1m=_blended_price(p_in, p_out),
                    throughput_tps=_as_float(perf.get("p50_throughput")),
                    latency_ms=_as_float(perf.get("p50_latency")),
                    wow_change=_as_float(item.get("change")),
                    extra={
                        "requests": _as_int(item.get("count")),
                        "prompt_tokens": round(_as_float(item.get("total_prompt_tokens")) or 0.0),
                        "completion_tokens": round(_as_float(item.get("total_completion_tokens")) or 0.0),
                        "reasoning_tokens": round(_as_float(item.get("total_native_tokens_reasoning")) or 0.0),
                        "cached_tokens": round(_as_float(item.get("total_native_tokens_cached")) or 0.0),
                        "tool_calls": _as_int(item.get("total_tool_calls")),
                        "variant": item.get("variant") or "standard",
                    },
                )
            )
    elif api_key:
        try:
            api_resp = client.get(
                "https://openrouter.ai/api/v1/datasets/rankings-daily",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            api_resp.raise_for_status()
            usage_entries, usage_as_of = _entries_from_openrouter_daily_api(api_resp.json(), catalog)
        except (httpx.HTTPError, ValueError) as exc:
            html_error = f"{html_error}; API fallback failed: {type(exc).__name__}: {exc}".strip("; ")

    if usage_entries:
        total_top_tokens = sum(e.score for e in usage_entries)
        open_tokens = sum(e.score for e in usage_entries if e.is_open_weights is True)
        known_open_tokens = sum(e.score for e in usage_entries if e.is_open_weights is not None)
        cn_tokens = sum(
            e.score for e in usage_entries if _is_chinese_lab(e.creator, e.model_id)
        )
        usage_meta: dict[str, Any] = {
            "total_top_tokens": round(total_top_tokens),
            "open_weight_token_share": round(open_tokens / known_open_tokens, 4)
            if known_open_tokens > 0
            else None,
            "chinese_lab_token_share": round(cn_tokens / total_top_tokens, 4)
            if total_top_tokens > 0
            else None,
        }
        if queries.get("task_spend"):
            usage_meta["task_spend"] = queries["task_spend"]
        bench_summary = _summarize_openrouter_benchmarks(queries.get("benchmarks"))
        if bench_summary:
            usage_meta["openrouter_benchmarks_summary"] = bench_summary
        usage_board = BoardSnapshot(
            id="openrouter_usage",
            title_zh="OpenRouter 全球 API 周调用量榜",
            title_en="OpenRouter Weekly Token Usage",
            category="usage",
            source_name="OpenRouter",
            source_url=usage_url,
            attribution=attribution,
            data_as_of=usage_as_of,
            fetched_at=_now_utc_iso(),
            status="ok",
            unit="tokens",
            entries=usage_entries,
            meta=usage_meta,
        )
    else:
        usage_board = _failure_board(
            "openrouter_usage",
            "OpenRouter 全球 API 周调用量榜",
            "OpenRouter Weekly Token Usage",
            "usage",
            "OpenRouter",
            usage_url,
            attribution,
            "tokens",
            html_error or "No weekly model usage payload found on OpenRouter rankings",
        )

    apps_data = queries.get("apps") or {}
    apps_rows = apps_data.get("week") or apps_data.get("day") or []
    apps_entries: list[LeaderboardEntry] = []
    if isinstance(apps_rows, list) and apps_rows:
        sorted_apps = sorted(
            [a for a in apps_rows if isinstance(a, dict)],
            key=lambda a: (
                -(_as_float(a.get("total_tokens")) or 0.0),
                _as_int(a.get("rank")) or 999999,
            ),
        )
        for idx, item in enumerate(sorted_apps[:20], 1):
            app_info = item.get("app") or {}
            title = str(app_info.get("title") or item.get("app_id") or f"App #{idx}").strip()
            apps_entries.append(
                LeaderboardEntry(
                    rank=_as_int(item.get("rank")) or idx,
                    model_id=str(item.get("app_id") or title),
                    name=title,
                    creator=str(app_info.get("origin_url") or ""),
                    score=_as_float(item.get("total_tokens")) or 0.0,
                    metric_label="tokens",
                    extra={
                        "total_requests": _as_int(item.get("total_requests")),
                        "categories": app_info.get("categories") or [],
                        "description": str(app_info.get("description") or "")[:200],
                    },
                )
            )
    if apps_entries:
        apps_board = BoardSnapshot(
            id="openrouter_apps",
            title_zh="OpenRouter 热门 Agent / 应用消耗榜",
            title_en="OpenRouter Top Apps by Token Usage",
            category="usage",
            source_name="OpenRouter",
            source_url=apps_url,
            attribution=attribution,
            data_as_of=usage_as_of,
            fetched_at=_now_utc_iso(),
            status="ok",
            unit="tokens",
            entries=apps_entries,
            meta={"window": "week" if apps_data.get("week") else "day"},
        )
    else:
        apps_board = _failure_board(
            "openrouter_apps",
            "OpenRouter 热门 Agent / 应用消耗榜",
            "OpenRouter Top Apps by Token Usage",
            "usage",
            "OpenRouter",
            apps_url,
            attribution,
            "tokens",
            html_error or "No OpenRouter apps usage payload found",
        )

    return [usage_board, apps_board]


def _extract_aa_rsc_models(rsc: str) -> list[dict[str, Any]]:
    idx = rsc.find('"modelCreatorName"')
    if idx == -1:
        return []
    arr_start = rsc.rfind('[{"id":', 0, idx)
    if arr_start == -1:
        arr_start = rsc.rfind("[{", 0, idx)
    if arr_start == -1:
        return []
    decoder = json.JSONDecoder()
    arr, _ = decoder.raw_decode(rsc, arr_start)
    return arr if isinstance(arr, list) else []


def _compute_pareto_value_models(entries: list[LeaderboardEntry], limit: int = 10) -> list[dict[str, Any]]:
    paid = [
        e for e in entries if e.price_blended_1m is not None and e.price_blended_1m > 0
    ]
    paid.sort(key=lambda e: (e.price_blended_1m or 0.0, -e.score))
    frontier: list[LeaderboardEntry] = []
    best_score = float("-inf")
    for entry in paid:
        if entry.score > best_score:
            frontier.append(entry)
            best_score = entry.score
    frontier.sort(key=lambda e: e.score, reverse=True)
    return [
        {
            "model_id": e.model_id,
            "name": e.name,
            "creator": e.creator,
            "intelligence_index": e.score,
            "price_blended_1m": e.price_blended_1m,
            "throughput_tps": e.throughput_tps,
        }
        for e in frontier[:limit]
    ]


def _normalize_aa_v2_items(raw_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        evals = item.get("evaluations") or {}
        pricing = item.get("pricing") or {}
        perf = item.get("performance") or {}
        creator_obj = item.get("model_creator")
        creator_name = (
            creator_obj.get("name")
            if isinstance(creator_obj, dict)
            else item.get("creator") or item.get("modelCreatorName") or ""
        )
        intel = (
            item.get("intelligence_index")
            if item.get("intelligence_index") is not None
            else evals.get("artificial_analysis_intelligence_index")
        )
        p_in = (
            pricing.get("price_1m_input_tokens")
            if pricing.get("price_1m_input_tokens") is not None
            else pricing.get("input_cost_per_million")
        )
        p_out = (
            pricing.get("price_1m_output_tokens")
            if pricing.get("price_1m_output_tokens") is not None
            else pricing.get("output_cost_per_million")
        )
        p_blend = pricing.get("price_1m_blended_3_to_1")
        speed = (
            item.get("median_output_tokens_per_second")
            if item.get("median_output_tokens_per_second") is not None
            else perf.get("median_output_speed_tok_sec")
        )
        ttft = (
            item.get("median_time_to_first_token_seconds")
            if item.get("median_time_to_first_token_seconds") is not None
            else perf.get("median_time_to_first_token_seconds")
        )
        slug = str(item.get("slug") or item.get("id") or item.get("name") or "")
        out.append(
            {
                "id": str(item.get("id") or slug),
                "release": {"slug": normalize_model_key(slug), "name": item.get("name") or slug},
                "name": item.get("name") or slug,
                "shortName": item.get("short_name") or item.get("name") or slug,
                "deprecated": bool(item.get("deprecated", False)),
                "isOpenWeights": item.get("is_open_weights"),
                "isReasoning": item.get("is_reasoning"),
                "modelCreatorName": str(creator_name or ""),
                "modelCreatorColor": item.get("creator_color") or "",
                "contextWindowTokens": item.get("context_window_tokens"),
                "intelligenceIndex": intel,
                "omniscience": item.get("omniscience"),
                "scores": evals if isinstance(evals, dict) else {},
                "price1mInputTokens": p_in,
                "price1mOutputTokens": p_out,
                "priceBlendedOverride": p_blend,
                "outputSpeed": speed,
                "timeToFirstToken": ttft,
            }
        )
    return out


def fetch_artificial_analysis(
    client: httpx.Client,
    *,
    api_key: str = "",
) -> BoardSnapshot:
    """Fetch Artificial Analysis Intelligence, Pricing, and Throughput leaderboard."""
    source_url = "https://artificialanalysis.ai/leaderboards/models"
    attribution = "Source: Artificial Analysis (artificialanalysis.ai)"
    raw_models: list[dict[str, Any]] = []
    source_mode = "rsc"
    last_err = ""

    if api_key:
        try:
            v2_resp = client.get(
                "https://artificialanalysis.ai/api/v2/language/models",
                headers={"x-api-key": api_key},
            )
            if v2_resp.status_code == 200:
                payload = v2_resp.json()
                data = payload.get("data") if isinstance(payload, dict) else payload
                if isinstance(data, list) and data:
                    raw_models = _normalize_aa_v2_items(data)
                    source_mode = "v2_api"
            else:
                last_err = f"V2 API HTTP {v2_resp.status_code}"
        except (httpx.HTTPError, ValueError) as exc:
            last_err = f"V2 API {type(exc).__name__}: {exc}"

    if not raw_models:
        try:
            resp = client.get(source_url)
            resp.raise_for_status()
            rsc = extract_next_f_payload(resp.text)
            raw_models = _extract_aa_rsc_models(rsc)
            source_mode = "rsc"
        except (httpx.HTTPError, ValueError) as exc:
            return _failure_board(
                "artificial_analysis",
                "Artificial Analysis 智力·价格·速度综合榜",
                "Artificial Analysis Intelligence & Economics",
                "economics",
                "Artificial Analysis",
                source_url,
                attribution,
                "intelligence_index",
                f"{last_err}; {type(exc).__name__}: {exc}".strip("; "),
            )

    valid = [
        m
        for m in raw_models
        if isinstance(m, dict)
        and not m.get("deprecated")
        and _as_float(m.get("intelligenceIndex")) is not None
    ]
    if not valid:
        return _failure_board(
            "artificial_analysis",
            "Artificial Analysis 智力·价格·速度综合榜",
            "Artificial Analysis Intelligence & Economics",
            "economics",
            "Artificial Analysis",
            source_url,
            attribution,
            "intelligence_index",
            last_err or "No valid models with intelligenceIndex found on Artificial Analysis",
        )

    valid.sort(key=lambda m: _as_float(m.get("intelligenceIndex")) or 0.0, reverse=True)
    deduped: list[dict[str, Any]] = []
    seen_releases: set[str] = set()
    for m in valid:
        release = m.get("release") or {}
        rel_key = str(release.get("slug") or normalize_model_key(str(m.get("name") or ""))).strip()
        if not rel_key:
            rel_key = str(m.get("id") or len(deduped))
        if rel_key in seen_releases:
            continue
        seen_releases.add(rel_key)
        deduped.append(m)

    entries: list[LeaderboardEntry] = []
    for rank, m in enumerate(deduped[:50], 1):
        release = m.get("release") or {}
        rel_slug = str(release.get("slug") or m.get("id") or "")
        p_in = _as_float(m.get("price1mInputTokens"))
        p_out = _as_float(m.get("price1mOutputTokens"))
        p_blend = _as_float(m.get("priceBlendedOverride"))
        if p_blend is None:
            p_blend = _blended_price(p_in, p_out)
        ttft_sec = _as_float(m.get("timeToFirstToken"))
        speed = _as_float(m.get("outputSpeed"))
        scores = m.get("scores") if isinstance(m.get("scores"), dict) else {}
        entries.append(
            LeaderboardEntry(
                rank=rank,
                model_id=rel_slug or str(m.get("id") or m.get("name")),
                name=str(m.get("shortName") or m.get("name") or rel_slug),
                creator=str(m.get("modelCreatorName") or ""),
                score=round(_as_float(m.get("intelligenceIndex")) or 0.0, 2),
                metric_label="intelligence_index",
                is_open_weights=m.get("isOpenWeights"),
                price_input_1m=round(p_in, 4) if p_in is not None else None,
                price_output_1m=round(p_out, 4) if p_out is not None else None,
                price_blended_1m=p_blend,
                throughput_tps=round(speed, 1) if speed is not None else None,
                latency_ms=round(ttft_sec * 1000.0, 1) if ttft_sec is not None else None,
                extra={
                    "full_name": m.get("name"),
                    "release_slug": rel_slug,
                    "release_name": release.get("name"),
                    "omniscience": _as_float(m.get("omniscience")),
                    "context_window": _as_int(m.get("contextWindowTokens")),
                    "is_reasoning": m.get("isReasoning"),
                    "creator_color": m.get("modelCreatorColor"),
                    "scores": scores,
                },
            )
        )

    return BoardSnapshot(
        id="artificial_analysis",
        title_zh="Artificial Analysis 智力·价格·速度综合榜",
        title_en="Artificial Analysis Intelligence & Economics",
        category="economics",
        source_name="Artificial Analysis",
        source_url=source_url,
        attribution=attribution,
        data_as_of=_now_shanghai().date().isoformat(),
        fetched_at=_now_utc_iso(),
        status="ok",
        unit="intelligence_index",
        entries=entries,
        meta={
            "raw_model_count": len(valid),
            "unique_release_count": len(deduped),
            "source_mode": source_mode,
            "pareto_value_models": _compute_pareto_value_models(entries, limit=10),
        },
    )


def _read_parquet_rows(payload: bytes) -> list[dict[str, Any]]:
    import pyarrow.parquet as pq

    table = pq.read_table(io.BytesIO(payload))
    return table.to_pylist()


def fetch_lmarena(
    client: httpx.Client,
    *,
    hf_endpoint: str = "",
) -> list[BoardSnapshot]:
    """Fetch LMArena Text, WebDev, and Agent leaderboards from Hugging Face Parquet snapshots."""
    hf_base = (hf_endpoint or os.getenv("HF_ENDPOINT") or "https://huggingface.co").rstrip("/")
    attribution = "Source: LMArena (lmarena-ai/leaderboard-dataset), CC BY 4.0"
    specs = [
        {
            "config": "text",
            "id": "lmarena_text",
            "title_zh": "LMArena 人类盲测总榜 (Text)",
            "title_en": "LMArena Text Arena",
            "category": "arena",
            "score_field": "rating",
            "metric_label": "elo",
            "unit": "elo",
        },
        {
            "config": "webdev",
            "id": "lmarena_webdev",
            "title_zh": "LMArena 网页编程竞技场 (WebDev)",
            "title_en": "LMArena WebDev Arena",
            "category": "coding",
            "score_field": "rating",
            "metric_label": "elo",
            "unit": "elo",
        },
        {
            "config": "agent",
            "id": "lmarena_agent",
            "title_zh": "LMArena 智能体竞技场 (Agent)",
            "title_en": "LMArena Agent Arena",
            "category": "arena",
            "score_field": "score",
            "metric_label": "agent_score",
            "unit": "agent_score",
        },
    ]

    boards: list[BoardSnapshot] = []
    for spec in specs:
        cfg = spec["config"]
        rel_path = f"datasets/lmarena-ai/leaderboard-dataset/resolve/main/{cfg}/latest-00000-of-00001.parquet"
        primary_url = f"{hf_base}/{rel_path}"
        canonical_url = f"https://huggingface.co/{rel_path}"
        source_page = "https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset"
        try:
            resp = client.get(primary_url)
            if resp.status_code != 200 and primary_url != canonical_url:
                resp = client.get(canonical_url)
            resp.raise_for_status()
            rows = _read_parquet_rows(resp.content)
        except Exception as exc:
            boards.append(
                _failure_board(
                    spec["id"],
                    spec["title_zh"],
                    spec["title_en"],
                    spec["category"],  # type: ignore[arg-type]
                    "LMArena",
                    source_page,
                    attribution,
                    spec["unit"],
                    f"{type(exc).__name__}: {exc}",
                )
            )
            continue

        overall_rows = [
            r for r in rows if str(r.get("category") or "").strip().lower() == "overall"
        ]
        if not overall_rows:
            overall_rows = [r for r in rows if not r.get("category")]
        if not overall_rows:
            boards.append(
                _failure_board(
                    spec["id"],
                    spec["title_zh"],
                    spec["title_en"],
                    spec["category"],  # type: ignore[arg-type]
                    "LMArena",
                    source_page,
                    attribution,
                    spec["unit"],
                    f"No 'overall' rows in LMArena {cfg} parquet",
                )
            )
            continue

        pub_dates = [
            str(r.get("leaderboard_publish_date") or "").strip()
            for r in overall_rows
            if r.get("leaderboard_publish_date")
        ]
        latest_date = max(pub_dates) if pub_dates else ""
        if latest_date:
            overall_rows = [
                r
                for r in overall_rows
                if str(r.get("leaderboard_publish_date") or "").strip() == latest_date
            ]

        score_field = spec["score_field"]
        overall_rows.sort(
            key=lambda r: (
                _as_float(r.get("rank")) if _as_float(r.get("rank")) is not None else 999999.0,
                -(_as_float(r.get(score_field)) or 0.0),
            )
        )

        entries: list[LeaderboardEntry] = []
        for idx, row in enumerate(overall_rows[:40], 1):
            m_name = str(row.get("model_name") or "").strip()
            if not m_name:
                continue
            val = _as_float(row.get(score_field))
            if val is None:
                continue
            org = str(row.get("organization") or "").strip()
            lic = str(row.get("license") or "").strip()
            extra: dict[str, Any] = {"license": lic}
            if cfg in {"text", "webdev"}:
                extra.update(
                    {
                        "rating_lower": _as_float(row.get("rating_lower")),
                        "rating_upper": _as_float(row.get("rating_upper")),
                        "vote_count": _as_int(row.get("vote_count")),
                    }
                )
                score_val = round(val, 2)
            else:
                extra.update(
                    {
                        "score_ci_lower": _as_float(row.get("score_ci_lower")),
                        "score_ci_upper": _as_float(row.get("score_ci_upper")),
                        "session_count": _as_int(row.get("session_count")),
                        "cost_per_task_p50": _as_float(row.get("cost_per_task_p50")),
                        "output_tokens_per_task_p50": _as_float(
                            row.get("output_tokens_per_task_p50")
                        ),
                    }
                )
                score_val = round(val, 4)
            entries.append(
                LeaderboardEntry(
                    rank=idx,
                    model_id=normalize_model_key(m_name) or m_name,
                    name=m_name,
                    creator=org,
                    score=score_val,
                    metric_label=spec["metric_label"],
                    is_open_weights=_is_open_license(lic),
                    extra=extra,
                )
            )

        meta: dict[str, Any] = {
            "total_models": len(overall_rows),
            "config": cfg,
        }
        if cfg == "text":
            subcats: dict[str, list[dict[str, Any]]] = {}
            for sub_name in ("chinese", "coding"):
                sub_rows = [
                    r
                    for r in rows
                    if str(r.get("category") or "").strip().lower() == sub_name
                    and (not latest_date or str(r.get("leaderboard_publish_date") or "").strip() == latest_date)
                ]
                sub_rows.sort(
                    key=lambda r: (
                        _as_float(r.get("rank")) if _as_float(r.get("rank")) is not None else 999999.0,
                        -(_as_float(r.get("rating")) or 0.0),
                    )
                )
                if sub_rows:
                    subcats[sub_name] = [
                        {
                            "rank": idx,
                            "name": str(r.get("model_name") or ""),
                            "creator": str(r.get("organization") or ""),
                            "rating": round(_as_float(r.get("rating")) or 0.0, 2),
                        }
                        for idx, r in enumerate(sub_rows[:10], 1)
                    ]
            if subcats:
                meta["subcategories"] = subcats

        boards.append(
            BoardSnapshot(
                id=spec["id"],
                title_zh=spec["title_zh"],
                title_en=spec["title_en"],
                category=spec["category"],  # type: ignore[arg-type]
                source_name="LMArena",
                source_url=source_page,
                attribution=attribution,
                data_as_of=latest_date,
                fetched_at=_now_utc_iso(),
                status="ok" if entries else "failed",
                error="" if entries else f"No ranked entries parsed for LMArena {cfg}",
                unit=spec["unit"],
                entries=entries,
                meta=meta,
            )
        )
    return boards


def _discover_livebench_release(client: httpx.Client) -> str:
    fallback = "20261106"
    try:
        idx_resp = client.get("https://livebench.ai/")
        if idx_resp.status_code != 200:
            return fallback
        js_matches = re.findall(r'src="([^"]*main[^"]*\.js)"', idx_resp.text)
        if not js_matches:
            return fallback
        js_path = js_matches[0]
        js_url = js_path if js_path.startswith("http") else f"https://livebench.ai/{js_path.lstrip('./')}"
        js_resp = client.get(js_url)
        if js_resp.status_code != 200:
            return fallback
        m = re.search(r'Yt=\[([^\]]+)\]', js_resp.text)
        if m:
            releases = re.findall(r'"(20\d{6})"', m.group(1))
            if releases:
                return max(releases)
        all_releases = re.findall(r'"(202[5-9]\d{4})"', js_resp.text)
        if all_releases:
            return max(all_releases)
    except httpx.HTTPError:
        return fallback
    return fallback


def fetch_livebench(client: httpx.Client) -> BoardSnapshot:
    """Fetch LiveBench 2.0 contamination-resistant benchmark scores."""
    source_url = "https://livebench.ai/"
    attribution = "Source: LiveBench (livebench.ai), CC BY 4.0"
    try:
        release = _discover_livebench_release(client)
        cat_resp = client.get(f"https://livebench.ai/data/{release}/categories.json")
        cat_resp.raise_for_status()
        tbl_resp = client.get(f"https://livebench.ai/data/{release}/table.csv")
        tbl_resp.raise_for_status()
        categories = cat_resp.json()
        rows = list(csv.DictReader(io.StringIO(tbl_resp.text)))
    except Exception as exc:
        return _failure_board(
            "livebench",
            "LiveBench 2.0 硬核防刷榜",
            "LiveBench 2.0 Contamination-Free",
            "reasoning",
            "LiveBench",
            source_url,
            attribution,
            "overall_score",
            f"{type(exc).__name__}: {exc}",
        )

    weights = categories.get("_overall_weights") if isinstance(categories, dict) else {}
    if not isinstance(weights, dict):
        weights = {}
    cat_map = {
        k: v
        for k, v in (categories.items() if isinstance(categories, dict) else [])
        if not str(k).startswith("_") and isinstance(v, list)
    }

    scored: list[tuple[float, str, dict[str, float]]] = []
    for row in rows:
        model_name = str(row.get("model") or "").strip()
        if not model_name:
            continue
        cat_scores: dict[str, float] = {}
        if cat_map:
            for cat_name, cols in cat_map.items():
                vals = [_as_float(row.get(col)) for col in cols if col in row]
                nums = [v for v in vals if v is not None]
                if nums:
                    cat_scores[cat_name] = round(sum(nums) / len(nums), 2)
        else:
            for k, v in row.items():
                if k == "model":
                    continue
                num = _as_float(v)
                if num is not None:
                    cat_scores[k] = round(num, 2)
        if not cat_scores:
            continue
        num_sum = 0.0
        den_sum = 0.0
        for cat_name, c_score in cat_scores.items():
            w = _as_float(weights.get(cat_name)) or 1.0
            num_sum += c_score * w
            den_sum += w
        overall = round(num_sum / den_sum, 2) if den_sum > 0 else 0.0
        scored.append((overall, model_name, cat_scores))

    if not scored:
        return _failure_board(
            "livebench",
            "LiveBench 2.0 硬核防刷榜",
            "LiveBench 2.0 Contamination-Free",
            "reasoning",
            "LiveBench",
            source_url,
            attribution,
            "overall_score",
            f"No valid scores parsed for LiveBench release {release}",
        )

    scored.sort(key=lambda item: item[0], reverse=True)
    entries = [
        LeaderboardEntry(
            rank=idx,
            model_id=normalize_model_key(name) or name,
            name=name,
            score=overall,
            metric_label="overall_score",
            extra={"category_scores": cat_scores},
        )
        for idx, (overall, name, cat_scores) in enumerate(scored[:40], 1)
    ]
    data_as_of = (
        f"{release[:4]}-{release[4:6]}-{release[6:8]}"
        if len(release) == 8 and release.isdigit()
        else release
    )
    return BoardSnapshot(
        id="livebench",
        title_zh="LiveBench 2.0 硬核防刷榜",
        title_en="LiveBench 2.0 Contamination-Free",
        category="reasoning",
        source_name="LiveBench",
        source_url=source_url,
        attribution=attribution,
        data_as_of=data_as_of,
        fetched_at=_now_utc_iso(),
        status="ok",
        unit="overall_score",
        entries=entries,
        meta={"release": release, "weights": weights, "total_models": len(scored)},
    )


def fetch_swebench(client: httpx.Client) -> list[BoardSnapshot]:
    """Fetch SWE-bench Verified and Multilingual agentic coding leaderboards."""
    json_url = "https://raw.githubusercontent.com/SWE-bench/swe-bench.github.io/master/data/leaderboards.json"
    source_page = "https://www.swebench.com/"
    attribution = "Source: SWE-bench (swebench.com)"
    targets = [
        (
            "Verified",
            "swebench_verified",
            "SWE-bench Verified 代码修复榜",
            "SWE-bench Verified",
        ),
        (
            "Multilingual",
            "swebench_multilingual",
            "SWE-bench Multilingual 多语言编程榜",
            "SWE-bench Multilingual",
        ),
    ]
    try:
        resp = client.get(json_url)
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:
        return [
            _failure_board(
                bid,
                tzh,
                ten,
                "coding",
                "SWE-bench",
                source_page,
                attribution,
                "resolved_pct",
                f"{type(exc).__name__}: {exc}",
            )
            for _, bid, tzh, ten in targets
        ]

    by_name = {
        str(lb.get("name") or ""): lb
        for lb in (payload.get("leaderboards") or [])
        if isinstance(lb, dict)
    }
    boards: list[BoardSnapshot] = []
    for raw_name, bid, tzh, ten in targets:
        lb = by_name.get(raw_name)
        results = lb.get("results") if isinstance(lb, dict) else None
        if not isinstance(results, list) or not results:
            boards.append(
                _failure_board(
                    bid,
                    tzh,
                    ten,
                    "coding",
                    "SWE-bench",
                    source_page,
                    attribution,
                    "resolved_pct",
                    f"Missing or empty '{raw_name}' board in SWE-bench JSON",
                )
            )
            continue
        valid = [r for r in results if isinstance(r, dict) and _as_float(r.get("resolved")) is not None]
        valid.sort(key=lambda r: _as_float(r.get("resolved")) or 0.0, reverse=True)
        dates = [str(r.get("date") or "").strip() for r in valid if r.get("date")]
        entries: list[LeaderboardEntry] = []
        for idx, r in enumerate(valid[:30], 1):
            name = str(r.get("name") or r.get("folder") or f"Entry #{idx}").strip()
            folder = str(r.get("folder") or "").strip()
            tags = [str(t).lower() for t in (r.get("tags") or [])]
            is_bash_only = (
                "bash" in name.lower()
                or "mini-swe-agent" in str(r.get("agent") or "").lower()
                or any("bash" in t for t in tags)
            )
            entries.append(
                LeaderboardEntry(
                    rank=idx,
                    model_id=folder or normalize_model_key(name) or name,
                    name=name,
                    creator=str(r.get("org") or r.get("agent_org") or "").strip(),
                    score=round(_as_float(r.get("resolved")) or 0.0, 2),
                    metric_label="resolved_pct",
                    extra={
                        "agent": r.get("agent"),
                        "date": r.get("date"),
                        "instance_cost": _as_float(r.get("instance_cost")),
                        "instance_calls": _as_float(r.get("instance_calls")),
                        "bash_only": is_bash_only,
                        "checked": bool(r.get("checked")),
                    },
                )
            )
        boards.append(
            BoardSnapshot(
                id=bid,
                title_zh=tzh,
                title_en=ten,
                category="coding",
                source_name="SWE-bench",
                source_url=source_page,
                attribution=attribution,
                data_as_of=max(dates) if dates else "",
                fetched_at=_now_utc_iso(),
                status="ok" if entries else "failed",
                unit="resolved_pct",
                entries=entries,
                meta={"board": raw_name, "total_submissions": len(valid)},
            )
        )
    return boards


def fetch_huggingface_trending(
    client: httpx.Client,
    *,
    hf_endpoint: str = "",
) -> BoardSnapshot:
    """Fetch Hugging Face trending open-weight text-generation models."""
    hf_base = (hf_endpoint or os.getenv("HF_ENDPOINT") or "https://huggingface.co").rstrip("/")
    query = "api/models?sort=trendingScore&direction=-1&limit=30&pipeline_tag=text-generation"
    source_page = "https://huggingface.co/models?pipeline_tag=text-generation&sort=trending"
    attribution = "Source: Hugging Face Hub (huggingface.co)"
    try:
        resp = client.get(f"{hf_base}/{query}")
        if resp.status_code != 200 and hf_base != "https://huggingface.co":
            resp = client.get(f"https://huggingface.co/{query}")
        resp.raise_for_status()
        items = resp.json()
    except Exception as exc:
        return _failure_board(
            "huggingface_trending",
            "Hugging Face 开源模型热榜",
            "Hugging Face Trending Open Models",
            "opensource",
            "Hugging Face",
            source_page,
            attribution,
            "trending_score",
            f"{type(exc).__name__}: {exc}",
        )

    if not isinstance(items, list) or not items:
        return _failure_board(
            "huggingface_trending",
            "Hugging Face 开源模型热榜",
            "Hugging Face Trending Open Models",
            "opensource",
            "Hugging Face",
            source_page,
            attribution,
            "trending_score",
            "Empty response from Hugging Face trending models API",
        )

    entries: list[LeaderboardEntry] = []
    for idx, item in enumerate(items[:30], 1):
        if not isinstance(item, dict):
            continue
        mid = str(item.get("id") or item.get("modelId") or "").strip()
        if not mid:
            continue
        creator = mid.split("/", 1)[0] if "/" in mid else ""
        short = mid.split("/", 1)[1] if "/" in mid else mid
        score = _as_float(item.get("trendingScore"))
        if score is None:
            score = _as_float(item.get("downloads")) or 0.0
        entries.append(
            LeaderboardEntry(
                rank=idx,
                model_id=mid,
                name=short,
                creator=creator,
                score=round(score, 2),
                metric_label="trending_score",
                is_open_weights=True,
                extra={
                    "downloads": _as_int(item.get("downloads")),
                    "likes": _as_int(item.get("likes")),
                    "library": item.get("library_name"),
                },
            )
        )

    return BoardSnapshot(
        id="huggingface_trending",
        title_zh="Hugging Face 开源模型热榜",
        title_en="Hugging Face Trending Open Models",
        category="opensource",
        source_name="Hugging Face",
        source_url=source_page,
        attribution=attribution,
        data_as_of=_now_shanghai().date().isoformat(),
        fetched_at=_now_utc_iso(),
        status="ok" if entries else "failed",
        unit="trending_score",
        entries=entries,
        meta={"count": len(entries)},
    )


def compute_snapshot_diff(
    current: WeeklyLeaderboardSnapshot,
    previous: WeeklyLeaderboardSnapshot | None,
) -> WeeklyLeaderboardSnapshot:
    """Annotate entries with week-over-week rank deltas, score deltas, and new-entrant flags."""
    if previous is None:
        current.previous_week = None
        return current
    current.previous_week = previous.week
    for board_id, board in current.boards.items():
        prev_board = previous.boards.get(board_id)
        if not prev_board or not prev_board.entries:
            continue
        prev_lookup: dict[str, LeaderboardEntry] = {}
        for prev_entry in prev_board.entries:
            for candidate in (
                normalize_model_key(prev_entry.model_id),
                normalize_model_key(prev_entry.name),
            ):
                if candidate and candidate not in prev_lookup:
                    prev_lookup[candidate] = prev_entry
        for entry in board.entries:
            match = prev_lookup.get(normalize_model_key(entry.model_id)) or prev_lookup.get(
                normalize_model_key(entry.name)
            )
            if match is None:
                entry.is_new = True
                entry.rank_delta = None
                entry.score_delta = None
            else:
                entry.is_new = False
                entry.rank_delta = match.rank - entry.rank
                entry.score_delta = round(entry.score - match.score, 4)
    current.insights = generate_cross_board_insights(current)
    current.summary = _build_snapshot_summary(current)
    return current


def _find_entry(board: BoardSnapshot | None, target_key: str) -> LeaderboardEntry | None:
    if not board or not target_key:
        return None
    for entry in board.entries:
        if target_key in {
            normalize_model_key(entry.model_id),
            normalize_model_key(entry.name),
        }:
            return entry
    return None


def generate_cross_board_insights(
    snapshot: WeeklyLeaderboardSnapshot,
) -> list[CrossBoardInsight]:
    """Derive automated video talking points comparing usage, benchmarks, and pricing."""
    insights: list[CrossBoardInsight] = []
    usage = snapshot.boards.get("openrouter_usage")
    aa = snapshot.boards.get("artificial_analysis")

    if usage and usage.status == "ok" and usage.entries and aa and aa.status == "ok" and aa.entries:
        top_intel = aa.entries[0]
        top_usage = usage.entries[0]
        intel_key = normalize_model_key(top_intel.model_id) or normalize_model_key(top_intel.name)
        usage_key = normalize_model_key(top_usage.model_id) or normalize_model_key(top_usage.name)
        if intel_key != usage_key:
            top_intel_usage = _find_entry(usage, intel_key)
            top_usage_aa = _find_entry(aa, usage_key)
            rank_note_zh = (
                f"在调用量榜仅排第 {top_intel_usage.rank} 位"
                if top_intel_usage
                else "甚至未进入调用量前 20"
            )
            rank_note_en = (
                f"ranks only #{top_intel_usage.rank} in token volume"
                if top_intel_usage
                else "is outside the Top 20 by token volume"
            )
            price_mult = ""
            if (
                top_intel.price_blended_1m
                and top_usage.price_blended_1m
                and top_usage.price_blended_1m > 0
            ):
                ratio = top_intel.price_blended_1m / top_usage.price_blended_1m
                price_mult = f"（单价相差 {ratio:.1f} 倍）"
            insights.append(
                CrossBoardInsight(
                    kind="divergence",
                    title_zh="跑分王 vs 调用王严重分化",
                    title_en="Benchmark Leader vs Token Volume Leader Divergence",
                    summary_zh=(
                        f"Artificial Analysis 综合智力第 1 的 {top_intel.name}"
                        f"（{top_intel.score:.1f} 分）{rank_note_zh}；而真实调用量冠军 "
                        f"{top_usage.name} 吞掉 {top_usage.score / 1e12:.2f}T Tokens{price_mult}。"
                    ),
                    summary_en=(
                        f"{top_intel.name} leads intelligence at {top_intel.score:.1f} "
                        f"but {rank_note_en}, while {top_usage.name} leads real-world traffic "
                        f"at {top_usage.score / 1e12:.2f}T weekly tokens."
                    ),
                    models=[top_intel.name, top_usage.name],
                    metrics={
                        "top_intelligence_score": top_intel.score,
                        "top_intelligence_usage_rank": top_intel_usage.rank if top_intel_usage else None,
                        "top_usage_tokens": top_usage.score,
                        "top_usage_intelligence": top_usage_aa.score if top_usage_aa else None,
                        "top_intel_price_1m": top_intel.price_blended_1m,
                        "top_usage_price_1m": top_usage.price_blended_1m,
                    },
                )
            )

    if usage and usage.status == "ok" and usage.entries:
        movers = [e for e in usage.entries if e.wow_change is not None and e.wow_change > 0]
        climbers = [e for e in usage.entries if e.rank_delta is not None and e.rank_delta > 0]
        if movers:
            top_mover = max(movers, key=lambda e: e.wow_change or 0.0)
            pct = (top_mover.wow_change or 0.0) * 100.0
            climb_zh = ""
            climb_en = ""
            if climbers:
                top_climb = max(climbers, key=lambda e: e.rank_delta or 0)
                climb_zh = f"；排名上升最快为 {top_climb.name}（▲{top_climb.rank_delta}）"
                climb_en = f"; biggest rank climber: {top_climb.name} (+{top_climb.rank_delta})"
            insights.append(
                CrossBoardInsight(
                    kind="mover",
                    title_zh="本周调用量黑马飙升",
                    title_en="Fastest-Growing Model by Token Volume",
                    summary_zh=(
                        f"{top_mover.name} 本周调用量环比暴涨 {pct:.1f}%，达到 "
                        f"{top_mover.score / 1e12:.2f}T Tokens{climb_zh}。"
                    ),
                    summary_en=(
                        f"{top_mover.name} surged {pct:.1f}% week-over-week to "
                        f"{top_mover.score / 1e12:.2f}T tokens{climb_en}."
                    ),
                    models=[top_mover.name],
                    metrics={"wow_change": top_mover.wow_change, "tokens": top_mover.score},
                )
            )

        open_share = usage.meta.get("open_weight_token_share")
        cn_share = usage.meta.get("chinese_lab_token_share")
        if open_share is not None or cn_share is not None:
            parts_zh: list[str] = []
            parts_en: list[str] = []
            if open_share is not None:
                parts_zh.append(f"开源权重模型占已知口径总量的 {open_share * 100:.1f}%")
                parts_en.append(f"open-weight models account for {open_share * 100:.1f}%")
            if cn_share is not None:
                parts_zh.append(f"中国实验室模型占据前 20 榜单流量的 {cn_share * 100:.1f}%")
                parts_en.append(f"Chinese lab models capture {cn_share * 100:.1f}% of Top 20 tokens")
            insights.append(
                CrossBoardInsight(
                    kind="ecosystem_share",
                    title_zh="生态格局：开源与国产模型真实占比",
                    title_en="Ecosystem Share: Open-Weight & Chinese Labs",
                    summary_zh="OpenRouter 周榜前 20 中，" + "，".join(parts_zh) + "。",
                    summary_en="Across OpenRouter Top 20 weekly usage, " + " and ".join(parts_en) + ".",
                    metrics={
                        "open_weight_token_share": open_share,
                        "chinese_lab_token_share": cn_share,
                    },
                )
            )

    if aa and aa.status == "ok" and aa.entries:
        top_score = aa.entries[0].score
        threshold = 0.8 * top_score
        paid_candidates = [
            e
            for e in aa.entries
            if e.score >= threshold and e.price_blended_1m is not None and e.price_blended_1m > 0
        ]
        if paid_candidates:
            best_val = min(paid_candidates, key=lambda e: (e.price_blended_1m or 1e9, -e.score))
            speed_note_zh = f"，吐字速度 {best_val.throughput_tps:.0f} tok/s" if best_val.throughput_tps else ""
            speed_note_en = f" at {best_val.throughput_tps:.0f} tok/s" if best_val.throughput_tps else ""
            insights.append(
                CrossBoardInsight(
                    kind="value_pick",
                    title_zh="本周性价比之王（达旗舰 80% 智力线）",
                    title_en="Best Value Frontier Pick (>=80% Top Intelligence)",
                    summary_zh=(
                        f"{best_val.name} 以仅 ${best_val.price_blended_1m:.2f}/百万 Token 的混合成本"
                        f"拿下 {best_val.score:.1f} 分（达到榜首 {best_val.score / top_score * 100:.0f}% 智力）"
                        f"{speed_note_zh}。"
                    ),
                    summary_en=(
                        f"{best_val.name} delivers {best_val.score:.1f} intelligence "
                        f"({best_val.score / top_score * 100:.0f}% of #1) at just "
                        f"${best_val.price_blended_1m:.2f}/1M blended tokens{speed_note_en}."
                    ),
                    models=[best_val.name],
                    metrics={
                        "intelligence_index": best_val.score,
                        "price_blended_1m": best_val.price_blended_1m,
                        "throughput_tps": best_val.throughput_tps,
                    },
                )
            )

    new_models: list[tuple[str, LeaderboardEntry]] = []
    for board in snapshot.boards.values():
        if board.status != "ok":
            continue
        for entry in board.entries[:10]:
            if entry.is_new:
                new_models.append((board.title_zh, entry))
    if new_models:
        new_models.sort(key=lambda pair: pair[1].rank)
        b_label, top_new = new_models[0]
        insights.append(
            CrossBoardInsight(
                kind="new_entrant",
                title_zh="本周新晋前十面孔",
                title_en="Highest New Top-10 Entrant",
                summary_zh=f"{top_new.name} 新上榜「{b_label}」即冲至第 {top_new.rank} 位。",
                summary_en=f"{top_new.name} debuted at #{top_new.rank} on {b_label}.",
                models=[top_new.name],
                metrics={"rank": top_new.rank, "score": top_new.score},
            )
        )

    return insights


def _build_snapshot_summary(snapshot: WeeklyLeaderboardSnapshot) -> dict[str, Any]:
    ok_boards = [bid for bid, b in snapshot.boards.items() if b.status == "ok"]
    failed_boards = [bid for bid, b in snapshot.boards.items() if b.status == "failed"]
    top_models: dict[str, str] = {}
    for bid, b in snapshot.boards.items():
        if b.status == "ok" and b.entries:
            top_models[bid] = b.entries[0].name
    return {
        "ok_count": len(ok_boards),
        "failed_count": len(failed_boards),
        "ok_boards": ok_boards,
        "failed_boards": failed_boards,
        "top_models": top_models,
    }


def fetch_weekly_snapshot(
    *,
    sources: list[str] | tuple[str, ...] | None = None,
    week: str | None = None,
    snapshot_date: date | None = None,
    client: httpx.Client | None = None,
    openrouter_api_key: str | None = None,
    aa_api_key: str | None = None,
    hf_endpoint: str | None = None,
) -> WeeklyLeaderboardSnapshot:
    """Fetch all configured leaderboard sources and return a unified weekly snapshot."""
    selected = tuple(dict.fromkeys(s.strip().lower() for s in (sources or DEFAULT_SOURCES) if s.strip()))
    unknown = [s for s in selected if s not in DEFAULT_SOURCES]
    if unknown:
        raise ValueError(f"未知数据源：{', '.join(unknown)}（可选：{', '.join(DEFAULT_SOURCES)}）")

    shanghai_today = snapshot_date or _now_shanghai().date()
    week_str = week or iso_week_label(shanghai_today)
    or_key = openrouter_api_key if openrouter_api_key is not None else os.getenv("OPENROUTER_API_KEY", "").strip()
    aa_key = aa_api_key if aa_api_key is not None else os.getenv("ARTIFICIAL_ANALYSIS_API_KEY", "").strip()
    hf_ep = hf_endpoint if hf_endpoint is not None else os.getenv("HF_ENDPOINT", "").strip()

    owns_client = client is None
    http = client or httpx.Client(
        timeout=DEFAULT_TIMEOUT,
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},
    )
    boards: dict[str, BoardSnapshot] = {}
    try:
        if "openrouter" in selected:
            for b in fetch_openrouter(http, api_key=or_key):
                boards[b.id] = b
        if "aa" in selected:
            b = fetch_artificial_analysis(http, api_key=aa_key)
            boards[b.id] = b
        if "lmarena" in selected:
            for b in fetch_lmarena(http, hf_endpoint=hf_ep):
                boards[b.id] = b
        if "livebench" in selected:
            b = fetch_livebench(http)
            boards[b.id] = b
        if "swebench" in selected:
            for b in fetch_swebench(http):
                boards[b.id] = b
        if "hf" in selected:
            b = fetch_huggingface_trending(http, hf_endpoint=hf_ep)
            boards[b.id] = b
    finally:
        if owns_client:
            http.close()

    snap = WeeklyLeaderboardSnapshot(
        week=week_str,
        snapshot_date=shanghai_today.isoformat(),
        fetched_at=_now_utc_iso(),
        boards=boards,
    )
    snap.insights = generate_cross_board_insights(snap)
    snap.summary = _build_snapshot_summary(snap)
    return snap


def resolve_leaderboards_dir(output_dir: Path | None = None) -> Path:
    """Resolve the writable leaderboards archive directory."""
    if output_dir is not None:
        base = Path(output_dir).expanduser()
        cand = base if base.is_absolute() else (ROOT / base)
        return (cand if cand.name == "leaderboards" else cand / "leaderboards").resolve()
    env_out = os.getenv("STUDIO_OUTPUT_DIR", "").strip()
    if env_out:
        base = Path(env_out).expanduser()
        cand = base if base.is_absolute() else (ROOT / base)
        return (cand / "leaderboards").resolve()
    return (ROOT / "output" / "leaderboards").resolve()


def load_snapshot(path: Path) -> WeeklyLeaderboardSnapshot:
    """Load and validate a WeeklyLeaderboardSnapshot JSON file."""
    return WeeklyLeaderboardSnapshot.model_validate_json(path.read_bytes())


def load_latest_snapshot(
    store_dir: Path,
    *,
    before_week: str | None = None,
) -> WeeklyLeaderboardSnapshot | None:
    """Load the latest archived snapshot, optionally strictly earlier than `before_week`."""
    weekly_dir = store_dir / "weekly"
    candidates = sorted(weekly_dir.glob("*.json")) if weekly_dir.is_dir() else []
    for path in reversed(candidates):
        if before_week and path.stem >= before_week:
            continue
        try:
            return load_snapshot(path)
        except Exception:
            continue
    if before_week is None:
        latest_path = store_dir / "latest.json"
        if latest_path.is_file():
            return load_snapshot(latest_path)
    return None


def save_weekly_snapshot(
    snapshot: WeeklyLeaderboardSnapshot,
    store_dir: Path,
) -> Path:
    """Atomically persist `weekly/<week>.json`, `latest.json`, and update `index.json`."""
    store_dir = store_dir.resolve()
    weekly_path = store_dir / "weekly" / f"{snapshot.week}.json"
    payload = snapshot.model_dump(mode="json")
    _save_atomic_json(weekly_path, payload)
    _save_atomic_json(store_dir / "latest.json", payload)

    index_path = store_dir / "index.json"
    existing_records: dict[str, dict[str, Any]] = {}
    if index_path.is_file():
        try:
            raw_idx = json.loads(index_path.read_text(encoding="utf-8"))
            if isinstance(raw_idx, list):
                for rec in raw_idx:
                    if isinstance(rec, dict) and rec.get("week"):
                        existing_records[str(rec["week"])] = rec
        except (OSError, json.JSONDecodeError):
            existing_records = {}

    summary = snapshot.summary or _build_snapshot_summary(snapshot)
    existing_records[snapshot.week] = {
        "week": snapshot.week,
        "snapshot_date": snapshot.snapshot_date,
        "fetched_at": snapshot.fetched_at,
        "previous_week": snapshot.previous_week,
        "ok_boards": summary.get("ok_boards", []),
        "failed_boards": summary.get("failed_boards", []),
        "top_models": summary.get("top_models", {}),
    }
    sorted_index = [existing_records[k] for k in sorted(existing_records.keys())]
    _save_atomic_json(index_path, sorted_index)
    return weekly_path


def _format_score(score: float, unit: str) -> str:
    if unit == "tokens":
        if score >= 1e12:
            return f"{score / 1e12:.2f}T"
        if score >= 1e9:
            return f"{score / 1e9:.1f}B"
        if score >= 1e6:
            return f"{score / 1e6:.1f}M"
        return f"{score:,.0f}"
    if unit == "resolved_pct":
        return f"{score:.1f}%"
    if unit == "agent_score":
        return f"{score * 100:.1f}%"
    if unit == "elo":
        return f"{score:.0f}"
    return f"{score:.2f}"


def _format_delta(entry: LeaderboardEntry) -> str:
    if entry.is_new:
        return "NEW"
    if entry.rank_delta is not None:
        if entry.rank_delta > 0:
            return f"▲{entry.rank_delta}"
        if entry.rank_delta < 0:
            return f"▼{abs(entry.rank_delta)}"
        return "="
    if entry.wow_change is not None:
        pct = entry.wow_change * 100.0
        return f"{pct:+.1f}% WoW"
    return ""


def format_snapshot_report(
    snapshot: WeeklyLeaderboardSnapshot,
    *,
    board_filter: str | None = None,
    top: int = 5,
) -> str:
    """Format a WeeklyLeaderboardSnapshot into a readable Chinese terminal summary."""
    lines = [
        f"=== 大模型榜单快照 {snapshot.week} ({snapshot.snapshot_date}) ===",
        f"抓取时间: {snapshot.fetched_at}"
        + (f" | 对比基线: {snapshot.previous_week}" if snapshot.previous_week else " | 首次基线快照"),
    ]
    if snapshot.insights:
        lines.append("\n--- 跨榜核心看点 ---")
        for ins in snapshot.insights:
            lines.append(f"• [{ins.title_zh}] {ins.summary_zh}")

    boards = snapshot.boards
    if board_filter:
        if board_filter not in boards:
            available = ", ".join(boards.keys())
            raise ValueError(f"未找到榜单 '{board_filter}'（可用：{available}）")
        items = [(board_filter, boards[board_filter])]
    else:
        items = list(boards.items())

    for _, board in items:
        as_of = f" | 数据截至 {board.data_as_of}" if board.data_as_of else ""
        lines.append(f"\n[{board.id}] {board.title_zh} ({board.status}{as_of})")
        if board.status != "ok":
            lines.append(f"  失败原因: {board.error}")
            continue
        for entry in board.entries[: max(1, top)]:
            score_txt = _format_score(entry.score, board.unit)
            delta_txt = _format_delta(entry)
            extras: list[str] = []
            if entry.price_blended_1m is not None:
                extras.append(f"${entry.price_blended_1m:.2f}/1M")
            if entry.throughput_tps is not None:
                extras.append(f"{entry.throughput_tps:.0f} tok/s")
            if entry.is_open_weights is True:
                extras.append("开源")
            tail = f" ({', '.join(extras)})" if extras else ""
            delta_col = f" [{delta_txt}]" if delta_txt else ""
            lines.append(f"  {entry.rank:>2}. {entry.name} — {score_txt}{delta_col}{tail}")
    return "\n".join(lines)
