import errno
import json
import os
import shutil
import tempfile
import time
import unittest
import wave
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

import httpx
import numpy as np
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from channels import CHANNELS, channel_for_root, get_channel
from curated_news import (
    _dedupe_and_merge,
    collect_candidates,
    curate_stories,
    render_issue_html,
    selection_page,
)
from digest import canonical_masthead_section, extract_metric_callout, localize_section
from editorial import Brief, Script, save_json
from hexmedia import tts_spoken_text, verify_film
from hexnews import write_script
from local_editor import create_app
from pipeline_tasks import render_deliveries
from program_audio import ProgramSettings, default_program_for_channel, load_program
from video_targets import TARGETS

SHANGHAI = ZoneInfo("Asia/Shanghai")


@contextmanager
def _patient_tempdir():
    # Linux CI: rmdir(output) races a sidecar recreated between scandir and rmdir.
    path = tempfile.mkdtemp()
    try:
        yield path
    finally:
        delay = 0.05
        for attempt in range(6):
            try:
                shutil.rmtree(path)
                break
            except OSError as exc:
                if exc.errno not in (errno.ENOTEMPTY, errno.EBUSY) or attempt == 5:
                    raise
                time.sleep(delay)
                delay *= 2


def _write_tone(path: Path, seconds: float = 1.1, rate: int = 24000, freq: float = 360.0):
    t = np.arange(int(seconds * rate), dtype=np.float32) / rate
    env = 0.5 + 0.5 * np.sin(2 * np.pi * 2.5 * t)
    samples = (0.24 * env * np.sin(2 * np.pi * freq * t) * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(samples.tobytes())


class ChannelsAndHardTechTests(unittest.TestCase):
    def test_channel_registry_and_program_defaults_compatibility(self):
        self.assertIn("ai", CHANNELS)
        self.assertIn("hardtech", CHANNELS)
        self.assertEqual(channel_for_root(Path("/tmp/output/hex2077")).id, "ai")
        self.assertEqual(channel_for_root(Path("/tmp/output/hardtech")).id, "hardtech")
        with self.assertRaises(ValueError):
            get_channel("unknown-channel")

        # Default ProgramSettings() must remain byte-compatible with AI channel.
        bare = ProgramSettings()
        ai_default = default_program_for_channel("ai")
        self.assertEqual(bare, ai_default)

        ht_default = default_program_for_channel("hardtech")
        self.assertEqual(ht_default.en_voice, "Aiden")
        self.assertIn("硬核科技", ht_default.opening)

        script = Script.model_validate(
            {
                "stories": [
                    {
                        "id": "news-001",
                        "headline": "英伟达发布新架构芯片",
                        "deck": "新芯片发布",
                        "highlights": ["3 纳米制程"],
                        "narration": ["英伟达公布新一代芯片规格。"],
                    }
                ]
            }
        )
        dyn_ai = ai_default.model_copy(update={"dynamic_opening": True})
        dyn_ht = ht_default.model_copy(update={"dynamic_opening": True})
        self.assertIn(
            "AI资讯",
            dyn_ai.opening_text(script, lang="zh", issue_date=date(2026, 12, 6), channel="ai"),
        )
        self.assertIn(
            "硬科技资讯",
            dyn_ht.opening_text(script, lang="zh", issue_date=date(2026, 12, 6), channel="hardtech"),
        )
        self.assertNotEqual(
            ai_default.render_key(script, lang="zh", issue_date=date(2026, 12, 6), channel="ai"),
            ai_default.render_key(script, lang="zh", issue_date=date(2026, 12, 6), channel="hardtech"),
        )

        # Metric callouts for hardware & EV domains
        self.assertEqual(extract_metric_callout("采用 3 纳米工艺制程，续航达 700 公里。", lang="zh"), "3 纳米")
        self.assertEqual(extract_metric_callout("Built on a 3nm process with 700 km range.", lang="en"), "3nm")
        self.assertEqual(localize_section("芯片与算力硬件", "en", channel="hardtech"), "Chips & Silicon")

    def test_collect_curate_and_issue_html_contract(self):
        rss_nvidia = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>NVIDIA</title>
          <item>
            <title>NVIDIA Unveils Rubin Ultra 3nm GPU Rack</title>
            <link>https://nvidianews.nvidia.com/news/rubin-ultra?utm_source=rss</link>
            <pubDate>Sun, 06 Dec 2026 01:00:00 +0000</pubDate>
            <description>NVIDIA announced Rubin Ultra on a 3nm process with 288GB HBM4.</description>
          </item>
        </channel></rss>"""
        rss_toms = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>Toms</title>
          <item>
            <title>Black Friday SSD Deals: Save $80 on 4TB NVMe</title>
            <link>https://www.tomshardware.com/deals/ssd-sale</link>
            <pubDate>Sun, 06 Dec 2026 02:00:00 +0000</pubDate>
            <description>Best SSD deal right now.</description>
          </item>
          <item>
            <title>NVIDIA Unveils Rubin Ultra 3nm GPU Rack Specs</title>
            <link>https://www.tomshardware.com/pc-components/gpus/rubin-ultra</link>
            <pubDate>Sun, 06 Dec 2026 02:10:00 +0000</pubDate>
            <description>Details on https://nvidianews.nvidia.com/news/rubin-ultra specs.</description>
          </item>
        </channel></rss>"""
        rss_verge = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>Verge</title>
          <item>
            <title>Review: The best holiday rom-com movies on streaming</title>
            <link>https://www.theverge.com/entertainment/movies</link>
            <pubDate>Sun, 06 Dec 2026 03:00:00 +0000</pubDate>
            <description>Streaming recommendations for December.</description>
          </item>
          <item>
            <title>Apple tests foldable OLED MacBook hardware prototype</title>
            <link>https://www.theverge.com/tech/apple-foldable-macbook</link>
            <pubDate>Sun, 06 Dec 2026 03:15:00 +0000</pubDate>
            <description>A new 18-inch foldable OLED laptop prototype is reportedly under testing.</description>
          </item>
        </channel></rss>"""
        rss_ithome = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>ITHome</title>
          <item>
            <title>京东国补直降 500 元，叠加优惠券立减</title>
            <link>https://www.ithome.com/0/800/001.htm</link>
            <pubDate>Sun, 06 Dec 2026 09:00:00 +0800</pubDate>
            <description>促销信息。</description>
          </item>
          <item>
            <title>比亚迪新一代固态电池完成装车冬测，续航突破 1000 公里</title>
            <link>https://www.ithome.com/0/800/002.htm</link>
            <pubDate>Sun, 06 Dec 2026 09:30:00 +0800</pubDate>
            <description>比亚迪宣布固态电池完成高寒测试。</description>
          </item>
        </channel></rss>"""
        spaceflight_json = json.dumps(
            {
                "results": [
                    {
                        "title": "SpaceX launches Starship Flight 12 orbital refueling test",
                        "url": "https://nasaspaceflight.com/2026/12/starship-flight-12/",
                        "news_site": "NASASpaceflight",
                        "summary": "SpaceX completed orbital propellant transfer milestone.",
                        "published_at": "2026-12-06T01:45:00Z",
                    }
                ]
            }
        )

        def handler(request: httpx.Request) -> httpx.Response:
            u = str(request.url)
            if "nvidianews.nvidia.com" in u:
                return httpx.Response(200, text=rss_nvidia)
            if "tomshardware.com" in u:
                return httpx.Response(200, text=rss_toms)
            if "theverge.com" in u:
                return httpx.Response(200, text=rss_verge)
            if "ithome.com" in u:
                return httpx.Response(200, text=rss_ithome)
            if "spaceflightnewsapi.net" in u:
                return httpx.Response(200, json=json.loads(spaceflight_json))
            return httpx.Response(200, text="<rss version='2.0'><channel></channel></rss>")

        day = date(2026, 12, 6)
        now = datetime(2026, 12, 6, 12, 0, tzinfo=SHANGHAI)
        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            candidates, coverage = collect_candidates("hardtech", day, now=now, client=client)

        self.assertEqual(len(coverage), len(CHANNELS["hardtech"].feeds))
        titles = [c["topic"] for c in candidates]
        self.assertTrue(any("Rubin Ultra" in t for t in titles))
        self.assertTrue(any("foldable OLED" in t for t in titles))
        self.assertTrue(any("固态电池" in t for t in titles))
        self.assertTrue(any("Starship Flight 12" in t for t in titles))
        # Deal & off-topic entertainment items must be filtered out.
        self.assertFalse(any("Black Friday" in t for t in titles))
        self.assertFalse(any("rom-com" in t for t in titles))
        self.assertFalse(any("国补直降" in t for t in titles))
        # NVIDIA official announcement and Tom's Hardware article referencing it should merge, preferring official tier.
        rubin = next(c for c in candidates if "Rubin Ultra" in c["topic"])
        self.assertEqual(rubin["source"], "NVIDIA Newsroom")
        self.assertEqual(rubin["event_size"], 2)

        # Offline deterministic curation works without MAGPIE_API_KEY.
        with patch.dict(os.environ, {"MAGPIE_API_KEY": ""}, clear=False):
            brief_offline = curate_stories("hardtech", day, candidates, target_count=4, use_llm=True)
        self.assertTrue(brief_offline.is_daily)
        self.assertTrue(brief_offline.curated)
        self.assertIsNone(brief_offline.digest_url)
        self.assertEqual(brief_offline.channel, "hardtech")
        self.assertEqual(len(brief_offline.stories), 4)

        # LLM curation rejects fabricated IDs on first attempt, then succeeds on retry.
        c0, c1 = candidates[0], candidates[1]
        bad_reply = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({
                "items": [{"id": "fake-id-999", "section": "芯片与算力硬件", "topic": "假新闻", "summary": "不应通过"}]
            })))]
        )
        good_reply = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({
                "items": [
                    {
                        "id": c0["id"],
                        "section": "未知错误栏目",
                        "topic": "英伟达公布 3 纳米芯片架构",
                        "summary": "英伟达公布新一代芯片与 288G HBM4 内存规格。",
                    },
                    {
                        "id": c1["id"],
                        "section": "机器人与航天",
                        "topic": "星舰完成第十二次轨道测试",
                        "summary": "SpaceX 完成轨道推进剂转移验证。",
                    },
                ]
            })))]
        )
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "curate-cache"
            with patch.dict(os.environ, {"MAGPIE_API_KEY": "test-key"}, clear=False):
                with patch("curated_news.OpenAI") as mock_openai:
                    mock_client = mock_openai.return_value.__enter__.return_value
                    mock_client.chat.completions.create.side_effect = [bad_reply, good_reply]
                    brief_llm = curate_stories(
                        "hardtech", day, candidates, target_count=2, cache_dir=cache_dir, use_llm=True
                    )
            self.assertEqual(len(brief_llm.stories), 2)
            # Invalid section falls back to candidate's default section.
            self.assertEqual(brief_llm.stories[0].section, c0["section"])
            html = render_issue_html(brief_llm, CHANNELS["hardtech"])
            self.assertIn('<h3 id="sec-1">', html)
            for s in brief_llm.stories:
                self.assertIn(f"<strong>{s.topic}</strong>", html)
            selection_page(brief_llm, Path(tmp), CHANNELS["hardtech"])
            self.assertTrue((Path(tmp) / "topics.html").is_file())

    def test_hardtech_three_platform_e2e_render_and_api_isolation(self):
        with _patient_tempdir() as tmp:
            root = Path(tmp) / "output" / "hex2077"
            ht_root = Path(tmp) / "output" / "hardtech"
            eid = "2026-12-06_abcdef012345"
            folder = ht_root / "2026-12-06" / "abcdef012345"
            folder.mkdir(parents=True)

            ev = folder / "ev.png"
            im = Image.new("RGB", (900, 360), "white")
            ImageDraw.Draw(im).rectangle((20, 20, 860, 140), fill="#e6f4f1")
            im.save(ev)

            brief = Brief.model_validate(
                {
                    "date": "2026-12-06",
                    "channel": "hardtech",
                    "curated": True,
                    "edition_style": "briefing",
                    "date_basis": "北京时间（UTC+8）；多源按发布时间筛选、去重并自动编审。",
                    "stories": [
                        {
                            "id": "news-001",
                            "topic": "英伟达公布 3 纳米架构芯片",
                            "section": "芯片与算力硬件",
                            "source": "NVIDIA Newsroom",
                            "url": "https://nvidianews.nvidia.com/rubin",
                            "facts": ["采用 3 纳米工艺制程，配备 288GB 内存。"],
                            "evidence_image": "ev.png",
                            "image_credit": "资讯摘要",
                            "publication_date": "2026-12-05",
                        },
                        {
                            "id": "news-002",
                            "topic": "星舰完成轨道推进剂转移测试",
                            "section": "机器人与航天",
                            "source": "Spaceflight News",
                            "url": "https://nasaspaceflight.com/starship-12",
                            "facts": ["完成关键在轨补加验证。"],
                            "evidence_image": "ev.png",
                            "image_credit": "引用页正文",
                            "publication_date": "2026-12-06",
                        },
                    ],
                }
            )
            save_json(folder / "brief.json", brief.model_dump(mode="json", exclude_defaults=True))
            save_json(
                folder / "script.json",
                {
                    "stories": [
                        {
                            "id": "news-001",
                            "headline": "英伟达公布 3 纳米芯片",
                            "deck": "新一代硬件发布",
                            "highlights": ["3 纳米制程"],
                            "narration": ["英伟达发布新一代 3 纳米架构芯片，面向超大规模计算。"],
                            "beats": [{"shot": "source", "graphic": "evidence"}],
                        },
                        {
                            "id": "news-002",
                            "headline": "星舰完成轨道补加测试",
                            "deck": "航天进展",
                            "highlights": ["在轨补加"],
                            "narration": ["星舰在第十二次试飞中完成轨道推进剂转移验证。"],
                            "beats": [{"shot": "source", "graphic": "evidence"}],
                        },
                    ]
                },
            )
            save_json(
                folder / "script.en.json",
                {
                    "stories": [
                        {
                            "id": "news-001",
                            "headline": "Nvidia Details 3nm Architecture",
                            "deck": "Next-gen GPU",
                            "highlights": ["3nm process"],
                            "narration": ["Nvidia revealed its next-generation 3nm compute architecture."],
                            "section": "Chips & Silicon",
                            "source_label": "NVIDIA Newsroom",
                            "beats": [{"shot": "source", "graphic": "evidence"}],
                        },
                        {
                            "id": "news-002",
                            "headline": "Starship Completes Orbital Fuel Test",
                            "deck": "Spaceflight milestone",
                            "highlights": ["Propellant transfer"],
                            "narration": ["SpaceX completed a key orbital propellant transfer test on Flight 12."],
                            "section": "Robotics & Space",
                            "source_label": "Spaceflight News",
                            "beats": [{"shot": "source", "graphic": "evidence"}],
                        },
                    ]
                },
            )

            def fake_anchor(lines, cache, *, force=False, lang="zh", voice=None):
                cache.mkdir(parents=True, exist_ok=True)
                out = []
                for idx, line in enumerate(lines):
                    p = cache / f"{lang}-{idx}-{abs(hash(line)) % 100000}.wav"
                    if force or not p.is_file():
                        _write_tone(p, seconds=0.8)
                    out.append(p)
                return out

            program = load_program(ht_root, channel="hardtech").model_copy(
                update={"opening": "", "closing": "", "opening_en": "", "closing_en": "", "section_cards": True}
            )
            with (
                patch("hexmedia.anchor_audio", side_effect=fake_anchor),
                patch("local_editor.anchor_audio", side_effect=fake_anchor),
                patch("broadcast.try_to_load_from_cache", return_value=None),
            ):
                result = render_deliveries(
                    folder,
                    ["bilibili", "douyin", "youtube"],
                    program,
                    channel="hardtech",
                )

            self.assertEqual(set(result["deliveries"]), {"bilibili", "douyin", "youtube"})
            for target_key in ("bilibili", "douyin", "youtube"):
                self.assertIn("?channel=hardtech", result["deliveries"][target_key]["film"])
                ver = result["deliveries"][target_key]["version"]
                render_path = folder / ".editor" / "renders" / ver
                chapters = json.loads((render_path / "chapters.json").read_bytes())
                verify_film(
                    render_path,
                    chapters,
                    chapters[-1]["end"],
                    dimensions=TARGETS[target_key].dimensions,
                )
                prog = json.loads((render_path / "program.json").read_bytes())
                self.assertEqual(prog["target"], target_key)

            # Multi-channel API isolation via create_app
            client = TestClient(create_app(root))
            ai_lib = client.get("/api/library").json()
            ht_lib = client.get("/api/library?channel=hardtech").json()
            self.assertEqual(ai_lib["channel"], "ai")
            self.assertEqual(ai_lib["editions"], [])
            self.assertEqual(ht_lib["channel"], "hardtech")
            self.assertEqual([e["id"] for e in ht_lib["editions"]], [eid])
            self.assertEqual([c["id"] for c in ht_lib["channels"]], ["ai", "hardtech", "dev", "auto", "leaderboards"])

            ed = client.get(f"/api/edition/{eid}?channel=hardtech").json()
            self.assertEqual(ed["channel"], "hardtech")
            self.assertIsNone(ed["coverage"])
            self.assertIn("?channel=hardtech", ed["stories"][0]["evidence"][0]["image"])
            self.assertIn("?channel=hardtech", ed["deliveries"]["bilibili"]["film"]["url"])

            save_json(
                folder / "coverage.json",
                {
                    "channel": "hardtech",
                    "date": "2026-12-06",
                    "sources": [
                        {"source": "NVIDIA Newsroom", "section": "芯片与算力硬件", "kind": "rss", "state": "ok", "received": 3},
                        {"source": "Apple Newsroom", "section": "消费电子与终端", "kind": "rss", "state": "failed", "received": 0, "error": "Timeout"},
                    ],
                },
            )
            ed_cov = client.get(f"/api/edition/{eid}?channel=hardtech").json()
            self.assertEqual(ed_cov["coverage"]["total"], 2)
            self.assertEqual(ed_cov["coverage"]["ok"], 1)
            self.assertEqual(ed_cov["coverage"]["failed"], 1)

            with patch.dict(os.environ, {"MAGPIE_REASONING_EFFORT": ""}, clear=False):
                self.assertEqual(
                    client.get("/api/settings/runtime").json()["magpie_reasoning_effort"],
                    "off",
                )

            ev_resp = client.get(ed["stories"][0]["evidence"][0]["image"])
            self.assertEqual(ev_resp.status_code, 200)
            film_resp = client.get(ed["deliveries"]["douyin"]["film"]["cover_url"])
            self.assertEqual(film_resp.status_code, 200)

            ai_prog = client.get("/api/program").json()
            ht_prog = client.get("/api/program?channel=hardtech").json()
            self.assertEqual(ai_prog["en_voice"], "Ryan")
            self.assertEqual(ht_prog["en_voice"], "Aiden")

            with patch("pipeline_tasks.TaskStore.wake"):
                job = client.post(
                    "/api/jobs",
                    json={"kind": "prepare", "day": "2026-12-06", "channel": "hardtech"},
                    headers={"X-Editor": "studio"},
                ).json()
            self.assertEqual(job["channel"], "hardtech")
            self.assertEqual(len(client.get("/api/tasks").json()), 0)
            self.assertEqual(len(client.get("/api/tasks?channel=hardtech").json()), 1)
            self.assertEqual(client.get("/api/channels/activity").json(), {"hardtech": 1})
            self.assertEqual(client.get("/api/library").json()["channel_active"], {"hardtech": 1})

            # Symmetric startup on hardtech root still allows explicit ?channel=ai switch
            ht_client = TestClient(create_app(ht_root))
            self.assertEqual(ht_client.get("/api/library").json()["channel"], "hardtech")
            self.assertEqual(ht_client.get("/api/library").json()["default_channel"], "hardtech")
            self.assertEqual(ht_client.get("/api/library?channel=ai").json()["channel"], "ai")
            self.assertEqual(ht_client.get("/api/library?channel=ai").json()["editions"], [])
            ht_client.close()
            client.close()

    def test_source_diversity_units_and_deterministic_en_section(self):
        day = date(2026, 12, 6)
        raw_rows = []
        # 12 prolific IT之家 items + diverse hardware/EV/space sources (>= 24 total).
        for idx in range(12):
            raw_rows.append(
                {
                    "id": f"it-{idx}",
                    "channel": "rss",
                    "source": "IT之家",
                    "url": f"https://example.org/it/{idx}",
                    "norm_url": f"https://example.org/it/{idx}",
                    "topic": f"IT之家硬件快讯 {idx}",
                    "facts": [f"新品发布规格说明 {idx}"],
                    "section": "消费电子与终端",
                    "tier": "media",
                    "published_at": f"2026-12-06T15:{10 + idx:02d}:00+08:00",
                }
            )
        for src, sec, count in (
            ("Apple Newsroom", "消费电子与终端", 3),
            ("9to5Mac", "消费电子与终端", 3),
            ("NVIDIA Newsroom", "芯片与算力硬件", 3),
            ("Electrek", "新能源与智驾", 3),
            ("NASA", "机器人与航天", 3),
        ):
            for idx in range(count):
                raw_rows.append(
                    {
                        "id": f"{src}-{idx}",
                        "channel": "rss",
                        "source": src,
                        "url": f"https://example.org/{src.replace(' ', '')}/{idx}",
                        "norm_url": f"https://example.org/{src.replace(' ', '')}/{idx}",
                        "topic": f"{src} 发布重大进展 {idx}",
                        "facts": [f"{src} 原文说明 {idx}"],
                        "section": sec,
                        "tier": "official" if "Newsroom" in src or src == "NASA" else "media",
                        "published_at": f"2026-12-06T08:{10 + idx:02d}:00+08:00",
                    }
                )
        pool = _dedupe_and_merge(day, raw_rows, CHANNELS["hardtech"].sections)
        it_count = sum(1 for row in pool if row["source"] == "IT之家")
        other_ce = {row["source"] for row in pool if row["section"] == "消费电子与终端"}
        self.assertLessEqual(it_count, 5)
        self.assertIn("Apple Newsroom", other_ce)
        self.assertIn("9to5Mac", other_ce)

        # Hardtech Chinese TTS unit expansions.
        spoken = tts_spoken_text("手机配 5000mAh 电池、笔记本 80Wh 电池、车端 100kWh、主频 3.8GHz、3nm 制程。")
        for expected in ("5000 毫安时", "80 瓦时", "100 千瓦时", "3.8 吉赫兹", "3 纳米"):
            self.assertIn(expected, spoken)

        # English script locks section deterministically from channel section_en mapping.
        brief = Brief.model_validate(
            {
                "date": "2026-12-06",
                "channel": "hardtech",
                "curated": True,
                "edition_style": "briefing",
                "stories": [
                    {
                        "id": "news-001",
                        "topic": "车企发布电池与机器人战略",
                        "section": "新能源与智驾",
                        "source": "Electrek",
                        "url": "https://electrek.co/example",
                        "facts": ["公司公布相关展望。"],
                    }
                ],
            }
        )
        mismatched_reply = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps(
                            {
                                "items": [
                                    {
                                        "id": "news-001",
                                        "section": "Robotics & Space",
                                        "source_label": "Electrek",
                                        "title": "EV Maker Outlines Battery Roadmap",
                                        "spoken": "Electrek reports the automaker shared new long-term targets this week.",
                                    }
                                ]
                            }
                        )
                    )
                )
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"MAGPIE_API_KEY": "test-key"}, clear=False):
                with patch("hexnews.OpenAI") as mock_openai:
                    mock_openai.return_value.__enter__.return_value.chat.completions.create.return_value = mismatched_reply
                    en_script = write_script(brief, Path(tmp), lang="en")
        self.assertEqual(en_script.stories[0].section, "EVs & Autonomy")

    def test_dev_and_auto_channels_collection_filtering_and_units(self):
        self.assertIn("dev", CHANNELS)
        self.assertIn("auto", CHANNELS)
        self.assertEqual(channel_for_root(Path("/tmp/output/dev")).id, "dev")
        self.assertEqual(channel_for_root(Path("/tmp/output/auto")).id, "auto")
        self.assertEqual(default_program_for_channel("dev").en_voice, "Vivian")
        self.assertEqual(default_program_for_channel("auto").en_voice, "Aiden")

        self.assertEqual(localize_section("开源与热门仓库", "en", channel="dev"), "Open Source")
        self.assertEqual(localize_section("智驾与智能座舱", "en", channel="auto"), "Autonomy & Cockpit")
        self.assertEqual(canonical_masthead_section("Rust Compiler", "en", channel="dev"), "Languages & Frameworks")
        self.assertEqual(canonical_masthead_section("Robotaxi & FSD", "en", channel="auto"), "Autonomy & Cockpit")

        self.assertEqual(extract_metric_callout("峰值功率达 580 千瓦，延迟仅 12 毫秒。", lang="zh"), "580 千瓦")
        self.assertEqual(extract_metric_callout("Delivers 1,000 hp and 420 miles of range.", lang="en"), "420 miles")
        self.assertEqual(extract_metric_callout("Surpassed 2,400 GitHub stars in two days.", lang="en"), "2,400 stars")
        spoken = tts_spoken_text("电机功率 480kW，极速 250km/h，扭矩 650N·m，响应 8ms。")
        for expected in ("480 千瓦", "250 公里每小时", "650 牛米", "8 毫秒"):
            self.assertIn(expected, spoken)

        day = date(2026, 12, 7)
        now = datetime(2026, 12, 7, 20, 0, tzinfo=SHANGHAI)

        gh_json = json.dumps(
            {
                "items": [
                    {
                        "full_name": "acme/fast-sql",
                        "html_url": "https://github.com/acme/fast-sql",
                        "description": "Embedded zero-copy SQL engine written in Rust",
                        "stargazers_count": 1850,
                        "language": "Rust",
                        "created_at": "2026-12-06T09:00:00Z",
                        "pushed_at": "2026-12-07T06:00:00Z",
                    }
                ]
            }
        )
        hn_json = json.dumps(
            {
                "hits": [
                    {
                        "objectID": "420001",
                        "title": "PostgreSQL 19 adds zero-downtime schema migration hooks",
                        "url": "https://example.dev/postgres-19-hooks",
                        "points": 320,
                        "num_comments": 95,
                        "created_at": "2026-12-07T04:00:00Z",
                    },
                    {
                        "objectID": "420002",
                        "title": "Why ancient Roman roads lasted two millennia",
                        "url": "https://example.org/roman-roads",
                        "points": 210,
                        "num_comments": 64,
                        "created_at": "2026-12-07T05:00:00Z",
                    },
                ]
            }
        )

        def dev_handler(request: httpx.Request) -> httpx.Response:
            u = str(request.url)
            if "api.github.com/search/repositories" in u:
                return httpx.Response(200, content=gh_json.encode())
            if "hn.algolia.com" in u:
                return httpx.Response(200, content=hn_json.encode())
            return httpx.Response(
                200,
                content=b'<?xml version="1.0"?><rss version="2.0"><channel></channel></rss>',
            )

        with httpx.Client(transport=httpx.MockTransport(dev_handler)) as dev_client:
            dev_cands, dev_cov = collect_candidates("dev", day, now=now, client=dev_client)
        self.assertEqual(len(dev_cov), len(CHANNELS["dev"].feeds))
        dev_urls = {c["url"] for c in dev_cands}
        self.assertIn("https://github.com/acme/fast-sql", dev_urls)
        self.assertIn("https://example.dev/postgres-19-hooks", dev_urls)
        self.assertNotIn("https://example.org/roman-roads", dev_urls)

        ithome_rss = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>ITHome</title>
          <item>
            <title>比亚迪发布新一代刀片电池与高阶智驾系统</title>
            <link>https://www.ithome.com/0/801/100.htm</link>
            <pubDate>Mon, 07 Dec 2026 03:00:00 +0000</pubDate>
            <description>新车支持 800V 超充与城市领航辅助驾驶。</description>
          </item>
          <item>
            <title>苹果为 iPhone 推送新固件，修复锁屏小组件闪烁</title>
            <link>https://www.ithome.com/0/801/101.htm</link>
            <pubDate>Mon, 07 Dec 2026 03:10:00 +0000</pubDate>
            <description>面向手机终端的例行系统更新。</description>
          </item>
        </channel></rss>"""
        electrek_rss = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>Electrek</title>
          <item>
            <title>Rivian R2 electric SUV enters trial production ahead of launch</title>
            <link>https://electrek.co/2026/12/07/rivian-r2-trial/</link>
            <pubDate>Mon, 07 Dec 2026 05:00:00 +0000</pubDate>
            <description>Rivian confirmed new battery pack specs for the electric SUV.</description>
          </item>
          <item>
            <title>New commuter electric bike launches with lightweight frame</title>
            <link>https://electrek.co/2026/12/07/commuter-ebike/</link>
            <pubDate>Mon, 07 Dec 2026 05:30:00 +0000</pubDate>
            <description>Two-wheel e-bike for city cycling.</description>
          </item>
        </channel></rss>"""

        def auto_handler(request: httpx.Request) -> httpx.Response:
            u = str(request.url)
            if "ithome.com" in u:
                return httpx.Response(200, content=ithome_rss.encode())
            if "electrek.co" in u:
                return httpx.Response(200, content=electrek_rss.encode())
            return httpx.Response(
                200,
                content=b'<?xml version="1.0"?><rss version="2.0"><channel></channel></rss>',
            )

        with httpx.Client(transport=httpx.MockTransport(auto_handler)) as auto_client:
            auto_cands, auto_cov = collect_candidates("auto", day, now=now, client=auto_client)
        self.assertEqual(len(auto_cov), len(CHANNELS["auto"].feeds))
        auto_urls = {c["url"] for c in auto_cands}
        self.assertIn("https://www.ithome.com/0/801/100.htm", auto_urls)
        self.assertIn("https://electrek.co/2026/12/07/rivian-r2-trial/", auto_urls)
        self.assertNotIn("https://www.ithome.com/0/801/101.htm", auto_urls)
        self.assertNotIn("https://electrek.co/2026/12/07/commuter-ebike/", auto_urls)
