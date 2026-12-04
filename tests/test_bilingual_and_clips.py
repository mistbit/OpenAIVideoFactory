import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from broadcast import display_caption, export_broadcast, phrases
from clips import ClipBeat, ClipDraft, ClipPublish, clip_to_brief_and_script, render_clip, save_clip
from digest import extract_metric_callout, localize_credit, localize_section
from editorial import Brief, Script, TitleOption, save_json
from hexmedia import tts_spoken_text, verify_film, voice_cache_name
from local_editor import create_app
from maintenance import cleanup_storage
from pipeline_tasks import TaskStore
from program_audio import ProgramSettings


def _write_tone(path: Path, seconds: float = 1.2, rate: int = 24000, freq: float = 330.0):
    t = np.arange(int(seconds * rate), dtype=np.float32) / rate
    env = 0.5 + 0.5 * np.sin(2 * np.pi * 2.5 * t)
    samples = (0.24 * env * np.sin(2 * np.pi * freq * t) * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(samples.tobytes())


def _sample_brief(root: Path) -> Brief:
    img = root / "ev1.png"
    im = Image.new("RGB", (900, 360), "white")
    dr = ImageDraw.Draw(im)
    dr.rectangle((30, 30, 860, 120), fill="#eef2ff")
    im.save(img)
    return Brief.model_validate(
        {
            "date": "2026-12-04",
            "digest_url": "https://hex2077.dev/docs/2026-12/2026-12-04/",
            "edition_style": "briefing",
            "stories": [
                {
                    "id": "news-001",
                    "topic": "OpenAI向Plus用户开放个人智能体Dots。",
                    "section": "产品与功能更新",
                    "source": "个人智能体Dots",
                    "url": "https://openai.com/blog/dots",
                    "facts": [
                        "OpenAI rolled out personal agent Dots to ChatGPT Plus users across Europe, the UK, and Switzerland with over 10,000 plugins."
                    ],
                    "evidence_image": "ev1.png",
                    "image_credit": "引用页正文",
                },
                {
                    "id": "news-002",
                    "topic": "谷歌实时音频模型将首音延迟压至0.39秒。",
                    "section": "前沿研究",
                    "source": "Google Blog",
                    "url": "https://blog.google/gemini-live",
                    "facts": [
                        "Google cut first-audio latency from over 1 second down to 0.39 seconds across 70+ languages."
                    ],
                    "evidence_image": "ev1.png",
                    "image_credit": "论文摘要",
                },
            ],
        }
    )


class BilingualAndClipsTests(unittest.TestCase):
    def test_english_captions_metrics_localization_and_tts_cache(self):
        line = (
            "OpenAI just rolled out its personal agent Dots to ChatGPT Plus users across "
            "Europe, the UK, and Switzerland. It connects to over 10,000 plugins and remembers your chats."
        )
        parts = phrases(line, lang="en")
        self.assertGreaterEqual(len(parts), 3)
        self.assertTrue(all(len(p) <= 68 for p in parts), parts)
        self.assertEqual(display_caption("Hello world, ", lang="en"), "Hello world")
        self.assertEqual(display_caption("Is this huge?", lang="en"), "Is this huge?")

        self.assertEqual(
            extract_metric_callout("Accuracy jumped from 36.9% to 63.2% overnight.", lang="en"),
            "36.9% → 63.2%",
        )
        self.assertEqual(
            extract_metric_callout("AWS is offering 25 million dollars in credits.", lang="en"),
            "$25M",
        )
        self.assertEqual(
            extract_metric_callout("Latency dropped to 0.39 seconds on mobile.", lang="en"),
            "0.39s latency",
        )
        self.assertEqual(localize_section("产品与功能更新", "en"), "Product Updates")
        self.assertEqual(localize_credit("引用页正文", "openai.com", "en"), "Source Article")

        # Cache isolation across language, voice, and style
        self.assertEqual(tts_spoken_text("AWS re:Invent — big news", lang="en"), "AWS re Invent, big news")
        zh_key = voice_cache_name("Hello AI", lang="zh")
        en_ryan = voice_cache_name("Hello AI", lang="en", voice="Ryan")
        en_aiden = voice_cache_name("Hello AI", lang="en", voice="Aiden")
        en_clip = voice_cache_name("Hello AI", lang="en", voice="Ryan", style="clip")
        self.assertEqual(len({zh_key, en_ryan, en_aiden, en_clip}), 4)

    def test_program_settings_bilingual_openings_and_render_keys(self):
        script = Script.model_validate(
            {
                "stories": [
                    {
                        "id": "news-001",
                        "headline": "OpenAI Ships Personal Agent Dots",
                        "deck": "OpenAI Ships Personal Agent Dots",
                        "highlights": ["OpenAI Ships Personal Agent Dots"],
                        "narration": ["OpenAI launched Dots for Plus users across Europe."],
                        "section": "Product Updates",
                        "source_label": "OpenAI Blog",
                    },
                    {
                        "id": "news-002",
                        "headline": "Google Cuts Live Audio Latency to 0.39s",
                        "deck": "Google Cuts Live Audio Latency to 0.39s",
                        "highlights": ["Google Cuts Live Audio Latency to 0.39s"],
                        "narration": ["Google dropped first-audio delay to 0.39 seconds."],
                        "section": "AI Research",
                        "source_label": "Google Blog",
                    },
                ]
            }
        )
        prog = ProgramSettings(dynamic_opening=True)
        en_open = prog.opening_text(script, lang="en")
        self.assertIn("Today in AI:", en_open)
        self.assertIn("OpenAI Ships Personal Agent Dots", en_open)
        self.assertNotEqual(
            prog.render_key(script, lang="zh"),
            prog.render_key(script, lang="en"),
        )
        self.assertNotEqual(
            ProgramSettings(en_voice="Ryan").render_key(script, lang="en"),
            ProgramSettings(en_voice="Aiden").render_key(script, lang="en"),
        )

    def test_english_youtube_16x9_e2e_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            brief = _sample_brief(root)
            script = Script.model_validate(
                {
                    "stories": [
                        {
                            "id": "news-001",
                            "headline": "OpenAI Rolls Out Personal Agent Dots to Plus",
                            "deck": "OpenAI Rolls Out Personal Agent Dots to Plus",
                            "highlights": ["OpenAI Rolls Out Personal Agent Dots to Plus"],
                            "narration": [
                                "OpenAI has rolled out its personal agent Dots to ChatGPT Plus users across Europe, the UK, and Switzerland, connecting over 10,000 plugins."
                            ],
                            "section": "Product Updates",
                            "source_label": "OpenAI Blog",
                            "beats": [
                                {
                                    "shot": "source",
                                    "graphic": "evidence",
                                    "supertitle": "OpenAI Rolls Out Personal Agent Dots to Plus",
                                }
                            ],
                        },
                        {
                            "id": "news-002",
                            "headline": "Google Cuts Live Audio Latency to 0.39 Seconds",
                            "deck": "Google Cuts Live Audio Latency to 0.39 Seconds",
                            "highlights": ["Google Cuts Live Audio Latency to 0.39 Seconds"],
                            "narration": [
                                "Google unveiled Gemini Live updates that cut first-audio latency down to 0.39 seconds across more than 70 languages."
                            ],
                            "section": "AI Research",
                            "source_label": "Google Blog",
                            "beats": [
                                {
                                    "shot": "source",
                                    "graphic": "evidence",
                                    "supertitle": "Google Cuts Live Audio Latency to 0.39 Seconds",
                                }
                            ],
                        },
                    ]
                }
            )
            prog = ProgramSettings(language="en", section_cards=True, bgm=True, bgm_volume=10)
            wavs = []
            for idx in range(4):
                w = root / f"en-{idx}.wav"
                _write_tone(w, seconds=1.5, freq=320 + idx * 35)
                wavs.append(w)
            out_dir = root / "out-en"
            out_dir.mkdir()
            with patch("broadcast.try_to_load_from_cache", return_value=None):
                dur = export_broadcast(brief, script, wavs, out_dir, root, program=prog, lang="en")
            chapters = json.loads((out_dir / "chapters.json").read_bytes())
            self.assertEqual(chapters[0]["title"], "Intro")
            self.assertEqual(chapters[-1]["title"], "Outro")
            self.assertTrue(any(c["title"].startswith("Section · Product Updates") for c in chapters))
            quality = verify_film(out_dir, chapters, dur)
            self.assertEqual(quality["dimensions"], [1920, 1080])
            self.assertTrue(quality["decoded_to_end"])
            srt = (out_dir / "captions.srt").read_text(encoding="utf-8")
            self.assertIn("OpenAI", srt)

    def test_single_story_short_clip_zh_and_en_9x16_e2e_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            edition_dir = root / "2026-12-04" / "012345abcdef"
            edition_dir.mkdir(parents=True)
            brief = _sample_brief(edition_dir)
            program = ProgramSettings(bgm=True, bgm_volume=10)

            for lang, labels, headline, beats_text in (
                (
                    "zh",
                    ("开场钩子", "核心事实", "深度影响", "互动讨论"),
                    "OpenAI 个人智能体 Dots 正式向 Plus 开放",
                    [
                        "你的 ChatGPT 现在能直接替你操作上万款软件了。",
                        "OpenAI 正式向欧洲、英国和瑞士的 Plus 用户推送个人智能体 Dots，内置虚拟电脑并接入一万多款插件。",
                        "这意味着 AI 不再只回答问题，而是能跨工具自主干活，并支持随时监控和中止任务。",
                        "你会放心把日常办公交给 AI 智能体吗？评论区聊聊。",
                    ],
                ),
                (
                    "en",
                    ("HOOK", "WHAT HAPPENED", "WHY IT MATTERS", "YOUR TAKE"),
                    "OpenAI's Personal Agent Dots Hits ChatGPT Plus",
                    [
                        "ChatGPT can now run tasks across ten thousand apps on its own.",
                        "OpenAI just rolled out its personal agent Dots to Plus subscribers in Europe, the UK, and Switzerland, complete with a virtual computer.",
                        "Instead of just answering prompts, AI can now execute multi-step workflows while letting you monitor or pause anytime.",
                        "Would you trust an AI agent with your daily work apps? Drop your thoughts below.",
                    ],
                ),
            ):
                with self.subTest(lang=lang):
                    clip = ClipDraft(
                        story_id="news-001",
                        lang=lang,
                        aspect="9:16",
                        headline=headline,
                        section="Product Updates" if lang == "en" else "产品更新",
                        source_label="OpenAI Blog" if lang == "en" else "OpenAI",
                        angle="AI agents go mainstream",
                        takeaways=["10,000+ plugins", "Built-in virtual computer", "Live pause & control"],
                        beats=[
                            ClipBeat(
                                role="hook",
                                label=labels[0],
                                headline=headline,
                                narration=beats_text[0],
                                visual="evidence",
                                metric="10,000+ apps" if lang == "en" else "1 万+ 插件",
                            ),
                            ClipBeat(
                                role="facts",
                                label=labels[1],
                                headline=headline,
                                narration=beats_text[1],
                                visual="evidence",
                            ),
                            ClipBeat(
                                role="impact",
                                label=labels[2],
                                headline=headline,
                                narration=beats_text[2],
                                visual="takeaways",
                            ),
                            ClipBeat(
                                role="cta",
                                label=labels[3],
                                headline=headline,
                                narration=beats_text[3],
                                visual="evidence",
                            ),
                        ],
                        publish=ClipPublish(
                            titles=[
                                TitleOption(style="Hook", title=headline, reason="Direct hook"),
                                TitleOption(style="Short", title=headline[:30], reason="Compact"),
                            ],
                            description="Short clip description",
                            tags=["AI", "Shorts"],
                            selected=headline,
                        ),
                    )
                    save_clip(edition_dir, clip)
                    c_brief, c_script = clip_to_brief_and_script(brief, clip)
                    self.assertEqual(len(c_brief.stories), 1)
                    self.assertEqual(len(c_script.stories[0].narration), 4)

                    def fake_audio(lines, cache, **kwargs):
                        cache.mkdir(parents=True, exist_ok=True)
                        paths = []
                        for i, text in enumerate(lines):
                            p = cache / voice_cache_name(
                                text,
                                lang=kwargs.get("lang", "zh"),
                                voice=kwargs.get("voice"),
                                style=kwargs.get("style", "daily"),
                            )
                            _write_tone(p, seconds=1.1, freq=300 + i * 40)
                            paths.append(p)
                        return paths

                    with (
                        patch("clips.anchor_audio", side_effect=fake_audio),
                        patch("broadcast.try_to_load_from_cache", return_value=None),
                    ):
                        ver, dest, dur = render_clip(
                            edition_dir, brief, clip, program, audio_cache=root / ".audio"
                        )
                    self.assertTrue((dest / "video.mp4").is_file())
                    self.assertTrue((dest / "captions.srt").is_file())
                    chapters = json.loads((dest / "chapters.json").read_bytes())
                    self.assertEqual([c["title"] for c in chapters], list(labels))
                    quality = json.loads((dest / "quality.json").read_bytes())
                    self.assertEqual(quality["dimensions"], [1080, 1920])
                    self.assertTrue(quality["decoded_to_end"])
                    self.assertGreater(dur, 4.0)

    def test_editor_api_bilingual_and_clips_and_cleanup_preservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            eid = "2026-12-04_012345abcdef"
            folder = root / "2026-12-04" / "012345abcdef"
            folder.mkdir(parents=True)
            brief = _sample_brief(folder)
            save_json(folder / "brief.json", brief.model_dump(mode="json"))
            save_json(
                folder / "script.json",
                {
                    "stories": [
                        {
                            "id": "news-001",
                            "headline": "OpenAI 推个人智能体",
                            "deck": "Dots",
                            "highlights": ["Dots"],
                            "narration": ["OpenAI 推出个人智能体 Dots。"],
                        },
                        {
                            "id": "news-002",
                            "headline": "谷歌音频延迟降至 0.39 秒",
                            "deck": "Gemini",
                            "highlights": ["Gemini"],
                            "narration": ["谷歌把首音延迟压至 0.39 秒。"],
                        },
                    ]
                },
            )
            headers = {"X-Editor": "studio"}
            with patch.object(TaskStore, "wake"):
                client = TestClient(create_app(root))
                # EN script not yet generated
                en_missing = client.get(f"/api/edition/{eid}?lang=en").json()
                self.assertFalse(en_missing["has_script"])
                self.assertEqual(en_missing["available_langs"], ["zh"])

                # Submit translate job
                tjob = client.post(
                    "/api/jobs",
                    json={"kind": "translate", "edition": eid, "lang": "en"},
                    headers=headers,
                )
                self.assertEqual(tjob.status_code, 200)
                self.assertEqual(tjob.json()["kind"], "translate")

                # Add EN script and test editing longer English headline + narration
                save_json(
                    folder / "script.en.json",
                    {
                        "lang": "en",
                        "stories": [
                            {
                                "id": "news-001",
                                "headline": "OpenAI Rolls Out Personal Agent Dots Across Europe",
                                "deck": "Dots",
                                "highlights": ["Dots"],
                                "narration": [
                                    "OpenAI has started rolling out its personal agent Dots to ChatGPT Plus subscribers across Europe, the UK, and Switzerland."
                                ],
                                "section": "Product Updates",
                                "source_label": "OpenAI Blog",
                            },
                            {
                                "id": "news-002",
                                "headline": "Google Cuts Gemini Live Audio Latency to 0.39 Seconds",
                                "deck": "Gemini",
                                "highlights": ["Gemini"],
                                "narration": [
                                    "Google launched Gemini Live updates cutting first-audio delay to 0.39 seconds across 70 languages."
                                ],
                                "section": "AI Research",
                                "source_label": "Google Blog",
                            },
                        ],
                    },
                )
                en_ed = client.get(f"/api/edition/{eid}?lang=en").json()
                self.assertTrue(en_ed["has_script"])
                self.assertEqual(en_ed["available_langs"], ["zh", "en"])
                new_en_text = (
                    "OpenAI just expanded its personal agent Dots to ChatGPT Plus users across Europe, "
                    "the UK, and Switzerland with access to more than 10,000 plugins."
                )
                put_en = client.put(
                    f"/api/edition/{eid}/news-001",
                    json={
                        "lang": "en",
                        "previous": en_ed["stories"][0]["text"],
                        "text": new_en_text,
                        "title": "OpenAI Expands Personal Agent Dots to ChatGPT Plus in Europe",
                    },
                    headers=headers,
                )
                self.assertEqual(put_en.status_code, 200)

                # Hot picks & clip draft + save + clip job
                fake_picks = {
                    "lang": "en",
                    "model": "test",
                    "generated_at": "2026-12-04T16:00:00+08:00",
                    "picks": [
                        {
                            "story_id": "news-001",
                            "score": 96,
                            "angle": "AI agent with 10,000+ apps",
                            "hook_preview": "ChatGPT can now control 10,000 apps.",
                            "reason": "Massive utility shift for Plus users",
                        }
                    ],
                }
                fake_clip = ClipDraft(
                    story_id="news-001",
                    lang="en",
                    aspect="9:16",
                    headline="OpenAI Dots Agent Hits Plus",
                    section="Product Updates",
                    source_label="OpenAI Blog",
                    angle="AI agents go mainstream",
                    takeaways=["10,000+ plugins", "Virtual computer", "Pause anytime"],
                    beats=[
                        ClipBeat(role="hook", label="HOOK", headline="10,000+ Apps on Autopilot", narration="ChatGPT can now run 10,000 apps."),
                        ClipBeat(role="facts", label="WHAT HAPPENED", headline="Dots Rolls Out in Europe", narration="OpenAI shipped Dots to Plus users in Europe."),
                        ClipBeat(role="impact", label="WHY IT MATTERS", headline="From Chat to Action", narration="AI moves from answers to real multi-step execution.", visual="takeaways"),
                        ClipBeat(role="cta", label="YOUR TAKE", headline="Would You Use It?", narration="Would you hand your apps to an AI agent?"),
                    ],
                )
                with (
                    patch("local_editor.recommend_hot_stories", return_value=fake_picks),
                    patch("local_editor.generate_clip_draft", return_value=fake_clip),
                ):
                    hp = client.post(
                        f"/api/edition/{eid}/hot-picks",
                        json={"lang": "en"},
                        headers=headers,
                    )
                    self.assertEqual(hp.status_code, 200)
                    self.assertEqual(hp.json()["picks"][0]["story_id"], "news-001")

                    dr = client.post(
                        f"/api/edition/{eid}/clips/news-001/draft",
                        json={"lang": "en", "aspect": "9:16"},
                        headers=headers,
                    )
                    self.assertEqual(dr.status_code, 200)
                    self.assertEqual(dr.json()["clip"]["lang"], "en")

                    cjob = client.post(
                        "/api/jobs",
                        json={
                            "kind": "clip",
                            "edition": eid,
                            "story": "news-001",
                            "lang": "en",
                            "aspect": "9:16",
                        },
                        headers=headers,
                    )
                    self.assertEqual(cjob.status_code, 200)
                    self.assertEqual(cjob.json()["kind"], "clip")

                # Verify maintenance cleanup preserves EN + Clip audio and removes orphan
                audio_dir = root / ".audio"
                audio_dir.mkdir(parents=True)
                keep_en = audio_dir / voice_cache_name(new_en_text, lang="en", voice="Ryan")
                keep_clip = audio_dir / voice_cache_name(
                    "ChatGPT can now run 10,000 apps.", lang="en", voice="Ryan", style="clip"
                )
                orphan = audio_dir / ("a" * 64 + ".wav")
                for p in (keep_en, keep_clip, orphan):
                    p.write_bytes(b"1" * 256)
                res = cleanup_storage(root, root, keep_renders=2, prune_audio=True)
                self.assertEqual(res["removed_audio"], 1)
                self.assertTrue(keep_en.is_file())
                self.assertTrue(keep_clip.is_file())
                self.assertFalse(orphan.exists())
