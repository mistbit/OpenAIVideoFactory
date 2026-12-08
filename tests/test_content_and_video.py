import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw

from artwork import spaced_text
from broadcast import display_caption, export_broadcast, phrases
from digest import extract_metric_callout
from editorial import Brief, Script
from hexmedia import tts_spoken_text, verify_film, voice_cache_name
from program_audio import ProgramSettings


def _write_tone(path: Path, seconds: float = 1.4, rate: int = 24000, freq: float = 340.0):
    t = np.arange(int(seconds * rate), dtype=np.float32) / rate
    env = 0.5 + 0.5 * np.sin(2 * np.pi * 2.5 * t)
    samples = (0.24 * env * np.sin(2 * np.pi * freq * t) * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(samples.tobytes())


class ContentAndVideoTests(unittest.TestCase):
    def test_subtitle_phrases_and_display_caption(self):
        # Never split on enumeration comma '、'
        s = "赛富时升级插件，把销售、营销和营收运营流程接入ChatGPT与dots，委派任务时沿用现有权限。"
        parts = phrases(s)
        self.assertFalse(any(p.endswith("、") for p in parts), parts)
        # Never leave a tiny <8 char fragment alone when mergeable
        s2 = "OpenAI推出网络安全模型GPT-6.2 Cyber，布罗克曼转发公告称，将与AWS合作提供最高2500万美元额度。"
        parts2 = phrases(s2)
        self.assertTrue(all(len(p) >= 8 for p in parts2), parts2)
        # Strip trailing comma/period, keep '？' and '！', add CJK/Latin spacing
        self.assertEqual(display_caption("每天5分钟，了解最新的AI资讯。"), "每天 5 分钟，了解最新的 AI 资讯")
        self.assertEqual(display_caption("值得关注吗？"), "值得关注吗？")
        self.assertEqual(spaced_text("OpenAI推网络安全模型"), "OpenAI 推网络安全模型")

    def test_tts_spoken_text_cleanup_and_cache_compat(self):
        # Clean sentence keeps exact same cache key
        clean = "每天5分钟，了解最新的AI资讯。"
        self.assertEqual(tts_spoken_text(clean), clean)
        self.assertEqual(len(voice_cache_name(clean)), 68)
        # Diacritics, bilingual stutter, units, colons/hyphens cleaned
        self.assertEqual(tts_spoken_text("数学家Levent Alpöge提出思路"), "数学家Levent Alpoge提出思路")
        self.assertIn("上百G", tts_spoken_text("百GB以上查询成本降50%"))
        self.assertNotIn("Xiaomi", tts_spoken_text("小米Xiaomi-Robotics-U0能生成场景"))
        self.assertIn("re Invent", tts_spoken_text("AWS在re:Invent发布新品"))

    def test_metric_callout_extraction(self):
        self.assertEqual(
            extract_metric_callout("某策略分布外成功率从36.9%升到63.2%。"),
            "36.9% → 63.2%",
        )
        self.assertEqual(
            extract_metric_callout("精简版从约1740万行缩到约48万行。"),
            "1740 万 → 48 万行",
        )
        self.assertEqual(
            extract_metric_callout("提供最高2500万美元云额度。"),
            "2500 万美元",
        )
        self.assertEqual(
            extract_metric_callout("12月1日实测单流输出每秒137.9词元。"),
            "137.9 词元/秒",
        )
        # Spoken Chinese numeral metrics written for TTS friendliness
        self.assertEqual(
            extract_metric_callout("在长文智能体测试里最高提速四点二倍。"),
            "4.2 倍",
        )
        self.assertEqual(
            extract_metric_callout("在十一次对比里全部赢下。"),
            "11 轮全胜",
        )
        self.assertEqual(
            extract_metric_callout("英伟达占两家厂商营收近两成。"),
            "近20%",
        )

    def test_proper_noun_line_wrap_agenda_wall_and_cyber_bt709_mastering(self):
        from artwork import balanced_title, font, wrap
        from broadcast import _level_voice_clip
        from digest import (
            AgendaOpeningShot,
            BookendShot,
            PortraitDigestShot,
            canonical_masthead_section,
            render_cover_image,
        )

        # 1. Brand names like "SK 海力士" must never be torn into "SK 海力" / "士..."
        canvas = Image.new("RGB", (1080, 400))
        pen = ImageDraw.Draw(canvas)
        face = font(68, True, "zh")
        headline = "英伟达占 SK 海力士营收"
        # Force a break inside the brand if its characters were separate tokens,
        # independent of the font metrics available on each platform.
        width = pen.textlength("英伟达占 SK 海力", font=face)
        raw_rows = wrap(pen, headline, face, width)
        rows = balanced_title(pen, headline, face, width, raw_rows)
        self.assertEqual(len(rows), 2)
        self.assertEqual("".join(rows).replace(" ", ""), headline.replace(" ", ""))
        self.assertTrue(all(pen.textlength(row, font=face) <= width for row in rows))
        self.assertTrue(any("SK 海力士" in row for row in rows), rows)
        for row in rows:
            self.assertFalse(row.endswith("海力"), rows)
            self.assertFalse(row.startswith("士"), rows)

        # 2. Free-form English LLM sections collapse into canonical pillars
        self.assertEqual(canonical_masthead_section("Math AI", "en", "ai"), "AI Research")
        self.assertEqual(canonical_masthead_section("Rumor Watch", "en", "ai"), "Industry & Policy")
        self.assertEqual(canonical_masthead_section("Voice AI", "en", "ai"), "Product Updates")

        # 3. Per-clip loudness leveling pulls quiet & loud takes toward uniform RMS
        t_axis = np.linspace(0, 1.0, 24000, dtype=np.float32)
        quiet = 0.035 * np.sin(2 * np.pi * 260 * t_axis)
        loud = 0.24 * np.sin(2 * np.pi * 260 * t_axis)
        q_lvl = _level_voice_clip(quiet)
        l_lvl = _level_voice_clip(loud)
        q_rms = float(np.sqrt(np.mean(q_lvl * q_lvl)))
        l_rms = float(np.sqrt(np.mean(l_lvl * l_lvl)))
        self.assertAlmostEqual(q_rms, l_rms, delta=0.03)

        # 4. Option A 29-story single-screen Full Matrix Wall + Zoom-Through + Covers
        entries_29 = [
            {
                "index": i,
                "id": f"news-{i + 1:03d}",
                "headline": f"前沿科技动态第 {i + 1} 条测试标题",
                "section": ("产品与功能更新", "前沿研究", "开源TOP项目", "行业展望与社会影响")[i % 4],
                "section_short": ("产品更新", "前沿研究", "开源项目", "行业展望")[i % 4],
                "start_sec": 6.5 + i * 12.8,
                "metric": "4.2 倍" if i in (0, 3, 7) else "",
            }
            for i in range(29)
        ]
        brief_29 = Brief.model_validate(
            {
                "date": "2026-12-06",
                "digest_url": "https://hex2077.dev/docs/2026-12/2026-12-06/",
                "edition_style": "briefing",
                "stories": [
                    {
                        "id": e["id"],
                        "topic": e["headline"],
                        "section": e["section"],
                        "source": "测试信源",
                        "url": f"https://example.org/{e['id']}",
                        "facts": ["测试事实内容。"],
                        "evidence_text": "测试原文核验引文段落，推理速度最高提速 4.2 倍。",
                        "image_credit": "日报转述",
                    }
                    for e in entries_29
                ],
            }
        )
        script_29 = Script.model_validate(
            {
                "stories": [
                    {
                        "id": e["id"],
                        "headline": e["headline"],
                        "deck": e["headline"],
                        "highlights": [e["headline"]],
                        "narration": ["测试口播句子，最高提速四点二倍。"],
                    }
                    for e in entries_29
                ]
            }
        )
        wall = AgendaOpeningShot(brief_29, entries_29, secs=6.0)
        self.assertFalse(wall.large_mode)
        self.assertEqual(len(wall.cards), 29)
        self.assertEqual(wall.frame(0.4, None).size, (1920, 1080))   # Wave charge-in
        self.assertEqual(wall.frame(2.5, None).size, (1920, 1080))   # Settled spotlight hold
        self.assertEqual(wall.frame(5.75, None).size, (1920, 1080))  # OpenCV Zoom-Through

        bk = BookendShot(brief_29, "opening", theme="cyber", story_entries=entries_29[:12], secs=5.8)
        self.assertIsNotNone(bk._delegate)
        self.assertTrue(bk._delegate.large_mode)
        self.assertEqual(bk.frame(2.0, None).size, (1920, 1080))

        # Portrait 3-card opening TOC stack
        beat0 = script_29.stories[0].production_beats(brief_29.stories[0])[0]
        p_toc = PortraitDigestShot(
            brief_29,
            brief_29.stories[0],
            script_29.stories[0],
            beat0,
            0,
            Path("."),
            np.zeros(24000, dtype=np.float32),
            24000,
            {},
            0,
            5,
            theme="cyber",
            clip_kind="opening",
            story_entries=entries_29[:3],
        )
        self.assertEqual(len(p_toc._toc_cards), 3)
        self.assertEqual(p_toc.frame(1.2, None).size, (1080, 1920))
        self.assertEqual(p_toc.frame(0.95, None).size, (1080, 1920))

        # Dedicated covers
        self.assertEqual(render_cover_image(brief_29, script_29, portrait=False).size, (1920, 1080))
        self.assertEqual(render_cover_image(brief_29, script_29, portrait=True).size, (1080, 1920))
        # Paper theme switch changes render_key
        p_cyber = ProgramSettings(visual_theme="cyber", opening_toc=True)
        p_paper = ProgramSettings(visual_theme="paper", opening_toc=True)
        p_notoc = ProgramSettings(visual_theme="cyber", opening_toc=False)
        self.assertEqual(
            len(
                {
                    p_cyber.render_key(script_29, issue_date=brief_29.date),
                    p_paper.render_key(script_29, issue_date=brief_29.date),
                    p_notoc.render_key(script_29, issue_date=brief_29.date),
                }
            ),
            3,
        )

    def test_dynamic_opening_section_cards_and_speech_rate_e2e(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Tall evidence image to exercise soft cropped fade-out
            tall = Image.new("RGB", (800, 620), "white")
            dr = ImageDraw.Draw(tall)
            for row in range(20):
                dr.rectangle((30, 20 + row * 28, 760, 34 + row * 28), fill="#22252c")
            tall.save(root / "ev1.png")
            Image.new("RGB", (800, 260), "#f3f5fa").save(root / "ev2.png")
            Image.new("RGB", (800, 260), "#eef6f2").save(root / "sup1.png")

            brief = Brief.model_validate(
                {
                    "date": "2026-12-03",
                    "digest_url": "https://hex2077.dev/docs/2026-12/2026-12-03/",
                    "edition_style": "briefing",
                    "stories": [
                        {
                            "id": "news-001",
                            "topic": "OpenAI推出网络安全模型",
                            "section": "产品与功能更新",
                            "source": "OpenAI公告",
                            "url": "https://example.org/a",
                            "facts": ["提供最高2500万美元云额度。"],
                            "evidence_image": "ev1.png",
                            "supporting_image": "sup1.png",
                            "related_urls": ["https://hex2077.dev/docs/2026-12/2026-12-03/"],
                            "image_credit": "X 原帖",
                        },
                        {
                            "id": "news-002",
                            "topic": "Lean项目瘦身",
                            "section": "前沿研究",
                            "source": "arXiv",
                            "url": "https://arxiv.org/abs/1234.5678",
                            "facts": ["精简版从约1740万行缩到约48万行。"],
                            "evidence_image": "ev2.png",
                            "image_credit": "论文摘要",
                        },
                    ],
                }
            )
            script = Script.model_validate(
                {
                    "stories": [
                        {
                            "id": "news-001",
                            "headline": "OpenAI推网络安全模型",
                            "deck": "OpenAI推网络安全模型",
                            "highlights": ["OpenAI推网络安全模型"],
                            "narration": ["OpenAI推出网络安全模型GPT-6.2，提供最高2500万美元云额度。"],
                            "beats": [{"shot": "source", "graphic": "evidence", "supertitle": "OpenAI推网络安全模型"}],
                        },
                        {
                            "id": "news-002",
                            "headline": "Lean项目靠重写瘦身",
                            "deck": "Lean项目靠重写瘦身",
                            "highlights": ["Lean项目靠重写瘦身"],
                            "narration": ["研究比对三个Lean版本，精简版从约1740万行缩到约48万行。"],
                            "beats": [{"shot": "source", "graphic": "evidence", "supertitle": "Lean项目靠重写瘦身"}],
                        },
                    ]
                }
            )
            prog = ProgramSettings(
                speech_rate=1.08,
                dynamic_opening=True,
                section_cards=True,
                bgm=True,
                bgm_volume=12,
            )
            self.assertIn("OpenAI推网络安全模型", prog.opening_text(script, issue_date=brief.date))
            self.assertNotEqual(prog.render_key(script, issue_date=brief.date), ProgramSettings().render_key(script, issue_date=brief.date))

            wavs = []
            for idx in range(4):
                p = root / f"clip-{idx}.wav"
                _write_tone(p, seconds=1.6, freq=300 + idx * 40)
                wavs.append(p)

            out_dir = root / "render-16x9"
            out_dir.mkdir()
            with patch("broadcast.try_to_load_from_cache", return_value=None):
                dur = export_broadcast(brief, script, wavs, out_dir, root, program=prog)
            chapters = json.loads((out_dir / "chapters.json").read_bytes())
            # Opening + Section1 + Story1 + Section2 + Story2 + Closing = 6 chapters
            self.assertEqual([c["kind"] for c in chapters], ["opening", "section", "story", "section", "story", "closing"])
            quality = verify_film(out_dir, chapters, dur)
            self.assertEqual(quality["dimensions"], [1920, 1080])
            self.assertTrue(quality["decoded_to_end"])
            # Captions should not have trailing commas/periods
            srt = (out_dir / "captions.srt").read_text(encoding="utf-8")
            self.assertNotIn("云额度。", srt)
            self.assertIn("2500 万美元", srt)

    def test_publish_title_api_generation_and_selection(self):
        from fastapi.testclient import TestClient

        from editorial import save_json
        from local_editor import create_app
        from pipeline_tasks import TaskStore

        fake_pack = {
            "titles": [
                {"style": "数字冲击", "title": "OpenAI 预计明年烧 450 亿美元，DeepSeek 开源昇腾代码", "reason": "重磅数字直击眼球"},
                {"style": "头条合集", "title": "OpenAI 新安全模型 + DeepSeek 昇腾开源 + 赛富时接入 ChatGPT", "reason": "多巨头热点同框"},
                {"style": "短平快", "title": "OpenAI 明年烧 450 亿，开源能追上吗？", "reason": "短句反问强停留"},
            ],
            "tags": ["AI日报", "OpenAI", "DeepSeek"],
            "description_long": "本期详细版简介内容。",
            "description_short": "本期精简版简介内容。",
            "summary": "本期精简版简介内容。",
            "model": "test-model",
            "selected": "OpenAI 预计明年烧 450 亿美元，DeepSeek 开源昇腾代码",
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            eid = "2026-12-03_012345abcdef"
            folder = root / "2026-12-03" / "012345abcdef"
            save_json(
                folder / "brief.json",
                {
                    "date": "2026-12-03",
                    "digest_url": "https://example.org/daily/",
                    "stories": [
                        {
                            "id": "news-001",
                            "topic": "OpenAI 推出新安全模型",
                            "section": "产品更新",
                            "source": "OpenAI",
                            "url": "https://example.org/1",
                            "facts": ["提供 2500 万美元额度"],
                        }
                    ],
                },
            )
            save_json(
                folder / "script.json",
                {
                    "stories": [
                        {
                            "id": "news-001",
                            "headline": "OpenAI 推新安全模型",
                            "deck": "安全模型",
                            "highlights": ["安全模型"],
                            "narration": ["OpenAI 推出新安全模型。"],
                        }
                    ]
                },
            )
            headers = {"X-Editor": "studio"}
            with (
                patch.object(TaskStore, "wake"),
                patch("local_editor.generate_edition_titles", return_value=dict(fake_pack)),
            ):
                client = TestClient(create_app(root))
                self.assertIsNone(client.get(f"/api/edition/{eid}").json()["publish"])
                r = client.post(f"/api/edition/{eid}/titles", json={}, headers=headers)
                self.assertEqual(r.status_code, 200)
                self.assertEqual(len(r.json()["titles"]), 3)
                # Select second title and update long description
                sel = client.put(
                    f"/api/edition/{eid}/titles",
                    json={
                        "selected": fake_pack["titles"][1]["title"],
                        "description_long": "修改后的详细简介。",
                    },
                    headers=headers,
                )
                self.assertEqual(sel.status_code, 200)
                saved_pub = client.get(f"/api/edition/{eid}").json()["publish"]
                self.assertEqual(saved_pub["selected"], fake_pack["titles"][1]["title"])
                self.assertEqual(saved_pub["description_long"], "修改后的详细简介。")
                self.assertTrue(saved_pub.get("content_hash"))

    def test_auto_publish_titles_on_render_reuse_stale_and_best_effort(self):
        import io
        from contextlib import redirect_stderr

        from fastapi.testclient import TestClient

        from editorial import save_json
        from local_editor import create_app, snapshot_copy, titles_path_for, worker
        from pipeline_tasks import TaskStore

        def make_pack(tag):
            return {
                "titles": [
                    {"style": "数字冲击", "title": f"{tag} 标题 1", "reason": "抓手1"},
                    {"style": "头条合集", "title": f"{tag} 标题 2", "reason": "抓手2"},
                    {"style": "短平快", "title": f"{tag} 标题 3", "reason": "抓手3"},
                ],
                "tags": ["AI日报", "OpenAI"],
                "description_long": f"{tag} 详细简介。",
                "description_short": f"{tag} 精简简介。",
                "summary": f"{tag} 精简简介。",
                "lang": "zh",
                "model": "test-model",
                "selected": f"{tag} 标题 1",
            }

        def tone_audio(lines, cache, *, lang="zh", voice=None):
            cache.mkdir(parents=True, exist_ok=True)
            paths = []
            for line in lines:
                p = cache / voice_cache_name(line, lang=lang, voice=voice)
                if not p.is_file():
                    _write_tone(p, seconds=0.65, freq=330.0)
                paths.append(p)
            return paths

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            eid = "2026-12-03_012345abcdef"
            folder = root / "2026-12-03" / "012345abcdef"
            folder.mkdir(parents=True)
            Image.new("RGB", (900, 360), "white").save(folder / "ev.png")
            brief_doc = {
                "date": "2026-12-03",
                "digest_url": "https://example.org/daily/",
                "edition_style": "briefing",
                "stories": [
                    {
                        "id": "news-001",
                        "topic": "OpenAI 推出新安全模型",
                        "section": "产品更新",
                        "source": "OpenAI",
                        "url": "https://example.org/1",
                        "evidence_image": "ev.png",
                        "facts": ["提供 2500 万美元额度"],
                    }
                ],
            }
            save_json(folder / "brief.json", brief_doc)
            save_json(
                folder / "script.json",
                {
                    "stories": [
                        {
                            "id": "news-001",
                            "headline": "OpenAI 推新安全模型",
                            "deck": "安全模型",
                            "highlights": ["安全模型"],
                            "narration": ["OpenAI 推出新安全模型。"],
                            "beats": [{"shot": "source", "graphic": "evidence"}],
                        }
                    ]
                },
            )
            brief = Brief.model_validate(brief_doc)
            headers = {"X-Editor": "studio"}
            program = ProgramSettings()
            seen_calls = []

            def fake_gen(b, s, *, previous=None, style_hint="", lang="zh"):
                seen_calls.append((s.stories[0].headline, list(previous or []), style_hint))
                return make_pack(f"v{len(seen_calls)}")

            with (
                patch.object(TaskStore, "wake"),
                patch("local_editor.anchor_audio", side_effect=tone_audio),
                patch("broadcast.try_to_load_from_cache", return_value=None),
            ):
                client = TestClient(create_app(root))
                # 1. Best-effort: title failure never fails the video render itself.
                v1 = snapshot_copy(folder, brief, "zh")
                snap1 = folder / ".editor" / "scripts" / f"{v1}.json"
                with (
                    patch("local_editor.generate_edition_titles", side_effect=RuntimeError("gateway 502")),
                    redirect_stderr(io.StringIO()),
                ):
                    key1 = worker("render", folder, snap1, "", program=program, target="bilibili")
                self.assertTrue((folder / ".editor" / "renders" / key1 / "video.mp4").is_file())
                self.assertFalse(titles_path_for(folder, "zh").exists())

                # 2. Rendering when titles are missing auto-generates titles.json even on cached video.
                with patch("local_editor.generate_edition_titles", side_effect=fake_gen):
                    worker("render", folder, snap1, "", program=program, target="bilibili")
                self.assertEqual(len(seen_calls), 1)
                pub1 = client.get(f"/api/edition/{eid}").json()["deliveries"]["bilibili"]
                self.assertEqual(pub1["publish"]["selected"], "v1 标题 1")
                self.assertFalse(pub1["publish_stale"])

                # 3. User customizes selected title & description; re-rendering with only BGM change preserves them.
                client.put(
                    f"/api/edition/{eid}/titles",
                    json={"selected": "v1 标题 2", "description_long": "我的自定义简介"},
                    headers=headers,
                )
                with patch("local_editor.generate_edition_titles", side_effect=fake_gen):
                    worker(
                        "render",
                        folder,
                        snap1,
                        "",
                        program=program.model_copy(update={"bgm": True, "bgm_volume": 10}),
                        target="bilibili",
                    )
                self.assertEqual(len(seen_calls), 1)
                preserved = client.get(f"/api/edition/{eid}").json()["publish"]
                self.assertEqual(preserved["selected"], "v1 标题 2")
                self.assertEqual(preserved["description_long"], "我的自定义简介")

                # 4. Editing story marks publish_stale=True, and re-rendering auto-refreshes titles with previous titles avoided.
                ed_data = client.get(f"/api/edition/{eid}").json()
                put_res = client.put(
                    f"/api/edition/{eid}/news-001",
                    json={
                        "previous": ed_data["stories"][0]["text"],
                        "text": "OpenAI 发布全新安全大模型并开放企业评测。",
                        "title": "OpenAI 发新版安全大模型",
                    },
                    headers=headers,
                )
                self.assertEqual(put_res.status_code, 200)
                self.assertTrue(
                    client.get(f"/api/edition/{eid}").json()["deliveries"]["bilibili"]["publish_stale"]
                )
                v2 = snapshot_copy(folder, brief, "zh")
                snap2 = folder / ".editor" / "scripts" / f"{v2}.json"
                with patch("local_editor.generate_edition_titles", side_effect=fake_gen):
                    worker("render", folder, snap2, "", program=program, target="bilibili")
                self.assertEqual(len(seen_calls), 2)
                self.assertEqual(seen_calls[1][0], "OpenAI 发新版安全大模型")
                self.assertIn("v1 标题 1", seen_calls[1][1])
                refreshed = client.get(f"/api/edition/{eid}").json()["deliveries"]["bilibili"]
                self.assertEqual(refreshed["publish"]["selected"], "v2 标题 1")
                self.assertFalse(refreshed["publish_stale"])
