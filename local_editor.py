"""Local editorial workspace for Hex2077 issues and their production assets."""

import base64
import fcntl
import hashlib
import json
import os
import plistlib
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import uuid
import wave
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx
import numpy as np
from dotenv import dotenv_values
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

import bilibili_publish
import llm_client
import media_utils
import model_hub
import sources_config
import tts_backends
import xnews
import youtube_publish
from bilibili_publish import (
    QR_LOGIN_MANAGER,
    BilibiliPublishConfig,
    BilibiliPublishError,
    BilibiliUploadRequest,
    bilibili_status,
    build_publish_payload,
    install_biliup,
    list_biliup_seasons_structured,
    load_publish_history,
    logout_biliup,
    renew_biliup_login,
    resolve_biliup_bin,
    resolve_cookies_path,
    save_bilibili_config,
)
from channels import (
    CHANNELS,
    DEFAULT_CHANNEL,
    CustomChannelCreate,
    CustomChannelUpdate,
    all_channels,
    channel_for_brief,
    channel_for_root,
    channel_metadata,
    create_custom_channel,
    delete_custom_channel,
    get_channel,
    is_builtin_channel,
    resolve_channels_config_path,
    update_custom_channel,
)
from digest import localize_section
from editorial import Brief, Script, generate_edition_titles, save_json
from explainer.web_api import build_explainer_router
from hexmedia import (
    ROOT,
    aligner_model_id,
    anchor_audio,
    en_tts_spec,
    resolve_hf_cache_dir,
    verify_film,
    voice_cache_name,
    zh_ref_audio_path,
    zh_ref_text,
    zh_tts_spec,
)
from job_progress import report
from llm_client import LLM_PRESETS, resolve_llm_config
from maintenance import cleanup_storage, disk_summary, resolve_cache_dir
from media_utils import resolve_ffmpeg
from pipeline_tasks import STAGES, TaskStore, read_worker_logs, sanitize_text
from program_audio import TURN_FILE, ProgramSettings, load_program
from video_targets import TARGETS, TargetId, daily_targets, full_target

WEB = ROOT / "editor_ui"
WEB_DIST = WEB / "dist"
ENV_FILE = ROOT / ".env"


def norm_lang(lang: str | None) -> Literal["zh", "en"]:
    return "en" if lang == "en" else "zh"


def script_path_for(folder: Path, lang: str = "zh") -> Path:
    return folder / ("script.en.json" if norm_lang(lang) == "en" else "script.json")


def draft_path_for(folder: Path, lang: str = "zh") -> Path:
    return folder / ".editor" / ("draft.en.json" if norm_lang(lang) == "en" else "draft.json")


def plan_path_for(folder: Path, lang: str = "zh") -> Path:
    return folder / ".editor" / ("plan.en.json" if norm_lang(lang) == "en" else "plan.json")


def titles_path_for(folder: Path, lang: str = "zh") -> Path:
    return folder / ".editor" / ("titles.en.json" if norm_lang(lang) == "en" else "titles.json")


def title_pack_digest(brief: Brief, script: Script, *, lang: str = "zh") -> str:
    ch = channel_for_brief(brief)
    target_lang = norm_lang(lang)
    lines = [
        f"{src.id}|{copy.section or src.section}|{copy.headline}|{copy.narration[0] if copy.narration else ''}"
        for src, copy in zip(brief.stories, script.stories, strict=True)
    ]
    payload = json.dumps(
        {
            "v": 1,
            "channel": ch.id,
            "date": str(brief.date),
            "lang": target_lang,
            "stories": lines,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def ensure_publish_titles(
    folder: Path,
    brief: Brief,
    script: Script,
    *,
    lang: str = "zh",
    refresh: bool = False,
    style_hint: str = "",
    best_effort: bool = False,
    report_progress: bool = False,
) -> dict | None:
    """Ensure publish titles/descriptions exist for the active stories, reusing fresh packs under a file lock."""
    target_lang = norm_lang(lang)
    hint = style_hint.strip()
    digest = title_pack_digest(brief, script, lang=target_lang)
    state_dir = folder / ".editor"
    state_dir.mkdir(parents=True, exist_ok=True)
    titles_path = titles_path_for(folder, target_lang)
    lock_path = state_dir / f".titles.{target_lang}.lock"

    with lock_path.open("a") as disk_lock:
        fcntl.flock(disk_lock, fcntl.LOCK_EX)
        previous: list[str] = []
        if titles_path.is_file():
            try:
                old = read(titles_path)
            except (OSError, ValueError):
                old = None
            if isinstance(old, dict) and old.get("titles"):
                old_hash = old.get("content_hash")
                is_fresh = not old_hash or old_hash == digest
                if not refresh and not hint and is_fresh:
                    return old
                previous = [
                    t.get("title", "")
                    for t in old.get("titles") or []
                    if isinstance(t, dict) and t.get("title")
                ]

        if report_progress:
            report("titles", "running")
        try:
            pack = generate_edition_titles(
                brief,
                script,
                previous=previous,
                style_hint=hint,
                lang=target_lang,
            )
        except Exception as exc:
            if best_effort:
                print(
                    f"自动生成发布标题与简介失败（不影响成片）：{sanitize_text(str(exc), max_len=200)}",
                    file=sys.stderr,
                    flush=True,
                )
                return None
            raise

        pack["generated_at"] = datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(
            timespec="seconds"
        )
        pack["content_hash"] = digest
        save_json(titles_path, pack)
        if best_effort:
            print(
                f"  已自动生成发布标题与简介（{'EN' if target_lang == 'en' else 'ZH'}）",
                flush=True,
            )
        if report_progress:
            report("titles", "done")
        return pack


def latest_render_path_for(folder: Path, target: TargetId) -> Path:
    return folder / ".editor" / "renders" / TARGETS[target].pointer


def read(path):
    return json.loads(path.read_bytes())


def editions(root):
    found = [
        f.parent
        for f in root.glob("????-??-??/*/brief.json")
        if re.fullmatch(r"[a-f0-9]{12}", f.parent.name)
        and ((f.parent / "script.json").is_file() or (f.parent / "script.en.json").is_file())
    ]
    return sorted(
        found,
        key=lambda p: (p.parent.name, (p / "brief.json").stat().st_mtime_ns),
        reverse=True,
    )


def load_plan(folder, default_order, lang: str = "zh"):
    plan_path = plan_path_for(folder, lang)
    raw = read(plan_path) if plan_path.is_file() else {}
    valid = set(default_order)
    titles = {
        k: v.strip()
        for k, v in (raw.get("titles") or {}).items()
        if k in valid and isinstance(v, str) and v.strip()
    }
    excluded = [sid for sid in (raw.get("excluded") or []) if sid in valid]
    seen = set()
    order = []
    for sid in raw.get("order") or []:
        if sid in valid and sid not in seen:
            order.append(sid)
            seen.add(sid)
    for sid in default_order:
        if sid not in seen:
            order.append(sid)
            seen.add(sid)
    return {"titles": titles, "excluded": list(dict.fromkeys(excluded)), "order": order}


def save_plan(folder, plan, default_order, lang: str = "zh"):
    plan_path = plan_path_for(folder, lang)
    cleaned = {
        "titles": plan.get("titles") or {},
        "excluded": plan.get("excluded") or [],
        "order": plan.get("order") or list(default_order),
    }
    is_default = (
        not cleaned["titles"]
        and not cleaned["excluded"]
        and cleaned["order"] == list(default_order)
    )
    if is_default:
        plan_path.unlink(missing_ok=True)
    else:
        save_json(plan_path, cleaned)


def apply_plan(brief, script, plan, *, drop_excluded=False):
    brief_map = {s.id: s for s in brief.stories}
    script_map = {s.id: s for s in script.stories}
    excluded = set(plan.get("excluded") or [])
    titles = plan.get("titles") or {}
    order = plan.get("order") or [s.id for s in brief.stories]
    ordered_ids = [
        sid for sid in order if sid in brief_map and sid in script_map and (not drop_excluded or sid not in excluded)
    ]
    if drop_excluded and not ordered_ids:
        raise ValueError("至少需要保留一条播报选题")
    new_brief = brief.model_copy(update={"stories": [brief_map[sid] for sid in ordered_ids]})
    new_stories = []
    for sid in ordered_ids:
        copy = script_map[sid].model_copy(deep=True)
        if sid in titles:
            copy.headline = titles[sid]
            copy.deck = titles[sid]
            if copy.highlights:
                copy.highlights = [titles[sid], *copy.highlights[1:]]
            for b in copy.beats:
                b.supertitle = titles[sid]
        new_stories.append(copy)
    new_script = script.model_copy(update={"stories": new_stories})
    return new_brief, new_script


def plan_extra_key(plan, default_order):
    excluded = sorted(plan.get("excluded") or [])
    order = plan.get("order") or list(default_order)
    if not excluded and order == list(default_order):
        return ""
    return hashlib.sha256(
        json.dumps({"excluded": excluded, "order": order}, sort_keys=True).encode()
    ).hexdigest()[:16]


def load_copy(folder, lang: str = "zh"):
    script = Script.model_validate_json(script_path_for(folder, lang).read_bytes())
    draft_path = draft_path_for(folder, lang)
    edits = read(draft_path) if draft_path.is_file() else {}
    for story in script.stories:
        if story.id in edits:
            story.narration = [edits[story.id]]
    return script, edits


def revision(script, plan=None, default_order=None, lang: str = "zh"):
    payload = script.model_dump_json().encode()
    if norm_lang(lang) == "en":
        payload = b"lang:en\0" + payload
    if plan and default_order is not None:
        extra = plan_extra_key(plan, default_order)
        if extra:
            payload += b"\0" + extra.encode()
    return hashlib.sha256(payload).hexdigest()[:24]


def snapshot_copy(folder, brief, lang, *, expected_version=None):
    """Persist the submitted text, titles, order, and exclusions for the queue and retries."""
    state_dir = folder / ".editor"
    state_dir.mkdir(exist_ok=True)
    with (state_dir / "draft.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        default_order = [s.id for s in brief.stories]
        script, _ = load_copy(folder, lang=lang)
        plan = load_plan(folder, default_order, lang=lang)
        _, script = apply_plan(brief, script.check_sources(brief), plan)
        version = revision(script, plan, default_order, lang=lang)
        if expected_version is not None and expected_version != version:
            raise ValueError("稿件已更新，请重新载入后操作")
        path = state_dir / "scripts" / (version + ".json")
        save_json(path, script.model_dump(mode="json"))
        save_json(path.with_suffix(".plan.json"), plan)
        return version


def delivery_info(folder, eid, target, program, inputs, *, channel: str = DEFAULT_CHANNEL):
    info = {"has_script": inputs is not None, "story_count": 0, "film": None}
    if inputs is None:
        return info
    brief, script, plan, order = inputs
    brief, script = apply_plan(brief, script, plan, drop_excluded=True)
    brief, _, _, key = target.render_inputs(brief, script, program, plan_extra_key(plan, order))
    info["story_count"] = len(brief.stories)
    latest = latest_render_path_for(folder, target.id)
    versions = [key]
    original = folder / "program.json"
    original_key = read(original).get("render_key") if original.is_file() else None
    if target.id == "bilibili" and original_key == key:
        versions.append("original")
    if latest.is_file():
        versions.append(read(latest).get("version"))
    if target.id == "bilibili":
        versions.append("original")
    suffix = f"?channel={channel}" if channel != DEFAULT_CHANNEL else ""
    for version in dict.fromkeys(versions):
        if not version or (version != "original" and not re.fullmatch(r"[a-f0-9]{24}", version)):
            continue
        if version == "original" and target.id != "bilibili":
            continue
        place = render_dir(folder, version)
        if not all((place / f).is_file() for f in ("quality.json", "chapters.json", "video.mp4")):
            continue
        quality = read(place / "quality.json")
        if quality.get("dimensions") != list(target.dimensions) or quality.get("target", target.id) != target.id:
            continue
        base = f"/media/{eid}/film/{version}"
        info["film"] = {
            "version": version,
            "url": base + "/video.mp4" + suffix,
            "srt_url": (base + "/captions.srt" + suffix) if (place / "captions.srt").is_file() else None,
            "cover_url": (base + "/cover.jpg" + suffix) if (place / "cover.jpg").is_file() else None,
            "current": (original_key if version == "original" else version) == key,
            "seconds": quality["duration_seconds"],
            "chapters": read(place / "chapters.json"),
        }
        break
    return info


def render_dir(folder, version):
    if version == "original":
        return folder
    if not re.fullmatch(r"[a-f0-9]{24}", version):
        raise HTTPException(404, "找不到成片")
    return folder / ".editor" / "renders" / version


@lru_cache(maxsize=128)
def waveform(path, modified):
    with wave.open(str(path)) as wav:
        values = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").astype(
            float
        )
        seconds = len(values) / wav.getframerate()
    bins = np.array(
        [np.sqrt(np.mean(b * b)) if len(b) else 0 for b in np.array_split(values, 160)]
    )
    peaks = np.minimum(1, bins / max(1, np.percentile(bins, 96)))
    return {"seconds": seconds, "peaks": peaks.round(3).tolist()}


def _format_env_value(value: str) -> str:
    if any(ch in value for ch in ("\r", "\n", "\x00")):
        raise ValueError("环境变量值不能包含换行符")
    if value == "":
        return ""
    if any(ch.isspace() or ch in ("#", '"', "'", "$", "`", "\\") for ch in value):
        if "'" not in value:
            return f"'{value}'"
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return value


def _update_env_file(
    env_path: Path, updates: dict[str, str], *, remove: set[str] | None = None
):
    resolved_env = Path(env_path).resolve()
    lock_dir = (
        (resolve_cache_dir(ROOT) / "run")
        if resolved_env.parent == ROOT.resolve()
        else resolved_env.parent
    )
    lock_dir.mkdir(parents=True, exist_ok=True)
    remove_keys = set(remove or ())
    with (lock_dir / ".env.lock").open("a") as env_lock:
        fcntl.flock(env_lock, fcntl.LOCK_EX)
        lines = resolved_env.read_text(encoding="utf-8").splitlines() if resolved_env.is_file() else []
        remaining = {k: v for k, v in updates.items() if k not in remove_keys}
        written: set[str] = set()
        out = []
        for line in lines:
            m = re.match(r"^\s*(export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=.*$", line)
            if m and m.group(2) in remove_keys:
                continue
            if m and m.group(2) in remaining:
                prefix = m.group(1) or ""
                key = m.group(2)
                val = remaining.pop(key)
                written.add(key)
                out.append(f"{prefix}{key}={_format_env_value(val)}")
            elif m and m.group(2) in written:
                continue
            else:
                out.append(line)
        for key, value in remaining.items():
            out.append(f"{key}={_format_env_value(value)}")
        resolved_env.parent.mkdir(parents=True, exist_ok=True)
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=resolved_env.parent, delete=False
            ) as f:
                tmp_path = Path(f.name)
                f.write("\n".join(out) + "\n")
            os.chmod(tmp_path, 0o600)
            tmp_path.replace(resolved_env)
            tmp_path = None
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)


class Edit(BaseModel):
    text: str = Field(min_length=1, max_length=420)
    previous: str
    title: str | None = Field(default=None, min_length=1, max_length=120)
    lang: Literal["zh", "en"] = "zh"


class PlanUpdate(BaseModel):
    excluded: list[str] | None = None
    order: list[str] | None = None
    lang: Literal["zh", "en"] = "zh"


class Task(BaseModel):
    kind: str
    edition: str = ""
    story: str = ""
    day: date | None = None
    version: str = ""
    lang: Literal["zh", "en", "both"] | None = None
    target: TargetId | None = None
    targets: list[TargetId] | None = Field(default=None, min_length=1, max_length=3)
    channel: str = DEFAULT_CHANNEL
    publish: dict | None = None


def _check_no_newlines(value: str | None) -> str | None:
    if value is not None and any(ch in value for ch in ("\r", "\n", "\x00")):
        raise ValueError("配置项不能包含换行符")
    return value


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    return _check_no_newlines(str(value)).strip()


def _clean_optional_url(
    value: str | None,
    *,
    label: str,
    allow_empty: bool = False,
    schemes: tuple[str, ...] = ("http://", "https://"),
) -> str | None:
    if value is None:
        return None
    text = _check_no_newlines(str(value)).strip().rstrip("/")
    if not text:
        if allow_empty:
            return ""
        raise ValueError(f"{label}不能为空")
    if not text.startswith(schemes):
        scheme_hint = " 或 ".join(schemes)
        raise ValueError(f"{label}必须以 {scheme_hint} 开头")
    return text


_CLEARABLE_ENV_FIELDS: tuple[tuple[str, str], ...] = (
    ("hf_endpoint", "HF_ENDPOINT"),
    ("hf_home", "HF_HOME"),
    ("zh_tts_model", "STUDIO_ZH_TTS_MODEL"),
    ("zh_tts_revision", "STUDIO_ZH_TTS_REVISION"),
    ("en_tts_model", "STUDIO_EN_TTS_MODEL"),
    ("en_tts_revision", "STUDIO_EN_TTS_REVISION"),
    ("aligner_model", "STUDIO_ALIGNER_MODEL"),
    ("zh_ref_audio", "STUDIO_ZH_REF_AUDIO"),
    ("zh_ref_text", "STUDIO_ZH_REF_TEXT"),
    ("tts_base_url", "STUDIO_TTS_BASE_URL"),
    ("tts_model", "STUDIO_TTS_MODEL"),
    ("tts_zh_voice", "STUDIO_TTS_ZH_VOICE"),
    ("tts_en_voice", "STUDIO_TTS_EN_VOICE"),
    ("tts_edge_zh_voice", "STUDIO_TTS_EDGE_ZH_VOICE"),
    ("tts_edge_en_voice", "STUDIO_TTS_EDGE_EN_VOICE"),
    ("volc_tts_resource_id", "VOLC_TTS_RESOURCE_ID"),
    ("volc_tts_endpoint", "VOLC_TTS_ENDPOINT"),
    ("tts_volc_zh_voice", "STUDIO_TTS_VOLC_ZH_VOICE"),
    ("tts_volc_en_voice", "STUDIO_TTS_VOLC_EN_VOICE"),
    ("tts_volc_context", "STUDIO_TTS_VOLC_CONTEXT"),
    ("youtube_client_id", "STUDIO_YOUTUBE_CLIENT_ID"),
    ("youtube_redirect_uri", "STUDIO_YOUTUBE_REDIRECT_URI"),
    ("ui_host", "STUDIO_UI_HOST"),
    ("allowed_hosts", "STUDIO_ALLOWED_HOSTS"),
    ("output_dir", "STUDIO_OUTPUT_DIR"),
    ("cache_dir", "STUDIO_CACHE_DIR"),
    ("sources_config", "STUDIO_SOURCES_CONFIG"),
    ("channels_config", "STUDIO_CHANNELS_CONFIG"),
    ("ffmpeg_bin", "OVD_FFMPEG_BIN"),
    ("ffprobe_bin", "OVD_FFPROBE_BIN"),
    ("biliup_bin", "BILIUP_BIN"),
    ("biliup_cookies", "BILIUP_COOKIES"),
    ("http_proxy", "HTTP_PROXY"),
    ("https_proxy", "HTTPS_PROXY"),
    ("no_proxy", "NO_PROXY"),
    ("x_accounts", "STUDIO_X_ACCOUNTS"),
)


class RuntimeSettingsUpdate(BaseModel):
    # Canonical multi-protocol LLM config
    llm_provider: Literal["openai", "anthropic", "gemini"] | None = None
    llm_base_url: str | None = Field(default=None, max_length=300)
    llm_api_key: str | None = Field(default=None, max_length=400)
    clear_llm_api_key: bool = False
    llm_model: str | None = Field(default=None, max_length=160)
    llm_reasoning_effort: Literal["low", "medium", "high", "off"] | None = None
    llm_max_tokens: int | None = Field(default=None, ge=1024, le=32768)

    # Backwards-compatible Magpie aliases
    magpie_base_url: str | None = Field(default=None, max_length=300)
    magpie_api_key: str | None = Field(default=None, max_length=400)
    magpie_model: str | None = Field(default=None, max_length=160)
    magpie_reasoning_effort: Literal["low", "medium", "high", "off"] | None = None

    # HuggingFace / TTS Backend / Aligner / Voice Reference
    hf_endpoint: str | None = Field(default=None, max_length=300)
    hf_home: str | None = Field(default=None, max_length=400)
    zh_tts_model: str | None = Field(default=None, max_length=240)
    zh_tts_revision: str | None = Field(default=None, max_length=120)
    en_tts_model: str | None = Field(default=None, max_length=240)
    en_tts_revision: str | None = Field(default=None, max_length=120)
    aligner_model: str | None = Field(default=None, max_length=240)
    zh_ref_audio: str | None = Field(default=None, max_length=400)
    zh_ref_text: str | None = Field(default=None, max_length=500)
    tts_provider: Literal["mlx", "volc", "openai", "edge", "http"] | None = None
    tts_base_url: str | None = Field(default=None, max_length=300)
    tts_api_key: str | None = Field(default=None, max_length=400)
    clear_tts_api_key: bool = False
    tts_model: str | None = Field(default=None, max_length=160)
    tts_zh_voice: str | None = Field(default=None, max_length=120)
    tts_en_voice: str | None = Field(default=None, max_length=120)
    tts_edge_zh_voice: str | None = Field(default=None, max_length=120)
    tts_edge_en_voice: str | None = Field(default=None, max_length=120)
    volc_tts_api_key: str | None = Field(default=None, max_length=400)
    clear_volc_tts_api_key: bool = False
    volc_tts_resource_id: str | None = Field(default=None, max_length=120)
    volc_tts_endpoint: str | None = Field(default=None, max_length=300)
    tts_volc_zh_voice: str | None = Field(default=None, max_length=120)
    tts_volc_en_voice: str | None = Field(default=None, max_length=120)
    tts_volc_speech_rate: int | None = Field(default=None, ge=-50, le=100)
    tts_volc_context: str | None = Field(default=None, max_length=500)

    # Paths & External Binaries & UI Network
    output_dir: str | None = Field(default=None, max_length=400)
    cache_dir: str | None = Field(default=None, max_length=400)
    sources_config: str | None = Field(default=None, max_length=400)
    channels_config: str | None = Field(default=None, max_length=400)
    ffmpeg_bin: str | None = Field(default=None, max_length=400)
    ffprobe_bin: str | None = Field(default=None, max_length=400)
    biliup_bin: str | None = Field(default=None, max_length=400)
    biliup_cookies: str | None = Field(default=None, max_length=400)
    ui_host: str | None = Field(default=None, max_length=120)
    ui_port: int | None = Field(default=None, ge=1024, le=65535)
    allowed_hosts: str | None = Field(default=None, max_length=400)

    # YouTube OAuth
    youtube_client_id: str | None = Field(default=None, max_length=240)
    youtube_client_secret: str | None = Field(default=None, max_length=400)
    clear_youtube_client_secret: bool = False
    youtube_redirect_uri: str | None = Field(default=None, max_length=300)

    # Render, Capture & Worker
    video_encoder: Literal["auto", "videotoolbox", "libx264"] | None = None
    vt_quality: int | None = Field(default=None, ge=30, le=100)
    capture_skip_hosts: str | None = Field(default=None, max_length=400)
    capture_timeout_ms: int | None = Field(default=None, ge=3000, le=120000)
    worker_idle_seconds: int | None = Field(default=None, ge=0, le=3600)
    task_timeout_seconds: int | None = Field(default=None, ge=60, le=14400)

    # Proxy, Sources, Leaderboards & X/Twitter API
    http_proxy: str | None = Field(default=None, max_length=300)
    https_proxy: str | None = Field(default=None, max_length=300)
    no_proxy: str | None = Field(default=None, max_length=400)
    x_provider: Literal["auto", "official", "twitterapi-io"] | None = None
    x_bearer_token: str | None = Field(default=None, max_length=400)
    clear_x_bearer_token: bool = False
    twitterapi_io_key: str | None = Field(default=None, max_length=400)
    clear_twitterapi_io_key: bool = False
    x_accounts: str | None = Field(default=None, max_length=600)
    github_token: str | None = Field(default=None, max_length=400)
    clear_github_token: bool = False
    openrouter_api_key: str | None = Field(default=None, max_length=400)
    clear_openrouter_api_key: bool = False
    artificial_analysis_api_key: str | None = Field(default=None, max_length=400)
    clear_artificial_analysis_api_key: bool = False

    @field_validator("magpie_model", "llm_model", mode="before")
    @classmethod
    def _validate_model(cls, value):
        if value is None:
            return None
        text = _check_no_newlines(str(value)).strip()
        if not text:
            raise ValueError("写稿模型名称不能为空")
        return text

    @field_validator("magpie_base_url", "llm_base_url", mode="before")
    @classmethod
    def _validate_base_url(cls, value):
        return _clean_optional_url(value, label="LLM 网关地址", allow_empty=False)

    @field_validator("hf_endpoint", "tts_base_url", "volc_tts_endpoint", "youtube_redirect_uri", mode="before")
    @classmethod
    def _validate_hf_or_tts_endpoint(cls, value):
        return _clean_optional_url(value, label="服务或镜像地址", allow_empty=True)

    @field_validator("http_proxy", "https_proxy", mode="before")
    @classmethod
    def _validate_proxy_url(cls, value):
        return _clean_optional_url(
            value,
            label="网络代理地址",
            allow_empty=True,
            schemes=("http://", "https://", "socks5://", "socks5h://", "socks4://"),
        )

    @field_validator(
        "magpie_api_key",
        "llm_api_key",
        "tts_api_key",
        "volc_tts_api_key",
        "youtube_client_secret",
        "x_bearer_token",
        "twitterapi_io_key",
        "github_token",
        "openrouter_api_key",
        "artificial_analysis_api_key",
        mode="before",
    )
    @classmethod
    def _validate_secret_key(cls, value):
        if value is None:
            return None
        text = _check_no_newlines(str(value)).strip()
        return text or None

    @field_validator(
        "hf_home",
        "zh_tts_model",
        "zh_tts_revision",
        "en_tts_model",
        "en_tts_revision",
        "aligner_model",
        "zh_ref_audio",
        "zh_ref_text",
        "tts_model",
        "tts_zh_voice",
        "tts_en_voice",
        "tts_edge_zh_voice",
        "tts_edge_en_voice",
        "volc_tts_resource_id",
        "tts_volc_zh_voice",
        "tts_volc_en_voice",
        "tts_volc_context",
        "youtube_client_id",
        "ui_host",
        "allowed_hosts",
        "output_dir",
        "cache_dir",
        "sources_config",
        "channels_config",
        "ffmpeg_bin",
        "ffprobe_bin",
        "biliup_bin",
        "biliup_cookies",
        "no_proxy",
        mode="before",
    )
    @classmethod
    def _validate_optional_text_fields(cls, value):
        return _clean_optional_text(value)

    @field_validator("x_accounts", mode="before")
    @classmethod
    def _validate_x_accounts(cls, value):
        if value is None:
            return None
        text = _check_no_newlines(str(value)).strip()
        if not text:
            return ""
        accounts = []
        for raw in re.split(r"[,，\s]+", text):
            handle = raw.strip().lstrip("@")
            if not handle:
                continue
            if "#" in handle or any(ch.isspace() for ch in handle):
                raise ValueError("X 观察账号名不能包含空格或 #")
            accounts.append(handle)
        return ", ".join(dict.fromkeys(accounts))

    @field_validator("capture_skip_hosts", mode="before")
    @classmethod
    def _validate_skip_hosts(cls, value):
        if value is None:
            return None
        text = _check_no_newlines(str(value)).strip()
        if not text:
            return ""
        hosts = []
        for raw in re.split(r"[,，]+", text):
            token = raw.strip()
            if not token:
                continue
            if any(ch.isspace() or ch == "#" for ch in token):
                raise ValueError("截图跳过域名不能包含空格或 #")
            hosts.append(token)
        return ", ".join(dict.fromkeys(hosts))


class MagpieTestRequest(BaseModel):
    provider: Literal["openai", "anthropic", "gemini"] | None = None
    model: str | None = Field(default=None, max_length=160)
    base_url: str | None = Field(default=None, max_length=300)
    api_key: str | None = Field(default=None, max_length=400)

    @field_validator("model", "api_key", mode="before")
    @classmethod
    def _clean_optional_text(cls, value):
        if value is None:
            return None
        text = _check_no_newlines(str(value)).strip()
        return text or None

    @field_validator("base_url", mode="before")
    @classmethod
    def _clean_base_url(cls, value):
        if value is None:
            return None
        text = _check_no_newlines(str(value)).strip().rstrip("/")
        if not text:
            return None
        if not text.startswith(("http://", "https://")):
            raise ValueError("LLM 网关地址必须以 http:// 或 https:// 开头")
        return text


class ModelDownloadRequest(BaseModel):
    target_id: Literal["zh_tts", "en_tts", "aligner", "all_required", "all"] = "all_required"


class TTSTestRequest(BaseModel):
    provider: Literal["mlx", "volc", "openai", "edge", "http"] | None = None
    base_url: str | None = Field(default=None, max_length=300)
    api_key: str | None = Field(default=None, max_length=400)
    model: str | None = Field(default=None, max_length=160)
    zh_voice: str | None = Field(default=None, max_length=120)
    edge_zh_voice: str | None = Field(default=None, max_length=120)
    volc_resource_id: str | None = Field(default=None, max_length=120)
    volc_zh_voice: str | None = Field(default=None, max_length=120)
    volc_speech_rate: int | None = Field(default=None, ge=-50, le=100)
    volc_context: str | None = Field(default=None, max_length=500)

    @field_validator("base_url", mode="before")
    @classmethod
    def _clean_tts_base_url(cls, value):
        if value is None:
            return None
        text = _check_no_newlines(str(value)).strip().rstrip("/")
        if not text:
            return None
        if not text.startswith(("http://", "https://")):
            raise ValueError("TTS 接口地址必须以 http:// 或 https:// 开头")
        return text

    @field_validator(
        "api_key",
        "model",
        "zh_voice",
        "edge_zh_voice",
        "volc_resource_id",
        "volc_zh_voice",
        mode="before",
    )
    @classmethod
    def _clean_tts_opt_text(cls, value):
        if value is None:
            return None
        text = _check_no_newlines(str(value)).strip()
        return text or None

    @field_validator("volc_context", mode="before")
    @classmethod
    def _clean_volc_ctx(cls, value):
        return _clean_optional_text(value)


class RefAudioUploadRequest(BaseModel):
    filename: str = Field(default="reference.wav", min_length=1, max_length=160)
    data_base64: str = Field(min_length=8, max_length=15_000_000)

    @field_validator("filename", mode="before")
    @classmethod
    def _clean_filename(cls, value):
        text = _check_no_newlines(str(value or "reference.wav")).strip()
        return Path(text).name or "reference.wav"


class ScheduleInstallRequest(BaseModel):
    channel: str = DEFAULT_CHANNEL
    hour: int = Field(default=9, ge=0, le=23)
    minute: int = Field(default=30, ge=0, le=59)
    mode: Literal["prepare", "daily"] = "prepare"


class ScheduleChannelRequest(BaseModel):
    channel: str = DEFAULT_CHANNEL


class CleanupRequest(BaseModel):
    keep_renders: int = Field(default=2, ge=1, le=20)
    prune_audio: bool = True


class TitleGenerateRequest(BaseModel):
    refresh: bool = False
    style_hint: str = Field(default="", max_length=100)
    lang: Literal["zh", "en"] = "zh"


class TitleSelectRequest(BaseModel):
    selected: str | None = Field(default=None, min_length=1, max_length=120)
    description_long: str | None = Field(default=None, max_length=2600)
    description_short: str | None = Field(default=None, max_length=700)
    lang: Literal["zh", "en"] = "zh"


def resolve_allowed_hosts() -> list[str]:
    """Resolve TrustedHostMiddleware allowed hosts from defaults and STUDIO_ALLOWED_HOSTS."""
    base = ["localhost", "127.0.0.1", "testserver"]
    raw = os.getenv("STUDIO_ALLOWED_HOSTS", "").strip()
    if not raw:
        return base
    extra = [part.strip() for part in raw.split(",") if part.strip()]
    if "*" in extra:
        return ["*"]
    seen = set(base)
    for host in extra:
        if host not in seen:
            base.append(host)
            seen.add(host)
    return base


def create_app(
    root,
    *,
    channel_roots: dict[str, Path] | None = None,
    env_file: Path | None = None,
    explainer_episodes_dir: Path | None = None,
    explainer_output_dir: Path | None = None,
):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    default_ch = channel_for_root(root)
    if channel_roots is not None:
        roots = {cid: Path(p).resolve() for cid, p in channel_roots.items()}
        roots.setdefault(default_ch.id, root)
    else:
        roots = {default_ch.id: root}
        for cid, ch_obj in CHANNELS.items():
            if cid in roots:
                continue
            if root.name == default_ch.storage_subdir:
                roots[cid] = (root.parent / ch_obj.storage_subdir).resolve()
            else:
                roots[cid] = (root / ".channels" / cid).resolve()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=resolve_allowed_hosts()
    )
    lock = threading.RLock()

    def _active_env_file() -> Path:
        return Path(env_file) if env_file is not None else ENV_FILE

    def _env_sig(path: Path) -> tuple[int, int] | None:
        try:
            st = path.stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    init_env = _active_env_file()
    env_state: dict = {
        "path": init_env,
        "sig": _env_sig(init_env),
        "keys": set(dotenv_values(init_env).keys()) if init_env.is_file() else set(),
        "restart_required": False,
    }

    def root_for_channel(cid: str) -> Path:
        if cid in roots:
            return roots[cid]
        ch_obj = get_channel(cid)
        if root.name == default_ch.storage_subdir:
            p = (root.parent / ch_obj.storage_subdir).resolve()
        else:
            p = (root / ".channels" / ch_obj.id).resolve()
        roots[cid] = p
        return p

    def all_channel_roots_map() -> dict[str, Path]:
        return {cid: root_for_channel(cid) for cid in all_channels()}

    def _sync_auto_hf_hub_cache() -> None:
        if (
            os.getenv("STUDIO_HF_HUB_CACHE_AUTO", "").strip() == "1"
            and "HF_HUB_CACHE" not in env_state["keys"]
            and "HUGGINGFACE_HUB_CACHE" not in env_state["keys"]
        ):
            hub = str(resolve_hf_cache_dir())
            os.environ["HF_HUB_CACHE"] = hub
            os.environ["HUGGINGFACE_HUB_CACHE"] = hub

    def _reload_env_if_changed() -> None:
        path = _active_env_file()
        sig = _env_sig(path)
        with lock:
            same_path = path == env_state["path"]
            if same_path and sig == env_state["sig"]:
                return
            new_vals = dotenv_values(path) if path.is_file() else {}
            if same_path:
                for removed_k in env_state["keys"] - set(new_vals.keys()):
                    os.environ.pop(removed_k, None)
            for k, v in new_vals.items():
                if v is not None:
                    os.environ[k] = v
            env_state["path"] = path
            env_state["sig"] = sig
            env_state["keys"] = set(new_vals.keys())
            _sync_auto_hf_hub_cache()

    stores: dict[str, TaskStore] = {default_ch.id: TaskStore(roots[default_ch.id])}
    stores[default_ch.id].recover_if_needed()
    for cid, ch_root in list(roots.items()):
        if cid not in stores and (ch_root / ".tasks" / "history.sqlite3").is_file():
            stores[cid] = TaskStore(ch_root)
            stores[cid].recover_if_needed()

    def ctx(channel: str | None = None):
        try:
            ch_obj = get_channel(channel or DEFAULT_CHANNEL)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        ch_root = root_for_channel(ch_obj.id)
        ch_root.mkdir(parents=True, exist_ok=True)
        with lock:
            if ch_obj.id not in stores:
                stores[ch_obj.id] = TaskStore(ch_root)
                stores[ch_obj.id].recover_if_needed()
            ch_store = stores[ch_obj.id]
        return ch_obj, ch_root, ch_store

    def media_suffix(ch_obj):
        return f"?channel={ch_obj.id}" if ch_obj.id != DEFAULT_CHANNEL else ""

    def channel_active_counts() -> dict[str, int]:
        counts: dict[str, int] = {}
        with lock:
            for cid in all_channels():
                store = stores.get(cid)
                if store is None:
                    ch_root = root_for_channel(cid)
                    if (ch_root / ".tasks" / "history.sqlite3").is_file():
                        store = TaskStore(ch_root)
                        store.recover_if_needed()
                        stores[cid] = store
                if store is not None:
                    n = sum(
                        1
                        for t in store.history()
                        if t.get("state") in ("running", "queued")
                    )
                    if n:
                        counts[cid] = n
        return counts

    @app.middleware("http")
    async def local_writes(request: Request, call_next):
        if (
            request.method not in ("GET", "HEAD")
            and request.headers.get("X-Editor") != "studio"
        ):
            return JSONResponse({"detail": "请从本地编辑室操作"}, status_code=403)
        response = await call_next(request)
        if request.url.path in ("/", "/index.html", "/logo.svg"):
            response.headers["Cache-Control"] = "no-cache"
        elif request.url.path.startswith("/assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    def folder_for(ch_root: Path, eid: str):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}_[a-f0-9]{12}", eid):
            raise HTTPException(404, "找不到这一期")
        day, key = eid.split("_")
        folder = ch_root / day / key
        if not (folder / "brief.json").is_file():
            raise HTTPException(404, "本期素材尚未就绪")
        return folder

    @app.get("/api/library")
    def library(channel: str | None = None):
        ch_obj, ch_root, ch_store = ctx(channel or default_ch.id)
        with lock:
            return {
                "channel": ch_obj.id,
                "default_channel": default_ch.id,
                "channels": [channel_metadata(c) for c in all_channels().values()],
                "channel_active": channel_active_counts(),
                "editions": [
                    {"id": p.parent.name + "_" + p.name, "date": p.parent.name}
                    for p in editions(ch_root)
                ],
                "job": current_job(ch_store),
                "today": datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat(),
                "targets": [
                    {"id": p.id, "label": p.label, "lang": p.lang, "aspect": p.aspect,
                     "dimensions": p.dimensions, "story_limit": p.story_limit}
                    for p in TARGETS.values()
                ],
            }

    @app.get("/api/edition/{eid}")
    def edition(eid: str, lang: str = "zh", channel: str = DEFAULT_CHANNEL):
        target_lang = norm_lang(lang)
        ch_obj, ch_root, _ = ctx(channel)
        folder = folder_for(ch_root, eid)
        raw_brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
        brief_ch = channel_for_brief(raw_brief)
        available_langs = [
            code
            for code in ("zh", "en")
            if script_path_for(folder, code).is_file()
        ]
        program = load_program(ch_root, channel=ch_obj.id)
        base = f"/media/{eid}"
        suffix = media_suffix(ch_obj)
        default_order = [s.id for s in raw_brief.stories]
        copies = {}
        publishes = {}
        publish_digests = {}
        for code in available_langs:
            script, edits = load_copy(folder, lang=code)
            plan = load_plan(folder, default_order, lang=code)
            checked = script.check_sources(raw_brief)
            copies[code] = (checked, edits, plan)
            titles = titles_path_for(folder, code)
            if titles.is_file():
                try:
                    publishes[code] = read(titles)
                except (OSError, ValueError):
                    publishes[code] = None
            else:
                publishes[code] = None
            try:
                active_brief, active_script = apply_plan(
                    raw_brief, checked, plan, drop_excluded=True
                )
                publish_digests[code] = title_pack_digest(
                    active_brief, active_script, lang=code
                )
            except ValueError:
                publish_digests[code] = ""
        deliveries = {}
        for key, target in TARGETS.items():
            content = copies.get(target.lang)
            inputs = (raw_brief, content[0], content[2], default_order) if content else None
            deliveries[key] = delivery_info(
                folder, eid, target, program, inputs, channel=ch_obj.id
            )
            if target.story_limit is None:
                pack = publishes.get(target.lang)
                deliveries[key]["publish"] = pack
                digest = publish_digests.get(target.lang, "")
                deliveries[key]["publish_stale"] = bool(
                    isinstance(pack, dict)
                    and pack.get("content_hash")
                    and digest
                    and pack.get("content_hash") != digest
                )
            if key == "bilibili":
                bili_history = load_publish_history(folder)
                deliveries[key]["published"] = bili_history[0] if bili_history else None
                deliveries[key]["publish_history"] = bili_history[:10]
            elif key == "youtube" and (rendered := deliveries[key].get("film")):
                try:
                    deliveries[key]["published"] = youtube_publish.get_receipt(folder, rendered["version"])
                except youtube_publish.YouTubePublishError as exc:
                    deliveries[key]["publish_error"] = str(exc)

        def evidence_items(s):
            items = (
                [
                    {
                        "label": s.image_credit or "原文截图",
                        "image": f"{base}/evidence/{s.id}/main{suffix}",
                        "url": str(s.evidence_page or s.url),
                    }
                ]
                if s.evidence_image
                else []
            )
            if s.supporting_image and raw_brief.digest_url:
                items.append(
                    {
                        "label": "日报摘录",
                        "image": f"{base}/evidence/{s.id}/digest{suffix}",
                        "url": str(raw_brief.digest_url),
                    }
                )
            return items

        source_desc = (
            str(raw_brief.digest_url)
            if raw_brief.digest_url
            else brief_ch.source_label_zh
        )
        coverage_data = None
        cov_file = folder / "coverage.json"
        if cov_file.is_file():
            try:
                raw_cov = read(cov_file)
                srcs = raw_cov.get("sources") if isinstance(raw_cov, dict) else None
                if isinstance(srcs, list) and srcs:
                    ok_count = sum(
                        1
                        for item in srcs
                        if isinstance(item, dict) and item.get("state") == "ok"
                    )
                    coverage_data = {
                        "total": len(srcs),
                        "ok": ok_count,
                        "failed": len(srcs) - ok_count,
                        "sources": srcs,
                    }
            except (OSError, ValueError):
                coverage_data = None

        if not script_path_for(folder, target_lang).is_file():
            preview_rows = [
                {
                    "id": s.id,
                    "title": s.topic,
                    "topic": s.topic,
                    "section": (
                        localize_section(s.section, target_lang, channel=brief_ch.id)
                        if target_lang == "en"
                        else s.section
                    ),
                    "text": "",
                    "edited": False,
                    "excluded": False,
                    "source": s.source,
                    "source_url": str(s.url),
                    "audio": None,
                    "evidence": evidence_items(s),
                }
                for s in raw_brief.stories
            ]
            return {
                "id": eid,
                "channel": ch_obj.id,
                "channel_info": channel_metadata(ch_obj),
                "lang": target_lang,
                "available_langs": available_langs,
                "has_script": False,
                "en_voice": program.en_voice,
                "date": str(raw_brief.date),
                "source": source_desc,
                "coverage": coverage_data,
                "stories": preview_rows,
                "version": "",
                "film": None,
                "publish": None,
                "deliveries": deliveries,
            }

        raw_script, edits, plan = copies[target_lang]
        excluded_set = set(plan["excluded"])
        brief, script = apply_plan(raw_brief, raw_script, plan, drop_excluded=False)
        rows = []
        for s, c in zip(brief.stories, script.stories, strict=True):
            text = c.narration[0]
            name = voice_cache_name(
                text,
                lang=target_lang,
                voice=program.en_voice if target_lang == "en" else None,
            )
            ready = (ch_root / ".audio" / name).is_file()
            rows.append(
                {
                    "id": s.id,
                    "title": c.headline,
                    "topic": s.topic,
                    "section": (
                        (c.section or localize_section(s.section, "en", channel=brief_ch.id))
                        if target_lang == "en"
                        else s.section
                    ),
                    "text": text,
                    "edited": s.id in edits or s.id in plan["titles"],
                    "excluded": s.id in excluded_set,
                    "source": (c.source_label or s.source) if target_lang == "en" else s.source,
                    "source_url": str(s.url),
                    "audio": f"{base}/audio/{name}{suffix}" if ready else None,
                    "evidence": evidence_items(s),
                }
            )
        key = revision(script, plan, default_order, lang=target_lang)
        delivery = deliveries[full_target(target_lang)]
        return {
            "id": eid,
            "channel": ch_obj.id,
            "channel_info": channel_metadata(ch_obj),
            "lang": target_lang,
            "available_langs": available_langs,
            "has_script": True,
            "en_voice": program.en_voice,
            "date": str(brief.date),
            "source": source_desc,
            "coverage": coverage_data,
            "stories": rows,
            "version": key,
            "film": delivery["film"],
            "publish": delivery["publish"],
            "deliveries": deliveries,
        }

    @app.post("/api/edition/{eid}/titles")
    def create_titles(
        eid: str,
        body: TitleGenerateRequest | None = None,
        channel: str = DEFAULT_CHANNEL,
    ):
        _, ch_root, _ = ctx(channel)
        folder = folder_for(ch_root, eid)
        req = body or TitleGenerateRequest()
        target_lang = norm_lang(req.lang)
        if not script_path_for(folder, target_lang).is_file():
            raise HTTPException(404, "请先生成该语言版本的口播稿")
        raw_brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
        raw_script, _ = load_copy(folder, lang=target_lang)
        default_order = [s.id for s in raw_brief.stories]
        plan = load_plan(folder, default_order, lang=target_lang)
        try:
            active_brief, active_script = apply_plan(
                raw_brief, raw_script, plan, drop_excluded=True
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        try:
            return ensure_publish_titles(
                folder,
                active_brief,
                active_script,
                lang=target_lang,
                refresh=req.refresh,
                style_hint=req.style_hint,
            )
        except Exception as exc:
            raise HTTPException(
                502,
                "标题生成失败：" + sanitize_text(str(exc), max_len=160),
            ) from exc

    @app.put("/api/edition/{eid}/titles")
    def select_title(eid: str, body: TitleSelectRequest, channel: str = DEFAULT_CHANNEL):
        _, ch_root, _ = ctx(channel)
        folder = folder_for(ch_root, eid)
        target_lang = norm_lang(body.lang)
        state_dir = folder / ".editor"
        state_dir.mkdir(parents=True, exist_ok=True)
        titles_path = titles_path_for(folder, target_lang)
        with (state_dir / f".titles.{target_lang}.lock").open("a") as disk_lock:
            fcntl.flock(disk_lock, fcntl.LOCK_EX)
            data = (
                read(titles_path)
                if titles_path.is_file()
                else {"lang": target_lang, "titles": [], "tags": [], "description_long": "", "description_short": "", "summary": ""}
            )
            if body.selected is not None:
                data["selected"] = body.selected.strip()
            if body.description_long is not None:
                data["description_long"] = body.description_long.strip()
            if body.description_short is not None:
                data["description_short"] = body.description_short.strip()
                data["summary"] = data["description_short"]
            save_json(titles_path, data)
            return data

    @app.put("/api/edition/{eid}/plan")
    def update_plan(eid: str, body: PlanUpdate, channel: str = DEFAULT_CHANNEL):
        _, ch_root, _ = ctx(channel)
        folder = folder_for(ch_root, eid)
        target_lang = norm_lang(body.lang)
        state_dir = folder / ".editor"
        state_dir.mkdir(exist_ok=True)
        with lock, (state_dir / "draft.lock").open("a") as disk_lock:
            fcntl.flock(disk_lock, fcntl.LOCK_EX)
            raw_brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
            default_order = [s.id for s in raw_brief.stories]
            valid = set(default_order)
            plan = load_plan(folder, default_order, lang=target_lang)
            if body.excluded is not None:
                excluded = [sid for sid in dict.fromkeys(body.excluded) if sid in valid]
                if len(excluded) >= len(default_order):
                    raise HTTPException(422, "至少需要保留一条播报选题")
                plan["excluded"] = excluded
            if body.order is not None:
                seen = set()
                ordered = []
                for sid in body.order:
                    if sid in valid and sid not in seen:
                        ordered.append(sid)
                        seen.add(sid)
                for sid in default_order:
                    if sid not in seen:
                        ordered.append(sid)
                plan["order"] = ordered
            save_plan(folder, plan, default_order, lang=target_lang)
        return {"ok": True}

    @app.put("/api/edition/{eid}/{sid}")
    def edit(eid: str, sid: str, body: Edit, channel: str = DEFAULT_CHANNEL):
        _, ch_root, _ = ctx(channel)
        folder = folder_for(ch_root, eid)
        target_lang = norm_lang(body.lang)
        text = body.text.strip()
        if not text:
            raise HTTPException(422, "口播稿不能为空")
        max_text = 400 if target_lang == "en" else 92
        max_title = 100 if target_lang == "en" else 38
        if len(text) > max_text:
            raise HTTPException(422, f"口播稿不能超过 {max_text} 字符")
        if body.title is not None and len(body.title.strip()) > max_title:
            raise HTTPException(422, f"画面标题不能超过 {max_title} 字符")
        if not script_path_for(folder, target_lang).is_file():
            raise HTTPException(404, "尚未生成该语言的口播稿")
        state_dir = folder / ".editor"
        state_dir.mkdir(exist_ok=True)
        with lock, (state_dir / "draft.lock").open("a") as disk_lock:
            fcntl.flock(disk_lock, fcntl.LOCK_EX)
            raw_brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
            default_order = [s.id for s in raw_brief.stories]
            script, edits = load_copy(folder, lang=target_lang)
            story = next((s for s in script.stories if s.id == sid), None)
            if not story:
                raise HTTPException(404, "找不到选题")
            if story.narration[0] != body.previous and story.narration[0] != text:
                raise HTTPException(409, "这条稿件已在其他窗口更新，请重新载入后核对")
            original = next(
                s for s in read(script_path_for(folder, target_lang))["stories"] if s["id"] == sid
            )
            if text == original["narration"][0]:
                edits.pop(sid, None)
            else:
                edits[sid] = text
            save_json(draft_path_for(folder, target_lang), edits)
            if body.title is not None:
                title = body.title.strip()
                if not title:
                    raise HTTPException(422, "标题不能为空")
                plan = load_plan(folder, default_order, lang=target_lang)
                if title == original["headline"]:
                    plan["titles"].pop(sid, None)
                else:
                    plan["titles"][sid] = title
                save_plan(folder, plan, default_order, lang=target_lang)
        return {"ok": True}

    @app.get("/media/{eid}/evidence/{sid}/{kind}")
    def evidence(eid: str, sid: str, kind: str, channel: str = DEFAULT_CHANNEL):
        _, ch_root, _ = ctx(channel)
        folder = folder_for(ch_root, eid)
        for s in read(folder / "brief.json")["stories"]:
            if s["id"] == sid:
                image = s.get(
                    {"main": "evidence_image", "digest": "supporting_image"}.get(
                        kind, ""
                    )
                )
                if image:
                    path = (folder / image).resolve()
                    if path.is_relative_to(folder) and path.is_file():
                        return FileResponse(path)
        raise HTTPException(404, "找不到截图")

    @app.get("/media/{eid}/audio/{name}")
    def audio(eid: str, name: str, peaks: bool = False, channel: str = DEFAULT_CHANNEL):
        _, ch_root, _ = ctx(channel)
        folder_for(ch_root, eid)
        if not re.fullmatch(r"[0-9a-f]{64}\.wav", name):
            raise HTTPException(404, "找不到配音")
        path = ch_root / ".audio" / name
        if not path.is_file():
            raise HTTPException(404, "当前稿件还没有配音")
        if peaks:
            return waveform(path, path.stat().st_mtime_ns)
        return FileResponse(path, media_type="audio/wav")

    @app.get("/media/{eid}/film/{version}/{asset}")
    def film(eid: str, version: str, asset: str, channel: str = DEFAULT_CHANNEL):
        if asset not in ("video.mp4", "captions.srt", "cover.jpg"):
            raise HTTPException(404)
        _, ch_root, _ = ctx(channel)
        place = render_dir(folder_for(ch_root, eid), version)
        if not (place / asset).is_file():
            raise HTTPException(404, "成片尚未生成")
        return FileResponse(place / asset)

    def current_job(ch_store):
        tasks = ch_store.history()
        return next(
            (t for t in tasks if t["state"] == "running"), tasks[0] if tasks else {}
        )

    def submit(payload, retry_of=None, *, channel: str = DEFAULT_CHANNEL):
        if payload["kind"] not in STAGES:
            raise ValueError("此任务类型已停用，无法重试")
        ch_obj, ch_root, ch_store = ctx(channel)
        if ch_obj.id != DEFAULT_CHANNEL and "channel" not in payload:
            payload = {**payload, "channel": ch_obj.id}
        if payload["kind"] in ("daily", "render", "voice", "voice_all") and "program" not in payload:
            payload = {**payload, "program": load_program(ch_root, channel=ch_obj.id).model_dump()}
        task = ch_store.enqueue(payload, retry_of)
        ch_store.wake()
        return task

    def youtube_preview(folder, eid, version, ch_obj, ch_root):
        if not script_path_for(folder, "en").is_file():
            raise youtube_publish.YouTubePublishError("请先制作 YouTube 英文成片。")
        brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
        order = [s.id for s in brief.stories]
        script, _ = load_copy(folder, lang="en")
        script = script.check_sources(brief)
        plan = load_plan(folder, order, lang="en")
        info = delivery_info(
            folder, eid, TARGETS["youtube"], load_program(ch_root, channel=ch_obj.id),
            (brief, script, plan, order), channel=ch_obj.id,
        )
        film = info.get("film")
        if not film or film["version"] != version or not film["current"]:
            raise youtube_publish.YouTubePublishError("YouTube 成片已过时或已更新，请重新制作或载入当前版本。")
        _, cover, chapters = youtube_publish.render_assets(folder, version)
        titles = titles_path_for(folder, "en")
        if not titles.is_file():
            raise youtube_publish.YouTubePublishError("请先生成英文发布标题与简介。")
        pack = read(titles)
        active_brief, active_script = apply_plan(brief, script, plan, drop_excluded=True)
        if pack.get("content_hash") and pack["content_hash"] != title_pack_digest(active_brief, active_script, lang="en"):
            raise youtube_publish.YouTubePublishError("英文发布文案已过时，请先生成最新文案。")
        snippet = youtube_publish.make_snippet(pack, chapters)
        key = hashlib.sha256(json.dumps(snippet, sort_keys=True).encode()).hexdigest()
        return {"snippet": snippet, "preview_key": key, "has_cover": cover.is_file()}

    @app.post("/api/jobs")
    def start(body: Task, channel: str | None = None):
        ch_obj, ch_root, _ = ctx(channel or body.channel or DEFAULT_CHANNEL)
        day = body.day or datetime.now(ZoneInfo("Asia/Shanghai")).date()
        base_extra = {"channel": ch_obj.id} if ch_obj.id != DEFAULT_CHANNEL else {}
        if body.kind == "prepare":
            return submit(
                {"kind": "prepare", "day": str(day), "lang": body.lang or "zh", **base_extra},
                channel=ch_obj.id,
            )
        if body.kind == "daily":
            requested = {"targets": body.targets} if body.targets else {"lang": body.lang}
            targets = daily_targets(requested)
            payload = {"kind": "daily", "day": str(day), "targets": targets, **base_extra}
            if body.edition:
                folder = folder_for(ch_root, body.edition)
                brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
                versions = {
                    lang: snapshot_copy(folder, brief, lang)
                    for lang in dict.fromkeys(TARGETS[key].lang for key in targets)
                    if script_path_for(folder, lang).is_file()
                }
                payload.update(edition=body.edition, day=folder.parent.name, versions=versions)
            return submit(payload, channel=ch_obj.id)
        if body.kind == "publish_youtube":
            folder = folder_for(ch_root, body.edition)
            try:
                config = youtube_publish.oauth_config()
                connection = youtube_publish.load_connection(config)
                if not connection:
                    raise youtube_publish.YouTubePublishError("请先连接 Google 账号。")
                preview = youtube_preview(folder, body.edition, body.version, ch_obj, ch_root)
                if youtube_publish.get_receipt(folder, body.version):
                    raise HTTPException(409, "当前成片已上传到 YouTube，请打开已有稿件。")
                if (body.publish or {}).get("preview_key") != preview["preview_key"]:
                    raise HTTPException(409, "英文发布文案已更新，请重新打开上传确认面板。")
            except (youtube_publish.YouTubePublishError, ValueError) as exc:
                raise HTTPException(422, str(exc)) from exc
            return submit({
                "kind": "publish_youtube", "day": folder.parent.name, "edition": body.edition,
                "target": "youtube", "version": body.version,
                "publish": {"snippet": preview["snippet"], "connection_id": connection["id"]},
                **base_extra,
            }, channel=ch_obj.id)
        if body.kind == "publish_bilibili":
            folder = folder_for(ch_root, body.edition)
            try:
                req = BilibiliUploadRequest.model_validate(body.publish or {})
                if not resolve_biliup_bin():
                    raise BilibiliPublishError("未检测到 biliup，请先运行 ./studio bilibili install")
                if not resolve_cookies_path().is_file():
                    raise BilibiliPublishError("尚未登录 B 站，请先运行 ./studio bilibili login 扫码登录")
                prepared = build_publish_payload(folder, ch_root, channel=ch_obj.id, req=req)
            except BilibiliPublishError as exc:
                raise HTTPException(422, str(exc)) from exc
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            if prepared["existing_receipt"] and not req.force:
                prev_vid = prepared["existing_receipt"].get("bvid") or "已有记录"
                raise HTTPException(
                    409,
                    f"当前成片版本已投稿至 B 站（{prev_vid}）。如需重复投稿，请勾选“确认重复投稿此成片”。",
                )
            normalized_req = req.model_dump(exclude_none=True)
            normalized_req.update(
                title=prepared["title"],
                desc=prepared["desc"],
                tags=prepared["tags"],
                tid=prepared["tid"],
                copyright=prepared["copyright"],
                source=prepared["source"],
                publish_mode=prepared["publish_mode"],
                dtime=prepared["dtime"],
                dynamic=prepared["dynamic"],
                include_chapters=prepared["include_chapters"],
                no_reprint=prepared["no_reprint"],
                submit=prepared["submit"],
                line=prepared["line"],
                limit=prepared["limit"],
                force=req.force,
                dry_run=False,
            )
            if prepared["tid_v2"] is not None:
                normalized_req["tid_v2"] = prepared["tid_v2"]
            if prepared["section_id"] is not None:
                normalized_req["section_id"] = prepared["section_id"]
            if prepared["extra_fields_dict"]:
                normalized_req["extra_fields"] = json.dumps(
                    prepared["extra_fields_dict"], ensure_ascii=False, separators=(",", ":")
                )
            return submit(
                {
                    "kind": "publish_bilibili",
                    "day": folder.parent.name,
                    "edition": body.edition,
                    "target": "bilibili",
                    "publish": normalized_req,
                    **base_extra,
                },
                channel=ch_obj.id,
            )
        if body.kind not in ("translate", "voice", "voice_all", "render"):
            raise HTTPException(422, "请选择有效操作")
        folder = folder_for(ch_root, body.edition)
        payload = {"kind": body.kind, "day": folder.parent.name, "edition": body.edition, **base_extra}
        if body.kind == "translate":
            return submit({**payload, "lang": norm_lang(body.lang or "en")}, channel=ch_obj.id)
        target = body.target or full_target(norm_lang(body.lang))
        lang = TARGETS[target].lang if body.kind == "render" else norm_lang(body.lang)
        if not script_path_for(folder, lang).is_file():
            raise HTTPException(409, "请先生成该语言版本的口播稿")
        brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
        if body.kind == "voice" and not any(s.id == body.story for s in brief.stories):
            raise HTTPException(404, "找不到选题")
        try:
            version = snapshot_copy(folder, brief, lang, expected_version=body.version)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        payload.update(version=version, lang=lang)
        if body.kind == "render":
            payload["target"] = target
        elif body.kind == "voice":
            payload["story"] = body.story
        return submit(payload, channel=ch_obj.id)

    @app.get("/api/jobs")
    def status(channel: str = DEFAULT_CHANNEL):
        _, _, ch_store = ctx(channel)
        return current_job(ch_store)

    @app.get("/api/channels/activity")
    def channels_activity():
        return channel_active_counts()

    @app.get("/api/tasks")
    def history(channel: str = DEFAULT_CHANNEL):
        _, _, ch_store = ctx(channel)
        return ch_store.history()

    @app.get("/api/tasks/logs")
    def task_logs(lines: int = 80, channel: str = DEFAULT_CHANNEL):
        _, ch_root, _ = ctx(channel)
        return {"logs": read_worker_logs(ch_root, lines=lines)}

    @app.post("/api/tasks/{tid}/{action}")
    def change(tid: str, action: str, channel: str = DEFAULT_CHANNEL):
        ch_obj, _, ch_store = ctx(channel)
        try:
            if action == "cancel":
                return ch_store.cancel(tid)
            old = ch_store.get(tid)
            if action != "retry" or old["state"] not in ("failed", "cancelled"):
                raise ValueError("当前任务无法执行此操作")
            payload = {
                k: old[k]
                for k in ("kind", "day", "edition", "version", "versions", "story", "program", "lang", "target", "targets", "channel", "publish")
                if k in old
            }
            result = old.get("result") or {}
            if old["kind"] == "daily" and result.get("failures"):
                payload.update(edition=result["edition"], versions=result["versions"], targets=list(result["failures"]))
            return submit(payload, tid, channel=old.get("channel") or ch_obj.id)
        except KeyError as exc:
            raise HTTPException(404, "任务不存在") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    youtube_oauth_lock = threading.Lock()
    youtube_auth: dict = {}
    youtube_cookie = "studio_youtube_oauth"
    oauth_headers = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}

    @app.get("/api/youtube/status")
    def get_youtube_status():
        return youtube_publish.status()

    @app.get("/api/youtube/preview/{eid}")
    def get_youtube_preview(eid: str, version: str, channel: str = DEFAULT_CHANNEL):
        ch_obj, ch_root, _ = ctx(channel)
        try:
            return youtube_preview(folder_for(ch_root, eid), eid, version, ch_obj, ch_root)
        except (youtube_publish.YouTubePublishError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/youtube/oauth/start")
    def start_youtube_oauth(request: Request):
        try:
            config = youtube_publish.oauth_config()
        except youtube_publish.YouTubePublishError as exc:
            raise HTTPException(422, str(exc)) from exc
        redirect = urlsplit(config.redirect_uri)
        if request.url.netloc != redirect.netloc or request.headers.get("origin", f"{redirect.scheme}://{redirect.netloc}") != f"{redirect.scheme}://{redirect.netloc}":
            raise HTTPException(409, f"请先用 {redirect.scheme}://{redirect.netloc} 打开工作台，再连接 Google 账号。")
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        with youtube_oauth_lock:
            youtube_auth.update(state=state, verifier=verifier, config=config, expires=monotonic() + 600)
        response = JSONResponse({"url": youtube_publish.authorization_url(config, state, verifier)}, headers=oauth_headers)
        response.set_cookie(
            youtube_cookie, state, max_age=600, path=youtube_publish.CALLBACK_PATH,
            httponly=True, secure=redirect.scheme == "https", samesite="lax",
        )
        return response

    @app.get(youtube_publish.CALLBACK_PATH)
    def youtube_callback(request: Request, state: str = "", code: str = "", error: str = ""):
        # Uvicorn logs the request scope; never include the authorization code in it.
        request.scope["query_string"] = b""
        outcome, matched, secure = "expired", False, False
        with youtube_oauth_lock:
            candidate = youtube_auth.get("state", "")
            cookie = request.cookies.get(youtube_cookie, "")
            if state and state == candidate == cookie:
                matched = True
                config = youtube_auth["config"]
                redirect = urlsplit(config.redirect_uri)
                secure = redirect.scheme == "https"
                verifier, expires = youtube_auth["verifier"], youtube_auth["expires"]
                youtube_auth.clear()
                if monotonic() <= expires and request.url.netloc == redirect.netloc:
                    if error or not code:
                        outcome = "denied"
                    else:
                        try:
                            youtube_publish.connect(config, code, verifier)
                            outcome = "connected"
                        except (youtube_publish.YouTubePublishError, OSError):
                            outcome = "failed"
        response = RedirectResponse(f"/api/youtube/oauth/result?status={outcome}", status_code=303, headers=oauth_headers)
        if matched:
            response.delete_cookie(youtube_cookie, path=youtube_publish.CALLBACK_PATH, httponly=True, secure=secure)
        return response

    @app.get("/api/youtube/oauth/result", response_class=HTMLResponse)
    def youtube_oauth_result(status: str):
        messages = {
            "connected": "YouTube 已连接。关闭此标签页，回到上传面板。",
            "denied": "未授权 YouTube 上传。回到工作台后可以重新连接。",
            "failed": "连接失败。请检查 Google OAuth 客户端配置和测试用户权限，再回到工作台重试。",
        }
        message = messages.get(status, "授权请求已过期或与浏览器不匹配。请返回工作台重新连接。")
        return HTMLResponse(
            f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>YouTube 授权</title><main><h1>YouTube 授权</h1><p>{message}</p></main></html>',
            headers={**oauth_headers, "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'"},
        )

    @app.post("/api/youtube/oauth/disconnect")
    def disconnect_youtube():
        with youtube_oauth_lock:
            youtube_auth.clear()
            youtube_publish.disconnect()
        return youtube_publish.status()

    @app.get("/api/bilibili/status")
    def get_bilibili_status(channel: str = DEFAULT_CHANNEL):
        ch_obj, ch_root, _ = ctx(channel)
        return bilibili_status(ch_root, channel=ch_obj.id)

    @app.put("/api/bilibili/config")
    def put_bilibili_config(body: BilibiliPublishConfig, channel: str = DEFAULT_CHANNEL):
        _, ch_root, _ = ctx(channel)
        return save_bilibili_config(ch_root, body).model_dump()

    @app.post("/api/bilibili/renew")
    def post_bilibili_renew(channel: str = DEFAULT_CHANNEL):
        ch_obj, ch_root, _ = ctx(channel)
        try:
            result = renew_biliup_login()
        except BilibiliPublishError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {**result, "status": bilibili_status(ch_root, channel=ch_obj.id)}

    @app.post("/api/bilibili/install")
    def post_bilibili_install(channel: str = DEFAULT_CHANNEL):
        ch_obj, ch_root, _ = ctx(channel)
        try:
            install_biliup()
        except (BilibiliPublishError, httpx.HTTPError) as exc:
            raise HTTPException(502, sanitize_text(str(exc), max_len=240)) from exc
        return {"ok": True, "status": bilibili_status(ch_root, channel=ch_obj.id)}

    @app.post("/api/bilibili/login/start")
    def post_bilibili_login_start(channel: str = DEFAULT_CHANNEL):
        ctx(channel)
        try:
            return QR_LOGIN_MANAGER.start()
        except BilibiliPublishError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/bilibili/login/status")
    def get_bilibili_login_status(channel: str = DEFAULT_CHANNEL):
        ch_obj, ch_root, _ = ctx(channel)
        return {**QR_LOGIN_MANAGER.status(), "status": bilibili_status(ch_root, channel=ch_obj.id)}

    @app.post("/api/bilibili/login/cancel")
    def post_bilibili_login_cancel(channel: str = DEFAULT_CHANNEL):
        ch_obj, ch_root, _ = ctx(channel)
        return {**QR_LOGIN_MANAGER.cancel(), "status": bilibili_status(ch_root, channel=ch_obj.id)}

    @app.post("/api/bilibili/logout")
    def post_bilibili_logout(channel: str = DEFAULT_CHANNEL):
        ch_obj, ch_root, _ = ctx(channel)
        QR_LOGIN_MANAGER.cancel()
        logout_biliup()
        return {"ok": True, "status": bilibili_status(ch_root, channel=ch_obj.id)}

    @app.get("/api/bilibili/seasons")
    def get_bilibili_seasons():
        try:
            return list_biliup_seasons_structured()
        except BilibiliPublishError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/program")
    def program_settings(channel: str = DEFAULT_CHANNEL):
        ch_obj, ch_root, _ = ctx(channel)
        return load_program(ch_root, channel=ch_obj.id)

    @app.put("/api/program")
    def save_program(settings: ProgramSettings, channel: str = DEFAULT_CHANNEL):
        _, ch_root, _ = ctx(channel)
        save_json(ch_root / ".program-settings.json", settings.model_dump())
        return settings

    @app.get("/media/page-turn.wav")
    def page_turn_audio():
        return FileResponse(TURN_FILE, media_type="audio/wav")

    @app.get("/api/environment")
    def environment():
        import shutil

        from hexmedia import resolve_cached_hf_model

        _reload_env_if_changed()
        llm_cfg = resolve_llm_config()
        tts_cfg = tts_backends.resolve_tts_config()
        zh_repo, zh_rev = zh_tts_spec()
        en_repo, en_rev = en_tts_spec()
        align_repo = aligner_model_id()
        ref_audio = zh_ref_audio_path()

        def weights(
            repo,
            rev=None,
            required_files: tuple[str, ...] = ("model.safetensors",),
        ):
            return bool(
                resolve_cached_hf_model(repo, required_files, revision=rev)
            )

        try:
            ff = Path(resolve_ffmpeg())
            ffprobe_env = os.getenv("OVD_FFPROBE_BIN", "").strip()
            media = ff.is_file() and (
                ff.with_name("ffprobe").is_file()
                or (bool(ffprobe_env) and Path(ffprobe_env).is_file())
                or bool(shutil.which("ffprobe"))
            )
        except (RuntimeError, FileNotFoundError):
            media = False

        has_chrome, _, browser_label = media_utils.detect_browser()
        has_local_pw = (
            ROOT / ".tools/playwright-cli/node_modules/.bin/playwright-cli"
        ).is_file() or bool(shutil.which("playwright-cli"))
        has_npx = bool(shutil.which("npx"))
        capture_ready = has_chrome and (has_local_pw or has_npx)
        capture_degraded = bool(capture_ready and not has_local_pw)
        if not has_chrome:
            capture_hint = "未检测到 Google Chrome / Chromium，请先安装浏览器。"
        elif capture_degraded:
            capture_hint = (
                "未检测到项目隔离版 Playwright CLI，当前将回退使用 npx 临时拉取执行（建议运行 ./studio setup 安装至 .tools/playwright-cli）。"
            )
        else:
            capture_hint = f"截图使用 {browser_label or 'Chrome'} 和隔离在项目目录内的 Playwright CLI。"

        bili_bin = resolve_biliup_bin()
        bili_ver = bilibili_publish.biliup_version(bili_bin) if bili_bin else ""
        bili_cookies = bilibili_publish.inspect_cookies(resolve_cookies_path())
        bili_ready = bool(bili_bin and bili_ver and bili_cookies["has_session"])
        yt_st = youtube_publish.status()

        if tts_cfg["provider"] == "mlx":
            voice_card = {
                "label": "Serena 中文配音",
                "ready": weights(
                    zh_repo,
                    zh_rev,
                    ("model.safetensors", "speech_tokenizer/model.safetensors"),
                )
                and ref_audio.is_file(),
                "hint": f"模型：{zh_repo}；参考音频：{ref_audio}。可在「TTS 与本地模型」管理权重下载与音色参考。",
            }
        else:
            voice_card = {
                "label": f"TTS 配音引擎 ({tts_cfg['provider']})",
                "ready": bool(tts_cfg["ready"]),
                "hint": tts_cfg["status_hint"],
            }

        return [
            {
                "label": "文稿大模型 (LLM)",
                "ready": llm_cfg["ready"],
                "hint": (
                    f"当前协议：{llm_cfg['provider']} · 模型：{llm_cfg['model']} · 接口：{llm_cfg['base_url']}。"
                    "支持 OpenAI 兼容网关 / Claude / Gemini / Ollama 本地。"
                ),
            },
            voice_card,
            {
                "label": "英文主播配音",
                "ready": weights(
                    en_repo,
                    en_rev,
                    ("model.safetensors", "speech_tokenizer/model.safetensors"),
                )
                if tts_cfg["provider"] == "mlx"
                else bool(tts_cfg["ready"]),
                "optional": True,
                "hint": (
                    f"用于 YouTube 英文横屏版（模型：{en_repo}，支持 Ryan/Aiden/Serena/Vivian）。"
                    if tts_cfg["provider"] == "mlx"
                    else f"由当前外部 TTS 引擎 ({tts_cfg['provider']}) 统一合成英文配音。"
                ),
            },
            {
                "label": "来源截图",
                "ready": capture_ready,
                "degraded": capture_degraded,
                "hint": capture_hint,
            },
            {
                "label": "视频合成与校验",
                "ready": media,
                "hint": "需要可用的 FFmpeg 和 ffprobe（支持自定义 OVD_FFMPEG_BIN 与 Apple Silicon VideoToolbox）。",
            },
            {
                "label": "字幕精确对齐",
                "ready": weights(align_repo),
                "optional": True,
                "hint": f"可选（{align_repo}）。缺少模型时仍可按文本比例生成字幕。",
            },
            {
                "label": "B 站自动投稿 (biliup)",
                "ready": bili_ready,
                "optional": True,
                "hint": "可在「总览与账户」一键安装 biliup 并扫码登录，或运行 ./studio bilibili install / login。",
            },
            {
                "label": "YouTube 自动上传 (OAuth)",
                "ready": bool(yt_st.get("connected")),
                "degraded": bool(yt_st.get("configured") and not yt_st.get("connected")),
                "optional": True,
                "hint": "配置好 Google OAuth 并授权连接后，可一键私密上传英文版成片；请在「账号定时与系统」配置。",
            },
            {
                "label": "火山豆包语音 (Seed-TTS)",
                "ready": bool(tts_cfg["volc_key_configured"]),
                "optional": True,
                "hint": "跨工坊可用的云端语音引擎（科普动画默认、资讯工坊可选）。可在「写稿模型与语音」配置 API Key 与音色。",
            },
            {
                "label": "科普动画渲染 (Remotion)",
                "ready": bool(shutil.which("node"))
                and (ROOT / "explainer_studio" / "node_modules" / ".bin" / "remotion").is_file(),
                "optional": True,
                "hint": "用于科普动画工坊 1080p 分镜增量渲染；需安装 Node.js 并在 explainer_studio/ 目录执行 npm install。",
            },
        ]

    @app.get("/api/settings/runtime")
    def runtime_settings():
        from broadcast import _supports_videotoolbox
        from explainer.providers.base import VOLC_SPEAKER_CATALOG

        _reload_env_if_changed()
        llm_cfg = resolve_llm_config()
        tts_cfg = tts_backends.resolve_tts_config()
        zh_repo, zh_rev = zh_tts_spec()
        en_repo, en_rev = en_tts_spec()
        try:
            ffmpeg_eff = resolve_ffmpeg()
            vt_ok = _supports_videotoolbox(ffmpeg_eff)
        except Exception:
            ffmpeg_eff = ""
            vt_ok = False
        try:
            ffprobe_eff = media_utils.resolve_ffprobe()
        except Exception:
            ffprobe_eff = ""
        bili_bin_eff = resolve_biliup_bin()
        bili_cookies_eff = resolve_cookies_path()
        raw_encoder = os.getenv("STUDIO_VIDEO_ENCODER", "auto").strip().lower()
        if raw_encoder in ("videotoolbox", "h264_videotoolbox"):
            encoder = "videotoolbox"
        elif raw_encoder == "libx264":
            encoder = "libx264"
        else:
            encoder = "auto"
        try:
            vt_quality = max(
                30, min(100, int(float(os.getenv("STUDIO_VT_QUALITY", "76"))))
            )
        except ValueError:
            vt_quality = 76
        try:
            capture_timeout_ms = max(
                3000,
                min(120000, int(float(os.getenv("STUDIO_CAPTURE_TIMEOUT_MS", "12000")))),
            )
        except ValueError:
            capture_timeout_ms = 12000
        try:
            idle_seconds = max(
                0, min(3600, int(float(os.getenv("STUDIO_WORKER_IDLE_SECONDS", "240"))))
            )
        except ValueError:
            idle_seconds = 240
        try:
            task_timeout_seconds = max(
                60, min(14400, int(float(os.getenv("STUDIO_TASK_TIMEOUT_SECONDS", "1800"))))
            )
        except ValueError:
            task_timeout_seconds = 1800
        try:
            ui_port = max(
                1024, min(65535, int(float(os.getenv("STUDIO_UI_PORT", "8740"))))
            )
        except ValueError:
            ui_port = 8740
        ui_host_raw = os.getenv("STUDIO_UI_HOST", "").strip()
        raw_x_provider = os.getenv("X_PROVIDER", "auto").strip().lower()
        x_provider = (
            raw_x_provider
            if raw_x_provider in ("auto", "official", "twitterapi-io")
            else "auto"
        )
        default_root = roots[DEFAULT_CHANNEL]
        base_output_dir = (
            default_root.parent
            if default_root.name == default_ch.storage_subdir
            else default_root
        )
        return {
            # Canonical multi-protocol LLM fields
            "llm_provider": llm_cfg["provider"],
            "llm_base_url": llm_cfg["base_url"],
            "llm_model": llm_cfg["model"],
            "llm_key_configured": llm_cfg["key_configured"],
            "llm_is_local": llm_cfg["is_local"],
            "llm_ready": llm_cfg["ready"],
            "llm_reasoning_effort": llm_cfg["reasoning_effort"],
            "llm_max_tokens": llm_cfg["max_tokens"],
            "llm_presets": LLM_PRESETS,

            # Legacy Magpie aliases (backwards compatible)
            "magpie_base_url": llm_cfg["base_url"],
            "magpie_model": llm_cfg["model"],
            "magpie_key_configured": llm_cfg["key_configured"],
            "magpie_reasoning_effort": llm_cfg["reasoning_effort"],

            # HuggingFace, TTS & Aligner
            "hf_endpoint": os.getenv("HF_ENDPOINT", "").strip(),
            "hf_home": os.getenv("HF_HOME", "").strip(),
            "hf_cache_dir": str(resolve_hf_cache_dir()),
            "zh_tts_model": zh_repo,
            "zh_tts_revision": os.getenv("STUDIO_ZH_TTS_REVISION", "").strip(),
            "zh_tts_revision_effective": zh_rev or "",
            "en_tts_model": en_repo,
            "en_tts_revision": os.getenv("STUDIO_EN_TTS_REVISION", "").strip(),
            "en_tts_revision_effective": en_rev or "",
            "aligner_model": aligner_model_id(),
            "zh_ref_audio": os.getenv("STUDIO_ZH_REF_AUDIO", "").strip(),
            "zh_ref_audio_effective": str(zh_ref_audio_path()),
            "zh_ref_text": os.getenv("STUDIO_ZH_REF_TEXT", "").strip(),
            "zh_ref_text_effective": zh_ref_text(),
            "tts_provider": tts_cfg["provider"],
            "tts_base_url": os.getenv("STUDIO_TTS_BASE_URL", "").strip(),
            "tts_base_url_effective": tts_cfg["base_url"],
            "tts_key_configured": tts_cfg["key_configured"],
            "tts_is_local": tts_cfg["is_local"],
            "tts_ready": tts_cfg["ready"],
            "tts_status_hint": tts_cfg["status_hint"],
            "tts_model": os.getenv("STUDIO_TTS_MODEL", "").strip() or "tts-1",
            "tts_zh_voice": tts_cfg["zh_voice"],
            "tts_en_voice": tts_cfg["en_voice"],
            "tts_edge_zh_voice": tts_cfg["edge_zh_voice"],
            "tts_edge_en_voice": tts_cfg["edge_en_voice"],
            "volc_tts_key_configured": tts_cfg["volc_key_configured"],
            "volc_tts_resource_id": tts_cfg["volc_resource_id"],
            "volc_tts_endpoint": os.getenv("VOLC_TTS_ENDPOINT", "").strip(),
            "volc_tts_endpoint_effective": tts_cfg["volc_endpoint"],
            "tts_volc_zh_voice": tts_cfg["volc_zh_voice"],
            "tts_volc_en_voice": tts_cfg["volc_en_voice"],
            "tts_volc_speech_rate": tts_cfg["volc_speech_rate"],
            "tts_volc_context": tts_cfg["volc_context"],
            "volc_speakers": VOLC_SPEAKER_CATALOG,

            # Paths & Tools & Web UI Network
            "output_dir": os.getenv("STUDIO_OUTPUT_DIR", "").strip(),
            "effective_output_dir": str(base_output_dir),
            "cache_dir": os.getenv("STUDIO_CACHE_DIR", "").strip(),
            "effective_cache_dir": str(resolve_cache_dir(ROOT)),
            "sources_config": os.getenv("STUDIO_SOURCES_CONFIG", "").strip(),
            "effective_sources_config": str(sources_config.resolve_sources_config_path()),
            "channels_config": os.getenv("STUDIO_CHANNELS_CONFIG", "").strip(),
            "effective_channels_config": str(resolve_channels_config_path()),
            "ffmpeg_bin": os.getenv("OVD_FFMPEG_BIN", "").strip(),
            "ffmpeg_bin_effective": ffmpeg_eff,
            "ffprobe_bin": os.getenv("OVD_FFPROBE_BIN", "").strip(),
            "ffprobe_bin_effective": ffprobe_eff,
            "biliup_bin": os.getenv("BILIUP_BIN", "").strip(),
            "biliup_bin_effective": str(bili_bin_eff or ""),
            "biliup_cookies": os.getenv("BILIUP_COOKIES", "").strip(),
            "biliup_cookies_effective": str(bili_cookies_eff),
            "ui_host": ui_host_raw,
            "ui_host_effective": ui_host_raw or "127.0.0.1",
            "ui_port": ui_port,
            "allowed_hosts": os.getenv("STUDIO_ALLOWED_HOSTS", "").strip(),

            # YouTube OAuth
            "youtube_client_id": os.getenv("STUDIO_YOUTUBE_CLIENT_ID", "").strip(),
            "youtube_client_secret_configured": bool(os.getenv("STUDIO_YOUTUBE_CLIENT_SECRET", "").strip()),
            "youtube_redirect_uri": os.getenv("STUDIO_YOUTUBE_REDIRECT_URI", "").strip(),
            "youtube_redirect_uri_effective": youtube_publish.DEFAULT_REDIRECT,

            # Render, Capture & Worker
            "video_encoder": encoder,
            "videotoolbox_available": vt_ok,
            "vt_quality": vt_quality,
            "capture_skip_hosts": os.getenv("STUDIO_CAPTURE_SKIP_HOSTS", "").strip(),
            "capture_timeout_ms": capture_timeout_ms,
            "worker_idle_seconds": idle_seconds,
            "task_timeout_seconds": task_timeout_seconds,

            # Proxy, Sources, Leaderboards & X/Twitter
            "http_proxy": os.getenv("HTTP_PROXY", "").strip(),
            "https_proxy": os.getenv("HTTPS_PROXY", "").strip(),
            "no_proxy": os.getenv("NO_PROXY", "").strip(),
            "x_provider": x_provider,
            "x_bearer_configured": bool(os.getenv("X_BEARER_TOKEN", "").strip()),
            "twitterapi_io_key_configured": bool(os.getenv("TWITTERAPI_IO_KEY", "").strip()),
            "x_accounts": os.getenv("STUDIO_X_ACCOUNTS", "").strip(),
            "effective_x_accounts": list(xnews.watched_accounts()),
            "github_token_configured": bool(os.getenv("GITHUB_TOKEN", "").strip()),
            "openrouter_api_key_configured": bool(os.getenv("OPENROUTER_API_KEY", "").strip()),
            "artificial_analysis_api_key_configured": bool(os.getenv("ARTIFICIAL_ANALYSIS_API_KEY", "").strip()),

            "restart_required": bool(env_state.get("restart_required", False)),
        }

    @app.get("/api/settings/magpie/models")
    def magpie_models(model: str | None = None):
        _reload_env_if_changed()
        return llm_client.probe_llm_models(
            checked_model=model,
            http_client_cls=httpx.Client,
        )

    @app.post("/api/settings/magpie/test")
    @app.post("/api/settings/llm/test")
    def test_magpie_settings(body: MagpieTestRequest | None = None):
        _reload_env_if_changed()
        req = body or MagpieTestRequest()
        return llm_client.probe_llm_models(
            provider=req.provider,
            base_url=req.base_url,
            api_key=req.api_key,
            checked_model=req.model,
            http_client_cls=httpx.Client,
        )

    @app.put("/api/settings/runtime")
    def update_runtime_settings(body: RuntimeSettingsUpdate):
        _reload_env_if_changed()
        updates: dict[str, str] = {}
        removals: set[str] = set()
        current_llm = resolve_llm_config()
        target_provider = body.llm_provider or current_llm["provider"]

        # Track whether caller sent canonical LLM_* vs legacy MAGPIE_*
        sent_canonical_llm = any(
            v is not None
            for v in (
                body.llm_provider,
                body.llm_base_url,
                body.llm_api_key,
                body.llm_model,
                body.llm_reasoning_effort,
                body.llm_max_tokens,
            )
        ) or body.clear_llm_api_key

        if body.llm_provider is not None:
            updates["LLM_PROVIDER"] = body.llm_provider
        if body.llm_base_url is not None:
            updates["LLM_BASE_URL"] = body.llm_base_url
        if body.clear_llm_api_key:
            removals.add("LLM_API_KEY")
            if target_provider == "openai":
                removals.add("MAGPIE_API_KEY")
        elif body.llm_api_key is not None:
            updates["LLM_API_KEY"] = body.llm_api_key
        if body.llm_model is not None:
            updates["LLM_MODEL"] = body.llm_model
        if body.llm_reasoning_effort is not None:
            updates["LLM_REASONING_EFFORT"] = body.llm_reasoning_effort
        if body.llm_max_tokens is not None:
            updates["LLM_MAX_TOKENS"] = str(body.llm_max_tokens)

        # Legacy Magpie keys (backwards compatibility)
        if body.magpie_base_url is not None:
            updates["MAGPIE_BASE_URL"] = body.magpie_base_url
            if body.llm_base_url is None and "LLM_BASE_URL" in env_state["keys"]:
                updates["LLM_BASE_URL"] = body.magpie_base_url
        if body.magpie_api_key is not None:
            updates["MAGPIE_API_KEY"] = body.magpie_api_key
            if body.llm_api_key is None and "LLM_API_KEY" in env_state["keys"]:
                updates["LLM_API_KEY"] = body.magpie_api_key
        if body.magpie_model is not None:
            updates["MAGPIE_MODEL"] = body.magpie_model
            if body.llm_model is None and "LLM_MODEL" in env_state["keys"]:
                updates["LLM_MODEL"] = body.magpie_model
        if body.magpie_reasoning_effort is not None:
            updates["MAGPIE_REASONING_EFFORT"] = body.magpie_reasoning_effort
            if (
                body.llm_reasoning_effort is None
                and "LLM_REASONING_EFFORT" in env_state["keys"]
            ):
                updates["LLM_REASONING_EFFORT"] = body.magpie_reasoning_effort

        # If UI updated OpenAI-compatible canonical fields while legacy MAGPIE_* keys exist
        # in .env, keep them aligned so existing CLI tools/readers stay consistent.
        if sent_canonical_llm and target_provider == "openai":
            existing_keys = env_state["keys"]
            if body.llm_base_url is not None and "MAGPIE_BASE_URL" in existing_keys:
                updates["MAGPIE_BASE_URL"] = body.llm_base_url
            if (
                body.llm_api_key is not None
                and not body.clear_llm_api_key
                and "MAGPIE_API_KEY" in existing_keys
            ):
                updates["MAGPIE_API_KEY"] = body.llm_api_key
            if body.llm_model is not None and "MAGPIE_MODEL" in existing_keys:
                updates["MAGPIE_MODEL"] = body.llm_model
            if (
                body.llm_reasoning_effort is not None
                and "MAGPIE_REASONING_EFFORT" in existing_keys
            ):
                updates["MAGPIE_REASONING_EFFORT"] = body.llm_reasoning_effort

        for attr, env_key in _CLEARABLE_ENV_FIELDS:
            val = getattr(body, attr)
            if val is not None:
                if val == "":
                    removals.add(env_key)
                else:
                    updates[env_key] = val

        if body.video_encoder is not None:
            updates["STUDIO_VIDEO_ENCODER"] = body.video_encoder
        if body.vt_quality is not None:
            updates["STUDIO_VT_QUALITY"] = str(body.vt_quality)
        if body.capture_skip_hosts is not None:
            updates["STUDIO_CAPTURE_SKIP_HOSTS"] = body.capture_skip_hosts
        if body.capture_timeout_ms is not None:
            updates["STUDIO_CAPTURE_TIMEOUT_MS"] = str(body.capture_timeout_ms)
        if body.worker_idle_seconds is not None:
            updates["STUDIO_WORKER_IDLE_SECONDS"] = str(body.worker_idle_seconds)
        if body.task_timeout_seconds is not None:
            updates["STUDIO_TASK_TIMEOUT_SECONDS"] = str(body.task_timeout_seconds)
        if body.ui_port is not None:
            updates["STUDIO_UI_PORT"] = str(body.ui_port)

        if body.tts_provider is not None:
            updates["STUDIO_TTS_PROVIDER"] = body.tts_provider
        if body.clear_tts_api_key:
            removals.add("STUDIO_TTS_API_KEY")
        elif body.tts_api_key is not None:
            updates["STUDIO_TTS_API_KEY"] = body.tts_api_key
        if body.clear_volc_tts_api_key:
            removals.add("VOLC_TTS_API_KEY")
        elif body.volc_tts_api_key is not None:
            updates["VOLC_TTS_API_KEY"] = body.volc_tts_api_key
        if body.tts_volc_speech_rate is not None:
            updates["STUDIO_TTS_VOLC_SPEECH_RATE"] = str(body.tts_volc_speech_rate)

        if body.clear_youtube_client_secret:
            removals.add("STUDIO_YOUTUBE_CLIENT_SECRET")
        elif body.youtube_client_secret is not None:
            updates["STUDIO_YOUTUBE_CLIENT_SECRET"] = body.youtube_client_secret

        if body.x_provider is not None:
            if body.x_provider == "auto" and "X_PROVIDER" in env_state["keys"]:
                updates["X_PROVIDER"] = "auto"
            else:
                updates["X_PROVIDER"] = body.x_provider
        if body.clear_x_bearer_token:
            removals.add("X_BEARER_TOKEN")
        elif body.x_bearer_token is not None:
            updates["X_BEARER_TOKEN"] = body.x_bearer_token
        if body.clear_twitterapi_io_key:
            removals.add("TWITTERAPI_IO_KEY")
        elif body.twitterapi_io_key is not None:
            updates["TWITTERAPI_IO_KEY"] = body.twitterapi_io_key
        if body.clear_github_token:
            removals.add("GITHUB_TOKEN")
        elif body.github_token is not None:
            updates["GITHUB_TOKEN"] = body.github_token
        if body.clear_openrouter_api_key:
            removals.add("OPENROUTER_API_KEY")
        elif body.openrouter_api_key is not None:
            updates["OPENROUTER_API_KEY"] = body.openrouter_api_key
        if body.clear_artificial_analysis_api_key:
            removals.add("ARTIFICIAL_ANALYSIS_API_KEY")
        elif body.artificial_analysis_api_key is not None:
            updates["ARTIFICIAL_ANALYSIS_API_KEY"] = body.artificial_analysis_api_key

        if updates or removals:
            with lock:
                before_restart = {
                    k: os.getenv(k, "").strip()
                    for k in (
                        "STUDIO_OUTPUT_DIR",
                        "STUDIO_CACHE_DIR",
                        "STUDIO_UI_HOST",
                        "STUDIO_UI_PORT",
                        "STUDIO_ALLOWED_HOSTS",
                    )
                }
                target_env = _active_env_file()
                _update_env_file(target_env, updates, remove=removals)
                for k in removals:
                    os.environ.pop(k, None)
                for k, v in updates.items():
                    if k not in removals:
                        os.environ[k] = v
                after_restart = {
                    k: os.getenv(k, "").strip()
                    for k in (
                        "STUDIO_OUTPUT_DIR",
                        "STUDIO_CACHE_DIR",
                        "STUDIO_UI_HOST",
                        "STUDIO_UI_PORT",
                        "STUDIO_ALLOWED_HOSTS",
                    )
                }
                if before_restart != after_restart:
                    env_state["restart_required"] = True
                env_state["path"] = target_env
                env_state["sig"] = _env_sig(target_env)
                env_state["keys"] = (
                    set(dotenv_values(target_env).keys())
                    if target_env.is_file()
                    else set()
                )
                _sync_auto_hf_hub_cache()
        return runtime_settings()

    @app.post("/api/settings/tts/test")
    def test_tts_settings(body: TTSTestRequest | None = None):
        _reload_env_if_changed()
        req = body or TTSTestRequest()
        return tts_backends.probe_tts_backend(
            provider=req.provider,
            base_url=req.base_url,
            api_key=req.api_key,
            model=req.model,
            zh_voice=req.zh_voice,
            edge_zh_voice=req.edge_zh_voice,
            volc_resource_id=req.volc_resource_id,
            volc_zh_voice=req.volc_zh_voice,
            volc_speech_rate=req.volc_speech_rate,
            volc_context=req.volc_context,
            http_client_cls=httpx.Client,
        )

    @app.get("/api/models/status")
    def models_status():
        _reload_env_if_changed()
        payload = model_hub.list_local_models()
        ref_path = zh_ref_audio_path()
        ref_is_custom = bool(os.getenv("STUDIO_ZH_REF_AUDIO", "").strip())
        ref_text_warning = ref_is_custom and not os.getenv("STUDIO_ZH_REF_TEXT", "").strip()
        payload["download"] = model_hub.MODEL_DOWNLOAD_MANAGER.status()
        payload["zh_ref_audio"] = str(ref_path)
        payload["zh_ref_audio_exists"] = ref_path.is_file()
        payload["zh_ref_audio_info"] = media_utils.inspect_wav_file(ref_path)
        payload["zh_ref_is_custom"] = ref_is_custom
        payload["zh_ref_text"] = zh_ref_text()
        payload["zh_ref_text_warning"] = ref_text_warning
        payload["tts_provider"] = tts_backends.resolve_tts_config()["provider"]
        return payload

    @app.get("/api/models/ref-audio")
    def models_ref_audio():
        _reload_env_if_changed()
        ref_path = zh_ref_audio_path()
        if not ref_path.is_file():
            raise HTTPException(404, f"未找到参考音频文件：{ref_path}")
        return FileResponse(ref_path, media_type="audio/wav", filename=ref_path.name)

    @app.post("/api/models/ref-audio/upload")
    def models_ref_audio_upload(body: RefAudioUploadRequest):
        _reload_env_if_changed()
        raw_b64 = body.data_base64.strip()
        if raw_b64.startswith("data:") and "," in raw_b64:
            raw_b64 = raw_b64.split(",", 1)[1]
        try:
            raw_bytes = base64.b64decode(raw_b64, validate=True)
        except Exception as exc:
            raise HTTPException(422, f"音频 Base64 编码无效：{exc}") from exc
        if len(raw_bytes) > 10 * 1024 * 1024:
            raise HTTPException(413, "参考音频大小不能超过 10 MB")
        suffix = Path(body.filename).suffix or ".wav"
        voice_dir = resolve_cache_dir(ROOT) / "voice"
        voice_dir.mkdir(parents=True, exist_ok=True)
        dest_path = (voice_dir / "custom-ref.wav").resolve()
        try:
            probe_tmp = voice_dir / f"upload-{uuid.uuid4().hex[:8]}.wav"
            media_utils.decode_audio_to_pcm16_wav(
                raw_bytes, probe_tmp, sample_rate=24000, suffix=suffix
            )
            info = media_utils.inspect_wav_file(probe_tmp)
            if not info["valid"] or info["duration_sec"] < 1.0 or info["duration_sec"] > 60.0:
                probe_tmp.unlink(missing_ok=True)
                raise HTTPException(
                    422,
                    f"参考音频时长须在 1 至 60 秒之间（当前 {info.get('duration_sec', 0)} 秒）",
                )
            probe_tmp.replace(dest_path)
        except HTTPException:
            probe_tmp.unlink(missing_ok=True)
            raise
        except Exception as exc:
            probe_tmp.unlink(missing_ok=True)
            raise HTTPException(422, sanitize_text(str(exc), max_len=240)) from exc

        with lock:
            target_env = _active_env_file()
            _update_env_file(target_env, {"STUDIO_ZH_REF_AUDIO": str(dest_path)})
            os.environ["STUDIO_ZH_REF_AUDIO"] = str(dest_path)
            env_state["path"] = target_env
            env_state["sig"] = _env_sig(target_env)
            env_state["keys"] = (
                set(dotenv_values(target_env).keys())
                if target_env.is_file()
                else set()
            )
        text_warning = not os.getenv("STUDIO_ZH_REF_TEXT", "").strip()
        return {
            "ok": True,
            "path": str(dest_path),
            "duration_sec": info["duration_sec"],
            "sample_rate": info["sample_rate"],
            "text_warning": text_warning,
        }

    @app.get("/api/channels")
    def list_all_channels():
        return [channel_metadata(c) for c in all_channels().values()]

    @app.post("/api/channels")
    def create_channel_route(body: CustomChannelCreate):
        try:
            created = create_custom_channel(body)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        root_for_channel(created.id)
        return {
            "channel": channel_metadata(created),
            "channels": [channel_metadata(c) for c in all_channels().values()],
        }

    @app.put("/api/channels/{channel}")
    def update_channel_route(channel: str, body: CustomChannelUpdate):
        if is_builtin_channel(channel):
            raise HTTPException(400, "内置频道不可编辑")
        try:
            updated = update_custom_channel(channel, body)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {
            "channel": channel_metadata(updated),
            "channels": [channel_metadata(c) for c in all_channels().values()],
        }

    @app.delete("/api/channels/{channel}")
    def delete_channel_route(channel: str):
        if is_builtin_channel(channel):
            raise HTTPException(400, "内置频道不可删除")
        if channel in channel_active_counts():
            raise HTTPException(409, "该频道尚有任务在运行或排队，无法删除")
        try:
            sources_config.reset_channel_sources(channel)
            delete_custom_channel(channel)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        label = _schedule_label(channel)
        plist_path = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
        if plist_path.is_file():
            if sys.platform == "darwin":
                subprocess.run(
                    ["launchctl", "unload", str(plist_path)],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
            plist_path.unlink(missing_ok=True)
        with lock:
            roots.pop(channel, None)
            stores.pop(channel, None)
        return {
            "ok": True,
            "channels": [channel_metadata(c) for c in all_channels().values()],
        }

    @app.post("/api/models/download")
    def models_download(body: ModelDownloadRequest | None = None):
        _reload_env_if_changed()
        req = body or ModelDownloadRequest()
        try:
            return model_hub.MODEL_DOWNLOAD_MANAGER.start(req.target_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/models/download/cancel")
    def models_download_cancel():
        return model_hub.MODEL_DOWNLOAD_MANAGER.cancel()

    @app.get("/api/models/download/status")
    def models_download_status():
        status = model_hub.MODEL_DOWNLOAD_MANAGER.status()
        status["models"] = model_hub.list_local_models()["models"]
        return status

    @app.get("/api/sources/{channel}")
    def get_channel_sources(channel: str):
        _reload_env_if_changed()
        try:
            get_channel(channel)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return sources_config.list_channel_sources(channel)

    @app.put("/api/sources/{channel}")
    def put_channel_sources(channel: str, body: sources_config.ChannelSourceUpdate):
        _reload_env_if_changed()
        try:
            get_channel(channel)
            return sources_config.save_channel_sources(channel, body)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/sources/{channel}/reset")
    def post_reset_channel_sources(channel: str):
        _reload_env_if_changed()
        try:
            get_channel(channel)
            return sources_config.reset_channel_sources(channel)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/sources/test")
    def post_test_feed_source(body: sources_config.FeedTestRequest):
        _reload_env_if_changed()
        try:
            get_channel(body.channel)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return sources_config.test_feed_source(body.feed, body.channel)

    def _leaderboard_status_payload(store_dir: Path) -> dict:
        from leaderboards import load_latest_snapshot

        index_path = store_dir / "index.json"
        history: list[dict] = []
        if index_path.is_file():
            try:
                raw_idx = json.loads(index_path.read_text(encoding="utf-8"))
                if isinstance(raw_idx, list):
                    history = [item for item in raw_idx if isinstance(item, dict)]
            except (OSError, ValueError):
                history = []

        snap = load_latest_snapshot(store_dir)
        if snap is None:
            return {
                "has_snapshot": False,
                "store_dir": str(store_dir),
                "week": None,
                "snapshot_date": None,
                "fetched_at": None,
                "previous_week": None,
                "ok_count": 0,
                "failed_count": 0,
                "boards": [],
                "insights": [],
                "history_count": len(history),
                "history": list(reversed(history[-8:])),
            }

        boards_list = [
            {
                "id": b.id,
                "title_zh": b.title_zh,
                "category": b.category,
                "source_name": b.source_name,
                "status": b.status,
                "data_as_of": b.data_as_of,
                "count": len(b.entries),
                "top_model": b.entries[0].name if b.entries else "",
                "error": b.error,
            }
            for b in snap.boards.values()
        ]
        ok_n = sum(1 for b in boards_list if b["status"] == "ok")
        fail_n = sum(1 for b in boards_list if b["status"] == "failed")
        return {
            "has_snapshot": True,
            "store_dir": str(store_dir),
            "week": snap.week,
            "snapshot_date": snap.snapshot_date,
            "fetched_at": snap.fetched_at,
            "previous_week": snap.previous_week,
            "ok_count": ok_n,
            "failed_count": fail_n,
            "boards": boards_list,
            "insights": [
                {"kind": ins.kind, "title_zh": ins.title_zh, "summary_zh": ins.summary_zh}
                for ins in snap.insights
            ],
            "history_count": len(history),
            "history": list(reversed(history[-8:])),
        }

    @app.get("/api/leaderboards/status")
    def get_leaderboards_status():
        _reload_env_if_changed()
        return _leaderboard_status_payload(root_for_channel("leaderboards"))

    @app.post("/api/leaderboards/fetch")
    def post_leaderboards_fetch():
        _reload_env_if_changed()
        from leaderboards import (
            compute_snapshot_diff,
            fetch_weekly_snapshot,
            load_latest_snapshot,
            save_weekly_snapshot,
        )

        store_dir = root_for_channel("leaderboards")
        try:
            snap = fetch_weekly_snapshot()
        except Exception as exc:
            raise HTTPException(
                502, sanitize_text(f"抓取大模型榜单失败：{exc}", max_len=240)
            ) from exc
        if snap.summary.get("ok_count", 0) == 0 and snap.summary.get("failed_count", 0) > 0:
            raise HTTPException(502, "所有大模型榜单数据源均抓取失败，请检查网络或代理设置后重试")
        prev = load_latest_snapshot(store_dir, before_week=snap.week)
        compute_snapshot_diff(snap, prev)
        save_weekly_snapshot(snap, store_dir)
        return _leaderboard_status_payload(store_dir)

    def _schedule_label(ch_id: str) -> str:
        return (
            "com.newsvideostudio.daily"
            if ch_id == "ai"
            else f"com.newsvideostudio.daily.{ch_id}"
        )

    @app.get("/api/maintenance/schedule")
    def maintenance_schedule():
        launch_dir = Path.home() / "Library" / "LaunchAgents"
        loaded_labels: set[str] = set()
        if sys.platform == "darwin" and launch_dir.is_dir():
            try:
                proc = subprocess.run(
                    ["launchctl", "list"],
                    capture_output=True,
                    text=True,
                    timeout=3,
                    check=False,
                )
                if proc.returncode == 0:
                    for line in proc.stdout.splitlines():
                        parts = line.split()
                        if len(parts) >= 3:
                            loaded_labels.add(parts[-1])
            except Exception:
                pass
        cache_dir = resolve_cache_dir(ROOT)
        items = []
        for ch_id, ch_obj in all_channels().items():
            label = _schedule_label(ch_id)
            plist_path = launch_dir / f"{label}.plist"
            installed = plist_path.is_file()
            hour = None
            minute = None
            mode = ""
            log_path = ""
            if installed:
                try:
                    plist_data = plistlib.loads(plist_path.read_bytes())
                    cal = plist_data.get("StartCalendarInterval") or {}
                    if isinstance(cal, dict):
                        if isinstance(cal.get("Hour"), int):
                            hour = cal["Hour"]
                        if isinstance(cal.get("Minute"), int):
                            minute = cal["Minute"]
                    prog_args = plist_data.get("ProgramArguments") or []
                    if isinstance(prog_args, list):
                        mode = "prepare" if "--prepare" in prog_args else "daily"
                    log_path = str(plist_data.get("StandardOutPath") or "")
                except Exception:
                    pass
            cron_h = hour if hour is not None else 9
            cron_m = minute if minute is not None else 30
            cron_flag = " --prepare" if (mode or "prepare") == "prepare" else ""
            cron_log = cache_dir / "logs" / (
                "schedule.log" if ch_id == "ai" else f"schedule-{ch_id}.log"
            )
            cron_line = (
                f"{cron_m} {cron_h} * * * cd {ROOT} && ./studio edition --channel {ch_id}{cron_flag} "
                f">> {cron_log} 2>&1"
            )
            items.append(
                {
                    "channel": ch_id,
                    "name": ch_obj.label_zh,
                    "label": label,
                    "installed": installed,
                    "loaded": label in loaded_labels,
                    "hour": hour,
                    "minute": minute,
                    "time": (
                        f"{hour:02d}:{minute:02d}"
                        if (hour is not None and minute is not None)
                        else ""
                    ),
                    "mode": mode or "prepare",
                    "plist_path": str(plist_path),
                    "log_path": log_path,
                    "cron_line": cron_line,
                    "install_cmd": f"./studio-schedule.sh install --channel {ch_id} --hour 9 --minute 30",
                    "uninstall_cmd": f"./studio-schedule.sh uninstall --channel {ch_id}",
                }
            )
        return {"platform": sys.platform, "items": items}

    @app.post("/api/maintenance/schedule/install")
    def install_schedule_route(body: ScheduleInstallRequest):
        try:
            get_channel(body.channel)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if sys.platform != "darwin":
            raise HTTPException(
                400,
                "LaunchAgents 仅支持 macOS；非 macOS 环境请复制该频道对应的 Cron 表达式加入 crontab。",
            )
        label = _schedule_label(body.channel)
        launch_dir = Path.home() / "Library" / "LaunchAgents"
        launch_dir.mkdir(parents=True, exist_ok=True)
        plist_path = launch_dir / f"{label}.plist"
        log_dir = resolve_cache_dir(ROOT) / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / (
            "schedule.log" if body.channel == "ai" else f"schedule-{body.channel}.log"
        )
        prog_args = [
            str(ROOT / "studio"),
            "edition",
            "--channel",
            body.channel,
            *(["--prepare"] if body.mode == "prepare" else []),
        ]
        plist_data = {
            "Label": label,
            "ProgramArguments": prog_args,
            "WorkingDirectory": str(ROOT),
            "StartCalendarInterval": {"Hour": body.hour, "Minute": body.minute},
            "StandardOutPath": str(log_file),
            "StandardErrorPath": str(log_file),
            "EnvironmentVariables": {
                "PATH": "/opt/homebrew/opt/node@22/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
            },
        }
        plist_path.write_bytes(plistlib.dumps(plist_data))
        subprocess.run(
            ["launchctl", "unload", str(plist_path)],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        proc = subprocess.run(
            ["launchctl", "load", str(plist_path)],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode != 0:
            err = sanitize_text((proc.stderr or proc.stdout or "").strip(), max_len=200)
            raise HTTPException(500, f"launchctl load 失败：{err or proc.returncode}")
        return maintenance_schedule()

    @app.post("/api/maintenance/schedule/uninstall")
    def uninstall_schedule_route(body: ScheduleChannelRequest):
        try:
            get_channel(body.channel)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        label = _schedule_label(body.channel)
        plist_path = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
        if plist_path.is_file():
            if sys.platform == "darwin":
                subprocess.run(
                    ["launchctl", "unload", str(plist_path)],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
            plist_path.unlink(missing_ok=True)
        return maintenance_schedule()

    @app.get("/api/maintenance/disk")
    def maintenance_disk(channel: str = DEFAULT_CHANNEL):
        _, ch_root, _ = ctx(channel)
        return disk_summary(ch_root, ROOT, all_channel_roots=all_channel_roots_map())

    @app.post("/api/maintenance/cleanup")
    def maintenance_cleanup(body: CleanupRequest | None = None, channel: str = DEFAULT_CHANNEL):
        ch_obj, ch_root, _ = ctx(channel)
        active_counts = channel_active_counts()
        if ch_obj.id in active_counts:
            raise HTTPException(409, "当前频道有任务正在执行或排队中，请等待完成后再清理缓存")
        other_busy = (
            bool(active_counts)
            or bilibili_publish.is_biliup_installing()
            or model_hub.is_model_downloading()
        )
        req = body or CleanupRequest()
        return cleanup_storage(
            ch_root,
            ROOT,
            keep_renders=req.keep_renders,
            prune_audio=req.prune_audio,
            clean_tmp=not other_busy,
            all_channel_roots=all_channel_roots_map(),
        )

    app.include_router(
        build_explainer_router(
            episodes_dir=explainer_episodes_dir,
            output_dir=explainer_output_dir,
        )
    )
    static_dir = WEB_DIST if (WEB_DIST / "index.html").is_file() else WEB
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="editor")
    return app


def worker(
    kind,
    folder,
    snapshot,
    sid,
    *,
    program=None,
    lang: str = "zh",
    target: TargetId | None = None,
    report_titles: bool = False,
):
    from broadcast import export_broadcast

    preset = TARGETS[target or full_target(norm_lang(lang))]
    target_lang = preset.lang if kind == "render" else norm_lang(lang)
    script = Script.model_validate_json(snapshot.read_bytes())
    raw_brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
    default_order = [s.id for s in raw_brief.stories]
    plan_file = snapshot.with_suffix(".plan.json")
    plan = (
        read(plan_file)
        if plan_file.is_file()
        else load_plan(folder, default_order, lang=target_lang)
    )
    brief, script = apply_plan(raw_brief, script, plan, drop_excluded=False)
    script.check_sources(brief)
    cache = folder.parents[1] / ".audio"
    program = program or load_program(folder.parents[1], channel=raw_brief.channel)
    en_voice = program.en_voice if target_lang == "en" else None
    if kind == "voice":
        story = next(s for s in script.stories if s.id == sid)
        return anchor_audio(
            story.narration, cache, force=True, lang=target_lang, voice=en_voice
        )[0]
    active_brief, active_script = apply_plan(raw_brief, script, plan, drop_excluded=True)
    if kind == "voice_all":
        lines = [line for s in active_script.stories for line in s.narration]
        paths = anchor_audio(
            lines, cache, force=False, lang=target_lang, voice=en_voice
        )
        return len(paths)
    active_brief, active_script, program, key = preset.render_inputs(
        active_brief, active_script, program, plan_extra_key(plan, default_order)
    )
    renders = folder / ".editor" / "renders"
    renders.mkdir(parents=True, exist_ok=True)
    destination = renders / key
    with (renders / ".render.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not (destination / "quality.json").is_file():
            paths = anchor_audio(
                program.narration(
                    (line for s in active_script.stories for line in s.narration),
                    script=active_script,
                    lang=target_lang,
                    issue_date=active_brief.date,
                    channel=active_brief.channel,
                ),
                cache,
                lang=target_lang,
                voice=en_voice,
            )
            with tempfile.TemporaryDirectory(dir=renders) as tmp:
                out = Path(tmp) / "edition"
                out.mkdir()
                duration = export_broadcast(
                    active_brief, active_script, paths, out, folder, program=program, lang=target_lang,
                )
                quality = verify_film(out, read(out / "chapters.json"), duration, dimensions=preset.dimensions)
                quality.update(lang=target_lang, target=preset.id)
                save_json(out / "quality.json", quality)
                save_json(out / "script.json", active_script.model_dump(mode="json"))
                receipt = out / "program.json"
                if receipt.is_file():
                    save_json(receipt, {**read(receipt), "render_key": key, "target": preset.id})
                out.rename(destination)
        else:
            count = len(program.narration(
                (line for s in active_script.stories for line in s.narration),
                script=active_script, lang=target_lang, issue_date=active_brief.date, channel=active_brief.channel,
            ))
            report("voice", "done", done=count, total=count, reused=count)
            report("render", "done", done=count, total=count, reused=count)
            chapters = read(destination / "chapters.json")
            verify_film(destination, chapters, chapters[-1]["end"], dimensions=preset.dimensions)
        save_json(latest_render_path_for(folder, preset.id), {"version": key})
    if preset.story_limit is None:
        ensure_publish_titles(
            folder,
            active_brief,
            active_script,
            lang=target_lang,
            best_effort=True,
            report_progress=report_titles,
        )
    return key


def serve(root, port, host: str | None = None):
    import uvicorn

    bind_host = (host or os.getenv("STUDIO_UI_HOST", "") or "127.0.0.1").strip() or "127.0.0.1"
    uvicorn.run(create_app(root), host=bind_host, port=port)


if __name__ == "__main__":
    worker(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
