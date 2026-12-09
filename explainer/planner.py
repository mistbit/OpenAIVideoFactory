"""LLM-powered script generation and natural-language revision for the explainer pipeline."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

import llm_client
from broadcast import normalized
from explainer.alignment import check_script
from explainer.pronunciation import resolve_spoken_text
from explainer.schema import (
    REGISTERED_COMPONENTS,
    ExplainerScript,
    load_script,
    validate_scene_props,
)
from explainer.sfx import SUPPORTED_SFX

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TTS_CONTEXT = (
    "请用标准大陆普通话、年轻清亮、干脆利落的硬核科技科普解说女声来讲述，语调自然克制不拖腔。"
)

LlmJsonFn = Callable[..., tuple[str, str]]


def llm_status() -> dict[str, Any]:
    """Return readiness summary for the configured studio LLM without leaking credentials."""
    load_dotenv(ROOT / ".env", override=False)
    cfg = llm_client.resolve_llm_config()
    return {
        "ready": bool(cfg["ready"]),
        "provider": str(cfg["provider"]),
        "model": str(cfg["model"]),
        "is_local": bool(cfg["is_local"]),
    }


def _extract_json_object(raw: str) -> dict[str, Any]:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z0-9_-]*\s*\n?", "", text)
        text = re.sub(r"\n?```\s*$", "", text).strip()
    if "{" not in text:
        raise ValueError("模型未返回合法的 JSON 对象。")
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.index("{")
        parsed, _ = json.JSONDecoder().raw_decode(text[start:])
    if not isinstance(parsed, dict):
        raise ValueError("模型返回的顶层 JSON 必须是对象。")
    return parsed


def _slugify_episode_id(prompt: str, episode_number: str) -> str:
    tokens = re.findall(r"[A-Za-z0-9]+", prompt.lower())
    # Drop pure short noise numbers if there are meaningful ascii tokens
    words = [t for t in tokens if len(t) >= 2 or not t.isdigit()][:3]
    slug = "-".join(words)[:28].strip("-")
    if not slug:
        slug = hashlib.sha1(prompt.encode("utf-8")).hexdigest()[:6]
    num_clean = re.sub(r"[^A-Za-z0-9]+", "", episode_number) or "02"
    cand = f"ep{num_clean}-{slug}"
    return cand[:56].rstrip("-")


def next_episode_slot(episodes_dir: Path, prompt: str) -> tuple[str, str]:
    """Pick the next available sequential `episode_number` and safe `episode_id`."""
    existing_nums: list[int] = []
    existing_ids: set[str] = set()
    if episodes_dir.is_dir():
        for path in sorted(episodes_dir.glob("*.json")):
            try:
                sc = load_script(path)
                existing_ids.add(sc.episode_id)
                m = re.search(r"\d+", sc.episode_number)
                if m:
                    existing_nums.append(int(m.group(0)))
            except Exception:
                continue
    next_num = (max(existing_nums) + 1) if existing_nums else 2
    ep_num_str = f"{next_num:02d}"
    base_id = _slugify_episode_id(prompt, ep_num_str)
    cand = base_id
    suffix = 2
    while cand in existing_ids or (episodes_dir / f"{cand.replace('-', '_')}.json").exists():
        cand = f"{base_id}-{suffix}"
        suffix += 1
    return ep_num_str, cand


def _fallback_component(name: str, scene_idx: int, total_scenes: int) -> str:
    clean = (name or "").strip()
    if clean in REGISTERED_COMPONENTS:
        return clean
    low = clean.lower()
    if any(k in low for k in ("bar", "dist", "prob", "chart", "hist")):
        return "BarDistributionScene"
    if any(k in low for k in ("takeaway", "summary", "outro", "card", "sheet")):
        return "TakeawaySheetScene"
    if any(k in low for k in ("bug", "chat", "hook")):
        return "ChatBugScene"
    if any(k in low for k in ("title", "reveal", "intro")):
        return "TitleRevealScene"
    if any(k in low for k in ("token", "split")):
        return "TokenSplitScene"
    if scene_idx == 0:
        return "TitleRevealScene"
    if total_scenes >= 2 and scene_idx == total_scenes - 1:
        return "TakeawaySheetScene"
    return "AlgoStepBoardScene"


def _repair_scene_props(component: str, props: Any) -> dict[str, Any]:
    defaults = dict(REGISTERED_COMPONENTS[component]["default_props"])
    merged: dict[str, Any] = dict(props) if isinstance(props, dict) else {}
    if component == "TokenSplitScene":
        toks = merged.get("tokens")
        ids = merged.get("tokenIds")
        if isinstance(toks, list) and isinstance(ids, list) and len(toks) != len(ids):
            n = min(len(toks), len(ids))
            merged["tokens"] = toks[:n]
            merged["tokenIds"] = ids[:n]
    errors = validate_scene_props(component, merged)
    if not errors:
        return merged
    # Replace malformed required structural keys from registered template defaults
    if component == "AlgoStepBoardScene" and (
        not isinstance(merged.get("steps"), list) or not merged.get("steps")
    ):
        merged["steps"] = list(defaults["steps"])
    if component == "BarDistributionScene" and (
        not isinstance(merged.get("bars"), list) or not merged.get("bars")
    ):
        merged["bars"] = list(defaults["bars"])
    if component == "TakeawaySheetScene" and (
        not isinstance(merged.get("cards"), list) or not merged.get("cards")
    ):
        merged["cards"] = list(defaults["cards"])
    if validate_scene_props(component, merged):
        return {**defaults, **{k: v for k, v in merged.items() if k not in ("steps", "bars", "cards", "codeLines", "tokens", "tokenIds")}}
    return merged


def _clean_sfx(name: Any) -> str | None:
    if not name or not isinstance(name, str):
        return None
    clean = name.strip()
    return clean if clean in SUPPORTED_SFX else None


def _sanitize_script_payload(
    raw_obj: dict[str, Any],
    *,
    episode_id: str,
    episode_number: str,
    series_title: str,
    default_speaker: str,
    tts_provider: str,
    speech_rate: int,
    tts_context: str,
    bgm_enabled: bool = True,
    bgm_gain: float = 0.22,
) -> ExplainerScript:
    title = str(raw_obj.get("title") or "").strip() or "AI 原理解说"
    pron_map_raw = raw_obj.get("pronunciation_map")
    pron_map: dict[str, str] = {}
    if isinstance(pron_map_raw, dict):
        for k, v in pron_map_raw.items():
            ks = str(k).strip()
            vs = str(v).strip()
            if ks and vs:
                pron_map[ks] = vs

    raw_scenes = raw_obj.get("scenes")
    if not isinstance(raw_scenes, list) or not raw_scenes:
        raise ValueError("生成的脚本缺少至少 1 个 scenes 分镜。")

    seen_scene_ids: set[str] = set()
    clean_scenes: list[dict[str, Any]] = []
    total_raw = len(raw_scenes)

    for s_idx, raw_sc in enumerate(raw_scenes):
        if not isinstance(raw_sc, dict):
            continue
        raw_sid = re.sub(r"[^A-Za-z0-9_-]+", "_", str(raw_sc.get("id") or f"s{s_idx + 1:02d}")).strip("_")
        sid = raw_sid or f"s{s_idx + 1:02d}"
        if sid in seen_scene_ids:
            sid = f"{sid}_{s_idx + 1}"
        seen_scene_ids.add(sid)

        comp = _fallback_component(str(raw_sc.get("component") or ""), s_idx, total_raw)
        props = _repair_scene_props(comp, raw_sc.get("props"))

        raw_lines = raw_sc.get("lines")
        if not isinstance(raw_lines, list) or not raw_lines:
            raw_lines = [
                {
                    "id": f"l{s_idx + 1}_1",
                    "text": str(raw_sc.get("title") or title),
                    "hold": 0.22,
                    "cues": [],
                }
            ]

        seen_line_ids: set[str] = set()
        seen_cue_ids: set[str] = set()
        clean_lines: list[dict[str, Any]] = []

        for l_idx, raw_line in enumerate(raw_lines):
            if not isinstance(raw_line, dict):
                continue
            text = str(raw_line.get("text") or "").strip()
            if not text:
                continue
            lid_raw = re.sub(
                r"[^A-Za-z0-9_-]+", "_", str(raw_line.get("id") or f"l{s_idx + 1}_{l_idx + 1}")
            ).strip("_")
            lid = lid_raw or f"l{s_idx + 1}_{l_idx + 1}"
            if lid in seen_line_ids:
                lid = f"{lid}_{l_idx + 1}"
            seen_line_ids.add(lid)

            spoken_raw = raw_line.get("spoken")
            explicit_spoken = str(spoken_raw).strip() if isinstance(spoken_raw, str) and spoken_raw.strip() else None
            resolved_spoken, _ = resolve_spoken_text(text, explicit_spoken, pron_map)
            spoken_norm = normalized(resolved_spoken)

            clean_cues: list[dict[str, Any]] = []
            search_cursor = 0
            for c_idx, raw_cue in enumerate(raw_line.get("cues") or []):
                if not isinstance(raw_cue, dict):
                    continue
                match_txt = str(raw_cue.get("match") or "").strip()
                if not match_txt:
                    continue
                needle = normalized(match_txt)
                if not needle:
                    continue
                pos = spoken_norm.find(needle, search_cursor)
                if pos < 0:
                    pos = spoken_norm.find(needle)
                if pos < 0:
                    continue
                search_cursor = pos + len(needle)

                cid_raw = re.sub(
                    r"[^A-Za-z0-9_-]+", "_", str(raw_cue.get("id") or f"cue_{s_idx + 1}_{len(seen_cue_ids) + 1}")
                ).strip("_")
                cid = cid_raw or f"cue_{c_idx + 1}"
                if cid in seen_cue_ids:
                    cid = f"{cid}_{len(seen_cue_ids) + 1}"
                seen_cue_ids.add(cid)
                clean_cues.append(
                    {
                        "id": cid,
                        "match": match_txt,
                        "sfx": _clean_sfx(raw_cue.get("sfx")),
                    }
                )

            try:
                hold = max(0.05, min(3.0, float(raw_line.get("hold") if raw_line.get("hold") is not None else 0.20)))
            except (TypeError, ValueError):
                hold = 0.20

            clean_lines.append(
                {
                    "id": lid,
                    "text": text,
                    "spoken": explicit_spoken,
                    "direction": str(raw_line.get("direction") or "").strip(),
                    "hold": round(hold, 2),
                    "sfx_at_start": _clean_sfx(raw_line.get("sfx_at_start")),
                    "cues": clean_cues,
                }
            )

        if not clean_lines:
            clean_lines.append(
                {
                    "id": f"l{s_idx + 1}_1",
                    "text": str(raw_sc.get("title") or title),
                    "spoken": None,
                    "direction": "",
                    "hold": 0.22,
                    "sfx_at_start": None,
                    "cues": [],
                }
            )

        try:
            lead_in = max(0.0, min(2.0, float(raw_sc.get("lead_in") if raw_sc.get("lead_in") is not None else 0.12)))
        except (TypeError, ValueError):
            lead_in = 0.12
        try:
            tail_out = max(0.1, min(3.0, float(raw_sc.get("tail_out") if raw_sc.get("tail_out") is not None else 0.26)))
        except (TypeError, ValueError):
            tail_out = 0.26

        clean_scenes.append(
            {
                "id": sid,
                "component": comp,
                "chapter": str(raw_sc.get("chapter") or f"{s_idx + 1:02d} · 核心解析").strip(),
                "title": str(raw_sc.get("title") or "").strip(),
                "subtitle": str(raw_sc.get("subtitle") or "").strip(),
                "props": props,
                "lines": clean_lines,
                "transition_sfx": _clean_sfx(raw_sc.get("transition_sfx")),
                "lead_in": round(lead_in, 2),
                "tail_out": round(tail_out, 2),
            }
        )

    cover_headline = str(raw_obj.get("cover_headline") or title).strip()[:28]
    cover_highlight = str(raw_obj.get("cover_highlight") or "").strip()[:12]
    cover_badge = str(raw_obj.get("cover_badge") or f"{series_title} · EP{episode_number}").strip()[:28]

    assembled = {
        "episode_id": episode_id,
        "series_title": str(raw_obj.get("series_title") or series_title).strip(),
        "episode_number": str(raw_obj.get("episode_number") or episode_number).strip(),
        "title": title,
        "cover_headline": cover_headline,
        "cover_highlight": cover_highlight,
        "cover_badge": cover_badge,
        "fps": 30,
        "width": 1920,
        "height": 1080,
        "tts_provider": tts_provider if tts_provider in ("volc", "mlx") else "volc",
        "default_speaker": default_speaker,
        "speech_rate": int(speech_rate),
        "tts_context": tts_context,
        "bgm_enabled": bool(bgm_enabled),
        "bgm_gain": float(bgm_gain),
        "bgm_path": None,
        "pronunciation_map": pron_map,
        "scenes": clean_scenes,
    }
    return ExplainerScript.model_validate(assembled)


def _component_catalog_guide() -> str:
    parts: list[str] = []
    for name, info in REGISTERED_COMPONENTS.items():
        parts.append(
            f"- {name} ({info['label']}): {info['description']}\n"
            f"  默认 cues: {json.dumps(info['default_cues'], ensure_ascii=False)}\n"
            f"  props 示例: {json.dumps(info['default_props'], ensure_ascii=False)}"
        )
    return "\n".join(parts)


def _build_system_prompt(target_duration_sec: int) -> str:
    est_chars = max(120, int(target_duration_sec * 5.2))
    scene_count = 3 if target_duration_sec <= 65 else (4 if target_duration_sec <= 120 else 5)
    return f"""你是顶级「AI / 计算机原理」不露脸科普动画导演，负责把用户的主题提示词编排成一套【暖白手记风 · 1080p】Audio-First 分镜剧本 JSON（仅输出严格 JSON 对象，不要任何多余解释）。

美学与叙事节奏准则：
1. 主攻 B 站：开篇前 5 秒必须抛出反直觉现象/痛点提问抓人（Hook），中段用具体数字与直观视觉隐喻拆解底层原理，结尾凝练 2~3 条工程直觉收束。
2. 口播语速约 5.2 字/秒，目标时长 {target_duration_sec} 秒，全片口播总字数控制在约 {est_chars} 字，建议规划 {scene_count} 个分镜，每句口播 12~34 字、干脆有停顿感（hold 0.16~0.32s）。
3. 发音保真：展示字幕 text 里可以自然保留 `9.11`、`3.14`、`105.3%`；如果有容易被语音引擎读错的英文缩写或数字写法，可填在 `pronunciation_map` 或该句的 `spoken` 字段中。
4. 节点精确对齐：每条 cue 的 `match` 必须是该句实际读音文字中连续出现的子串！若无把握命中可少放节点。

可用的视觉组件（`component` 必须严格使用以下 6 个之一）与 Props 格式：
{_component_catalog_guide()}

可用手绘/纸笔音效（`transition_sfx`, `sfx_at_start`, `cue.sfx`）：
{", ".join(sorted(SUPPORTED_SFX))}

输出 JSON 顶层结构：
{{
  "title": "B站吸引点击的剧集主标题",
  "cover_headline": "16字以内的封面超大主标题",
  "cover_highlight": "cover_headline 中要加琥珀色荧光笔底纹的2-5个核心词",
  "cover_badge": "封面副标签（如 动画拆解 Attention）",
  "pronunciation_map": {{"可选专词": "读音"}},
  "scenes": [
    {{
      "id": "s01_hook",
      "component": "TitleRevealScene | ChatBugScene | AlgoStepBoardScene | ...",
      "chapter": "01 · 章节名",
      "title": "分镜抬头标题",
      "subtitle": "一句话副标题",
      "transition_sfx": "page_turn 或 null",
      "lead_in": 0.12,
      "tail_out": 0.26,
      "props": {{ ... 严格符合对应组件字段 ... }},
      "lines": [
        {{
          "id": "l1",
          "text": "展示与字幕文案",
          "spoken": null,
          "hold": 0.20,
          "cues": [
            {{"id": "与组件匹配的节点ID", "match": "本句text中出现的触发词", "sfx": "wood_tick"}}
          ]
        }}
      ]
    }}
  ]
}}"""


def generate_script_from_prompt(
    prompt: str,
    *,
    episode_id: str | None = None,
    episode_number: str = "02",
    series_title: str = "AI 黑盒手记",
    target_duration_sec: int = 60,
    speaker: str | None = None,
    tts_provider: str = "volc",
    speech_rate: int = 12,
    tts_context: str | None = None,
    llm_fn: LlmJsonFn | None = None,
) -> tuple[ExplainerScript, dict[str, Any]]:
    """Generate a validated, check-passing `ExplainerScript` directly from a user prompt."""
    clean_prompt = (prompt or "").strip()
    if len(clean_prompt) < 2:
        raise ValueError("请输入至少 2 个字符的视频提示词。")

    load_dotenv(ROOT / ".env", override=False)
    eff_provider = tts_provider if tts_provider in ("volc", "mlx") else "volc"
    eff_speaker = (speaker or "").strip() or (
        "Vivian" if eff_provider == "mlx" else "zh_female_tianmeixiaoyuan_uranus_bigtts"
    )
    eff_ctx = DEFAULT_TTS_CONTEXT if tts_context is None else tts_context
    ep_id = episode_id or _slugify_episode_id(clean_prompt, episode_number)

    caller = llm_fn or llm_client.complete_json
    messages: list[dict[str, str]] = [
        {"role": "system", "content": _build_system_prompt(target_duration_sec)},
        {
            "role": "user",
            "content": (
                f"系列名：{series_title}（第 {episode_number} 期）\n"
                f"用户需求提示词：{clean_prompt}\n"
                "请直接输出严格 JSON。"
            ),
        },
    ]

    last_err: Exception | None = None
    for attempt in range(2):
        raw_reply, _model = caller(messages, max_tokens=4096)
        try:
            obj = _extract_json_object(raw_reply)
            script = _sanitize_script_payload(
                obj,
                episode_id=ep_id,
                episode_number=episode_number,
                series_title=series_title,
                default_speaker=eff_speaker,
                tts_provider=eff_provider,
                speech_rate=speech_rate,
                tts_context=eff_ctx,
            )
            report = check_script(script)
            if report["ok"]:
                return script, report
            last_err = ValueError("；".join(report["errors"]))
        except Exception as exc:
            last_err = exc
        if attempt == 0:
            messages.append({"role": "assistant", "content": raw_reply})
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"上一次输出未通过静态校验：{last_err}。"
                        "请修正后重新输出完整严格的 JSON（确保组件名、props 和 cues.match 全部匹配）。"
                    ),
                }
            )
    raise RuntimeError(f"提示词生成脚本失败：{last_err}")


def revise_script_with_prompt(
    script: ExplainerScript,
    instruction: str,
    *,
    target_duration_sec: int | None = None,
    llm_fn: LlmJsonFn | None = None,
) -> tuple[ExplainerScript, dict[str, Any]]:
    """Revise an existing `ExplainerScript` according to natural-language instructions."""
    clean_inst = (instruction or "").strip()
    if len(clean_inst) < 2:
        raise ValueError("请输入修改指令。")

    load_dotenv(ROOT / ".env", override=False)
    caller = llm_fn or llm_client.complete_json
    dur_hint = (
        f"并尽量把总节奏调整至约 {target_duration_sec} 秒。"
        if target_duration_sec
        else "未提及改动的部分请保留高质量衔接。"
    )
    sys_msg = (
        "你是硬核科技科普动画剧本主笔。请根据修改指令改写下方已有剧本 JSON，"
        "严格保留相同的 JSON 结构（6 种已注册视觉组件："
        + ", ".join(REGISTERED_COMPONENTS.keys())
        + "；确保每条 cue.match 准确出现在对应台词中）。仅输出修改后的完整严格 JSON。"
    )
    user_msg = (
        f"修改指令：{clean_inst}\n{dur_hint}\n\n"
        f"当前剧本 JSON：\n{json.dumps(script.model_dump(), ensure_ascii=False, indent=2)}"
    )
    messages: list[dict[str, str]] = [
        {"role": "system", "content": sys_msg},
        {"role": "user", "content": user_msg},
    ]

    last_err: Exception | None = None
    for attempt in range(2):
        raw_reply, _ = caller(messages, max_tokens=4096)
        try:
            obj = _extract_json_object(raw_reply)
            updated = _sanitize_script_payload(
                obj,
                episode_id=script.episode_id,
                episode_number=script.episode_number,
                series_title=script.series_title,
                default_speaker=script.default_speaker,
                tts_provider=script.tts_provider,
                speech_rate=script.speech_rate,
                tts_context=script.tts_context,
                bgm_enabled=script.bgm_enabled,
                bgm_gain=script.bgm_gain,
            )
            report = check_script(updated)
            if report["ok"]:
                return updated, report
            last_err = ValueError("；".join(report["errors"]))
        except Exception as exc:
            last_err = exc
        if attempt == 0:
            messages.append({"role": "assistant", "content": raw_reply})
            messages.append(
                {
                    "role": "user",
                    "content": f"校验失败：{last_err}。请修复并仅输出完整严格 JSON。",
                }
            )
    raise RuntimeError(f"提示词改写脚本失败：{last_err}")
