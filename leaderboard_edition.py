"""Convert WeeklyLeaderboardSnapshot archives into Bilibili 16:9 editions and videos."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from openai import OpenAI

from editorial import Beat, Brief, Copy, Script, Source, save_json, strip_json_fence
from leaderboards import (
    BoardSnapshot,
    LeaderboardEntry,
    WeeklyLeaderboardSnapshot,
    normalize_model_key,
    resolve_leaderboards_dir,
)
from llm_client import complete_json, resolve_llm_config

_VENDOR_PREFIX_RE = re.compile(
    r"^(?:DeepSeek|Z\.ai|Anthropic|OpenAI|Google|MoonshotAI|MiniMax|Tencent|NVIDIA|Meta|Amazon|Qwen|Alibaba|xAI|Mistral|Baidu|Xiaomi):\s*",
    re.IGNORECASE,
)


def _display_name(raw: str) -> str:
    """Shorten verbose OpenRouter vendor prefixes for chart labels while keeping version/date cues."""
    cleaned = _VENDOR_PREFIX_RE.sub("", (raw or "").strip())
    return cleaned or (raw or "").strip()


def _spoken_name(raw: str) -> str:
    """Clean model display name for natural Chinese TTS pronunciation."""
    text = _display_name(raw)
    text = re.sub(r"\s*\([^)]*\)", "", text)
    text = re.sub(r"\s+(?:20\d{6}|\d{4})$", "", text)
    text = re.sub(r"[-_](?:20\d{2}-\d{2}-\d{2}|20\d{6}|\d{4})$", "", text)
    text = text.replace("-", " ")
    text = re.sub(r"\s{2,}", " ", text).strip()
    return text or _display_name(raw)


def _spoken_price_zh(price_1m: float | None) -> str:
    """Format USD per 1M tokens in natural spoken Chinese (avoiding raw '$' or '/1M')."""
    if price_1m is None:
        return "暂无公开报价"
    if price_1m <= 0.0:
        return "免费"
    if price_1m < 0.1:
        cents = round(price_1m * 100)
        return f"每百万 Token 不到 {max(1, cents)} 美分"
    if price_1m < 1.0:
        cents = round(price_1m * 100)
        return f"每百万 Token 约 {cents} 美分"
    if price_1m < 10.0:
        return f"每百万 Token 约 {price_1m:.1f} 美元"
    return f"每百万 Token {round(price_1m)} 美元"


def _spoken_tokens_zh(tokens: float) -> str:
    if tokens >= 1e12:
        return f"{tokens / 1e12:.1f} 万亿"
    if tokens >= 1e9:
        return f"{tokens / 1e9:.0f} 十亿"
    return f"{tokens / 1e6:.0f} 百万"


def _spoken_wow_zh(change: float | None) -> str:
    if change is None:
        return ""
    pct = change * 100.0
    if pct >= 200.0:
        factor = change + 1.0
        return f"环比暴涨超过 {factor:.0f} 倍"
    if pct >= 1.0:
        return f"环比上涨 {pct:.0f}%"
    if pct <= -1.0:
        return f"环比回落 {abs(pct):.0f}%"
    return "与上周基本持平"


def _fmt_tokens_short(tokens: float) -> str:
    if tokens >= 1e12:
        return f"{tokens / 1e12:.2f}T"
    if tokens >= 1e9:
        return f"{tokens / 1e9:.1f}B"
    return f"{tokens / 1e6:.1f}M"


def _find_entry_by_key(board: BoardSnapshot | None, key: str) -> LeaderboardEntry | None:
    if not board or board.status != "ok" or not key:
        return None
    for entry in board.entries:
        if key in {
            normalize_model_key(entry.model_id),
            normalize_model_key(entry.name),
        }:
            return entry
    return None


def _compute_pareto_flags(entries: list[LeaderboardEntry]) -> set[str]:
    paid = [
        e for e in entries if e.price_blended_1m is not None and e.price_blended_1m > 0
    ]
    paid.sort(key=lambda e: (e.price_blended_1m or 0.0, -e.score))
    pareto_ids: set[str] = set()
    best_score = float("-inf")
    for e in paid:
        if e.score > best_score:
            pareto_ids.add(e.model_id)
            best_score = e.score
    return pareto_ids


def _ok_board(snapshot: WeeklyLeaderboardSnapshot, board_id: str) -> BoardSnapshot | None:
    board = snapshot.boards.get(board_id)
    if board and board.status == "ok" and board.entries:
        return board
    return None


def _pick_value_and_budget(
    aa: BoardSnapshot | None,
) -> tuple[LeaderboardEntry | None, LeaderboardEntry | None, LeaderboardEntry | None]:
    if not aa or not aa.entries:
        return None, None, None
    flagship = aa.entries[0]
    threshold = 0.8 * flagship.score
    paid = [
        e for e in aa.entries if e.price_blended_1m is not None and e.price_blended_1m > 0
    ]
    value_pick = None
    if paid:
        high_intel = [e for e in paid if e.score >= threshold]
        if high_intel:
            value_pick = min(high_intel, key=lambda e: (e.price_blended_1m or 1e9, -e.score))
        else:
            value_pick = min(paid, key=lambda e: (e.price_blended_1m or 1e9, -e.score))

    budget_candidates = [
        e
        for e in paid
        if (e.price_blended_1m or 0.0) <= 1.2
        and (value_pick is None or e.model_id != value_pick.model_id)
    ]
    if not budget_candidates:
        budget_candidates = [e for e in paid if value_pick is None or e.model_id != value_pick.model_id]
    budget_pick = (
        max(budget_candidates, key=lambda e: (e.score, e.throughput_tps or 0.0))
        if budget_candidates
        else None
    )
    return flagship, value_pick, budget_pick


def build_chart_data(snapshot: WeeklyLeaderboardSnapshot) -> dict[str, dict[str, Any]]:
    """Build structured animation chart specifications for all 5 leaderboard video chapters."""
    usage = _ok_board(snapshot, "openrouter_usage")
    aa = _ok_board(snapshot, "artificial_analysis")
    webdev = _ok_board(snapshot, "lmarena_webdev")
    agent = _ok_board(snapshot, "lmarena_agent")
    livebench = _ok_board(snapshot, "livebench")
    swebench = _ok_board(snapshot, "swebench_verified")
    hf = _ok_board(snapshot, "huggingface_trending")
    text_arena = _ok_board(snapshot, "lmarena_text")

    if not usage and not aa and not webdev and not text_arena:
        raise ValueError("快照缺少可用的榜单数据，无法生成榜单视频")

    # 1. Real-world API usage bar chart + ecosystem share side cards
    usage_board = usage or text_arena or aa
    assert usage_board is not None
    usage_rows = []
    for e in usage_board.entries[:7]:
        badge = ""
        if e.is_new:
            badge = "NEW"
        elif e.wow_change is not None:
            badge = f"{e.wow_change * 100:+.1f}%"
        elif e.is_open_weights:
            badge = "开源"
        usage_rows.append(
            {
                "rank": e.rank,
                "name": _display_name(e.name),
                "creator": e.creator,
                "score": e.score,
                "display_score": _fmt_tokens_short(e.score)
                if usage_board.unit == "tokens"
                else f"{e.score:.1f}",
                "badge": badge,
                "is_open": e.is_open_weights,
                "highlight": e.rank == 1,
            }
        )

    side_cards_usage: list[dict[str, Any]] = []
    if usage:
        open_share = usage.meta.get("open_weight_token_share")
        cn_share = usage.meta.get("chinese_lab_token_share")
        if open_share is not None:
            side_cards_usage.append(
                {
                    "kind": "stat",
                    "title": "开源权重调用占比",
                    "value": f"{open_share * 100:.1f}%",
                    "subtitle": "OpenRouter 周榜前 20 已知权重口径",
                    "progress": float(open_share),
                    "accent": "#34d399",
                }
            )
        if cn_share is not None:
            side_cards_usage.append(
                {
                    "kind": "stat",
                    "title": "中国大模型流量份额",
                    "value": f"{cn_share * 100:.1f}%",
                    "subtitle": "DeepSeek / GLM / Kimi / 腾讯 / MiniMax",
                    "progress": float(cn_share),
                    "accent": "#38bdf8",
                }
            )
        movers = [e for e in usage.entries if e.wow_change is not None and e.wow_change > 0]
        if movers:
            top_mover = max(movers, key=lambda e: e.wow_change or 0.0)
            pct = (top_mover.wow_change or 0.0) * 100.0
            badge_txt = f"+{pct:,.0f}%" if pct >= 100 else f"+{pct:.1f}%"
            side_cards_usage.append(
                {
                    "kind": "spotlight",
                    "title": "本周增速黑马",
                    "model": _display_name(top_mover.name),
                    "badge": badge_txt,
                    "subtitle": f"周调用量 {_fmt_tokens_short(top_mover.score)} Tokens",
                    "accent": "#fbbf24",
                }
            )

    usage_spec = {
        "subtitle": f"{usage_board.title_zh}（前 7）",
        "unit_label": f"截至 {usage_board.data_as_of or snapshot.snapshot_date}",
        "rows": usage_rows,
        "side_cards": side_cards_usage,
        "footer_note": f"{usage_board.attribution}  ·  OpenRouter 偏重开发者与 Agent 自动调用流量",
    }

    # 2. Benchmark vs Real-World Usage Split PK Card
    left_board = aa or livebench or text_arena
    right_board = usage or hf or webdev
    assert left_board is not None and right_board is not None

    left_keys = {
        normalize_model_key(e.model_id) or normalize_model_key(e.name)
        for e in left_board.entries[:5]
    }
    right_keys = {
        normalize_model_key(e.model_id) or normalize_model_key(e.name)
        for e in right_board.entries[:5]
    }
    shared_keys = {k for k in (left_keys & right_keys) if k}

    def _pk_rows(board: BoardSnapshot) -> list[dict[str, Any]]:
        out = []
        for e in board.entries[:5]:
            skey = normalize_model_key(e.model_id) or normalize_model_key(e.name)
            if board.unit == "tokens":
                m_str = _fmt_tokens_short(e.score)
                bits = []
                if e.price_blended_1m is not None:
                    bits.append(f"${e.price_blended_1m:.2f}/1M")
                if e.throughput_tps:
                    bits.append(f"{e.throughput_tps:.0f} tok/s")
                if e.wow_change is not None:
                    bits.append(f"{e.wow_change * 100:+.1f}% WoW")
                sub_str = " · ".join(bits)
            else:
                m_str = f"{e.score:.2f}" if board.unit == "intelligence_index" else f"{e.score:.0f}"
                bits = []
                if e.price_blended_1m is not None:
                    bits.append(f"${e.price_blended_1m:.2f}/1M")
                if e.throughput_tps:
                    bits.append(f"{e.throughput_tps:.0f} tok/s")
                if e.creator:
                    bits.append(e.creator)
                sub_str = " · ".join(bits)
            out.append(
                {
                    "rank": e.rank,
                    "name": _display_name(e.name),
                    "metric": m_str,
                    "sub_metric": sub_str,
                    "shared_key": skey,
                    "is_shared": skey in shared_keys,
                }
            )
        return out

    top_l = left_board.entries[0]
    top_r = right_board.entries[0]
    top_l_key = normalize_model_key(top_l.model_id) or normalize_model_key(top_l.name)
    top_l_on_right = _find_entry_by_key(right_board, top_l_key)
    center_badge = "严重分化"
    if (
        top_l.price_blended_1m
        and top_r.price_blended_1m
        and top_r.price_blended_1m > 0
    ):
        ratio = top_l.price_blended_1m / top_r.price_blended_1m
        center_badge = f"{ratio:.0f}× 价差"
    rank_desc = (
        f"智力 #1 在调用榜排第 {top_l_on_right.rank}"
        if top_l_on_right
        else "智力 #1 未进调用榜前 20"
    )
    if shared_keys:
        rank_desc += "（绿线=双榜兼顾）"

    divergence_spec = {
        "left_title": "智力跑分 Top 5",
        "left_subtitle": left_board.source_name,
        "left_accent": "#a78bfa",
        "left_rows": _pk_rows(left_board),
        "right_title": "真实调用 Top 5",
        "right_subtitle": right_board.source_name,
        "right_accent": "#38bdf8",
        "right_rows": _pk_rows(right_board),
        "center_badge": center_badge,
        "center_sub": rank_desc,
        "footer_note": f"{left_board.attribution}  |  {right_board.attribution}",
    }

    # 3. Coding, Agent, and LiveBench 2.0
    coding_main = webdev or swebench or livebench or usage_board
    coding_rows = []
    for e in coding_main.entries[:6]:
        if coding_main.unit == "elo":
            disp = f"{e.score:.0f}"
        elif coding_main.unit == "resolved_pct":
            disp = f"{e.score:.1f}%"
        else:
            disp = f"{e.score:.1f}"
        coding_rows.append(
            {
                "rank": e.rank,
                "name": _display_name(e.name),
                "creator": e.creator,
                "score": e.score,
                "display_score": disp,
                "badge": e.creator.upper()[:10] if e.creator else "",
                "is_open": e.is_open_weights,
                "highlight": e.rank == 1,
            }
        )
    side_cards_coding: list[dict[str, Any]] = []
    if agent:
        side_cards_coding.append(
            {
                "kind": "mini_list",
                "title": "LMArena 智能体竞技场",
                "accent": "#34d399",
                "items": [
                    {
                        "rank": e.rank,
                        "name": _display_name(e.name),
                        "score": f"{e.score * 100:.1f}%",
                    }
                    for e in agent.entries[:3]
                ],
            }
        )
    if livebench:
        side_cards_coding.append(
            {
                "kind": "mini_list",
                "title": "LiveBench 2.0 防刷推理",
                "accent": "#38bdf8",
                "items": [
                    {
                        "rank": e.rank,
                        "name": _display_name(e.name),
                        "score": f"{e.score:.1f}",
                    }
                    for e in livebench.entries[:3]
                ],
            }
        )
    if swebench and len(side_cards_coding) < 3:
        side_cards_coding.append(
            {
                "kind": "mini_list",
                "title": "SWE-bench Verified",
                "accent": "#fbbf24",
                "items": [
                    {
                        "rank": e.rank,
                        "name": _display_name(e.name),
                        "score": f"{e.score:.1f}%",
                    }
                    for e in swebench.entries[:2]
                ],
            }
        )

    coding_spec = {
        "subtitle": f"{coding_main.title_zh}（前 6）",
        "unit_label": f"截至 {coding_main.data_as_of or snapshot.snapshot_date}",
        "rows": coding_rows,
        "side_cards": side_cards_coding,
        "footer_note": f"{coding_main.attribution}  |  SWE-bench Verified 截至 {swebench.data_as_of if swebench else snapshot.snapshot_date}",
    }

    # 4. Value & Speed Four-Quadrant Scatter Plot
    flagship, value_pick, budget_pick = _pick_value_and_budget(aa)
    scatter_points: list[dict[str, Any]] = []
    if aa:
        paid_aa = [
            e
            for e in aa.entries
            if e.price_blended_1m is not None and e.price_blended_1m > 0
        ]
        pareto_ids = _compute_pareto_flags(paid_aa)
        selected: dict[str, LeaderboardEntry] = {}
        for special in (flagship, value_pick, budget_pick):
            if special and special.price_blended_1m and special.price_blended_1m > 0:
                selected[special.model_id] = special
        for e in paid_aa:
            if e.model_id in pareto_ids or len(selected) < 22:
                selected.setdefault(e.model_id, e)
        for e in list(selected.values())[:24]:
            role = ""
            if flagship and e.model_id == flagship.model_id:
                role = "flagship"
            elif value_pick and e.model_id == value_pick.model_id:
                role = "value_pick"
            elif budget_pick and e.model_id == budget_pick.model_id:
                role = "fast_pick"
            short = re.sub(r"\s*\([^)]*\)\s*$", "", _display_name(e.name))
            scatter_points.append(
                {
                    "name": _display_name(e.name),
                    "short_name": short,
                    "price": float(e.price_blended_1m or 0.0),
                    "score": float(e.score),
                    "speed": float(e.throughput_tps or 75.0),
                    "is_open": e.is_open_weights,
                    "is_pareto": e.model_id in pareto_ids,
                    "role": role,
                }
            )

    callouts_scatter: list[dict[str, Any]] = []
    if flagship:
        callouts_scatter.append(
            {
                "tag": "综合智力天花板",
                "model": _display_name(flagship.name),
                "metric": f"{flagship.score:.1f} 分",
                "note": f"${flagship.price_blended_1m:.2f}/1M · {flagship.throughput_tps or 0:.0f} tok/s"
                if flagship.price_blended_1m is not None
                else flagship.creator,
                "accent": "#a78bfa",
            }
        )
    if value_pick and flagship:
        ratio_pct = value_pick.score / max(1.0, flagship.score) * 100.0
        callouts_scatter.append(
            {
                "tag": f"性价比之王（{ratio_pct:.0f}% 智力）",
                "model": _display_name(value_pick.name),
                "metric": f"${value_pick.price_blended_1m:.2f}/1M",
                "note": f"{value_pick.score:.1f} 分 · {value_pick.throughput_tps or 0:.0f} tok/s",
                "accent": "#34d399",
            }
        )
    if budget_pick:
        callouts_scatter.append(
            {
                "tag": "百元内极速档",
                "model": _display_name(budget_pick.name),
                "metric": f"${budget_pick.price_blended_1m:.2f}/1M",
                "note": f"{budget_pick.score:.1f} 分 · {budget_pick.throughput_tps or 0:.0f} tok/s",
                "accent": "#fbbf24",
            }
        )

    value_spec = {
        "x_label": "混合单价 USD / 百万 Token（3:1 输入输出，越左越便宜）",
        "y_label": "AA 综合智力指数",
        "sweet_price": 4.0,
        "sweet_score": round(0.8 * flagship.score, 2) if flagship else 45.0,
        "points": scatter_points,
        "callouts": callouts_scatter,
    }

    # 5. 2x2 Actionable Recommendations Grid
    coding_leader = _display_name(webdev.entries[0].name) if webdev else _display_name(coding_main.entries[0].name)
    agent_leader = _display_name(agent.entries[0].name) if agent else coding_leader
    daily_leader = _display_name(livebench.entries[0].name) if livebench else (
        _display_name(value_pick.name) if value_pick else coding_leader
    )
    usage_leader = _display_name(usage.entries[0].name) if usage else _display_name(usage_board.entries[0].name)
    usage_runner = _display_name(usage.entries[1].name) if (usage and len(usage.entries) > 1) else ""
    hf_leader = _display_name(hf.entries[0].name) if hf else usage_leader
    open_usage = next((e for e in (usage.entries if usage else []) if e.is_open_weights), None)

    coding_leader_short = re.sub(r"\s*\([^)]*\)\s*$", "", coding_leader)
    agent_leader_short = re.sub(r"\s*\([^)]*\)\s*$", "", agent_leader)
    picks_cards = [
        {
            "tag": "01 · 复杂编程 / Agent 任务",
            "models": f"{agent_leader_short} / {coding_leader_short}"
            if agent_leader_short != coding_leader_short
            else coding_leader,
            "metric": f"WebDev {webdev.entries[0].score:.0f}" if webdev else "实战第一梯队",
            "reason": "网页生成与复杂智能体盲测双双领跑，适合重度工程重构与自动化执行。",
            "accent": "#a78bfa",
        },
        {
            "tag": "02 · 日常主力 / 均衡性价比",
            "models": _display_name(value_pick.name) if value_pick else daily_leader,
            "metric": f"${value_pick.price_blended_1m:.2f}/1M · {value_pick.throughput_tps or 0:.0f} tok/s"
            if value_pick and value_pick.price_blended_1m is not None
            else "防刷榜第一",
            "reason": "达到旗舰八成以上智力，价格却压到旗舰的几分之一，响应速度快。",
            "accent": "#34d399",
        },
        {
            "tag": "03 · 高频批处理 / 省钱跑 Agent",
            "models": f"{usage_leader}" + (f"  /  {usage_runner}" if usage_runner else ""),
            "metric": f"${usage.entries[0].price_blended_1m:.2f}/1M · {_fmt_tokens_short(usage.entries[0].score)}"
            if usage and usage.entries[0].price_blended_1m is not None
            else "调用量冠军",
            "reason": "全球开发者用真金白银投票选出的高频主力，适合自动化循环与大吞吐调用。",
            "accent": "#38bdf8",
        },
        {
            "tag": "04 · 开源生态 / 本地私有部署",
            "models": f"{hf_leader}" + (f"  /  {_display_name(open_usage.name)}" if open_usage else ""),
            "metric": f"HF 热度 {hf.entries[0].score:.0f}" if hf else "开源热榜",
            "reason": "社区关注度与开源调用量双高，可按显存规模本地量化运行或私有化部署。",
            "accent": "#fbbf24",
        },
    ]

    picks_spec = {
        "cards": picks_cards,
        "footer_note": f"基于 {snapshot.week}（{snapshot.snapshot_date}）多源实测数据自动生成，按实际场景按需取用",
    }

    return {
        "lb-usage": usage_spec,
        "lb-divergence": divergence_spec,
        "lb-coding": coding_spec,
        "lb-value": value_spec,
        "lb-picks": picks_spec,
    }


def _polish_script_with_llm(
    brief: Brief,
    script: Script,
    snapshot: WeeklyLeaderboardSnapshot,
) -> Script:
    """Optionally polish deterministic narration lines using the configured LLM while locking beats."""
    cfg = resolve_llm_config()
    if not cfg.get("ready"):
        return script

    draft_payload = {
        "stories": [
            {
                "id": st.id,
                "headline": st.headline,
                "deck": st.deck,
                "highlights": st.highlights,
                "narration": st.narration,
            }
            for st in script.stories
        ]
    }
    sys_prompt = """你是 B 站硬核科技区《AI 大模型周榜》的资深口播编辑。
下面提供一份已经对齐好数据图表与镜头数量的中文口播初稿（JSON）。
你的任务是润色标题、摘要和口播词，让开场更有抓手、节奏更像科技主播面对面聊天，但必须严格遵守以下硬规则：
1. 按原顺序返回全部 5 个 story，字段为 stories 数组，每个 story 包含 id、headline（10-18 字）、deck（一句话）、highlights（3 条，每条 <= 16 字）、narration（句数必须与初稿完全一致，不能增减句子！）。
2. 每条 narration 句子要口语化、有信息差和对比感，但绝不许篡改初稿里的模型名称、排名、百分比、单价和 Token 数量，也不要把口语数字改回 "$0.07/1M" 或 "+11716%" 这类不适合语音朗读的符号。
3. 严禁标题党（不用“震惊”“炸裂”）、严禁 Markdown 符号、严禁使用表情符号。
4. 只返回合法 JSON 对象：{"stories": [...]}。"""

    user_msg = (
        f"周次：{snapshot.week}（{snapshot.snapshot_date}）\n"
        f"素材摘要：{brief.model_dump_json(exclude={'stories': {'__all__': {'image', 'evidence_image'}}})}\n"
        f"初稿 JSON：{json.dumps(draft_payload, ensure_ascii=False)}"
    )
    try:
        raw_text, _ = complete_json(
            [{"role": "system", "content": sys_prompt}, {"role": "user", "content": user_msg}],
            max_tokens=max(4000, cfg["max_tokens"]),
            timeout=65,
            max_retries=1,
            openai_cls=OpenAI,
        )
        parsed = json.loads(strip_json_fence(raw_text))
        raw_stories = parsed.get("stories")
        if not isinstance(raw_stories, list) or len(raw_stories) != len(script.stories):
            return script
        merged_stories: list[Copy] = []
        for orig, cand in zip(script.stories, raw_stories, strict=True):
            if not isinstance(cand, dict) or cand.get("id") != orig.id:
                return script
            cand_narr = cand.get("narration")
            if (
                not isinstance(cand_narr, list)
                or len(cand_narr) != len(orig.narration)
                or any(not isinstance(x, str) or not x.strip() or "$" in x for x in cand_narr)
            ):
                merged_stories.append(orig)
                continue
            cand_hl = str(cand.get("headline") or orig.headline).strip()[:120]
            cand_deck = str(cand.get("deck") or orig.deck).strip()[:220]
            cand_hi = [
                str(x).strip()[:120]
                for x in (cand.get("highlights") or orig.highlights)
                if str(x).strip()
            ][:3] or orig.highlights
            new_beats = [
                b.model_copy(update={"supertitle": cand_hl}) for b in orig.beats
            ]
            merged_stories.append(
                Copy(
                    id=orig.id,
                    headline=cand_hl,
                    deck=cand_deck,
                    highlights=cand_hi,
                    narration=[x.strip()[:420] for x in cand_narr],
                    beats=new_beats,
                    section=orig.section,
                    source_label=orig.source_label,
                )
            )
        return Script(stories=merged_stories).check_sources(brief)
    except Exception:
        return script


def build_leaderboard_brief_and_script(
    snapshot: WeeklyLeaderboardSnapshot,
    *,
    use_llm: bool = True,
) -> tuple[Brief, Script, dict[str, dict[str, Any]]]:
    """Compile a WeeklyLeaderboardSnapshot into Brief, Script (with chart Beats), and chart_data."""
    chart_data = build_chart_data(snapshot)
    issue_day = date.fromisoformat(snapshot.snapshot_date)

    usage = _ok_board(snapshot, "openrouter_usage")
    aa = _ok_board(snapshot, "artificial_analysis")
    webdev = _ok_board(snapshot, "lmarena_webdev")
    agent = _ok_board(snapshot, "lmarena_agent")
    livebench = _ok_board(snapshot, "livebench")
    swebench = _ok_board(snapshot, "swebench_verified")
    hf = _ok_board(snapshot, "huggingface_trending")
    text_arena = _ok_board(snapshot, "lmarena_text")

    usage_board = usage or text_arena or aa
    assert usage_board is not None
    top_u = usage_board.entries[0]
    second_u = usage_board.entries[1] if len(usage_board.entries) > 1 else top_u

    # Story 1: Real-World Usage
    u_top_name = _spoken_name(top_u.name)
    u_sec_name = _spoken_name(second_u.name)
    u_s1_vol = _spoken_tokens_zh(top_u.score) if usage_board.unit == "tokens" else f"{top_u.score:.0f} 分"
    u_s1_price = _spoken_price_zh(top_u.price_blended_1m)
    open_pct = (usage.meta.get("open_weight_token_share") * 100.0) if (usage and usage.meta.get("open_weight_token_share") is not None) else None
    cn_pct = (usage.meta.get("chinese_lab_token_share") * 100.0) if (usage and usage.meta.get("chinese_lab_token_share") is not None) else None
    movers = [e for e in (usage.entries if usage else []) if e.wow_change is not None and e.wow_change > 0]
    top_mover = max(movers, key=lambda e: e.wow_change or 0.0) if movers else None

    u_narr = [
        f"先看全球开发者真金白银投出来的 OpenRouter 周调用榜，{u_top_name} 一周吞掉 {u_s1_vol} 个 Token 稳居第一，混合单价 {u_s1_price}，排在第二的是 {u_sec_name}。"
    ]
    if open_pct is not None and cn_pct is not None:
        u_narr.append(
            f"更有意思的是前二十榜单结构，开源权重模型已经占到已知总调用量的 {open_pct:.1f}%，中国实验室模型也拿下了 {cn_pct:.1f}% 的流量。"
        )
    else:
        u_narr.append(
            "从前排榜单就能看出来，真正每天承担自动化循环的主力，已经从高价旗舰下沉到高速轻量档位。"
        )
    if top_mover:
        mover_name = _spoken_name(top_mover.name)
        mover_wow = _spoken_wow_zh(top_mover.wow_change)
        u_narr.append(
            f"本周最大黑马是 {mover_name}，单周调用量 {mover_wow}，直接冲到 {_spoken_tokens_zh(top_mover.score)} Token。"
        )
    else:
        u_narr.append("需要注意 OpenRouter 统计偏重开发者和自动化智能体调用，日常网页聊天体感会有所不同。")

    u_metric = f"{_fmt_tokens_short(top_u.score)} Tokens" if usage_board.unit == "tokens" else f"{top_u.score:.0f}"
    u_headline = f"{u_top_name[:12]}周吞{_fmt_tokens_short(top_u.score)}领跑调用榜" if usage_board.unit == "tokens" else "全球大模型周调用榜洗牌"
    if len(u_headline) > 22:
        u_headline = "开源与国产霸榜全球调用量"

    # Story 2: Divergence
    left_b = aa or livebench or text_arena
    assert left_b is not None
    top_l = left_b.entries[0]
    l_name = _spoken_name(top_l.name)
    top_l_key = normalize_model_key(top_l.model_id) or normalize_model_key(top_l.name)
    top_l_in_usage = _find_entry_by_key(usage_board, top_l_key)
    ratio_val = (
        top_l.price_blended_1m / top_u.price_blended_1m
        if (top_l.price_blended_1m and top_u.price_blended_1m and top_u.price_blended_1m > 0)
        else None
    )
    shared_models = []
    l_keys = {normalize_model_key(e.model_id) or normalize_model_key(e.name): _spoken_name(e.name) for e in left_b.entries[:5]}
    for e in usage_board.entries[:5]:
        k = normalize_model_key(e.model_id) or normalize_model_key(e.name)
        if k in l_keys:
            shared_models.append(l_keys[k])

    d_rank_phrase = (
        f"在调用榜只排在第 {top_l_in_usage.rank} 位"
        if top_l_in_usage
        else "甚至没有进入调用量前二十"
    )
    d_price_phrase = (
        f"单价高达 {_spoken_price_zh(top_l.price_blended_1m)}，和调用冠军相差接近 {ratio_val:.0f} 倍。"
        if ratio_val and ratio_val >= 2.0
        else "价格门槛明显高出一截。"
    )
    d_shared_phrase = (
        f"两张前五榜单里唯一同时上榜的是 {shared_models[0]}，说明它兼顾了高智力和一定生产落地。"
        if shared_models
        else "顶级闭源模型赚走了高难度任务的利润，低价轻量模型则吃下了海量日常和智能体流量。"
    )
    d_narr = [
        "但把跑分榜和真实调用榜摆到一起，你会发现两张榜严重分化。",
        f"{left_b.source_name} 智力排第一的 {l_name}，{d_rank_phrase}，因为它 {d_price_phrase}",
        f"{d_shared_phrase}",
    ]
    d_metric = f"{ratio_val:.0f}× 价差" if ratio_val and ratio_val >= 2.0 else "严重分化"
    d_headline = "跑分第一却进不了调用前二十" if not top_l_in_usage else "跑分榜与调用榜上演冰火两重天"

    # Story 3: Coding & Agents
    coding_main = webdev or swebench or livebench or usage_board
    c1 = _spoken_name(coding_main.entries[0].name)
    c2 = _spoken_name(coding_main.entries[1].name) if len(coding_main.entries) > 1 else c1
    c_narr = [
        f"程序员最关心的写代码和智能体战力，本周 LMArena WebDev 网页编程盲测由 {c1} 和 {c2} 领跑第一梯队。"
    ]
    if agent and len(agent.entries) >= 2:
        a1, a2 = agent.entries[0], agent.entries[1]
        c_narr.append(
            f"在更考验多步工具调用的智能体竞技场里，{_spoken_name(a1.name)} 以 {a1.score * 100:.1f}% 的胜率拉开身位，领先第二名 {_spoken_name(a2.name)} 将近 {abs(a1.score - a2.score) * 100:.0f} 个百分点。"
        )
    else:
        c_narr.append("在真实软件工程基准上，头部模型和智能体脚手架的配合差距依然非常明显。")
    if livebench:
        lb1 = livebench.entries[0]
        c_narr.append(
            f"而在每月更新题库防背题的 LiveBench 2.0 上，{_spoken_name(lb1.name)} 拿下 {lb1.score:.1f} 分排在榜首，硬核推理表现相当稳健。"
        )
    else:
        c_narr.append("看编程模型不能只看单题通过率，多轮调试稳定性和上下文保持能力才是真正分水岭。")
    c_metric = f"{coding_main.entries[0].score:.0f} Elo" if coding_main.unit == "elo" else f"{coding_main.entries[0].score:.1f}"
    c_headline = "写代码与智能体谁在真正领跑"

    # Story 4: Value & Speed Quadrant
    flagship, val_pick, bud_pick = _pick_value_and_budget(aa)
    if flagship and val_pick:
        pct_intel = val_pick.score / max(1.0, flagship.score) * 100.0
        v_narr = [
            "把智力、价格和吐字速度放进同一张四象限散点图，哪款模型最划算一目了然。",
            f"排在左上角甜点区的代表是 {_spoken_name(val_pick.name)}，{_spoken_price_zh(val_pick.price_blended_1m)}，却能拿到旗舰 {pct_intel:.0f}% 左右的智力分，每秒还能输出 {round(val_pick.throughput_tps or 0)} 个 Token。",
        ]
        if bud_pick:
            v_narr.append(
                f"如果预算压得更低，{_spoken_name(bud_pick.name)} 把混合成本控制在 {_spoken_price_zh(bud_pick.price_blended_1m)}，非常适合高并发批处理。"
            )
        else:
            v_narr.append("在帕累托前沿线上，并不是越贵的模型越值得默认接入，很多时候中档甜点模型反而最香。")
        v_metric = f"${val_pick.price_blended_1m:.2f}/1M" if val_pick.price_blended_1m is not None else f"{val_pick.score:.1f} 分"
    else:
        v_narr = [
            "把性能和价格放在一起看，本周甜点级模型正在快速逼近顶配旗舰的推理水准。",
            "开发者越来越倾向于用低价快模型处理常规任务，只在关键决策环节调用高价旗舰。",
            "这种路由分层策略正在成为当前生产环境省钱提效的标准做法。",
        ]
        v_metric = "甜点区黑马"
    v_headline = "四象限图看清本周性价比黑马"

    # Story 5: 4-Scenario Picks
    p1_model = _spoken_name(agent.entries[0].name if agent else coding_main.entries[0].name)
    p2_model = _spoken_name(val_pick.name if val_pick else (livebench.entries[0].name if livebench else u_top_name))
    p3_model = u_top_name
    p4_model = _spoken_name(hf.entries[0].name if hf else u_top_name)
    p_narr = [
        f"最后给你三十秒直接抄作业：写代码和跑复杂智能体，优先用 {p1_model}；",
        f"日常主力办公兼顾推理和响应速度，可以试试 {p2_model}；",
        f"如果是大吞吐自动化脚本最在乎成本，直接上 {p3_model}；",
        f"想做本地或私有化部署，本周 Hugging Face 开源热榜第一是 {p4_model}，按显存挑合适量化版就行。",
    ]
    p_headline = "30秒抄作业 四大场景直接选型"

    story_specs = [
        {
            "id": "lb-usage",
            "section": "真实调用榜",
            "source_name": "OpenRouter",
            "url": "https://openrouter.ai/rankings",
            "topic": f"本周 API 真实调用量榜：{u_top_name} 居首",
            "facts": [
                f"OpenRouter 周榜第 1：{top_u.name}（{top_u.score / 1e12:.2f}T Tokens）",
                f"OpenRouter 周榜第 2：{second_u.name}（{second_u.score / 1e12:.2f}T Tokens）",
            ],
            "headline": u_headline,
            "deck": "从 OpenRouter 真实 Token 消耗看清开发者与智能体正在高频调用谁。",
            "highlights": [
                f"榜首周消耗 {u_s1_vol}",
                f"开源占比 {open_pct:.1f}%" if open_pct is not None else "轻量 Flash 霸榜",
                f"国产占比 {cn_pct:.1f}%" if cn_pct is not None else "Agent 驱动暴涨",
            ],
            "narration": u_narr,
            "graphic": "rank_bars",
            "display_value": u_metric,
        },
        {
            "id": "lb-divergence",
            "section": "跑分与反差",
            "source_name": f"{left_b.source_name} vs {usage_board.source_name}",
            "url": "https://artificialanalysis.ai/leaderboards/models",
            "topic": f"跑分 vs 真实调用严重分化：{l_name} 与 {u_top_name}",
            "facts": [
                f"智力榜第 1：{top_l.name}（{top_l.score:.1f}）",
                f"调用榜第 1：{top_u.name}",
            ],
            "headline": d_headline,
            "deck": "高分旗舰未必是高频主力，开发者在性能与单价之间做出了截然不同的选择。",
            "highlights": [
                f"智力第1 {l_name[:12]}",
                d_metric,
                "高智赚利润 轻量吃流量",
            ],
            "narration": d_narr,
            "graphic": "split_pk",
            "display_value": d_metric,
        },
        {
            "id": "lb-coding",
            "section": "编程与智能体",
            "source_name": "LMArena / LiveBench",
            "url": "https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset",
            "topic": f"编程与智能体榜：{c1}、{c2} 领跑",
            "facts": [
                f"WebDev 榜第 1：{coding_main.entries[0].name}",
                f"Agent 榜第 1：{agent.entries[0].name if agent else coding_main.entries[0].name}",
            ],
            "headline": c_headline,
            "deck": "综合 WebDev 盲测、Agent 智能体与 LiveBench 2.0 防刷榜评估真实生产力。",
            "highlights": [
                f"WebDev {coding_main.entries[0].score:.0f} Elo" if coding_main.unit == "elo" else "编程盲测领跑",
                f"Agent {agent.entries[0].score * 100:.1f}%" if agent else "多步工具调用",
                f"LiveBench {livebench.entries[0].score:.1f}" if livebench else "防刷题硬核评测",
            ],
            "narration": c_narr,
            "graphic": "rank_bars",
            "display_value": c_metric,
        },
        {
            "id": "lb-value",
            "section": "性价比四象限",
            "source_name": "Artificial Analysis",
            "url": "https://artificialanalysis.ai/leaderboards/models",
            "topic": "性价比四象限：价格、智力与吐字速度同框对比",
            "facts": [
                f"综合智力第 1：{flagship.name if flagship else top_l.name}",
                f"甜点性价比代表：{val_pick.name if val_pick else top_u.name}",
            ],
            "headline": v_headline,
            "deck": "横轴看成本、纵轴看智力、气泡大小看输出速度，锁定帕累托前沿模型。",
            "highlights": [
                "横轴对数单价 越左越省",
                "纵轴 AA 综合智力",
                "气泡大小代表输出速度",
            ],
            "narration": v_narr,
            "graphic": "scatter_quad",
            "display_value": v_metric,
        },
        {
            "id": "lb-picks",
            "section": "本周抄作业",
            "source_name": "多源周榜汇总",
            "url": "https://openrouter.ai/rankings",
            "topic": "本周四大场景实操选型建议",
            "facts": [
                f"写代码/Agent 推荐：{p1_model}",
                f"省钱批处理推荐：{p3_model}",
            ],
            "headline": p_headline,
            "deck": "按编程、日常、批处理、本地部署四个高频场景给出直接选型建议。",
            "highlights": [
                "编程 Agent 选头部",
                "日常选甜点性价比",
                "批处理用低价 Flash",
            ],
            "narration": p_narr,
            "graphic": "takeaway_grid",
            "display_value": "4 大场景抄作业",
        },
    ]

    brief_sources = [
        Source(
            id=sp["id"],
            source=sp["source_name"],
            url=sp["url"],  # type: ignore[arg-type]
            topic=sp["topic"],
            facts=sp["facts"],
            section=sp["section"],
            publication_date=issue_day,
        )
        for sp in story_specs
    ]
    brief = Brief(
        date=issue_day,
        channel="leaderboards",
        curated=True,
        edition_style="briefing",
        stories=brief_sources,
    )

    copies = []
    for sp in story_specs:
        beats = [
            Beat(
                shot="chart",
                supertitle=sp["headline"],
                reveal=f"step:{idx}",
                hold=0.18 if idx < len(sp["narration"]) - 1 else 0.42,
                graphic=sp["graphic"],
                display_value=sp["display_value"],
            )
            for idx in range(len(sp["narration"]))
        ]
        copies.append(
            Copy(
                id=sp["id"],
                headline=sp["headline"],
                deck=sp["deck"],
                highlights=sp["highlights"],
                narration=sp["narration"],
                beats=beats,
                section=sp["section"],
                source_label=sp["source_name"],
            )
        )
    script = Script(stories=copies).check_sources(brief)
    if use_llm:
        script = _polish_script_with_llm(brief, script, snapshot)
    return brief, script, chart_data


def _edition_key(snapshot: WeeklyLeaderboardSnapshot) -> str:
    seed = f"{snapshot.week}|{snapshot.snapshot_date}|{snapshot.fetched_at}".encode()
    return hashlib.sha256(seed).hexdigest()[:12]


def prepare_leaderboard_edition(
    snapshot: WeeklyLeaderboardSnapshot,
    *,
    output_dir: Path | None = None,
    use_llm: bool = True,
) -> Path:
    """Write `brief.json`, `script.json`, `chart_data.json`, chart previews, and `coverage.json`."""
    from PIL import Image

    from channels import get_channel
    from leaderboard_charts import LeaderboardPanelRenderer

    store_dir = resolve_leaderboards_dir(output_dir)
    folder = (store_dir / snapshot.snapshot_date / _edition_key(snapshot)).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    brief, script, chart_data = build_leaderboard_brief_and_script(snapshot, use_llm=use_llm)

    charts_dir = folder / "charts"
    charts_dir.mkdir(exist_ok=True)
    ch_prof = get_channel("leaderboards")
    for src, copy in zip(brief.stories, script.stories, strict=True):
        graphic = (copy.beats[0].graphic if copy.beats else None) or "rank_bars"
        accent = ch_prof.section_colors.get(src.section, "#38bdf8")
        panel = LeaderboardPanelRenderer(
            graphic,
            chart_data.get(src.id) or {},
            accent,
            4.0,
        ).frame(2.0)
        preview = Image.new("RGB", panel.size, "#0b0f1b")
        preview.paste(panel, (0, 0), panel)
        preview_rel = f"charts/{src.id}.png"
        preview.save(folder / preview_rel)
        src.evidence_image = preview_rel
        src.image_credit = "动态图表预览"
        if not src.evidence_text:
            src.evidence_text = f"{copy.deck}（{' · '.join(copy.highlights)}）"

    save_json(folder / "brief.json", brief.model_dump(mode="json", exclude_defaults=True))
    save_json(folder / "script.json", {"date": brief.date.isoformat(), **script.model_dump(mode="json")})
    save_json(folder / "chart_data.json", chart_data)
    save_json(
        folder / "coverage.json",
        {
            "channel": "leaderboards",
            "date": snapshot.snapshot_date,
            "sources": [
                {
                    "source": b.title_zh,
                    "section": b.category,
                    "kind": "api",
                    "state": "ok" if b.status == "ok" else "failed",
                    "received": len(b.entries),
                    "error": b.error,
                }
                for b in snapshot.boards.values()
            ],
        },
    )
    save_json(
        folder / "snapshot_ref.json",
        {
            "week": snapshot.week,
            "snapshot_date": snapshot.snapshot_date,
            "previous_week": snapshot.previous_week,
            "fetched_at": snapshot.fetched_at,
        },
    )
    return folder


def ensure_and_prepare_leaderboard_edition(
    *,
    day: date | None = None,
    output_dir: Path | None = None,
    use_llm: bool = True,
) -> Path:
    """Load the archived leaderboard snapshot (or fetch a fresh one) and prepare an edition."""
    from leaderboards import (
        compute_snapshot_diff,
        fetch_weekly_snapshot,
        iso_week_label,
        load_latest_snapshot,
        load_snapshot,
        save_weekly_snapshot,
    )

    store_dir = resolve_leaderboards_dir(output_dir)
    snap: WeeklyLeaderboardSnapshot | None = None
    if day is not None:
        week_path = store_dir / "weekly" / f"{iso_week_label(day)}.json"
        if week_path.is_file():
            snap = load_snapshot(week_path)
    if snap is None:
        snap = load_latest_snapshot(store_dir)
    if snap is None:
        week_label = iso_week_label(day) if day is not None else None
        snap = fetch_weekly_snapshot(week=week_label, snapshot_date=day)
        prev = load_latest_snapshot(store_dir, before_week=snap.week)
        compute_snapshot_diff(snap, prev)
        save_weekly_snapshot(snap, store_dir)
    return prepare_leaderboard_edition(snap, output_dir=store_dir, use_llm=use_llm)


def render_leaderboard_edition(
    folder: Path,
    *,
    targets: tuple[str, ...] | list[str] = ("bilibili",),
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Render prepared leaderboard edition to requested targets (default Bilibili 16:9)."""
    from pipeline_tasks import render_deliveries
    from program_audio import load_program

    store_dir = resolve_leaderboards_dir(output_dir) if output_dir is not None else folder.parents[1]
    program = load_program(store_dir, channel="leaderboards")
    return render_deliveries(folder, list(targets), program, channel="leaderboards")
