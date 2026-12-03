"""A durable, serial local production queue. The worker lives independently of the UI."""

import fcntl
import json
import sqlite3
import subprocess
import sys
import threading
import traceback
import uuid
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

STAGES = {
    "daily": ("collect", "write", "evidence", "voice", "render", "verify"),
    "prepare": ("collect", "write", "evidence"),
    "voice": ("voice",),
    "render": ("voice", "render", "verify"),
}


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
            step = task["steps"][name]
            step.setdefault("started", stamp())
            if state in ("done", "failed"):
                step["finished"] = stamp()
            step.update(state=state, **info)

        self.mutate(task_id, apply)

    def finish(self, task_id, *, error=None, result=None):
        def apply(task):
            task.update(
                state="failed" if error else "done",
                finished=stamp(),
                error=error or "",
                result=result,
            )
            if error:
                for step in task["steps"].values():
                    if step["state"] == "running":
                        step.update(state="failed", finished=stamp())

        return self.mutate(task_id, apply)

    def cancel(self, task_id):
        def change(task):
            if task["state"] != "queued":
                raise ValueError("只能取消尚未开始的任务")
            task.update(state="cancelled", finished=stamp())

        return self.mutate(task_id, change)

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
            with (self.directory / "worker.log").open("a") as log:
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
                # If the interpreter died mid-job, a fresh drain records the interruption.
                if any(task["state"] == "running" for task in self.history()):
                    self.wake()

        threading.Thread(target=reap, daemon=True).start()

    def recover_if_needed(self):
        if any(t["state"] in ("running", "queued") for t in self.history()):
            self.wake()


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


def execute(root, task):
    from datetime import date
    from types import SimpleNamespace

    from editorial import save_json
    from hexnews import run_edition
    from local_editor import load_copy, revision, worker

    kind = task["kind"]
    if kind in ("daily", "prepare"):
        folder = run_edition(
            SimpleNamespace(
                date=date.fromisoformat(task["day"]),
                output_dir=root,
                html=None,
                topics_only=False,
                prepare=True,
            )
        )
        eid = f"{folder.parent.name}_{folder.name}"
        if kind == "prepare":
            return {"edition": eid}
        script, _ = load_copy(folder)
        version = revision(script)
        snapshot = folder / ".editor" / "scripts" / (version + ".json")
        save_json(snapshot, script.model_dump(mode="json"))
    else:
        eid = task["edition"]
        day, key = eid.split("_")
        folder = root / day / key
        version = task["version"]
        snapshot = folder / ".editor" / "scripts" / (version + ".json")
    if kind == "voice":
        audio = worker(kind, folder, snapshot, task["story"])
        return {
            "edition": eid,
            "audio": f"/media/{eid}/audio/{audio.name}",
            "story": task["story"],
        }
    from program_audio import ProgramSettings

    program = ProgramSettings.model_validate(task.get("program", {}))
    version = worker("render", folder, snapshot, "", program=program)
    return {
        "edition": eid,
        "film": f"/media/{eid}/film/{version}/video.mp4",
        "version": version,
    }


def drain(root):
    from dotenv import load_dotenv

    import job_progress

    load_dotenv(Path(__file__).with_name(".env"))
    store = TaskStore(root)
    with (store.directory / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for old in store.history():
            if old["state"] == "running":
                store.finish(
                    old["id"], error="上次制作进程意外停止，可重试并复用已生成的素材。"
                )
        while task := store.claim():
            tid = task["id"]
            job_progress.observer = partial(store.step, tid)
            try:
                result = execute(store.root, task)
                store.finish(tid, result=result)
            except Exception as exc:  # noqa: BLE001 - isolate a failed job and keep draining the queue
                # Print frame locations and the exception class; provider errors can contain credentials.
                traceback.print_tb(exc.__traceback__)
                print(type(exc).__name__, file=sys.stderr, flush=True)
                store.finish(tid, error=explain(exc, store.get(tid)))
            finally:
                job_progress.observer = None


if __name__ == "__main__":
    drain(Path(sys.argv[1]))
