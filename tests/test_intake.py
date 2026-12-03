import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone, time
from pathlib import Path
from unittest.mock import patch

import httpx

from intake import SHANGHAI, archive, gather, last_checkpoint, select_candidates
from xnews import post_time

INDEX = "https://daily.example/issue"
RSS = "https://rss.example/feed"
X = "https://x.com"


def post_id(stamp):
    return str((int(stamp.timestamp() * 1000) - 1288834974657) << 22)


class IntakeTest(unittest.TestCase):
    def setUp(self):
        self.day = datetime.now(SHANGHAI).date() - timedelta(days=1)
        self.start = datetime.combine(self.day, time.min, SHANGHAI)
        self.now = datetime.now(timezone.utc)
        self.one = post_id(self.start)
        self.two = post_id(self.start + timedelta(hours=1))
        self.candidates = tempfile.TemporaryDirectory()
        self.addCleanup(self.candidates.cleanup)
        self.root = Path(self.candidates.name)

    def test_public_trace_day_boundary_shortlist_replay(self):
        old = post_id(self.start - timedelta(seconds=1))
        other_day = post_id(self.start + timedelta(days=1))

        def reply(req):
            if str(req.url) == RSS:
                return httpx.Response(
                    200,
                    text=f"<rss><channel><item><title>AI release</title><link>https://company.example/news</link><pubDate>{self.start.isoformat()}</pubDate></item></channel></rss>",
                )
            if req.url.host == "daily.example":
                return httpx.Response(
                    200,
                    text="".join(
                        f'<a href="{X}/Demo/status/{i}?id=aa">s</a>'
                        for i in (self.one, self.one, old, other_day)
                    ),
                )
            self.assertNotIn("authorization", req.headers)
            link = f"{X}/Demo/status/{self.one}"
            self.assertEqual(req.url.params["url"], link)
            return httpx.Response(
                200,
                json={
                    "author_url": f"{X}/Demo",
                    "url": link,
                    "html": "<blockquote><p>Full <b>post</b><br>text</p>Dec 2</blockquote>",
                },
            )

        with httpx.Client(transport=httpx.MockTransport(reply)) as client:
            rows, coverage = gather(
                client,
                self.day,
                self.now,
                [RSS],
                [INDEX, INDEX + "-copy"],
                [],
                False,
                1,
            )
        self.assertEqual(
            (coverage[1]["linked_unique"], coverage[1]["outside_window"]), (3, 2)
        )
        self.assertEqual(post_time(self.one), self.start)
        db = self.root / "inbox.db"
        for _ in range(2):
            data = archive(db, self.day, self.now.isoformat(), rows, coverage)
        self.assertEqual(len(data["candidates"]), 2)
        post = next(s for s in data["candidates"] if s["channel"] == "x")
        self.assertEqual(post["facts"], ["Full post text"])
        self.assertEqual(post["discovered_via"], [INDEX, INDEX + "-copy"])
        inbox = self.root / "inbox.json"
        inbox.write_text(json.dumps(data))
        dest = self.root / "brief.json"
        select_candidates(inbox, [post["id"]], dest)
        self.assertEqual(
            json.loads(dest.read_text())["stories"][0]["publication_date"],
            str(self.day),
        )
        stale = archive(db, self.day, self.now.isoformat(), [], [])
        self.assertFalse(any(c["seen_this_run"] for c in stale["candidates"]))

    @patch.dict("os.environ", {"X_BEARER_TOKEN": "mock"})
    def test_active_search_resume_and_rate_limit(self):
        account = ["Demo"]
        pages = []

        def handle(req):
            self.assertEqual(req.headers.get("Authorization"), "Bearer mock")
            pages.append(dict(req.url.params))
            second = "next_token" in req.url.params
            i = self.two if second else self.one
            return httpx.Response(
                200,
                json={
                    "includes": {"users": [{"id": "2", "username": "Demo"}]},
                    "data": [
                        {
                            "id": i,
                            "created_at": post_time(i).isoformat(),
                            "text": "summary",
                            "author_id": "2",
                        }
                    ],
                    "meta": {} if second else {"next_token": "second"},
                },
            )

        db = self.root / "archive.sqlite"
        with httpx.Client(transport=httpx.MockTransport(handle)) as c:
            rows, cover = gather(c, self.day, self.now, [], [], account, True, 1)
            self.assertEqual(cover[0]["state"], "partial")
            archive(db, self.day, self.now.isoformat(), rows, cover)
            state = last_checkpoint(db, self.day, account)
            self.assertEqual(state["next"], "second")
            bad = httpx.MockTransport(
                lambda req: httpx.Response(429, headers={"x-rate-limit-reset": "123"})
            )
            with httpx.Client(transport=bad) as limited:
                _, failure = gather(
                    limited, self.day, self.now, [], [], account, True, 1, state
                )
            self.assertIn("429", failure[0]["error"])
            rows, cover = gather(c, self.day, self.now, [], [], account, True, 1, state)
            self.assertEqual(cover[0]["state"], "ok")
            snap = archive(db, self.day, self.now.isoformat(), rows, cover)
            self.assertEqual(len(snap["candidates"]), 2)
            self.assertNotIn("next_token", pages[0])
            self.assertEqual(pages[1]["next_token"], "second")
            self.assertEqual(pages[0]["end_time"], pages[1]["end_time"])
            state = last_checkpoint(db, self.day, account)
            _, again = gather(c, self.day, self.now, [], [], account, True, 1, state)
            self.assertEqual(again[0]["pages"], 0)

    @patch.dict("os.environ", {"X_BEARER_TOKEN": ""})
    def test_absent_credential_is_visible(self):
        with httpx.Client(
            transport=httpx.MockTransport(lambda req: self.fail("意外访问网络"))
        ) as c:
            rows, coverage = gather(c, self.day, self.now, [], [], ["Demo"], True, 1)
        self.assertFalse(rows)
        self.assertEqual(coverage[0]["state"], "awaiting_credentials")
        self.assertIn("X_BEARER_TOKEN", coverage[0]["error"])
