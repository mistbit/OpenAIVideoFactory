import io
import json
import tempfile
import unittest
import wave
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from digest import PortraitDigestShot
from editorial import Brief, Script, save_json
from hexmedia import verify_film, voice_cache_name
from local_editor import create_app, latest_render_path_for
from maintenance import cleanup_storage
from pipeline_tasks import TaskStore, drain, render_deliveries
from program_audio import ProgramSettings
from video_targets import TARGETS


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "2026-12-06" / "012345abcdef"
        self.folder.mkdir(parents=True)
        self.eid = "2026-12-06_012345abcdef"
        self.url = f"/api/edition/{self.eid}"
        self.headers = {"X-Editor": "studio"}
        self.ids = [f"news-{i:03}" for i in range(1, 6)]
        Image.new("RGB", (900, 360), "white").save(self.folder / "evidence.png")
        self.brief = Brief.model_validate(
            {
                "date": "2026-12-06",
                "edition_style": "briefing",
                "digest_url": "https://hex2077.dev/docs/2026-12/2026-12-06/",
                "stories": [
                    {
                        "id": sid,
                        "topic": f"科技新闻第 {i} 条",
                        "source": "示例来源",
                        "section": "要闻",
                        "url": f"https://example.org/{sid}",
                        "evidence_image": "evidence.png",
                        "facts": ["本地验收样例"],
                    }
                    for i, sid in enumerate(self.ids, 1)
                ],
            }
        )
        save_json(self.folder / "brief.json", self.brief.model_dump(mode="json"))
        save_json(self.folder / "script.json", self.script("zh"))

    def script(self, lang):
        return {
            "stories": [
                {
                    "id": sid,
                    "headline": f"Tech news item {i}"
                    if lang == "en"
                    else f"科技新闻第 {i} 条",
                    "deck": f"Story {i}",
                    "highlights": [f"Story {i}"],
                    "narration": [
                        f"Here are the facts for story {i}."
                        if lang == "en"
                        else f"这是第 {i} 条新闻的口播。"
                    ],
                    "beats": [{"shot": "source", "graphic": "evidence"}],
                }
                for i, sid in enumerate(self.ids, 1)
            ]
        }

    def test_presets_keep_the_review_order_and_share_configured_chinese_bookends(self):
        script = Script.model_validate(self.script("zh"))
        program = ProgramSettings(
            aspect="9:16", section_cards=True, dynamic_opening=True
        )
        self.assertEqual(
            TARGETS["bilibili"].render_inputs(self.brief, script, program)[2].aspect,
            "16:9",
        )
        self.assertEqual(
            TARGETS["youtube"].render_inputs(self.brief, script, program)[2].language,
            "en",
        )
        brief, short, settings, key = TARGETS["douyin"].render_inputs(
            self.brief, script, program
        )
        self.assertEqual([item.id for item in brief.stories], self.ids[:3])
        self.assertEqual(short.stories, script.stories[:3])
        self.assertEqual(settings.aspect, "9:16")
        self.assertEqual(settings.opening_text(short, issue_date=brief.date), "今天是2026年12月6日。" + program.opening)
        self.assertEqual(settings.closing_text(), program.closing)
        self.assertFalse(settings.dynamic_opening)
        self.assertFalse(settings.section_cards)
        self.assertFalse(settings.page_turn)
        changed = program.model_copy(update={"volume": 30})
        self.assertEqual(TARGETS["douyin"].render_inputs(self.brief, script, changed)[3], key)
        muted = program.model_copy(update={"opening": "", "closing": ""})
        _, _, quiet, other_key = TARGETS["douyin"].render_inputs(self.brief, script, muted)
        self.assertEqual(quiet.narration(["正文"], issue_date=brief.date), ["正文"])
        self.assertNotEqual(other_key, key)

    def test_three_real_exports_share_chinese_takes_and_respect_the_review_plan(self):
        save_json(self.folder / "script.en.json", self.script("en"))
        client = TestClient(create_app(self.root))
        ordered = [self.ids[i] for i in (4, 1, 3, 2, 0)]
        res = client.put(
            self.url + "/plan",
            json={"excluded": [self.ids[1]], "order": ordered},
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200)
        full = [self.ids[i] for i in (4, 3, 2, 0)]
        calls = []

        def tone_audio(lines, cache, *, lang, voice=None):
            cache.mkdir(parents=True, exist_ok=True)
            paths = []
            for line in lines:
                path = cache / voice_cache_name(line, lang=lang, voice=voice)
                if not path.is_file():
                    seconds, rate = 0.65, 24000
                    t = np.arange(int(seconds * rate)) / rate
                    samples = (np.sin(t * 2 * np.pi * 330) * 6000).astype("<i2")
                    with wave.open(str(path), "wb") as wav:
                        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                        wav.writeframes(samples.tobytes())
                paths.append(path)
            calls.append((lang, paths))
            return paths

        program = ProgramSettings()
        save_json(self.root / ".program-settings.json", program.model_dump())
        portrait_sources = []
        init_shot = PortraitDigestShot.__init__

        def record_shot(shot, brief, source, *args, **kwargs):
            portrait_sources.append(source.id)
            init_shot(shot, brief, source, *args, **kwargs)

        title_calls = []

        def fake_titles(brief, script, *, previous=None, style_hint="", lang="zh"):
            title_calls.append((lang, [s.id for s in brief.stories]))
            return {
                "titles": [
                    {"style": "Numbers" if lang == "en" else "数字冲击", "title": f"Auto {lang} title 1", "reason": "hook"},
                    {"style": "Roundup" if lang == "en" else "头条合集", "title": f"Auto {lang} title 2", "reason": "roundup"},
                    {"style": "Short" if lang == "en" else "短平快", "title": f"Auto {lang} title 3", "reason": "short"},
                ],
                "tags": ["AINews"] if lang == "en" else ["AI日报"],
                "description_long": f"Long {lang} description",
                "description_short": f"Short {lang} description",
                "summary": f"Short {lang} description",
                "lang": lang,
                "model": "test-model",
                "selected": f"Auto {lang} title 1",
            }

        with (
            patch.object(PortraitDigestShot, "__init__", record_shot),
            patch("local_editor.anchor_audio", side_effect=tone_audio),
            patch("local_editor.generate_edition_titles", side_effect=fake_titles),
            patch("broadcast.try_to_load_from_cache", return_value=None),
        ):
            result = render_deliveries(
                self.folder, ["bilibili", "douyin", "youtube"], program
            )
        self.assertEqual([lang for lang, _ in calls], ["zh", "zh", "en"])
        self.assertEqual(title_calls, [("zh", full), ("en", self.ids)])
        self.assertEqual(portrait_sources, [full[0], *full[:3], full[2]])
        # The portrait edition reuses the opening, its first three news takes and the closing.
        self.assertEqual(calls[1][1], calls[0][1][:4] + calls[0][1][-1:])
        self.assertEqual(calls[0][1][0].name, voice_cache_name("今天是2026年12月6日。" + program.opening))
        self.assertEqual(calls[2][1][0].name, voice_cache_name("It's December 6, 2026. " + program.opening_en, lang="en", voice=program.en_voice))
        self.assertTrue(set(calls[0][1]).isdisjoint(calls[2][1]))
        deliveries = client.get(self.url).json()["deliveries"]
        self.assertEqual(deliveries["bilibili"]["publish"]["selected"], "Auto zh title 1")
        self.assertFalse(deliveries["bilibili"]["publish_stale"])
        self.assertEqual(deliveries["youtube"]["publish"]["selected"], "Auto en title 1")
        self.assertFalse(deliveries["youtube"]["publish_stale"])
        expected_ids = {"bilibili": full, "douyin": full[:3], "youtube": self.ids}
        for target in TARGETS.values():
            with self.subTest(target=target.id):
                output = result["deliveries"][target.id]
                self.assertEqual(
                    json.loads(
                        latest_render_path_for(self.folder, target.id).read_text()
                    )["version"],
                    output["version"],
                )
                place = self.folder / ".editor" / "renders" / output["version"]
                quality = json.loads((place / "quality.json").read_text())
                self.assertTrue(quality["decoded_to_end"])
                self.assertEqual(quality["dimensions"], list(target.dimensions))
                self.assertEqual(quality["target"], target.id)
                film = deliveries[target.id]["film"]
                self.assertTrue(film["current"])
                self.assertEqual(
                    [c["id"] for c in film["chapters"]], ["opening", *expected_ids[target.id], "closing"]
                )
                receipt = json.loads((place / "program.json").read_bytes())
                self.assertEqual(receipt["opening_text"], program.opening_text(issue_date=self.brief.date, lang=target.lang))
                self.assertEqual(receipt["closing_text"], program.closing_text(lang=target.lang))
                output_script = json.loads((place / "script.json").read_bytes())["stories"]
                self.assertEqual([s["id"] for s in output_script], expected_ids[target.id])
                self.assertTrue(all(len(s["narration"]) == 1 and s["beats"][0]["graphic"] == "evidence" for s in output_script))
                self.assertEqual(film["url"], output["film"])
                self.assertEqual(
                    client.get(
                        film["url"], headers={"Range": "bytes=0-127"}
                    ).status_code,
                    206,
                )
                srt = client.get(film["srt_url"])
                self.assertEqual(srt.status_code, 200)
                self.assertIn("December 6, 2026" if target.lang == "en" else "今天是2026年12月6日",
                              srt.text if target.lang == "en" else srt.text.replace(" ", ""))
                self.assertIn(
                    "Here are the facts" if target.lang == "en" else "新闻", srt.text
                )
                self.assertEqual(client.get(film["cover_url"]).status_code, 200)
                if target.id == "douyin":
                    with self.assertRaisesRegex(ValueError, "成片规格不符"):
                        verify_film(
                            place,
                            film["chapters"],
                            quality["duration_seconds"],
                            dimensions=(1920, 1080),
                        )
        cleanup_storage(self.root, self.root, keep_renders=1)
        self.assertTrue(all(paths[0].is_file() and paths[-1].is_file() for _, paths in calls))
        self.assertTrue(
            all(
                item["film"]
                for item in client.get(self.url).json()["deliveries"].values()
            )
        )
        tail = client.get(self.url).json()["stories"][-1]
        edited = client.put(
            self.url + "/" + tail["id"],
            json={"previous": tail["text"], "text": "最后一条中文口播有更新。"},
            headers=self.headers,
        )
        self.assertEqual(edited.status_code, 200)
        updated = client.get(self.url).json()["deliveries"]
        self.assertFalse(updated["bilibili"]["film"]["current"])
        self.assertTrue(updated["bilibili"]["publish_stale"])
        self.assertTrue(updated["douyin"]["film"]["current"])
        self.assertTrue(updated["youtube"]["film"]["current"])
        self.assertFalse(updated["youtube"]["publish_stale"])

    def test_partial_failure_does_not_block_other_platforms_and_retry_is_scoped(self):
        client = TestClient(create_app(self.root))
        with patch.object(TaskStore, "wake"):
            task = client.post(
                "/api/jobs",
                json={"kind": "daily", "day": "2026-12-06"},
                headers=self.headers,
            ).json()
        with (
            patch("hexnews.run_edition", return_value=self.folder) as prepare,
            patch(
                "hexmedia.write_script",
                side_effect=ValueError("test English draft failure"),
            ) as write,
            patch("local_editor.worker", side_effect=["1" * 24, "2" * 24]) as worker,
            redirect_stderr(io.StringIO()),
        ):
            drain(self.root)
        prepare.assert_called_once()
        write.assert_called_once()
        self.assertEqual(
            [x.kwargs["target"] for x in worker.call_args_list], ["bilibili", "douyin"]
        )
        store = TaskStore(self.root)
        failed = store.get(task["id"])
        self.assertEqual(failed["state"], "failed")
        self.assertEqual(failed["steps"]["youtube"]["state"], "failed")
        self.assertEqual(set(failed["result"]["deliveries"]), {"bilibili", "douyin"})
        with patch.object(TaskStore, "wake"):
            retry = client.post(
                f"/api/tasks/{task['id']}/retry", headers=self.headers
            ).json()
        self.assertEqual(retry["targets"], ["youtube"])
        self.assertEqual(retry["edition"], self.eid)
        self.assertEqual(retry["versions"], failed["result"]["versions"])
        save_json(self.folder / "script.en.json", self.script("en"))
        with (
            patch("hexnews.run_edition") as prepare,
            patch("local_editor.worker", return_value="3" * 24) as worker,
        ):
            drain(self.root)
        prepare.assert_not_called()
        self.assertEqual(worker.call_args.kwargs["target"], "youtube")
        self.assertEqual(store.get(retry["id"])["state"], "done")

    def test_retired_endpoints_are_gone_and_current_edition_enqueues_snapshots(self):
        client = TestClient(create_app(self.root))
        self.assertEqual(client.get(self.url + "/hot-picks").status_code, 404)
        self.assertEqual(client.get(self.url + "/clips").status_code, 404)
        self.assertEqual(
            client.post(
                "/api/jobs",
                json={"kind": "clip", "edition": self.eid},
                headers=self.headers,
            ).status_code,
            422,
        )
        self.assertEqual(
            client.post(
                "/api/jobs", json={"kind": "daily", "targets": []}, headers=self.headers
            ).status_code,
            422,
        )
        with patch.object(TaskStore, "wake"):
            r = client.post(
                "/api/jobs",
                json={
                    "kind": "daily",
                    "edition": self.eid,
                    "targets": ["douyin", "youtube"],
                },
                headers=self.headers,
            )
        self.assertEqual(r.status_code, 200)
        task = r.json()
        self.assertEqual(task["day"], "2026-12-06")
        self.assertEqual(set(task["steps"]), {"douyin", "youtube"})
        self.assertEqual(set(task["versions"]), {"zh"})
        snapshot = (
            self.folder / ".editor" / "scripts" / (task["versions"]["zh"] + ".json")
        )
        self.assertEqual(
            json.loads(snapshot.read_text()),
            Script.model_validate(self.script("zh")).model_dump(mode="json"),
        )
