"""A durable, serial local production queue. The worker lives independently of the UI."""

import fcntl
import json
import os
import re
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import uuid
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

STAGES = {
    "daily": ("collect", "write", "evidence", "voice", "render", "verify"),
    "prepare": ("collect", "write", "evidence"),
    "translate": ("write",),
    "voice": ("voice",),
    "voice_all": ("voice",),
    "render": ("voice", "render", "verify"),
    "clip": ("voice", "render", "verify"),
    "clip_auto": ("write", "voice", "render", "verify"),
}

_SECRET_PATTERNS = (
    (re.compile(r"sk-[A-Za-z0-9_\-]{8,}"), "sk-***"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{8,}", re.I), r"\1***"),
    (re.compile(r"((?:api[_-]?key|token|secret|password)\s*[=:]\s*)([^\s'\",;]+)", re.I), r"\1***"),
)


def sanitize_text(text: str, *, max_len: int = 800) -> str:
    cleaned = str(text or "")
    for pattern, repl in _SECRET_PATTERNS:
        cleaned = pattern.sub(repl, cleaned)
    if max_len and len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 1] + "…"
    return cleaned


def stamp():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class TaskStore:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.directory = self.root / ".tasks"
        self.directory.mkdir(parents=True, exist_ok=True)
        self._dispatch = threading.Lock()
        self._process = None
        self.db = self.directory / "history.sqlite3"
        self.pid_file = self.directory / "worker.pid"
        with self.connection() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, signature TEXT, document TEXT NOT NULL)"
            )

    @contextmanager
    def connection(self, *, write=False):
        with closing(sqlite3.connect(self.db, timeout=15)) as db, db:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db

    def enqueue(self, payload, retry_of=None):
        signature = json.dumps(payload, sort_keys=True)
        with self.connection(write=True) as db:
            existing = db.execute(
                """SELECT document FROM tasks WHERE signature=?
                AND json_extract(document,'$.state') IN ('queued','running') LIMIT 1""",
                (signature,),
            ).fetchone()
            if existing:
                return json.loads(existing[0])
            task = {
                **payload,
                "id": uuid.uuid4().hex,
                "state": "queued",
                "created": stamp(),
                "started": None,
                "finished": None,
                "result": None,
                "error": "",
                "error_detail": "",
                "retry_of": retry_of,
                "steps": {k: {"state": "pending"} for k in STAGES[payload["kind"]]},
            }
            db.execute(
                "INSERT INTO tasks VALUES (?,?,?)",
                (task["id"], signature, json.dumps(task)),
            )
            return task

    def history(self):
        with self.connection() as db:
            rows = db.execute("SELECT document FROM tasks ORDER BY rowid DESC")
            return [json.loads(row[0]) for row in rows]

    def get(self, task_id):
        with self.connection() as db:
            row = db.execute(
                "SELECT document FROM tasks WHERE id=?", (task_id,)
            ).fetchone()
        if not row:
            raise KeyError(task_id)
        return json.loads(row[0])

    def mutate(self, task_id, update):
        with self.connection(write=True) as db:
            row = db.execute(
                "SELECT document FROM tasks WHERE id=?", (task_id,)
            ).fetchone()
            if not row:
                raise KeyError(task_id)
            task = json.loads(row[0])
            update(task)
            db.execute(
                "UPDATE tasks SET document=? WHERE id=?", (json.dumps(task), task_id)
            )
            return task

    def step(self, task_id, name, state, info):
        def apply(task):
            if task["state"] == "cancelled":
                return
            step = task["steps"][name]
            step.setdefault("started", stamp())
            if state in ("done", "failed"):
                step["finished"] = stamp()
            step.update(state=state, **info)

        self.mutate(task_id, apply)

    def finish(self, task_id, *, error=None, error_detail=None, result=None):
        def apply(task):
            if task["state"] == "cancelled":
                return
            task.update(
                state="failed" if error else "done",
                finished=stamp(),
                error=error or "",
                error_detail=sanitize_text(error_detail) if error_detail else "",
                result=result,
            )
            if error:
                for step in task["steps"].values():
                    if step["state"] == "running":
                        step.update(state="failed", finished=stamp())

        return self.mutate(task_id, apply)

    def _terminate_worker(self):
        pids = []
        with self._dispatch:
            if self._process is not None and self._process.poll() is None:
                pids.append(self._process.pid)
        if self.pid_file.is_file():
            try:
                pid = int(self.pid_file.read_text().strip())
                if pid > 0 and pid not in pids:
                    pids.append(pid)
            except (OSError, ValueError):
                pass
        for pid in pids:
            try:
                os.killpg(pid, signal.SIGTERM)
            except OSError:
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    pass

    def cancel(self, task_id):
        was_running = False

        def change(task):
            nonlocal was_running
            if task["state"] not in ("queued", "running"):
                raise ValueError("只能取消排队中或运行中的任务")
            was_running = task["state"] == "running"
            task.update(
                state="cancelled",
                finished=stamp(),
                error="任务已被手动中止。" if was_running else "",
            )
            if was_running:
                for step in task["steps"].values():
                    if step["state"] == "running":
                        step.update(state="failed", finished=stamp())

        result = self.mutate(task_id, change)
        if was_running:
            self._terminate_worker()
        return result

    def claim(self):
        with self.connection(write=True) as db:
            row = db.execute("""SELECT document FROM tasks WHERE json_extract(document,'$.state')='queued'
                              ORDER BY rowid LIMIT 1""").fetchone()
            if not row:
                return None
            task = json.loads(row[0])
            task.update(state="running", started=stamp())
            db.execute(
                "UPDATE tasks SET document=? WHERE id=?", (json.dumps(task), task["id"])
            )
            return task

    def wake(self):
        with self._dispatch:
            if self._process is not None and self._process.poll() is None:
                return
            log_path = self.directory / "worker.log"
            try:
                from maintenance import rotate_log_if_needed

                rotate_log_if_needed(log_path)
            except Exception:
                pass
            with log_path.open("a") as log:
                process = subprocess.Popen(
                    [
                        sys.executable,
                        "-u",
                        str(Path(__file__).resolve()),
                        str(self.root),
                    ],
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL,
                    start_new_session=True,
                )
            self._process = process

        # A submission can arrive after the last queue check and before process exit.
        def reap():
            result = process.wait()
            if result == 0:
                self.recover_if_needed()
            else:
                # If the interpreter died mid-job or was cancelled while others wait, wake again.
                if any(task["state"] in ("running", "queued") for task in self.history()):
                    self.wake()

        threading.Thread(target=reap, daemon=True).start()

    def recover_if_needed(self):
        if any(t["state"] in ("running", "queued") for t in self.history()):
            self.wake()


def read_worker_logs(root: Path, lines: int = 80) -> str:
    log_path = Path(root).resolve() / ".tasks" / "worker.log"
    if not log_path.is_file():
        return ""
    try:
        content = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    tail = "\n".join(content[-max(1, min(lines, 400)) :])
    return sanitize_text(tail, max_len=24000)


def explain(exc, task):
    import httpx
    from openai import APIConnectionError, APIStatusError

    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 404:
        return "该日期的日报页面尚未发布或已移动。核对期号，稍后重试。"
    if (
        isinstance(exc, (APIStatusError, APIConnectionError))
        or isinstance(exc, KeyError)
        and "MAGPIE_API_KEY" in str(exc)
    ):
        return "Magpie 写稿请求失败。检查制作环境中的 Key、模型及网关连接后重试。"
    if isinstance(exc, httpx.HTTPError):
        return "日报连接失败。检查网络后重试。"
    failed = next(
        (name for name, data in task["steps"].items() if data["state"] == "failed"),
        None,
    )
    return {
        "collect": "日报日期或页面结构不匹配，请核对期号。",
        "write": "写稿失败，请检查 Magpie 配置和网关后重试。",
        "evidence": "截图失败，请检查 Chrome、Node.js 和来源页面后重试。",
        "voice": "配音失败，请检查本机 TTS 权重、参考音频及磁盘空间。",
        "render": "视频合成失败，请检查 FFmpeg、素材及磁盘空间。",
        "verify": "成片未通过音画或章节校验，可重试本次制作。",
    }.get(failed, "任务执行失败，可重试并查看本地工作日志。")


def format_error_detail(exc: Exception) -> str:
    cls = type(exc).__name__
    msg = str(exc).strip().splitlines()
    first = msg[0] if msg else ""
    text = f"{cls}: {first}" if first else cls
    return sanitize_text(text, max_len=600)


def execute(root, task):
    from datetime import date
    from types import SimpleNamespace

    from clips import clip_slug, generate_clip_draft, load_clip, render_clip, save_clip
    from editorial import Brief, save_json
    from hexnews import run_edition, write_script
    from local_editor import load_copy, revision, worker
    from program_audio import ProgramSettings, load_program

    kind = task["kind"]
    lang = task.get("lang", "zh")
    if kind in ("daily", "prepare"):
        folder = run_edition(
            SimpleNamespace(
                date=date.fromisoformat(task["day"]),
                output_dir=root,
                html=None,
                topics_only=False,
                prepare=True,
                lang=lang,
            )
        )
        eid = f"{folder.parent.name}_{folder.name}"
        if kind == "prepare":
            return {"edition": eid, "lang": lang}
        target_lang = "en" if lang == "en" else "zh"
        script, _ = load_copy(folder, lang=target_lang)
        version = revision(script, lang=target_lang)
        snapshot = folder / ".editor" / "scripts" / (version + ".json")
        save_json(snapshot, script.model_dump(mode="json"))
        program = ProgramSettings.model_validate(task.get("program", {}))
        rendered = worker("render", folder, snapshot, "", program=program, lang=target_lang)
        return {
            "edition": eid,
            "lang": target_lang,
            "film": f"/media/{eid}/film/{rendered}/video.mp4",
            "version": rendered,
        }

    eid = task["edition"]
    day, key = eid.split("_")
    folder = root / day / key

    if kind == "translate":
        brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
        target_lang = "en" if lang == "en" else "zh"
        write_script(brief, folder, lang=target_lang)
        return {"edition": eid, "lang": target_lang}

    if kind in ("clip", "clip_auto"):
        brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
        sid = task["story"]
        target_lang = "en" if lang == "en" else "zh"
        aspect = task.get("aspect") or "9:16"
        clip = None if kind == "clip_auto" else load_clip(folder, sid, target_lang)
        if clip is None:
            clip = generate_clip_draft(
                brief,
                sid,
                lang=target_lang,
                aspect=aspect,
                style_hint=task.get("style_hint", ""),
            )
            save_clip(folder, clip)
        program = (
            ProgramSettings.model_validate(task["program"])
            if "program" in task
            else load_program(root)
        )
        ver, _, _ = render_clip(
            folder, brief, clip, program, audio_cache=root / ".audio"
        )
        slug = clip_slug(sid, target_lang)
        return {
            "edition": eid,
            "story": sid,
            "lang": target_lang,
            "clip": f"/media/{eid}/clip/{slug}/{ver}/video.mp4",
            "version": ver,
        }

    version = task["version"]
    snapshot = folder / ".editor" / "scripts" / (version + ".json")
    target_lang = "en" if lang == "en" else "zh"
    if kind == "voice":
        audio = worker(kind, folder, snapshot, task["story"], lang=target_lang)
        return {
            "edition": eid,
            "lang": target_lang,
            "audio": f"/media/{eid}/audio/{audio.name}",
            "story": task["story"],
        }
    if kind == "voice_all":
        count = worker(kind, folder, snapshot, "", lang=target_lang)
        return {
            "edition": eid,
            "lang": target_lang,
            "voiced": count,
        }
    program = ProgramSettings.model_validate(task.get("program", {}))
    rendered = worker("render", folder, snapshot, "", program=program, lang=target_lang)
    return {
        "edition": eid,
        "lang": target_lang,
        "film": f"/media/{eid}/film/{rendered}/video.mp4",
        "version": rendered,
    }


def drain(root, *, idle_seconds: float = 0.0):
    from dotenv import load_dotenv

    import job_progress

    env_path = Path(__file__).with_name(".env")
    load_dotenv(env_path)
    store = TaskStore(root)
    with (store.directory / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        store.pid_file.write_text(str(os.getpid()), encoding="utf-8")
        try:
            for old in store.history():
                if old["state"] == "running":
                    store.finish(
                        old["id"], error="上次制作进程意外停止，可重试并复用已生成的素材。"
                    )
            idle_deadline = None
            while True:
                task = store.claim()
                if task is None:
                    if idle_seconds <= 0:
                        break
                    now = time.monotonic()
                    if idle_deadline is None:
                        idle_deadline = now + idle_seconds
                    if now >= idle_deadline:
                        break
                    time.sleep(0.3)
                    continue
                idle_deadline = None
                # Reload .env so hot-changed model / encoder settings apply immediately to warm worker.
                load_dotenv(env_path, override=True)
                tid = task["id"]
                job_progress.observer = partial(store.step, tid)
                try:
                    result = execute(store.root, task)
                    store.finish(tid, result=result)
                except Exception as exc:  # noqa: BLE001 - isolate a failed job and keep draining the queue
                    # Print frame locations and the exception class; provider errors can contain credentials.
                    traceback.print_tb(exc.__traceback__)
                    print(format_error_detail(exc), file=sys.stderr, flush=True)
                    store.finish(
                        tid,
                        error=explain(exc, store.get(tid)),
                        error_detail=format_error_detail(exc),
                    )
                finally:
                    job_progress.observer = None
        finally:
            try:
                if store.pid_file.is_file() and store.pid_file.read_text().strip() == str(os.getpid()):
                    store.pid_file.unlink(missing_ok=True)
            except OSError:
                pass
            try:
                from hexmedia import release_anchor_model

                release_anchor_model()
            except Exception:
                pass


if __name__ == "__main__":
    try:
        idle = max(0.0, float(os.getenv("FACTORY_WORKER_IDLE_SECONDS", "240")))
    except ValueError:
        idle = 240.0
    drain(Path(sys.argv[1]), idle_seconds=idle)
