import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from editorial import save_json
from local_editor import create_app


class LocalEditorTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.eid = "2026-12-03_012345abcdef"
        self.folder = Path(root.name) / "2026-12-03" / "012345abcdef"
        save_json(
            self.folder / "brief.json",
            {
                "date": "2026-12-03",
                "digest_url": "https://example.org/daily/",
                "stories": [
                    {
                        "id": "news-001",
                        "topic": "机器人研究",
                        "source": "论文",
                        "url": "https://example.org/paper",
                        "facts": ["作者报告了结果"],
                    }
                ],
            },
        )
        save_json(
            self.folder / "script.json",
            {
                "stories": [
                    {
                        "id": "news-001",
                        "headline": "机器人研究",
                        "deck": "摘要",
                        "highlights": ["结果"],
                        "narration": ["作者报告了结果。"],
                    }
                ]
            },
        )
        self.client = TestClient(create_app(root.name))
        self.url = f"/api/edition/{self.eid}"
        self.headers = {"X-Editor": "studio"}

    def test_edit_conflict_and_restore(self):
        self.assertEqual(
            self.client.get("/api/library").json()["editions"][0]["id"], self.eid
        )
        original = self.client.get(self.url).json()
        data = {"previous": "作者报告了结果。", "text": "论文作者报告了新的研究结果。"}
        url = self.url + "/news-001"
        self.assertEqual(self.client.put(url, json=data).status_code, 403)
        self.assertEqual(
            self.client.put(url, json=data, headers=self.headers).status_code, 200
        )
        changed = self.client.get(self.url).json()
        self.assertEqual(changed["stories"][0]["text"], data["text"])
        self.assertIsNone(changed["stories"][0]["audio"])
        self.assertNotEqual(original["version"], changed["version"])
        self.assertEqual(
            self.client.put(
                url, json={**data, "text": "另一份文案"}, headers=self.headers
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.post(
                "/api/jobs",
                json={
                    "kind": "render",
                    "edition": self.eid,
                    "version": original["version"],
                },
                headers=self.headers,
            ).status_code,
            409,
        )
        self.client.put(
            url,
            json={"previous": data["text"], "text": data["previous"]},
            headers=self.headers,
        )
        self.assertEqual(self.client.get(self.url).json(), original)
