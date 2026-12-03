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
from zoneinfo import ZoneInfo

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from editorial import Brief, Script, save_json
from hexmedia import MODEL, REVISION, ROOT, anchor_audio, verify_film, voice_cache_name
from job_progress import report
from pipeline_tasks import TaskStore
from program_audio import ProgramSettings, TURN_FILE, load_program

WEB = ROOT / "editor_ui"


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


def load_copy(folder):
    script = Script.model_validate_json((folder / "script.json").read_bytes())
    draft_path = folder / ".editor" / "draft.json"
    edits = read(draft_path) if draft_path.is_file() else {}
    for story in script.stories:
        if story.id in edits:
            story.narration = [edits[story.id]]
    return script, edits


def revision(script):
    return hashlib.sha256(script.model_dump_json().encode()).hexdigest()[:24]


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


class Edit(BaseModel):
    text: str = Field(min_length=1, max_length=92)
    previous: str


class Task(BaseModel):
    kind: str
    edition: str = ""
    story: str = ""
    day: date | None = None
    version: str = ""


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
        brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
        script, edits = load_copy(folder)
        script.check_sources(brief)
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
                    "edited": s.id in edits,
                    "source": s.source,
                    "source_url": str(s.url),
                    "audio": f"{base}/audio/{name}" if ready else None,
                    "evidence": items,
                }
            )
        key = revision(script)
        render_key = load_program(root).render_key(script)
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
        return {
            "id": eid,
            "date": str(brief.date),
            "source": str(brief.digest_url),
            "stories": rows,
            "version": key,
            "film": film,
        }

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
        if body.kind not in ("voice", "render"):
            raise HTTPException(422, "请选择有效操作")
        folder = folder_for(body.edition)
        script, _ = load_copy(folder)
        if body.version != revision(script):
            raise HTTPException(409, "稿件已更新，请重新载入后操作")
        if body.kind == "voice" and not any(s.id == body.story for s in script.stories):
            raise HTTPException(404, "找不到选题")
        save_json(
            folder / ".editor" / "scripts" / (body.version + ".json"),
            script.model_dump(mode="json"),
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
                for k in ("kind", "day", "edition", "version", "story","program")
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
        return FileResponse(TURN_FILE,media_type="audio/wav")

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
                "hint": "在项目 .env 填写 MAGPIE_API_KEY 后重启编辑室。状态仅检查是否已配置。",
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
                "hint": "截图使用 Chrome 和 Node.js 的 npx，或已安装的 Playwright CLI。",
            },
            {
                "label": "视频合成与校验",
                "ready": media,
                "hint": "需要可用的 FFmpeg 和 ffprobe。",
            },
            {
                "label": "字幕精确对齐",
                "ready": weights("mlx-community/Qwen3-ForcedAligner-0.6B-8bit"),
                "optional": True,
                "hint": "可选。缺少模型时，仍可按文本比例生成字幕。",
            },
        ]

    app.mount("/", StaticFiles(directory=WEB, html=True), name="editor")
    return app


def worker(kind, folder, snapshot, sid, *, program=None):
    from broadcast import export_broadcast

    script = Script.model_validate_json(snapshot.read_bytes())
    brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
    script.check_sources(brief)
    cache = folder.parents[1] / ".audio"
    if kind == "voice":
        story = next(s for s in script.stories if s.id == sid)
        return anchor_audio(story.narration, cache, force=True)[0]
    program = program or load_program(folder.parents[1])
    key = program.render_key(script)
    renders = folder / ".editor" / "renders"
    renders.mkdir(parents=True, exist_ok=True)
    destination = renders / key
    if not (destination / "quality.json").is_file():
        paths = anchor_audio(program.narration(line for s in script.stories for line in s.narration), cache)
        with tempfile.TemporaryDirectory(dir=renders) as tmp:
            out = Path(tmp) / "edition"
            out.mkdir()
            duration = export_broadcast(brief, script, paths, out, folder, program=program)
            save_json(
                out / "quality.json",
                verify_film(out, read(out / "chapters.json"), duration),
            )
            save_json(out / "script.json", script.model_dump(mode="json"))
            if not destination.exists():
                out.rename(destination)
    else:
        count = sum(len(s.narration) for s in script.stories) + bool(program.opening) + bool(program.closing)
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
