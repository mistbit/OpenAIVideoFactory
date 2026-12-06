import os
import tempfile
import unittest
import wave
from datetime import date
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

from broadcast import export_broadcast, video_encoder_args
from digest import DigestShot, PortraitBookendShot, PortraitDigestShot
from editorial import Brief, Script, save_json, strip_json_fence
from hexmedia import playwright_env, verify_film, voice_cache_name
from local_editor import create_app
from maintenance import cleanup_storage, disk_summary, rotate_log_if_needed
from pipeline_tasks import TaskStore, drain, format_error_detail, sanitize_text
from program_audio import ProgramSettings


def _write_test_wav(path: Path, seconds: float = 1.2, rate: int = 24000, freq: float = 330.0):
    t = np.arange(int(seconds * rate), dtype=np.float32) / rate
    samples = (0.2 * np.sin(2 * np.pi * freq * t) * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(samples.tobytes())


class OptimizationTests(unittest.TestCase):
    def test_playwright_env_confines_all_caches_under_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cwd = root / "output" / "2026-12-04" / "edition"
            with patch.dict(os.environ, clear=True):
                env = playwright_env(root, cwd=cwd)
            for key in (
                "HOME",
                "PLAYWRIGHT_BROWSERS_PATH",
                "PWTEST_DAEMON_SESSION_DIR",
                "PLAYWRIGHT_CLI_INSTALLATION_FOR_TEST",
                "PWMCP_PROFILES_DIR_FOR_TEST",
            ):
                self.assertTrue(
                    Path(env[key]).resolve().is_relative_to(root.resolve()),
                    f"{key}={env[key]} not under {root}",
                )
            self.assertEqual(env["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"], "1")
            sockets = Path(env["PWTEST_SOCKETS_DIR"])
            self.assertFalse(sockets.is_absolute())
            self.assertEqual((cwd / sockets).resolve(), (root / ".cache/pw-sockets").resolve())

    def test_strip_json_fence_and_sanitize_secrets(self):
        fenced = '```json\n{"items": []}\n```'
        self.assertEqual(strip_json_fence(fenced), '{"items": []}')
        dirty = "HTTP 401 with Bearer secret_token_12345 and sk-magpie-key-abcdef123456"
        clean = sanitize_text(dirty)
        self.assertNotIn("secret_token_12345", clean)
        self.assertNotIn("abcdef123456", clean)
        self.assertIn("sk-***", clean)
        detail = format_error_detail(RuntimeError("api_key=supersecret999 failed\nline2"))
        self.assertNotIn("supersecret999", detail)
        self.assertTrue(detail.startswith("RuntimeError:"))

    def test_program_bgm_ducking_and_render_key_compat(self):
        script = Script.model_validate(
            {
                "stories": [
                    {
                        "id": "s1",
                        "headline": "测试标题",
                        "deck": "测试",
                        "highlights": ["要点"],
                        "narration": ["这是一段测试口播内容。"],
                    }
                ]
            }
        )
        default = ProgramSettings()
        portrait = ProgramSettings(aspect="9:16")
        with_bgm = ProgramSettings(bgm=True, bgm_volume=18)
        day = date(2026, 12, 3)
        key = default.render_key(script, issue_date=day)
        self.assertNotEqual(key, portrait.render_key(script, issue_date=day))
        self.assertNotEqual(key, with_bgm.render_key(script, issue_date=day))

        rate = 24000
        voice = np.zeros(rate * 4, dtype=np.float32)
        t = np.arange(rate * 2, dtype=np.float32) / rate
        voice[: rate * 2] = 0.25 * np.sin(2 * np.pi * 440 * t)
        bgm = with_bgm.bgm_samples(len(voice), rate, voice)
        self.assertEqual(len(bgm), len(voice))
        speech_rms = float(np.sqrt(np.mean(bgm[rate // 2 : rate + rate // 2] ** 2)))
        pause_rms = float(np.sqrt(np.mean(bgm[rate * 2 + rate // 2 : rate * 3 + rate // 2] ** 2)))
        self.assertGreater(pause_rms, speech_rms * 1.4)

    def test_video_encoder_selection(self):
        with patch.dict(os.environ, {"FACTORY_VIDEO_ENCODER": "libx264"}):
            args = video_encoder_args("/usr/bin/true")
            self.assertIn("libx264", args)
        with (
            patch.dict(os.environ, {"FACTORY_VIDEO_ENCODER": "videotoolbox"}),
            patch("broadcast._supports_videotoolbox", return_value=True),
        ):
            args = video_encoder_args("/usr/bin/true")
            self.assertIn("h264_videotoolbox", args)

    def test_fast_frame_bytes_and_portrait_end_to_end_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            img = root / "evidence.png"
            Image.new("RGB", (900, 320), "#eef2ff").save(img)
            brief = Brief.model_validate(
                {
                    "date": "2026-12-03",
                    "digest_url": "https://hex2077.dev/docs/2026-12/2026-12-03/",
                    "edition_style": "briefing",
                    "stories": [
                        {
                            "id": "news-001",
                            "topic": "新模型发布",
                            "section": "模型进展",
                            "source": "官方博客",
                            "url": "https://example.org/post",
                            "facts": ["发布了新模型。"],
                            "evidence_image": "evidence.png",
                            "image_credit": "引用页正文",
                        }
                    ],
                }
            )
            script = Script.model_validate(
                {
                    "stories": [
                        {
                            "id": "news-001",
                            "headline": "新模型正式发布",
                            "deck": "新模型正式发布",
                            "highlights": ["新模型正式发布"],
                            "narration": ["团队今天发布了新模型，推理速度提升一倍。"],
                            "beats": [
                                {
                                    "shot": "source",
                                    "graphic": "evidence",
                                    "supertitle": "新模型正式发布",
                                }
                            ],
                        }
                    ]
                }
            )
            wav_open = root / "open.wav"
            wav_story = root / "story.wav"
            wav_close = root / "close.wav"
            _write_test_wav(wav_open, 1.0, freq=300)
            _write_test_wav(wav_story, 1.2, freq=360)
            _write_test_wav(wav_close, 1.0, freq=280)

            # Verify fast RGB byte path dimensions for both 16:9 and 9:16
            samples = np.zeros(24000, dtype=np.float32)
            beat = script.stories[0].beats[0]
            land = DigestShot(
                brief, brief.stories[0], script.stories[0], beat, 0, root, samples, 24000, {}, 0, 1
            )
            cap_land = DigestShot.caption_bitmap("测试字幕")
            self.assertEqual(len(land.frame_bytes(0.9, cap_land)), 1920 * 1080 * 3)

            port = PortraitDigestShot(
                brief, brief.stories[0], script.stories[0], beat, 0, root, samples, 24000, {}, 0, 1
            )
            cap_port = PortraitDigestShot.caption_bitmap("测试竖屏字幕")
            self.assertEqual(len(port.frame_bytes(0.9, cap_port)), 1080 * 1920 * 3)
            bk = PortraitBookendShot(brief, "opening")
            self.assertEqual(bk.frame(0.5, cap_port).size, (1080, 1920))

            # End-to-end 9:16 portrait export with BGM enabled + FFmpeg verification
            out_dir = root / "out-portrait"
            out_dir.mkdir()
            prog = ProgramSettings(aspect="9:16", bgm=True, bgm_volume=15)
            with patch("broadcast.try_to_load_from_cache", return_value=None):
                dur = export_broadcast(
                    brief, script, [wav_open, wav_story, wav_close], out_dir, root, program=prog
                )
            chapters = __import__("json").loads((out_dir / "chapters.json").read_bytes())
            quality = verify_film(out_dir, chapters, dur)
            self.assertEqual(quality["dimensions"], [1080, 1920])
            self.assertTrue(quality["decoded_to_end"])

    def test_maintenance_cleanup_and_log_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "proj"
            out = proj / "output" / "hex2077"
            edition = out / "2026-12-03" / "012345abcdef"
            save_json(
                edition / "brief.json",
                {
                    "date": "2026-12-03",
                    "digest_url": "https://example.org/daily/",
                    "stories": [
                        {
                            "id": "news-001",
                            "topic": "测试",
                            "source": "来源",
                            "url": "https://example.org/1",
                            "facts": ["事实"],
                        }
                    ],
                },
            )
            save_json(
                edition / "script.json",
                {
                    "stories": [
                        {
                            "id": "news-001",
                            "headline": "测试标题",
                            "deck": "测试",
                            "highlights": ["要点"],
                            "narration": ["保留的口播文本。"],
                        }
                    ]
                },
            )
            renders = edition / ".editor" / "renders"
            for idx, name in enumerate(("aaaaaaaaaaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbbbbbbbbbb", "cccccccccccccccccccccccc")):
                d = renders / name
                d.mkdir(parents=True)
                (d / "video.mp4").write_bytes(b"0" * 1024)
                os.utime(d, (1000 + idx, 1000 + idx))
            save_json(renders / "latest.json", {"version": "aaaaaaaaaaaaaaaaaaaaaaaa"})

            audio_dir = out / ".audio"
            audio_dir.mkdir(parents=True)
            keep_wav = audio_dir / voice_cache_name("保留的口播文本。")
            orphan_wav = audio_dir / ("f" * 64 + ".wav")
            keep_wav.write_bytes(b"1" * 512)
            orphan_wav.write_bytes(b"2" * 512)

            log = out / ".tasks" / "worker.log"
            log.parent.mkdir(parents=True)
            log.write_bytes(b"x" * 2048)
            self.assertTrue(rotate_log_if_needed(log, max_bytes=1024))
            self.assertTrue(log.with_name("worker.log.1").is_file())

            res = cleanup_storage(out, proj, keep_renders=2, prune_audio=True)
            self.assertEqual(res["removed_renders"], 1)
            self.assertEqual(res["removed_audio"], 1)
            self.assertTrue((renders / "aaaaaaaaaaaaaaaaaaaaaaaa").is_dir())
            self.assertTrue(keep_wav.is_file())
            self.assertFalse(orphan_wav.exists())
            summary = disk_summary(out, proj)
            self.assertEqual(summary["render_versions"], 2)

    def test_editor_plan_title_reorder_exclude_voice_all_and_running_cancel(self):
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
                            "topic": "第一条",
                            "section": "模型",
                            "source": "A",
                            "url": "https://example.org/1",
                            "facts": ["一"],
                        },
                        {
                            "id": "news-002",
                            "topic": "第二条",
                            "section": "产品",
                            "source": "B",
                            "url": "https://example.org/2",
                            "facts": ["二"],
                        },
                    ],
                },
            )
            save_json(
                folder / "script.json",
                {
                    "stories": [
                        {
                            "id": "news-001",
                            "headline": "标题一",
                            "deck": "标题一",
                            "highlights": ["标题一"],
                            "narration": ["口播一。"],
                        },
                        {
                            "id": "news-002",
                            "headline": "标题二",
                            "deck": "标题二",
                            "highlights": ["标题二"],
                            "narration": ["口播二。"],
                        },
                    ]
                },
            )
            headers = {"X-Editor": "studio"}
            with patch.object(TaskStore, "wake"):
                client = TestClient(create_app(root))
                # Edit headline + text
                r = client.put(
                    f"/api/edition/{eid}/news-001",
                    json={"previous": "口播一。", "text": "新口播一。", "title": "自定义标题一"},
                    headers=headers,
                )
                self.assertEqual(r.status_code, 200)
                ed = client.get(f"/api/edition/{eid}").json()
                self.assertEqual(ed["stories"][0]["title"], "自定义标题一")

                # Reorder + exclude one story
                r = client.put(
                    f"/api/edition/{eid}/plan",
                    json={"order": ["news-002", "news-001"], "excluded": ["news-001"]},
                    headers=headers,
                )
                self.assertEqual(r.status_code, 200)
                ed = client.get(f"/api/edition/{eid}").json()
                self.assertEqual([s["id"] for s in ed["stories"]], ["news-002", "news-001"])
                self.assertTrue(ed["stories"][1]["excluded"])
                self.assertFalse(ed["stories"][0]["excluded"])

                # Cannot exclude every story
                r = client.put(
                    f"/api/edition/{eid}/plan",
                    json={"excluded": ["news-001", "news-002"]},
                    headers=headers,
                )
                self.assertEqual(r.status_code, 422)

                # Submit voice_all task
                job = client.post(
                    "/api/jobs",
                    json={"kind": "voice_all", "edition": eid, "version": ed["version"]},
                    headers=headers,
                )
                self.assertEqual(job.status_code, 200)
                self.assertEqual(job.json()["kind"], "voice_all")

                # Running task cancel & worker log endpoint
                store = TaskStore(root)
                claimed = store.claim()
                self.assertEqual(claimed["state"], "running")
                cancelled = client.post(
                    f"/api/tasks/{claimed['id']}/cancel", headers=headers
                )
                self.assertEqual(cancelled.status_code, 200)
                self.assertEqual(cancelled.json()["state"], "cancelled")
                # Subsequent finish() does not overwrite cancelled state
                store.finish(claimed["id"], error="should not overwrite")
                self.assertEqual(store.get(claimed["id"])["state"], "cancelled")

                # Worker log redaction endpoint
                (root / ".tasks" / "worker.log").write_text("Bearer abcdef123456\nline ok\n")
                logs = client.get("/api/tasks/logs?lines=10").json()["logs"]
                self.assertNotIn("abcdef123456", logs)
                self.assertIn("line ok", logs)

                # Maintenance endpoints
                self.assertEqual(client.get("/api/maintenance/disk").status_code, 200)
                self.assertEqual(
                    client.post("/api/maintenance/cleanup", json={}, headers=headers).status_code,
                    200,
                )
                self.assertEqual(client.get("/api/settings/runtime").status_code, 200)

    def test_drain_records_sanitized_error_detail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = TaskStore(root)
            t = store.enqueue({"kind": "prepare", "day": "2026-12-03"})
            with patch(
                "pipeline_tasks.execute",
                side_effect=RuntimeError("failed with sk-secret1234567890"),
            ):
                drain(root)
            done = store.get(t["id"])
            self.assertEqual(done["state"], "failed")
            self.assertIn("RuntimeError:", done["error_detail"])
            self.assertNotIn("secret1234567890", done["error_detail"])
            self.assertIn("sk-***", done["error_detail"])
