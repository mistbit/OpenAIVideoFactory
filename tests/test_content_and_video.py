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
