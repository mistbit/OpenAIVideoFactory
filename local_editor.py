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

from editorial import Brief, Script, generate_edition_titles, save_json
from hexmedia import MODEL, REVISION, ROOT, anchor_audio, verify_film, voice_cache_name
from job_progress import report
from maintenance import cleanup_storage, disk_summary
from pipeline_tasks import TaskStore, read_worker_logs, sanitize_text
from program_audio import ProgramSettings, TURN_FILE, load_program

WEB = ROOT / "editor_ui"
ENV_FILE = ROOT / ".env"


def read(path):
    return json.loads(path.read_bytes())


def editions(root):
    found = [
        f.parent
        for f in root.glob("????-??-??/*/brief.json")
        if re.fullmatch(r"[a-f0-9]{12}", f.parent.name)
        and (f.parent / "script.json").is_file()
    ]
    return sorted(
        found,
        key=lambda p: (p.parent.name, (p / "brief.json").stat().st_mtime_ns),
        reverse=True,
    )


def load_plan(folder, default_order):
    plan_path = folder / ".editor" / "plan.json"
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


def save_plan(folder, plan, default_order):
    plan_path = folder / ".editor" / "plan.json"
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


def load_copy(folder):
    script = Script.model_validate_json((folder / "script.json").read_bytes())
    draft_path = folder / ".editor" / "draft.json"
    edits = read(draft_path) if draft_path.is_file() else {}
    for story in script.stories:
        if story.id in edits:
            story.narration = [edits[story.id]]
    return script, edits


def revision(script, plan=None, default_order=None):
    payload = script.model_dump_json().encode()
    if plan and default_order is not None:
        extra = plan_extra_key(plan, default_order)
        if extra:
            payload += b"\0" + extra.encode()
    return hashlib.sha256(payload).hexdigest()[:24]


def original_render_key(folder):
    receipt = folder / "program.json"
    return read(receipt)["render_key"] if receipt.is_file() else None


def film_version(folder, key):
    renders = folder / ".editor" / "renders"
    if (renders / key / "quality.json").is_file():
        return key
    if (folder / "quality.json").is_file() and original_render_key(folder) == key:
        return "original"
    if (renders / "latest.json").is_file():
        return read(renders / "latest.json")["version"]
    return "original" if (folder / "quality.json").is_file() else None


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
    text: str = Field(min_length=1, max_length=92)
    previous: str
    title: str | None = Field(default=None, min_length=1, max_length=38)


class PlanUpdate(BaseModel):
    excluded: list[str] | None = None
    order: list[str] | None = None


class Task(BaseModel):
    kind: str
    edition: str = ""
    story: str = ""
    day: date | None = None
    version: str = ""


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


class TitleSelectRequest(BaseModel):
    selected: str | None = Field(default=None, min_length=1, max_length=60)
    description_long: str | None = Field(default=None, max_length=1200)
    description_short: str | None = Field(default=None, max_length=400)


def create_app(root):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"]
    )
    lock = threading.RLock()
    store = TaskStore(root)
    store.recover_if_needed()

    @app.middleware("http")
    async def local_writes(request: Request, call_next):
        if (
            request.method not in ("GET", "HEAD")
            and request.headers.get("X-Editor") != "studio"
        ):
            return JSONResponse({"detail": "请从本地编辑室操作"}, status_code=403)
        return await call_next(request)

    def folder_for(eid):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}_[a-f0-9]{12}", eid):
            raise HTTPException(404, "找不到这一期")
        day, key = eid.split("_")
        folder = root / day / key
        if not (folder / "brief.json").is_file():
            raise HTTPException(404, "本期素材尚未就绪")
        return folder

    @app.get("/api/library")
    def library():
        with lock:
            return {
                "editions": [
                    {"id": p.parent.name + "_" + p.name, "date": p.parent.name}
                    for p in editions(root)
                ],
                "job": current_job(),
                "today": datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat(),
            }

    @app.get("/api/edition/{eid}")
    def edition(eid: str):
        folder = folder_for(eid)
        raw_brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
        raw_script, edits = load_copy(folder)
        raw_script.check_sources(raw_brief)
        default_order = [s.id for s in raw_brief.stories]
        plan = load_plan(folder, default_order)
        excluded_set = set(plan["excluded"])
        brief, script = apply_plan(raw_brief, raw_script, plan, drop_excluded=False)
        base = f"/media/{eid}"
        rows = []
        for s, c in zip(brief.stories, script.stories, strict=True):
            text = c.narration[0]
            name = voice_cache_name(text)
            ready = (root / ".audio" / name).is_file()
            items = (
                [
                    {
                        "label": s.image_credit or "原文截图",
                        "image": f"{base}/evidence/{s.id}/main",
                        "url": str(s.evidence_page or s.url),
                    }
                ]
                if s.evidence_image
                else []
            )
            if s.supporting_image:
                items.append(
                    {
                        "label": "日报摘录",
                        "image": f"{base}/evidence/{s.id}/digest",
                        "url": str(brief.digest_url),
                    }
                )
            rows.append(
                {
                    "id": s.id,
                    "title": c.headline,
                    "topic": s.topic,
                    "section": s.section,
                    "text": text,
                    "edited": s.id in edits or s.id in plan["titles"],
                    "excluded": s.id in excluded_set,
                    "source": s.source,
                    "source_url": str(s.url),
                    "audio": f"{base}/audio/{name}" if ready else None,
                    "evidence": items,
                }
            )
        key = revision(script, plan, default_order)
        active_brief, active_script = apply_plan(
            raw_brief, raw_script, plan, drop_excluded=True
        )
        render_key = load_program(root).render_key(
            active_script, extra_key=plan_extra_key(plan, default_order)
        )
        version = film_version(folder, render_key)
        film = None
        if version:
            place = render_dir(folder, version)
            film = {
                "url": f"{base}/film/{version}/video.mp4",
                "current": (
                    original_render_key(folder) if version == "original" else version
                )
                == render_key,
                "seconds": read(place / "quality.json")["duration_seconds"],
                "chapters": read(place / "chapters.json"),
            }
        titles_path = folder / ".editor" / "titles.json"
        publish = read(titles_path) if titles_path.is_file() else None
        return {
            "id": eid,
            "date": str(brief.date),
            "source": str(brief.digest_url),
            "stories": rows,
            "version": key,
            "film": film,
            "publish": publish,
        }

    @app.post("/api/edition/{eid}/titles")
    def create_titles(eid: str, body: TitleGenerateRequest | None = None):
        folder = folder_for(eid)
        req = body or TitleGenerateRequest()
        titles_path = folder / ".editor" / "titles.json"
        previous = []
        if titles_path.is_file():
            old = read(titles_path)
            if not req.refresh and not req.style_hint.strip() and old.get("titles"):
                return old
            previous = [t.get("title", "") for t in old.get("titles") or [] if t.get("title")]
        raw_brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
        raw_script, _ = load_copy(folder)
        default_order = [s.id for s in raw_brief.stories]
        plan = load_plan(folder, default_order)
        active_brief, active_script = apply_plan(
            raw_brief, raw_script, plan, drop_excluded=True
        )
        try:
            pack = generate_edition_titles(
                active_brief,
                active_script,
                previous=previous,
                style_hint=req.style_hint,
            )
        except Exception as exc:
            raise HTTPException(
                502,
                "标题生成失败：" + sanitize_text(str(exc), max_len=160),
            ) from exc
        pack["generated_at"] = datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(
            timespec="seconds"
        )
        save_json(titles_path, pack)
        return pack

    @app.put("/api/edition/{eid}/titles")
    def select_title(eid: str, body: TitleSelectRequest):
        folder = folder_for(eid)
        titles_path = folder / ".editor" / "titles.json"
        data = (
            read(titles_path)
            if titles_path.is_file()
            else {"titles": [], "tags": [], "description_long": "", "description_short": "", "summary": ""}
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
    def update_plan(eid: str, body: PlanUpdate):
        folder = folder_for(eid)
        state_dir = folder / ".editor"
        state_dir.mkdir(exist_ok=True)
        with lock, (state_dir / "draft.lock").open("a") as disk_lock:
            fcntl.flock(disk_lock, fcntl.LOCK_EX)
            raw_brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
            default_order = [s.id for s in raw_brief.stories]
            valid = set(default_order)
            plan = load_plan(folder, default_order)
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
            save_plan(folder, plan, default_order)
        return {"ok": True}

    @app.put("/api/edition/{eid}/{sid}")
    def edit(eid: str, sid: str, body: Edit):
        folder = folder_for(eid)
        text = body.text.strip()
        if not text:
            raise HTTPException(422, "口播稿不能为空")
        state_dir = folder / ".editor"
        state_dir.mkdir(exist_ok=True)
        with lock, (state_dir / "draft.lock").open("a") as disk_lock:
            fcntl.flock(disk_lock, fcntl.LOCK_EX)
            raw_brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
            default_order = [s.id for s in raw_brief.stories]
            script, edits = load_copy(folder)
            story = next((s for s in script.stories if s.id == sid), None)
            if not story:
                raise HTTPException(404, "找不到选题")
            if story.narration[0] != body.previous and story.narration[0] != text:
                raise HTTPException(409, "这条稿件已在其他窗口更新，请重新载入后核对")
            original = next(
                s for s in read(folder / "script.json")["stories"] if s["id"] == sid
            )
            if text == original["narration"][0]:
                edits.pop(sid, None)
            else:
                edits[sid] = text
            save_json(folder / ".editor" / "draft.json", edits)
            if body.title is not None:
                title = body.title.strip()
                if not title:
                    raise HTTPException(422, "标题不能为空")
                plan = load_plan(folder, default_order)
                if title == original["headline"]:
                    plan["titles"].pop(sid, None)
                else:
                    plan["titles"][sid] = title
                save_plan(folder, plan, default_order)
        return {"ok": True}

    @app.get("/media/{eid}/evidence/{sid}/{kind}")
    def evidence(eid: str, sid: str, kind: str):
        folder = folder_for(eid)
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
    def audio(eid: str, name: str, peaks: bool = False):
        folder_for(eid)
        if not re.fullmatch(r"[0-9a-f]{64}\.wav", name):
            raise HTTPException(404, "找不到配音")
        path = root / ".audio" / name
        if not path.is_file():
            raise HTTPException(404, "当前稿件还没有配音")
        if peaks:
            return waveform(path, path.stat().st_mtime_ns)
        return FileResponse(path, media_type="audio/wav")

    @app.get("/media/{eid}/film/{version}/{asset}")
    def film(eid: str, version: str, asset: str):
        if asset not in ("video.mp4", "captions.srt", "cover.jpg"):
            raise HTTPException(404)
        place = render_dir(folder_for(eid), version)
        if not (place / asset).is_file():
            raise HTTPException(404, "成片尚未生成")
        return FileResponse(place / asset)

    def current_job():
        tasks = store.history()
        return next(
            (t for t in tasks if t["state"] == "running"), tasks[0] if tasks else {}
        )

    def submit(payload, retry_of=None):
        if payload["kind"] in ("daily", "render") and "program" not in payload:
            payload = {**payload, "program": load_program(root).model_dump()}
        task = store.enqueue(payload, retry_of)
        store.wake()
        return task

    @app.post("/api/jobs")
    def start(body: Task):
        if body.kind in ("daily", "prepare"):
            day = body.day or datetime.now(ZoneInfo("Asia/Shanghai")).date()
            return submit({"kind": body.kind, "day": str(day)})
        if body.kind not in ("voice", "voice_all", "render"):
            raise HTTPException(422, "请选择有效操作")
        folder = folder_for(body.edition)
        raw_brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
        raw_script, _ = load_copy(folder)
        default_order = [s.id for s in raw_brief.stories]
        plan = load_plan(folder, default_order)
        _, script = apply_plan(raw_brief, raw_script, plan, drop_excluded=False)
        if body.version != revision(script, plan, default_order):
            raise HTTPException(409, "稿件已更新，请重新载入后操作")
        if body.kind == "voice" and not any(s.id == body.story for s in script.stories):
            raise HTTPException(404, "找不到选题")
        save_json(
            folder / ".editor" / "scripts" / (body.version + ".json"),
            script.model_dump(mode="json"),
        )
        save_json(
            folder / ".editor" / "scripts" / (body.version + ".plan.json"),
            plan,
        )
        return submit(
            {
                "kind": body.kind,
                "day": folder.parent.name,
                "edition": body.edition,
                "version": body.version,
                "story": body.story if body.kind == "voice" else "",
            }
        )

    @app.get("/api/jobs")
    def status():
        return current_job()

    @app.get("/api/tasks")
    def history():
        return store.history()

    @app.get("/api/tasks/logs")
    def task_logs(lines: int = 80):
        return {"logs": read_worker_logs(root, lines=lines)}

    @app.post("/api/tasks/{tid}/{action}")
    def change(tid: str, action: str):
        try:
            if action == "cancel":
                return store.cancel(tid)
            old = store.get(tid)
            if action != "retry" or old["state"] not in ("failed", "cancelled"):
                raise ValueError("当前任务无法执行此操作")
            payload = {
                k: old[k]
                for k in ("kind", "day", "edition", "version", "story", "program")
                if k in old
            }
            return submit(payload, tid)
        except KeyError as exc:
            raise HTTPException(404, "任务不存在") from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/program")
    def program_settings():
        return load_program(root)

    @app.put("/api/program")
    def save_program(settings: ProgramSettings):
        save_json(root / ".program-settings.json", settings.model_dump())
        return settings

    @app.get("/media/page-turn.wav")
    def page_turn_audio():
        return FileResponse(TURN_FILE, media_type="audio/wav")

    @app.get("/api/environment")
    def environment():
        import shutil

        from huggingface_hub import try_to_load_from_cache
        from open_vivid_dub.media_tools import resolve_ffmpeg

        def weights(repo, rev=None):
            path = try_to_load_from_cache(repo, "model.safetensors", revision=rev)
            return isinstance(path, str) and Path(path).is_file()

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
                "label": "Serena 本地配音",
                "ready": weights(MODEL, REVISION)
                and (ROOT / "assets/serena-reference.wav").is_file(),
                "hint": "首次配音会下载 Qwen3-TTS 权重，并使用项目内的参考音频。",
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
            "magpie_reasoning_effort": os.getenv("MAGPIE_REASONING_EFFORT", "low"),
            "video_encoder": os.getenv("FACTORY_VIDEO_ENCODER", "auto"),
            "videotoolbox_available": vt_ok,
            "capture_skip_hosts": os.getenv("FACTORY_CAPTURE_SKIP_HOSTS", ""),
            "worker_idle_seconds": int(float(os.getenv("FACTORY_WORKER_IDLE_SECONDS", "240"))),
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
            updates["FACTORY_VIDEO_ENCODER"] = body.video_encoder
        if body.capture_skip_hosts is not None:
            updates["FACTORY_CAPTURE_SKIP_HOSTS"] = body.capture_skip_hosts.strip()
        if updates:
            with lock:
                for k, v in updates.items():
                    os.environ[k] = v
                _update_env_file(ENV_FILE, updates)
        return runtime_settings()

    @app.get("/api/maintenance/disk")
    def maintenance_disk():
        return disk_summary(root, ROOT)

    @app.post("/api/maintenance/cleanup")
    def maintenance_cleanup(body: CleanupRequest | None = None):
        if any(t["state"] in ("running", "queued") for t in store.history()):
            raise HTTPException(409, "有任务正在执行或排队中，请等待完成后再清理缓存")
        req = body or CleanupRequest()
        return cleanup_storage(
            root, ROOT, keep_renders=req.keep_renders, prune_audio=req.prune_audio
        )

    app.mount("/", StaticFiles(directory=WEB, html=True), name="editor")
    return app


def worker(kind, folder, snapshot, sid, *, program=None):
    from broadcast import export_broadcast

    script = Script.model_validate_json(snapshot.read_bytes())
    raw_brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
    default_order = [s.id for s in raw_brief.stories]
    plan_file = snapshot.with_suffix(".plan.json")
    plan = read(plan_file) if plan_file.is_file() else load_plan(folder, default_order)
    brief, script = apply_plan(raw_brief, script, plan, drop_excluded=False)
    script.check_sources(brief)
    cache = folder.parents[1] / ".audio"
    if kind == "voice":
        story = next(s for s in script.stories if s.id == sid)
        return anchor_audio(story.narration, cache, force=True)[0]
    active_brief, active_script = apply_plan(raw_brief, script, plan, drop_excluded=True)
    if kind == "voice_all":
        lines = [line for s in active_script.stories for line in s.narration]
        paths = anchor_audio(lines, cache, force=False)
        return len(paths)
    program = program or load_program(folder.parents[1])
    key = program.render_key(
        active_script, extra_key=plan_extra_key(plan, default_order)
    )
    renders = folder / ".editor" / "renders"
    renders.mkdir(parents=True, exist_ok=True)
    destination = renders / key
    if not (destination / "quality.json").is_file():
        paths = anchor_audio(
            program.narration(
                (line for s in active_script.stories for line in s.narration),
                script=active_script,
            ),
            cache,
        )
        with tempfile.TemporaryDirectory(dir=renders) as tmp:
            out = Path(tmp) / "edition"
            out.mkdir()
            duration = export_broadcast(
                active_brief, active_script, paths, out, folder, program=program
            )
            save_json(
                out / "quality.json",
                verify_film(out, read(out / "chapters.json"), duration),
            )
            save_json(out / "script.json", active_script.model_dump(mode="json"))
            if not destination.exists():
                out.rename(destination)
    else:
        count = (
            sum(len(s.narration) for s in active_script.stories)
            + bool(program.opening)
            + bool(program.closing)
        )
        report("voice", "done", done=count, total=count, reused=count)
        report("render", "done", done=count, total=count, reused=count)
        chapters = read(destination / "chapters.json")
        verify_film(destination, chapters, chapters[-1]["end"])
    save_json(renders / "latest.json", {"version": key})
    return key


def serve(root, port):
    import uvicorn

    uvicorn.run(create_app(root), host="127.0.0.1", port=port)


if __name__ == "__main__":
    worker(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
