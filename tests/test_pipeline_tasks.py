import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from job_progress import report, stage
from local_editor import create_app
from pipeline_tasks import TaskStore, drain


class PipelineTaskTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = TaskStore(self.root)

    def test_queue_is_fifo_and_duplicate_submissions_share_one_task(self):
        payload = {"kind": "daily", "day": "2026-12-03"}
        with ThreadPoolExecutor(max_workers=6) as pool:
            ids = {task["id"] for task in pool.map(self.store.enqueue, [payload] * 12)}
        self.assertEqual(len(ids), 1)
        other = self.store.enqueue({"kind": "prepare", "day": "2026-12-02"})
        self.assertEqual(self.store.claim()["id"], ids.pop())
        self.assertEqual(self.store.claim()["id"], other["id"])
        self.assertIsNone(self.store.claim())

    def test_stale_worker_parallel_stages_failure_and_retry_snapshot(self):
        store = self.store
        old = store.enqueue({"kind": "daily", "day": "2026-12-01"})
        store.claim()
        store.step(old["id"], "collect", "running", {})
        second = store.enqueue(
            {
                "kind": "render",
                "day": "2026-12-02",
                "edition": "issue",
                "version": "specific",
                "story": "",
            }
        )

        def fail(root, task):
            with stage("voice"):
                report("voice", done=1, total=1)
            with stage("render"):
                raise ValueError("example")

        with patch("pipeline_tasks.execute", side_effect=fail):
            drain(self.root)
        persisted = TaskStore(self.root)
        self.assertEqual(
            persisted.get(old["id"])["steps"]["collect"]["state"], "failed"
        )
        failed = persisted.get(second["id"])
        self.assertEqual(failed["state"], "failed")
        self.assertEqual(failed["steps"]["voice"]["state"], "done")
        self.assertEqual(failed["steps"]["render"]["state"], "failed")
        self.assertIn("合成", failed["error"])
        with patch.object(TaskStore, "wake"):
            client = TestClient(create_app(self.root))
            task = client.post(
                f"/api/tasks/{second['id']}/retry", headers={"X-Editor": "studio"}
            ).json()
            self.assertEqual(task["version"], "specific")
            self.assertEqual(task["retry_of"], second["id"])
            self.assertEqual(
                client.post(
                    f"/api/tasks/{task['id']}/cancel", headers={"X-Editor": "studio"}
                ).json()["state"],
                "cancelled",
            )
            self.assertEqual(
                client.post(
                    f"/api/tasks/{task['id']}/cancel", headers={"X-Editor": "studio"}
                ).status_code,
                409,
            )

    def test_empty_library_can_launch_today_and_refresh_history(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        with patch.object(TaskStore, "wake"):
            client = TestClient(create_app(self.root))
            task = client.post(
                "/api/jobs", json={"kind": "daily"}, headers={"X-Editor": "studio"}
            ).json()
            self.assertEqual(
                task["day"], str(datetime.now(ZoneInfo("Asia/Shanghai")).date())
            )
            self.assertEqual(set(task["steps"]), {"collect", "evidence", "bilibili", "youtube", "douyin"})
            second_client = TestClient(create_app(self.root))
            self.assertEqual(second_client.get("/api/tasks").json(), [task])
            again = second_client.post(
                "/api/jobs", json={"kind": "daily"}, headers={"X-Editor": "studio"}
            )
            self.assertEqual(again.json()["id"], task["id"])

    def test_queued_program_settings_survive_edits_and_retries(self):
        headers = {"X-Editor": "studio"}
        client = TestClient(create_app(self.root))
        original = client.get("/api/program").json()
        changed = {**original, "opening": "", "page_turn": False, "volume": 32}
        with patch.object(TaskStore, "wake"):
            job = client.post("/api/jobs", json={"kind": "daily"}, headers=headers).json()
            client.post(f"/api/tasks/{job['id']}/cancel", headers=headers)
            response = client.put("/api/program", json=changed, headers=headers)
            self.assertEqual(response.json(), changed)
            second = client.post("/api/jobs", json={"kind": "daily"}, headers=headers).json()
            retry = client.post(f"/api/tasks/{job['id']}/retry", headers=headers).json()
        self.assertEqual(retry["program"], original)
        self.assertEqual(second["program"], changed)
        self.assertNotEqual(second["id"], retry["id"])
        self.assertEqual(
            TestClient(create_app(self.root)).get("/api/program").json(), changed
        )
        self.assertEqual(client.put("/api/program", json={**changed, "volume": 101}, headers=headers).status_code, 422)
