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

from video_targets import TARGETS, daily_targets, full_target

STAGES = {
    "daily": ("collect", "evidence"),
    "prepare": ("collect", "evidence", "write"),
    "translate": ("write",),
    "voice": ("voice",),
    "voice_all": ("voice",),
    "render": ("voice", "render", "verify"),
    "publish_bilibili": ("check", "upload", "finalize"),
    "publish_youtube": ("check", "upload", "finalize"),
}

_SECRET_PATTERNS = (
    (re.compile(r"sk-[A-Za-z0-9_\-]{8,}"), "sk-***"),
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]{8,}", re.I), r"\1***"),
    (re.compile(r"((?:api[_-]?key|token|secret|password)\s*[=:]\s*)([^\s'\",;]+)", re.I), r"\1***"),
    (
        re.compile(
            r'(["\']?(?:SESSDATA|bili_jct|DedeUserID__ckMd5|access_token|refresh_token|csrf)["\']?\s*[=:]\s*["\']?)([^\s\'",;}{]+)',
            re.I,
        ),
        r"\1***",
    ),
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
        self._crash_streak = 0
        self._max_crashes = 3
        self.db = self.directory / "history.sqlite3"
        self.pid_file = self.directory / "worker.pid"
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
            db.execute(
                "CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, signature TEXT, document TEXT NOT NULL)"
            )

    @contextmanager
    def connection(self, *, write=False):
        with closing(sqlite3.connect(self.db, timeout=15)) as db, db:
            db.execute("PRAGMA busy_timeout=15000")
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db

    def enqueue(self, payload, retry_of=None):
        stages = STAGES[payload["kind"]]
        if payload["kind"] == "daily":
            stages = (() if payload.get("edition") else stages) + tuple(daily_targets(payload))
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
                "steps": {k: {"state": "pending"} for k in stages},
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
            step = task["steps"].setdefault(name, {})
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

        if pids:
            def _escalate_kill(target_pids: list[int]) -> None:
                deadline = time.monotonic() + 3.0
                remaining = list(target_pids)
                while remaining and time.monotonic() < deadline:
                    alive = []
                    for pid in remaining:
                        try:
                            os.kill(pid, 0)
                            alive.append(pid)
                        except OSError:
                            pass
                    if not alive:
                        return
                    remaining = alive
                    time.sleep(0.2)
                for pid in remaining:
                    try:
                        os.killpg(pid, signal.SIGKILL)
                    except OSError:
                        try:
                            os.kill(pid, signal.SIGKILL)
                        except OSError:
                            pass

            threading.Thread(target=_escalate_kill, args=(pids,), daemon=True).start()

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
            try:
                if not self.db.is_file():
                    return
                if result == 0:
                    self._crash_streak = 0
                    self.recover_if_needed()
                    return
                pending = [
                    t for t in self.history() if t["state"] in ("running", "queued")
                ]
                if not pending:
                    self._crash_streak = 0
                    return
                cancelled_sig = result in (
                    -signal.SIGTERM,
                    -signal.SIGKILL,
                    128 + signal.SIGTERM,
                    128 + signal.SIGKILL,
                )
                if cancelled_sig and not any(t["state"] == "running" for t in pending):
                    self._crash_streak = 0
                    self.wake()
                    return
                self._crash_streak += 1
                if self._crash_streak > self._max_crashes:
                    for item in pending:
                        self.finish(
                            item["id"],
                            error="后台制作 Worker 连续异常退出，已暂停自动重试，请查看工作日志后手动重试。",
                        )
                    return
                time.sleep(min(10.0, 0.5 * (2 ** (self._crash_streak - 1))))
                self.wake()
            except (sqlite3.Error, OSError):
                return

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

    from bilibili_publish import BilibiliPublishError
    from llm_client import LLMError
    from tts_backends import TTSError
    from youtube_publish import YouTubePublishError

    if isinstance(exc, (BilibiliPublishError, YouTubePublishError, TTSError)):
        return sanitize_text(str(exc), max_len=240)
    if isinstance(exc, TimeoutError):
        return sanitize_text(str(exc), max_len=240) or "任务执行超时已中止，请检查网络或配置后重试。"
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 404:
        return "该日期的日报页面尚未发布或已移动。核对期号，稍后重试。"
    if (
        isinstance(exc, (APIStatusError, APIConnectionError, LLMError))
        or (
            isinstance(exc, KeyError)
            and ("MAGPIE_API_KEY" in str(exc) or "LLM_API_KEY" in str(exc))
        )
    ):
        return "大模型写稿请求失败。请检查「制作环境 → 文稿大模型」中的协议、Key、模型及网关连接后重试。"
    if isinstance(exc, httpx.HTTPError):
        return "日报连接失败。检查网络后重试。"
    failed = next(
        (name for name, data in task["steps"].items() if data["state"] == "failed"),
        None,
    )
    return {
        "collect": "日报日期或页面结构不匹配，请核对期号。",
        "write": "写稿失败，请检查大模型配置和网关连接后重试。",
        "evidence": "截图失败，请检查 Chrome、Node.js 和来源页面后重试。",
        "voice": "配音失败，请检查本机 TTS 权重、参考音频及磁盘空间。",
        "render": "视频合成失败，请检查 FFmpeg、素材及磁盘空间。",
        "verify": "成片未通过音画或章节校验，可重试本次制作。",
        "check": "B 站投稿前校验失败，请检查登录状态、成片与参数设置。",
        "upload": "B 站视频上传或稿件提交失败，请查看工作日志后重试。",
        "finalize": "B 站稿件后续处理失败，请查看工作日志。",
    }.get(failed, "任务执行失败，可重试并查看本地工作日志。")


def format_error_detail(exc: Exception) -> str:
    cls = type(exc).__name__
    msg = str(exc).strip().splitlines()
    first = msg[0] if msg else ""
    text = f"{cls}: {first}" if first else cls
    return sanitize_text(text, max_len=600)


class DeliveryError(RuntimeError):
    def __init__(self, result):
        self.result = result
        names = "、".join(TARGETS[key].label for key in result["failures"])
        super().__init__(f"{names}版制作失败。已通过校验的版本仍可预览和下载。")


@contextmanager
def delivery_stage(target):
    import job_progress

    observer = job_progress.observer

    def progress(name, state, values):
        observer(target, "running", {"done": 0, "total": 0, "reused": 0, "note": "", **values, "phase": name})

    with job_progress.stage(target):
        if observer is not None:
            job_progress.observer = progress
        try:
            yield
        finally:
            job_progress.observer = observer


def film_result(eid, target, version, channel="ai"):
    suffix = f"?channel={channel}" if channel != "ai" else ""
    return {
        "target": target,
        "lang": TARGETS[target].lang,
        "film": f"/media/{eid}/film/{version}/video.mp4{suffix}",
        "version": version,
    }


def render_deliveries(folder, targets, program, versions=None, *, channel="ai"):
    """Attempt each selected destination independently using the same edition and snapshots."""
    from editorial import Brief
    from hexmedia import ensure_script
    from local_editor import snapshot_copy, worker

    eid = f"{folder.parent.name}_{folder.name}"
    brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
    resolved_channel = brief.channel or channel
    versions = dict(versions or {})
    result = {"edition": eid, "deliveries": {}, "failures": {}, "versions": versions}
    for target in targets:
        lang = TARGETS[target].lang
        try:
            with delivery_stage(target):
                if lang not in versions:
                    ensure_script(brief, folder, lang=lang)
                    versions[lang] = snapshot_copy(folder, brief, lang)
                snapshot = folder / ".editor" / "scripts" / (versions[lang] + ".json")
                version = worker(
                    "render",
                    folder,
                    snapshot,
                    "",
                    program=program,
                    target=target,
                    report_titles=True,
                )
                result["deliveries"][target] = film_result(eid, target, version, resolved_channel)
        except Exception as exc:
            # Report this destination but continue with the other selected versions.
            traceback.print_tb(exc.__traceback__)
            detail = format_error_detail(exc)
            print(detail, file=sys.stderr, flush=True)
            result["failures"][target] = detail
    if result["failures"]:
        raise DeliveryError(result)
    return result


def execute(root, task):
    from datetime import date
    from types import SimpleNamespace

    from channels import channel_for_root
    from curated_news import run_channel_edition
    from editorial import Brief
    from hexmedia import ensure_script
    from hexnews import run_edition
    from local_editor import worker
    from program_audio import ProgramSettings, load_program

    kind = task["kind"]
    if kind not in STAGES:
        raise ValueError("此任务类型已停用")
    lang = task.get("lang", "zh")
    channel = task.get("channel") or channel_for_root(root).id
    if kind in ("daily", "prepare"):
        if eid := task.get("edition"):
            day, key = eid.split("_")
            folder = root / day / key
        else:
            from sources_config import effective_channel_profile

            langs = ("zh", "en") if lang == "both" else (lang,)
            eff_ch = effective_channel_profile(channel)
            if channel == "leaderboards":
                from leaderboard_edition import ensure_and_prepare_leaderboard_edition

                folder = ensure_and_prepare_leaderboard_edition(
                    day=date.fromisoformat(task["day"]),
                    output_dir=root,
                )
            elif eff_ch.source_kind == "hex2077":
                folder = run_edition(
                    SimpleNamespace(date=date.fromisoformat(task["day"]), output_dir=root, html=None, topics_only=False),
                    languages=langs if kind == "prepare" else (),
                )
            else:
                folder = run_channel_edition(
                    channel,
                    day=date.fromisoformat(task["day"]),
                    output_dir=root,
                    languages=langs if kind == "prepare" else (),
                )
            eid = f"{folder.parent.name}_{folder.name}"
        if kind == "prepare":
            return {"edition": eid, "lang": "en" if lang == "en" else "zh", "channel": channel}
        program = ProgramSettings.model_validate(task["program"]) if "program" in task else load_program(root, channel=channel)
        return render_deliveries(folder, daily_targets(task), program, versions=task.get("versions"), channel=channel)

    eid = task["edition"]
    day, key = eid.split("_")
    folder = root / day / key
    target_lang = "en" if lang == "en" else "zh"
    if kind == "translate":
        brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
        ensure_script(brief, folder, lang=target_lang)
        return {"edition": eid, "lang": target_lang, "channel": channel}
    if kind == "publish_bilibili":
        from bilibili_publish import publish_to_bilibili

        return publish_to_bilibili(
            folder,
            root,
            channel=channel,
            req=task.get("publish") or {},
            use_job_progress=True,
        )

    if kind == "publish_youtube":
        from youtube_publish import publish

        return publish(folder, task["version"], task["publish"])

    snapshot = folder / ".editor" / "scripts" / (task["version"] + ".json")
    program = ProgramSettings.model_validate(task["program"]) if "program" in task else load_program(root, channel=channel)
    if kind == "voice":
        audio = worker(kind, folder, snapshot, task["story"], program=program, lang=target_lang)
        suffix = f"?channel={channel}" if channel != "ai" else ""
        return {
            "edition": eid,
            "lang": target_lang,
            "audio": f"/media/{eid}/audio/{audio.name}{suffix}",
            "story": task["story"],
        }
    if kind == "voice_all":
        count = worker(kind, folder, snapshot, "", program=program, lang=target_lang)
        return {"edition": eid, "lang": target_lang, "voiced": count}
    target = task.get("target") or full_target(target_lang)
    version = worker("render", folder, snapshot, "", program=program, target=target)
    return {"edition": eid, **film_result(eid, target, version, channel)}


def _read_idle_seconds(default: float = 240.0) -> float:
    try:
        return max(0.0, float(os.getenv("STUDIO_WORKER_IDLE_SECONDS", str(default))))
    except ValueError:
        return default


def _read_task_timeout(default: float = 1800.0) -> float:
    try:
        return max(0.0, float(os.getenv("STUDIO_TASK_TIMEOUT_SECONDS", str(default))))
    except ValueError:
        return default


def _sync_env_file(env_path: Path, prev_keys: set[str]) -> set[str]:
    from dotenv import dotenv_values

    new_vals = dotenv_values(env_path) if env_path.is_file() else {}
    for removed_k in prev_keys - set(new_vals.keys()):
        os.environ.pop(removed_k, None)
    for k, v in new_vals.items():
        if v is not None:
            os.environ[k] = v
    if (
        os.getenv("STUDIO_HF_HUB_CACHE_AUTO") == "1"
        and "HF_HUB_CACHE" not in new_vals
        and "HUGGINGFACE_HUB_CACHE" not in new_vals
    ):
        from hexmedia import resolve_hf_cache_dir

        hub = str(resolve_hf_cache_dir())
        os.environ["HF_HUB_CACHE"] = hub
        os.environ["HUGGINGFACE_HUB_CACHE"] = hub
    return set(new_vals.keys())


def drain(root, *, idle_seconds: float = 0.0, use_env_idle: bool = False):
    import job_progress

    env_path = Path(__file__).with_name(".env")
    tracked_env_keys = _sync_env_file(env_path, set())
    if use_env_idle:
        idle_seconds = _read_idle_seconds(240.0)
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
                # Sync .env (including removed keys) so hot changes apply immediately to warm worker.
                tracked_env_keys = _sync_env_file(env_path, tracked_env_keys)
                if use_env_idle:
                    idle_seconds = _read_idle_seconds(240.0)
                tid = task["id"]
                job_progress.observer = partial(store.step, tid)
                task_timeout = _read_task_timeout(1800.0)
                use_alarm = (
                    task_timeout > 0
                    and hasattr(signal, "SIGALRM")
                    and threading.current_thread() is threading.main_thread()
                )
                prev_alarm_handler = None
                if use_alarm:
                    def _on_alarm(_signum, _frame, limit=int(task_timeout)):
                        raise TimeoutError(f"任务执行超过 {limit} 秒超时中止，请检查网络或后台日志后重试。")

                    prev_alarm_handler = signal.getsignal(signal.SIGALRM)
                    signal.signal(signal.SIGALRM, _on_alarm)
                    signal.alarm(max(1, int(task_timeout)))
                try:
                    result = execute(store.root, task)
                    store.finish(tid, result=result)
                except DeliveryError as exc:
                    store.finish(tid, error=str(exc), result=exc.result)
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
                    if use_alarm:
                        signal.alarm(0)
                        if prev_alarm_handler is not None:
                            signal.signal(signal.SIGALRM, prev_alarm_handler)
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
    idle = _read_idle_seconds(240.0)
    drain(Path(sys.argv[1]), idle_seconds=idle, use_env_idle=True)
