import json
import os
import tempfile
import unittest
import wave
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import numpy as np
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from openai import BadRequestError
from PIL import Image

import curated_news
import hexnews
from broadcast import export_broadcast, video_encoder_args
from digest import DigestShot, PortraitBookendShot, PortraitDigestShot
from editorial import Brief, Script, save_json, strip_json_fence
from hexmedia import playwright_env, verify_film, voice_cache_name
from local_editor import _update_env_file, create_app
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
        with patch.dict(os.environ, {"STUDIO_VIDEO_ENCODER": "libx264"}):
            args = video_encoder_args("/usr/bin/true")
            self.assertIn("libx264", args)
        with (
            patch.dict(os.environ, {"STUDIO_VIDEO_ENCODER": "videotoolbox"}),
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

    def test_update_env_file_quoting_dedup_newline_rejection_and_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text(
                "export MAGPIE_MODEL=old-model\n"
                "MAGPIE_API_KEY=old-key\n"
                "MAGPIE_MODEL=stale-duplicate\n"
                "# keep comment\n"
                "OTHER_KEY=keep_me\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                _update_env_file(env_path, {"MAGPIE_MODEL": "bad\nOTHER=injected"})
            with self.assertRaises(ValueError):
                _update_env_file(env_path, {"MAGPIE_MODEL": "bad\rline"})

            _update_env_file(
                env_path,
                {
                    "MAGPIE_MODEL": "my model #v2",
                    "MAGPIE_API_KEY": "sk-new-123",
                    "SPECIAL_KEY": "a'b\"c$d",
                },
            )
            self.assertEqual(env_path.stat().st_mode & 0o777, 0o600)
            parsed = dotenv_values(env_path)
            self.assertEqual(parsed["MAGPIE_MODEL"], "my model #v2")
            self.assertEqual(parsed["MAGPIE_API_KEY"], "sk-new-123")
            self.assertEqual(parsed["SPECIAL_KEY"], "a'b\"c$d")
            self.assertEqual(parsed["OTHER_KEY"], "keep_me")
            raw_lines = env_path.read_text(encoding="utf-8").splitlines()
            model_lines = [line for line in raw_lines if "MAGPIE_MODEL=" in line]
            self.assertEqual(len(model_lines), 1)
            self.assertTrue(model_lines[0].startswith("export MAGPIE_MODEL="))

    def test_runtime_settings_validation_hot_reload_and_magpie_test(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "hex2077"
            tmp_env = Path(tmp) / ".env"
            tmp_env.write_text(
                "MAGPIE_BASE_URL=https://initial.example/v1\n"
                "MAGPIE_MODEL=initial-model\n"
                "MAGPIE_REASONING_EFFORT=none\n",
                encoding="utf-8",
            )
            headers = {"X-Editor": "studio"}
            with patch.dict(
                os.environ,
                {
                    "MAGPIE_BASE_URL": "https://initial.example/v1",
                    "MAGPIE_MODEL": "initial-model",
                    "MAGPIE_REASONING_EFFORT": "none",
                    "MAGPIE_API_KEY": "",
                },
                clear=False,
            ):
                client = TestClient(create_app(root, env_file=tmp_env))

                rt0 = client.get("/api/settings/runtime").json()
                self.assertEqual(rt0["magpie_reasoning_effort"], "off")
                self.assertFalse(rt0["magpie_key_configured"])

                # Reject blank/whitespace model, bad URL, and bad skip hosts.
                self.assertEqual(
                    client.put("/api/settings/runtime", json={"magpie_model": "   "}, headers=headers).status_code,
                    422,
                )
                self.assertEqual(
                    client.put("/api/settings/runtime", json={"magpie_base_url": "ftp://bad"}, headers=headers).status_code,
                    422,
                )
                self.assertEqual(
                    client.put("/api/settings/runtime", json={"capture_skip_hosts": "a.com\nb.com"}, headers=headers).status_code,
                    422,
                )
                self.assertEqual(
                    client.put("/api/settings/runtime", json={"capture_skip_hosts": "bad host"}, headers=headers).status_code,
                    422,
                )

                ok_put = client.put(
                    "/api/settings/runtime",
                    json={
                        "magpie_base_url": "https://gw.example/v1/",
                        "magpie_api_key": "sk-test-key-1234",
                        "magpie_model": "model-a",
                        "magpie_reasoning_effort": "medium",
                        "video_encoder": "libx264",
                        "capture_skip_hosts": "a.com， b.com",
                        "worker_idle_seconds": 120,
                    },
                    headers=headers,
                )
                self.assertEqual(ok_put.status_code, 200)
                rt1 = ok_put.json()
                self.assertEqual(rt1["magpie_base_url"], "https://gw.example/v1")
                self.assertTrue(rt1["magpie_key_configured"])
                self.assertEqual(rt1["magpie_model"], "model-a")
                self.assertEqual(rt1["magpie_reasoning_effort"], "medium")
                self.assertEqual(rt1["video_encoder"], "libx264")
                self.assertEqual(rt1["capture_skip_hosts"], "a.com, b.com")
                self.assertEqual(rt1["worker_idle_seconds"], 120)

                # Submitting blank API key preserves existing key.
                keep_put = client.put(
                    "/api/settings/runtime",
                    json={"magpie_api_key": ""},
                    headers=headers,
                )
                self.assertEqual(keep_put.status_code, 200)
                self.assertTrue(keep_put.json()["magpie_key_configured"])
                self.assertEqual(dotenv_values(tmp_env)["MAGPIE_API_KEY"], "sk-test-key-1234")

                # Manual edit of .env on disk is picked up without restart.
                tmp_env.write_text(
                    "MAGPIE_BASE_URL=https://gw.example/v1\n"
                    "MAGPIE_API_KEY=sk-manual-999\n"
                    "MAGPIE_MODEL=model-manual\n"
                    "MAGPIE_REASONING_EFFORT=low\n",
                    encoding="utf-8",
                )
                rt2 = client.get("/api/settings/runtime").json()
                self.assertEqual(rt2["magpie_model"], "model-manual")
                self.assertEqual(rt2["magpie_reasoning_effort"], "low")
                env_cards = client.get("/api/environment").json()
                magpie_card = next(
                    c for c in env_cards if "LLM" in c["label"] or "写稿" in c["label"]
                )
                self.assertTrue(magpie_card["ready"])

                # Mock /models probing for both GET and POST test endpoints.
                transport = httpx.MockTransport(
                    lambda req: httpx.Response(
                        200,
                        json={
                            "data": [
                                {"id": "model-manual", "display_name": "Manual"},
                                {"id": "model-other", "magpie_label": "Other"},
                            ]
                        },
                    )
                )
                orig_client = httpx.Client
                with patch(
                    "local_editor.httpx.Client",
                    side_effect=lambda **kw: orig_client(transport=transport, **kw),
                ):
                    ok_probe = client.get("/api/settings/magpie/models?model=model-manual").json()
                    self.assertTrue(ok_probe["ok"])
                    self.assertIs(ok_probe["model_available"], True)

                    miss_probe = client.get("/api/settings/magpie/models?model=missing-model").json()
                    self.assertTrue(miss_probe["ok"])
                    self.assertIs(miss_probe["model_available"], False)

                    post_probe = client.post(
                        "/api/settings/magpie/test",
                        json={
                            "base_url": "https://custom.example/v1",
                            "api_key": "sk-probe",
                            "model": "model-other",
                        },
                        headers=headers,
                    ).json()
                    self.assertTrue(post_probe["ok"])
                    self.assertIs(post_probe["model_available"], True)

    def test_maintenance_copytruncate_snapshot_pruning_missing_ref_and_cross_channel_tmp_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "proj"
            out = proj / "output" / "hex2077"
            dev_out = proj / "output" / "dev"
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
                            "headline": "当前标题",
                            "deck": "测试",
                            "highlights": ["要点"],
                            "narration": ["当前口播文本。"],
                        }
                    ]
                },
            )
            # Kept render with its own snapshot script.
            kept_ver = "a" * 24
            render_dir = edition / ".editor" / "renders" / kept_ver
            render_dir.mkdir(parents=True)
            (render_dir / "video.mp4").write_bytes(b"0" * 1024)
            save_json(
                render_dir / "program.json",
                {"lang": "zh", "opening_text": "开场留存", "closing_text": "收尾留存"},
            )
            save_json(
                render_dir / "script.json",
                {
                    "stories": [
                        {
                            "id": "news-001",
                            "headline": "旧渲染标题",
                            "deck": "测试",
                            "highlights": ["要点"],
                            "narration": ["已出片留存口播。"],
                        }
                    ]
                },
            )
            save_json(edition / ".editor" / "renders" / "latest.json", {"version": kept_ver})

            # Create 3 snapshots: 1 dead, 1 failed task, 1 queued task.
            scripts_dir = edition / ".editor" / "scripts"
            scripts_dir.mkdir(parents=True)
            dead_ver = "1" * 24
            failed_ver = "2" * 24
            queued_ver = "3" * 24
            for ver, text in (
                (dead_ver, "死掉快照独有口播。"),
                (failed_ver, "失败任务独有口播。"),
                (queued_ver, "排队任务独有口播。"),
            ):
                save_json(
                    scripts_dir / f"{ver}.json",
                    {
                        "stories": [
                            {
                                "id": "news-001",
                                "headline": "快照标题",
                                "deck": "测试",
                                "highlights": ["要点"],
                                "narration": [text],
                            }
                        ]
                    },
                )
            save_json(scripts_dir / f"{dead_ver}.plan.json", {"excluded": [], "order": ["news-001"], "titles": {}})

            store = TaskStore(out)
            t_fail = store.enqueue({"kind": "render", "edition": "2026-12-03_012345abcdef", "version": failed_ver})
            store.claim()
            store.finish(t_fail["id"], error="failed once")
            store.enqueue({"kind": "render", "edition": "2026-12-03_012345abcdef", "version": queued_ver})

            audio_dir = out / ".audio"
            audio_dir.mkdir(parents=True)
            wav_current = audio_dir / voice_cache_name("当前口播文本。")
            wav_rendered = audio_dir / voice_cache_name("已出片留存口播。")
            wav_queued = audio_dir / voice_cache_name("排队任务独有口播。")
            wav_dead = audio_dir / voice_cache_name("死掉快照独有口播。")
            for w in (wav_current, wav_rendered, wav_queued, wav_dead):
                w.write_bytes(b"1" * 512)

            # Test copytruncate keeps original inode and truncates in-place.
            log = out / ".tasks" / "worker.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            payload_bytes = b"log-line-" * 200
            log.write_bytes(payload_bytes)
            orig_ino = log.stat().st_ino
            self.assertTrue(rotate_log_if_needed(log, max_bytes=1024, copytruncate=True))
            self.assertEqual(log.stat().st_ino, orig_ino)
            self.assertEqual(log.stat().st_size, 0)
            self.assertEqual(log.with_name("worker.log.1").read_bytes(), payload_bytes)

            # disk_summary includes rotated worker.log.1 and channel totals.
            dev_out.mkdir(parents=True, exist_ok=True)
            (dev_out / "dummy.bin").write_bytes(b"d" * 2048)
            summary = disk_summary(out, proj, all_channel_roots={"ai": out, "dev": dev_out})
            self.assertGreaterEqual(summary["logs_bytes"], len(payload_bytes))
            self.assertIn("tmp_bytes", summary)
            self.assertIn("npm_cache_bytes", summary)
            self.assertGreaterEqual(summary["all_channels_bytes"], 2048)

            # Missing reference audio does not crash cleanup_storage and skips audio pruning.
            with patch("maintenance.__file__", str(proj / "maintenance.py")):
                safe_res = cleanup_storage(out, proj, keep_renders=2, prune_audio=True)
            self.assertEqual(safe_res["removed_snapshots"], 1)
            self.assertEqual(safe_res["removed_audio"], 0)
            self.assertTrue(wav_dead.is_file())

            # Full cleanup prunes newly unreferenced audio while preserving active/failed snapshots & kept audio.
            res = cleanup_storage(out, proj, keep_renders=2, prune_audio=True)
            self.assertEqual(res["removed_audio"], 1)
            self.assertFalse((scripts_dir / f"{dead_ver}.json").exists())
            self.assertFalse((scripts_dir / f"{dead_ver}.plan.json").exists())
            self.assertTrue((scripts_dir / f"{failed_ver}.json").is_file())
            self.assertTrue((scripts_dir / f"{queued_ver}.json").is_file())
            self.assertTrue(wav_current.is_file())
            self.assertTrue(wav_rendered.is_file())
            self.assertTrue(wav_queued.is_file())
            self.assertFalse(wav_dead.exists())

            # Cross-channel cleanup skips global .cache/tmp when another channel has queued/running tasks.
            tmp_marker = proj / ".cache" / "tmp" / "in-use.txt"
            tmp_marker.parent.mkdir(parents=True, exist_ok=True)
            tmp_marker.write_text("busy", encoding="utf-8")
            TaskStore(dev_out).enqueue({"kind": "prepare", "day": "2026-12-08"})
            with (
                patch("local_editor.ROOT", proj),
                patch.object(TaskStore, "wake"),
            ):
                # Keep only finished/idle state in ai store so ai cleanup is allowed, while dev is queued.
                app = create_app(out, channel_roots={"ai": out, "dev": dev_out})
                # Mark queued task in ai as cancelled so only dev is active.
                ai_store = TaskStore(out)
                for task in ai_store.history():
                    if task["state"] in ("queued", "running"):
                        ai_store.cancel(task["id"])
                client = TestClient(app)
                resp = client.post(
                    "/api/maintenance/cleanup?channel=ai",
                    json={},
                    headers={"X-Editor": "studio"},
                )
            self.assertEqual(resp.status_code, 200)
            self.assertTrue(resp.json()["skipped_tmp"])
            self.assertTrue(tmp_marker.is_file())

    def test_reasoning_effort_defaults_off_in_hexnews_and_curated_news(self):
        brief = Brief.model_validate(
            {
                "date": "2026-12-08",
                "digest_url": "https://hex2077.dev/docs/2026-12/2026-12-08/",
                "stories": [
                    {
                        "id": "s1",
                        "topic": "测试新品发布",
                        "section": "模型进展",
                        "source": "官方博客",
                        "url": "https://example.org/s1",
                        "facts": ["发布了新模型。"],
                    }
                ],
            }
        )
        hex_reply = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps(
                            {
                                "items": [
                                    {
                                        "id": "s1",
                                        "title": "测试新品正式发布",
                                        "spoken": "官方发布了新一代模型，推理速度提升一倍。",
                                    }
                                ]
                            },
                            ensure_ascii=False,
                        )
                    )
                )
            ]
        )
        candidates = [
            {
                "id": "c1",
                "section": "芯片与算力硬件",
                "source": "NVIDIA Newsroom",
                "published_at": "2026-12-08T08:00:00+08:00",
                "publication_date": "2026-12-08",
                "event_size": 1,
                "topic": "NVIDIA announces new GPU",
                "facts": ["NVIDIA announced a new GPU."],
                "url": "https://example.org/nv",
            }
        ]
        curate_reply = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=json.dumps(
                            {
                                "items": [
                                    {
                                        "id": "c1",
                                        "section": "芯片与算力硬件",
                                        "topic": "英伟达发布新款架构芯片",
                                        "summary": "英伟达正式公布新款数据中心芯片。",
                                    }
                                ]
                            },
                            ensure_ascii=False,
                        )
                    )
                )
            ]
        )

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "edition"
            folder.mkdir()
            with patch.dict(os.environ, {"MAGPIE_API_KEY": "test-key", "MAGPIE_REASONING_EFFORT": ""}, clear=False):
                with patch("hexnews.OpenAI") as mock_hex_ai:
                    mock_client = mock_hex_ai.return_value.__enter__.return_value
                    mock_client.chat.completions.create.return_value = hex_reply
                    hexnews.write_script(brief, folder, lang="zh")
                    self.assertNotIn(
                        "reasoning_effort",
                        mock_client.chat.completions.create.call_args.kwargs,
                    )

                with patch("curated_news.OpenAI") as mock_curate_ai:
                    mock_client = mock_curate_ai.return_value.__enter__.return_value
                    mock_client.chat.completions.create.return_value = curate_reply
                    curated_news.curate_stories(
                        "hardtech", date(2026, 12, 8), candidates, target_count=1, use_llm=True
                    )
                    self.assertNotIn(
                        "reasoning_effort",
                        mock_client.chat.completions.create.call_args.kwargs,
                    )

            # Medium reasoning_effort is forwarded to curated_news and falls back cleanly on BadRequestError.
            with patch.dict(os.environ, {"MAGPIE_API_KEY": "test-key", "MAGPIE_REASONING_EFFORT": "medium"}, clear=False):
                with patch("curated_news.OpenAI") as mock_curate_ai:
                    mock_client = mock_curate_ai.return_value.__enter__.return_value
                    bad_req = BadRequestError(
                        "reasoning_effort unsupported",
                        response=httpx.Response(400, request=httpx.Request("POST", "https://example.invalid")),
                        body=None,
                    )
                    mock_client.chat.completions.create.side_effect = [bad_req, curate_reply]
                    curated_news.curate_stories(
                        "hardtech", date(2026, 12, 8), candidates, target_count=1, use_llm=True
                    )
                    calls = mock_client.chat.completions.create.call_args_list
                    self.assertEqual(calls[0].kwargs.get("reasoning_effort"), "medium")
                    self.assertNotIn("reasoning_effort", calls[1].kwargs)
