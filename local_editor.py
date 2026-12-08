"""Local editorial workspace for Hex2077 issues and their production assets."""

import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
import threading
import wave
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import httpx
import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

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
    channel_for_brief,
    channel_for_root,
    channel_metadata,
    get_channel,
)
from digest import localize_section
from editorial import Brief, Script, generate_edition_titles, save_json
from hexmedia import (
    EN_MODEL,
    EN_REVISION,
    MODEL,
    REVISION,
    ROOT,
    anchor_audio,
    verify_film,
    voice_cache_name,
)
from job_progress import report
from maintenance import cleanup_storage, disk_summary
from pipeline_tasks import STAGES, TaskStore, read_worker_logs, sanitize_text
from program_audio import ProgramSettings, TURN_FILE, load_program
from video_targets import TARGETS, TargetId, daily_targets, full_target

WEB = ROOT / "editor_ui"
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


def _update_env_file(env_path: Path, updates: dict[str, str]):
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.is_file() else []
    remaining = dict(updates)
    out = []
    for line in lines:
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", line)
        if m and m.group(1) in remaining:
            key = m.group(1)
            out.append(f"{key}={remaining.pop(key)}")
        else:
            out.append(line)
    for key, value in remaining.items():
        out.append(f"{key}={value}")
    env_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=env_path.parent, delete=False
    ) as f:
        f.write("\n".join(out) + "\n")
    Path(f.name).replace(env_path)


class Edit(BaseModel):
    text: str = Field(min_length=1, max_length=400)
    previous: str
    title: str | None = Field(default=None, min_length=1, max_length=100)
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


class RuntimeSettingsUpdate(BaseModel):
    magpie_model: str | None = Field(default=None, min_length=1, max_length=160)
    magpie_reasoning_effort: Literal["low", "medium", "high", "off"] | None = None
    video_encoder: Literal["auto", "videotoolbox", "libx264"] | None = None
    capture_skip_hosts: str | None = Field(default=None, max_length=400)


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


def create_app(root, *, channel_roots: dict[str, Path] | None = None):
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
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
    )
    lock = threading.RLock()
    stores: dict[str, TaskStore] = {default_ch.id: TaskStore(roots[default_ch.id])}
    stores[default_ch.id].recover_if_needed()
    for cid, ch_root in roots.items():
        if cid not in stores and (ch_root / ".tasks" / "history.sqlite3").is_file():
            stores[cid] = TaskStore(ch_root)
            stores[cid].recover_if_needed()

    def ctx(channel: str | None = None):
        try:
            ch_obj = get_channel(channel or DEFAULT_CHANNEL)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        ch_root = roots.get(ch_obj.id) or (root / ".channels" / ch_obj.id).resolve()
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
            for cid in CHANNELS:
                store = stores.get(cid)
                if store is None:
                    ch_root = roots.get(cid) or (root / ".channels" / cid).resolve()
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
        if request.url.path in ("/", "/index.html", "/studio.js", "/studio.css", "/logo.svg"):
            response.headers["Cache-Control"] = "no-cache"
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
                "channels": [channel_metadata(c) for c in CHANNELS.values()],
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
        max_text = 360 if target_lang == "en" else 92
        max_title = 95 if target_lang == "en" else 38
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
        from open_vivid_dub.media_tools import resolve_ffmpeg

        def weights(repo, rev=None):
            return bool(resolve_cached_hf_model(repo, ("model.safetensors",), revision=rev))

        try:
            ff = Path(resolve_ffmpeg())
            media = ff.is_file() and (
                ff.with_name("ffprobe").is_file() or bool(shutil.which("ffprobe"))
            )
        except (RuntimeError, FileNotFoundError):
            media = False
        return [
            {
                "label": "Magpie 写稿",
                "ready": bool(os.getenv("MAGPIE_API_KEY")),
                "hint": "在项目 .env 填写 MAGPIE_API_KEY 后可直接使用，支持在此面板热切换模型。",
            },
            {
                "label": "Serena 中文配音",
                "ready": weights(MODEL, REVISION)
                and (ROOT / "assets/serena-reference.wav").is_file(),
                "hint": "首次配音会下载 Qwen3-TTS Base 权重，并使用项目内的参考音频。",
            },
            {
                "label": "英文主播配音",
                "ready": weights(EN_MODEL, EN_REVISION),
                "optional": True,
                "hint": "用于 YouTube 英文横屏版（Qwen3-TTS CustomVoice，支持 Ryan/Aiden/Serena/Vivian）。",
            },
            {
                "label": "来源截图",
                "ready": bool(shutil.which("npx") or shutil.which("playwright-cli"))
                and (
                    Path("/Applications/Google Chrome.app").is_dir()
                    or bool(shutil.which("google-chrome"))
                ),
                "hint": "截图使用 Chrome 和隔离在项目目录内的 Playwright CLI。",
            },
            {
                "label": "视频合成与校验",
                "ready": media,
                "hint": "需要可用的 FFmpeg 和 ffprobe（支持 Apple Silicon VideoToolbox 硬编）。",
            },
            {
                "label": "字幕精确对齐",
                "ready": weights("mlx-community/Qwen3-ForcedAligner-0.6B-8bit"),
                "optional": True,
                "hint": "可选。缺少模型时，仍可按文本比例生成字幕。",
            },
            {
                "label": "B 站自动投稿 (biliup)",
                "ready": bool(resolve_biliup_bin() and resolve_cookies_path().is_file()),
                "optional": True,
                "hint": "运行 ./studio bilibili install 安装工具，再执行 ./studio bilibili login 扫码登录。",
            },
        ]

    @app.get("/api/settings/runtime")
    def runtime_settings():
        from broadcast import _supports_videotoolbox
        from open_vivid_dub.media_tools import resolve_ffmpeg

        try:
            vt_ok = _supports_videotoolbox(resolve_ffmpeg())
        except Exception:
            vt_ok = False
        return {
            "magpie_base_url": os.getenv("MAGPIE_BASE_URL", "https://magpie.5111online.uk/v1"),
            "magpie_model": os.getenv("MAGPIE_MODEL", "river/deepseek-ai/DeepSeek-V4.1-Flash-1017"),
            "magpie_key_configured": bool(os.getenv("MAGPIE_API_KEY")),
            "magpie_reasoning_effort": os.getenv("MAGPIE_REASONING_EFFORT", "").strip().lower() or "off",
            "video_encoder": os.getenv("STUDIO_VIDEO_ENCODER", "auto"),
            "videotoolbox_available": vt_ok,
            "capture_skip_hosts": os.getenv("STUDIO_CAPTURE_SKIP_HOSTS", ""),
            "worker_idle_seconds": int(float(os.getenv("STUDIO_WORKER_IDLE_SECONDS", "240"))),
        }

    @app.get("/api/settings/magpie/models")
    def magpie_models():
        key = os.getenv("MAGPIE_API_KEY", "").strip()
        base = os.getenv("MAGPIE_BASE_URL", "https://magpie.5111online.uk/v1").rstrip("/")
        current = os.getenv("MAGPIE_MODEL", "river/deepseek-ai/DeepSeek-V4.1-Flash-1017")
        if not key:
            return {"ok": False, "error": "尚未配置 MAGPIE_API_KEY", "models": [], "current": current}
        try:
            with httpx.Client(timeout=10) as client:
                res = client.get(f"{base}/models", headers={"Authorization": f"Bearer {key}"})
                res.raise_for_status()
                data = res.json().get("data") or []
                models = [
                    {
                        "id": item.get("id", ""),
                        "label": item.get("magpie_label") or item.get("display_name") or item.get("id", ""),
                    }
                    for item in data
                    if isinstance(item, dict) and item.get("id")
                ]
            return {"ok": True, "models": models, "current": current}
        except Exception as exc:
            return {
                "ok": False,
                "error": sanitize_text(f"{type(exc).__name__}: {exc}", max_len=240),
                "models": [],
                "current": current,
            }

    @app.put("/api/settings/runtime")
    def update_runtime_settings(body: RuntimeSettingsUpdate):
        updates = {}
        if body.magpie_model is not None:
            updates["MAGPIE_MODEL"] = body.magpie_model.strip()
        if body.magpie_reasoning_effort is not None:
            updates["MAGPIE_REASONING_EFFORT"] = body.magpie_reasoning_effort
        if body.video_encoder is not None:
            updates["STUDIO_VIDEO_ENCODER"] = body.video_encoder
        if body.capture_skip_hosts is not None:
            updates["STUDIO_CAPTURE_SKIP_HOSTS"] = body.capture_skip_hosts.strip()
        if updates:
            with lock:
                for k, v in updates.items():
                    os.environ[k] = v
                _update_env_file(ENV_FILE, updates)
        return runtime_settings()

    @app.get("/api/maintenance/disk")
    def maintenance_disk(channel: str = DEFAULT_CHANNEL):
        _, ch_root, _ = ctx(channel)
        return disk_summary(ch_root, ROOT)

    @app.post("/api/maintenance/cleanup")
    def maintenance_cleanup(body: CleanupRequest | None = None, channel: str = DEFAULT_CHANNEL):
        _, ch_root, ch_store = ctx(channel)
        if any(t["state"] in ("running", "queued") for t in ch_store.history()):
            raise HTTPException(409, "有任务正在执行或排队中，请等待完成后再清理缓存")
        req = body or CleanupRequest()
        return cleanup_storage(
            ch_root, ROOT, keep_renders=req.keep_renders, prune_audio=req.prune_audio
        )

    app.mount("/", StaticFiles(directory=WEB, html=True), name="editor")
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


def serve(root, port):
    import uvicorn

    uvicorn.run(create_app(root), host="127.0.0.1", port=port)


if __name__ == "__main__":
    worker(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
