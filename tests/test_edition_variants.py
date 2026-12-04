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
from digest import extract_metric_callout, localize_credit, localize_section
from editorial import Brief, Script, save_json
from hexmedia import latest_render_path_for, produce, tts_spoken_text, verify_film, voice_cache_name
from local_editor import create_app
from maintenance import cleanup_storage
from pipeline_tasks import TaskStore, execute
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


class EditionVariantTests(unittest.TestCase):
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

    def test_cli_and_daily_worker_produce_three_verified_editions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "2026-12-04" / "012345abcdef"
            folder.mkdir(parents=True)
            eid = "2026-12-04_012345abcdef"
            brief = _sample_brief(folder)
            evidence = [
                {"file": s.evidence_image, "url": str(s.url), "type": "日报转述", "excerpt": ""}
                for s in brief.stories
            ]

            def write_script(brief, folder, *, lang):
                title = "AI Daily Update" if lang == "en" else "每日 AI 快讯"
                narration = "This is today's AI news." if lang == "en" else "来看今天的 AI 新闻。"
                script = Script.model_validate({"lang": lang, "stories": [
                    {"id": s.id, "headline": title, "deck": title,
                     "highlights": [title], "narration": [narration]}
                    for s in brief.stories
                ]})
                save_json(folder / ("script.en.json" if lang == "en" else "script.json"),
                          script.model_dump(mode="json"))
                return script

            def audio(lines, cache, *, lang, voice):
                return [tone] * len(lines)

            tone = root / "voice.wav"
            _write_tone(tone, seconds=0.5)
            settings = ProgramSettings(opening="", closing="", opening_en="", closing_en="", aspect="9:16")
            save_json(root / ".program-settings.json", settings.model_dump())
            with (
                patch("hexmedia.write_script", side_effect=write_script) as writer,
                patch("hexmedia.screenshots", return_value=evidence),
                patch("hexmedia.anchor_audio", side_effect=audio) as cli_audio,
                patch("broadcast.try_to_load_from_cache", return_value=None),
            ):
                produce(brief, folder)
            self.assertEqual([c.kwargs["lang"] for c in writer.call_args_list], ["zh", "en"])
            self.assertEqual([c.kwargs["lang"] for c in cli_audio.call_args_list], ["zh", "en"])
            expected = {"zh": [1920, 1080], "en": [1920, 1080], "short": [1080, 1920]}
            for variant, dimensions in expected.items():
                out = folder
                if variant != "zh":
                    version = json.loads(latest_render_path_for(folder, variant).read_bytes())["version"]
                    out = folder / ".editor" / "renders" / version
                quality = json.loads((out / "quality.json").read_bytes())
                self.assertEqual(quality["dimensions"], dimensions, variant)
                self.assertTrue(quality["decoded_to_end"])
                self.assertEqual(quality["chapters"], len(brief.stories))

            with patch.object(TaskStore, "wake"):
                client = TestClient(create_app(root))
                job = client.post("/api/jobs", json={"kind": "daily", "day": "2026-12-04"},
                                  headers={"X-Editor": "studio"}).json()
            self.assertEqual(job["lang"], "all")
            with (
                patch("hexnews.run_edition", return_value=folder) as collect,
                patch("local_editor.anchor_audio", side_effect=audio),
                patch("broadcast.try_to_load_from_cache", return_value=None),
            ):
                result = execute(root, job)
            self.assertEqual(collect.call_args.args[0].lang, "all")
            self.assertEqual(set(result["films"]), set(expected))
            self.assertEqual(len({film["version"] for film in result["films"].values()}), 3)
            cleanup_storage(root, root, keep_renders=1, prune_audio=False)
            for variant, dimensions in expected.items():
                film = result["films"][variant]
                edition = client.get(f"/api/edition/{eid}?lang={variant}").json()
                self.assertEqual(edition["film"]["url"], film["film"])
                self.assertTrue(edition["film"]["current"])
                out = folder / ".editor" / "renders" / film["version"]
                self.assertEqual(json.loads((out / "quality.json").read_bytes())["dimensions"], dimensions)
                self.assertEqual(client.get(film["film"].replace("video.mp4", "captions.srt")).status_code, 200)

            url = f"/api/edition/{eid}"
            edition = client.get(url).json()
            self.assertEqual(
                {variant: info["aspect"] for variant, info in edition["films"].items()},
                {"zh": "16:9", "en": "16:9", "short": "9:16"},
            )
            self.assertTrue(all(info["film"]["current"] for info in edition["films"].values()))
            old_film_urls = {variant: info["film"]["url"] for variant, info in edition["films"].items()}
            self.assertTrue(all(client.get(info["film"]["cover"]).status_code == 200 for info in edition["films"].values()))
            story = edition["stories"][0]
            saved = client.put(
                url + "/" + story["id"],
                json={"lang": "zh", "previous": story["text"], "text": "今天有一条新的人工智能资讯。"},
                headers={"X-Editor": "studio"},
            )
            self.assertEqual(saved.status_code, 200)
            films = client.get(url + "?lang=short").json()["films"]
            self.assertEqual(
                {variant: info["film"]["current"] for variant, info in films.items()},
                {"zh": False, "en": True, "short": False},
            )
            self.assertEqual({variant: info["film"]["url"] for variant, info in films.items()}, old_film_urls)

    def test_editor_api_for_bilingual_edits_and_short_render(self):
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
                self.assertFalse(en_missing["films"]["en"]["has_script"])
                self.assertTrue(en_missing["films"]["short"]["has_script"])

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

                zh = client.get(f"/api/edition/{eid}").json()
                short = client.get(f"/api/edition/{eid}?lang=short").json()
                self.assertEqual(short["stories"], zh["stories"])
                self.assertEqual(short["version"], zh["version"])
                job = client.post(
                    "/api/jobs",
                    json={"kind": "render", "edition": eid, "lang": "short", "version": short["version"]},
                    headers=headers,
                )
                self.assertEqual(job.status_code, 200)
                self.assertEqual(job.json()["lang"], "short")
                self.assertEqual(client.get(f"/api/edition/{eid}/hot-picks").status_code, 404)
                self.assertEqual(client.get(f"/api/edition/{eid}/clips").status_code, 404)
                self.assertEqual(client.post("/api/jobs", json={"kind": "clip"}, headers=headers).status_code, 422)

                audio_dir = root / ".audio"
                audio_dir.mkdir(parents=True)
                keep_en = audio_dir / voice_cache_name(new_en_text, lang="en", voice="Ryan")
                orphan = audio_dir / ("a" * 64 + ".wav")
                for p in (keep_en, orphan):
                    p.write_bytes(b"1" * 256)
                res = cleanup_storage(root, root, keep_renders=2, prune_audio=True)
                self.assertEqual(res["removed_audio"], 1)
                self.assertTrue(keep_en.is_file())
                self.assertFalse(orphan.exists())
