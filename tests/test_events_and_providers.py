import json
import tempfile
import unittest
from datetime import datetime, time, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx

from events import group_events, link_key
from intake import (
    SHANGHAI,
    archive,
    finish_previous_window,
    gather,
    last_checkpoint,
    select_candidates,
)
from xnews import PROVIDERS, select_provider, x_source


def record(key, publisher, headline, link, refs=(), body=""):
    return {
        "id": key,
        "source": publisher,
        "topic": headline,
        "facts": [body or headline],
        "channel": "x" if publisher.startswith("@") else "rss",
        "url": link,
        "published_at": "2026-12-03T09:00:00+08:00",
        "publication_date": "2026-12-03",
        "cited_urls": list(refs),
    }


class Events(unittest.TestCase):
    def test_cross_language_shared_release_and_shortlist(self):
        release = "https://example.org/releases/voice-4"
        rows = [
            record("r", "example.org", "Introducing Voice 4", release),
            record(
                "x",
                "@creator",
                "语音新品今日上线",
                "https://x.com/creator/status/24",
                [release + "?utm_source=X"],
            ),
            record("c", "@cn", "现已发布", "https://x.com/cn/status/25", [release]),
        ]
        groups = group_events("2026-12-03", rows)
        self.assertEqual(groups, group_events("2026-12-03", list(reversed(rows))))
        self.assertEqual(len(groups), 1)
        event = groups[0]
        self.assertEqual(len(event["merge_reasons"]), 3)
        with tempfile.TemporaryDirectory() as tmp:
            inbox, brief = Path(tmp) / "in.json", Path(tmp) / "out.json"
            inbox.write_text(
                json.dumps({"date": "2026-12-03", "candidates": rows, "events": groups})
            )
            select_candidates(inbox, [event["aliases"][0]], brief)
            story = json.loads(brief.read_text())["stories"][0]
            self.assertEqual(story["id"], "r")
            self.assertEqual(set(story["event_urls"]), {r["url"] for r in rows[1:]})
            with self.assertRaises(ValueError):
                select_candidates(inbox, ["x", "c"], brief)

    def test_topic_alone_roundup_and_different_versions_stay_apart(self):
        headline = "Introducing Gemini 4 Live for intelligent eyewear"
        rows = [
            record(
                str(i),
                f"@watch{i}",
                headline,
                f"https://x.com/watch{i}/status/{100 + i}",
            )
            for i in range(4)
        ]
        rows.extend(
            [
                record(
                    "other",
                    "blog.test",
                    "Introducing Gemini Tasks",
                    "https://blog.test/news/tasks",
                ),
                record(
                    "v5",
                    "paper.test",
                    headline.replace("4", "5"),
                    "https://paper.test/press/gemini-5",
                ),
                record(
                    "roundup",
                    "@week",
                    "Weekly AI roundup",
                    "https://x.com/week/status/111",
                    [rows[0]["url"]],
                ),
            ]
        )
        self.assertEqual(
            sorted(len(e["member_ids"]) for e in group_events("2026-12-03", rows)),
            [1, 1, 1, 4],
        )

    def test_shared_background_does_not_bridge_two_events(self):
        a, b = "https://org.test/news/model", "https://org.test/news/search"
        rows = [
            record("a", "models", "Model announcement", a),
            record("b", "search", "Search announcement", b),
            record(
                "x",
                "@analyst",
                "Two developments",
                "https://x.com/analyst/status/33",
                [a, b],
            ),
        ]
        groups = group_events("2026-12-03", rows)
        self.assertFalse(any({"a", "b"} <= set(e["member_ids"]) for e in groups))
        for url in (
            "https://t.co/abc",
            "https://org.test/pricing",
            "https://docs.org.test/v2/guide",
            "https://github.com/org/repo",
        ):
            self.assertIsNone(link_key(url))
        self.assertEqual(
            link_key("https://arxiv.org/pdf/2612.00001v2.pdf"),
            link_key("https://huggingface.co/papers/2612.00001"),
        )
        self.assertNotEqual(
            link_key("https://github.com/org/repo/releases/tag/v2"),
            link_key("https://github.com/org/repo/releases/tag/v3"),
        )


class Provider(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(SHANGHAI)
        self.day = self.now.date() - timedelta(days=1)
        self.start = datetime.combine(self.day, time.min, SHANGHAI)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "news.sqlite3"

    @patch.dict("os.environ", {"X_BEARER_TOKEN": "", "TWITTERAPI_IO_KEY": "fixture"})
    def test_vendor_auth_filtering_and_cursor_resume(self):
        self.assertEqual(select_provider("auto"), "twitterapi-io")
        with patch.dict("os.environ", {"X_BEARER_TOKEN": "official"}):
            self.assertEqual(select_provider("auto"), "official")
        stamp = self.start + timedelta(hours=1)
        base = {
            "id": "123",
            "text": "Release notes",
            "author": {"userName": "Demo"},
            "createdAt": stamp.strftime("%a %b %d %H:%M:%S %z %Y"),
            "entities": {"urls": [{"expanded_url": "https://org.test/news/one"}]},
        }

        def handle(req):
            self.assertEqual(req.url.host, "api.twitterapi.io")
            self.assertEqual(req.headers["x-api-key"], "fixture")
            self.assertNotIn("authorization", req.headers)
            self.assertIn(
                f"since_time:{int(self.start.timestamp())}", req.url.params["query"]
            )
            self.assertIn("from:Demo", req.url.params["query"])
            self.assertEqual(req.url.params["queryType"], "Latest")
            if "cursor" in req.url.params:
                self.assertEqual(req.url.params["cursor"], "page2")
                return httpx.Response(200, json={"tweets": [], "has_next_page": False})
            return httpx.Response(
                200,
                json={
                    "tweets": [
                        base,
                        dict(base, isRetweet=True),
                        dict(base, author={"userName": "outsider"}),
                    ],
                    "has_next_page": True,
                    "next_cursor": "page2",
                },
            )

        with httpx.Client(transport=httpx.MockTransport(handle)) as client:
            call = (client, self.day, self.now, [], [], ["Demo"], True, 1)
            rows, cov = gather(*call, provider="twitterapi-io")
            first = archive(self.db, self.day, self.now.isoformat(), rows, cov)
            self.assertEqual(cov[-1]["state"], "partial")
            self.assertEqual(
                first["candidates"][0]["cited_urls"], ["https://org.test/news/one"]
            )
            self.assertEqual(cov[-1]["received"], 1)
            self.assertIsNone(last_checkpoint(self.db, self.day, ["Demo"], "official"))
            state = last_checkpoint(self.db, self.day, ["Demo"], "twitterapi-io")
            rows, cov = gather(*call, state, "twitterapi-io")
            self.assertEqual(cov[-1]["state"], "ok")
            self.assertIsNone(cov[-1]["checkpoint"]["next"])

    @patch.dict("os.environ", {"TWITTERAPI_IO_KEY": "fixture"})
    def test_error_responses_never_advance_checkpoint(self):
        for body in (
            {"error": 503},
            {"has_next_page": True, "tweets": []},
            {"has_next_page": False, "tweets": [{}]},
        ):
            with (
                self.subTest(body=body),
                httpx.Client(
                    transport=httpx.MockTransport(
                        lambda req, b=body: httpx.Response(200, json=b)
                    )
                ) as c,
            ):
                _, cov = gather(
                    c,
                    self.day,
                    self.now,
                    [],
                    [],
                    ["Demo"],
                    True,
                    1,
                    provider="twitterapi-io",
                )
                self.assertIn(cov[-1]["state"], {"failed", "partial"})
                self.assertNotIn("checkpoint", cov[-1])

    def test_archive_preserves_full_post_and_evidence_routes(self):
        full = x_source(
            "Demo",
            "123",
            self.start,
            "First long sentence and more",
            ["https://org.test/news/one"],
        )
        clip = x_source("Demo", "123", self.start, "First long sentence…")
        clip.text_may_be_truncated = True
        for i, (s, route) in enumerate([(full, "active"), (clip, "index")]):
            result = archive(
                self.db,
                self.day,
                (self.now + timedelta(seconds=i)).isoformat(),
                [(s, "x", route)],
                [],
            )
        item = result["candidates"][0]
        self.assertEqual(item["facts"], full.facts)
        self.assertFalse(item.get("text_may_be_truncated", False))
        self.assertEqual(item["discovered_via"], ["active", "index"])
        self.assertEqual(item["cited_urls"], ["https://org.test/news/one"])

    @patch.dict("os.environ", {"TWITTERAPI_IO_KEY": "fixture"})
    def test_monitor_finishes_last_window_at_shanghai_midnight(self):
        endpoint, _ = PROVIDERS["twitterapi-io"]
        cutoff = self.start + timedelta(hours=23)
        coverage = [
            {
                "channel": "x-api",
                "source": endpoint,
                "provider": "twitterapi-io",
                "accounts": ["Demo"],
                "checkpoint": {
                    "start": self.start.isoformat(),
                    "end": cutoff.isoformat(),
                    "next": None,
                },
            }
        ]
        archive(self.db, self.day, self.now.isoformat(), [], coverage)

        def handle(req):
            window_end = self.start + timedelta(days=1)
            self.assertIn(
                f"until_time:{int(window_end.timestamp())}", req.url.params["query"]
            )
            return httpx.Response(200, json={"tweets": [], "has_next_page": False})

        with httpx.Client(transport=httpx.MockTransport(handle)) as c:
            args = (
                c,
                self.db,
                self.day + timedelta(days=1),
                self.now + timedelta(minutes=1),
                ["Demo"],
                "twitterapi-io",
                1,
            )
            self.assertEqual(finish_previous_window(*args)["state"], "ok")
            self.assertIsNone(finish_previous_window(*args))
