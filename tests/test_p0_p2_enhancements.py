import base64
import io
import os
import plistlib
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import numpy as np
from fastapi.testclient import TestClient

import bilibili_publish
import channels
import curated_news
import hexmedia
import llm_client
import local_editor
import media_utils
import pipeline_tasks
import sources_config
import studio_setup
import tts_backends


def _wav_bytes(seconds: float = 1.2, rate: int = 24000, freq: float = 330.0) -> bytes:
    t = np.arange(int(seconds * rate), dtype=np.float32) / rate
    samples = (0.2 * np.sin(2 * np.pi * freq * t) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wf.writeframes(samples.tobytes())
    return buf.getvalue()


class P0ToP2EnhancementsTests(unittest.TestCase):
    def test_media_utils_standalone_and_unified_cache_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            cache = t / "my-cache"
            wav_path = t / "sample.wav"
            arr = np.concatenate(
                [
                    np.zeros(2400, dtype=np.float32),
                    0.5 * np.ones(4800, dtype=np.float32),
                    np.zeros(2400, dtype=np.float32),
                ]
            )
            trimmed = media_utils.trim_and_normalize_waveform(arr, 24000)
            self.assertLess(len(trimmed), len(arr))
            dur = media_utils.write_pcm16_wav(wav_path, trimmed, 24000)
            self.assertGreater(dur, 0.15)
            info = media_utils.inspect_wav_file(wav_path)
            self.assertTrue(info["valid"])
            self.assertEqual(info["sample_rate"], 24000)
            self.assertEqual(info["channels"], 1)

            srt = t / "sub" / "out.srt"
            media_utils.write_srt_file(
                [media_utils.SubtitleCue(1, 0.5, 2.25, ["第一行"], ["Second"])],
                srt,
            )
            text = srt.read_text(encoding="utf-8")
            self.assertIn("00:00:00,500 --> 00:00:02,250", text)
            self.assertIn("第一行\nSecond", text)

            # Verify FFmpeg conversion helper produces valid 24kHz mono PCM16 WAV.
            raw_44k = _wav_bytes(1.1, rate=44100)
            decoded = media_utils.decode_audio_to_pcm16_wav(raw_44k, t / "conv.wav")
            dec_info = media_utils.inspect_wav_file(decoded)
            self.assertTrue(dec_info["valid"])
            self.assertEqual(dec_info["sample_rate"], 24000)

            with patch.dict(os.environ, {"STUDIO_CACHE_DIR": str(cache)}, clear=True):
                self.assertEqual(
                    sources_config.resolve_sources_config_path(),
                    (cache / "config" / "sources.json").resolve(),
                )
                self.assertEqual(
                    bilibili_publish.resolve_cookies_path(),
                    (cache / "bilibili" / "cookies.json").resolve(),
                )
                self.assertEqual(
                    channels.resolve_channels_config_path(),
                    (cache / "config" / "channels.json").resolve(),
                )
                pw_env = hexmedia.playwright_env(media_utils.ROOT)
                self.assertEqual(Path(pw_env["TMPDIR"]), (cache / "tmp").resolve())

                # _update_env_file puts lock under STUDIO_CACHE_DIR/run when env is in ROOT? Test custom parent lock clean.
                env_copy = t / ".env"
                local_editor._update_env_file(env_copy, {"FOO": "bar"})
                self.assertEqual(env_copy.read_text(encoding="utf-8").strip(), "FOO=bar")

    def test_worker_sync_env_file_and_hf_home_hot_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            env_path = t / ".env"
            hf1 = t / "hf1"
            hf2 = t / "hf2"
            env_path.write_text(f"HF_HOME={hf1}\nHTTP_PROXY=http://127.0.0.1:7890\n", encoding="utf-8")
            with patch.dict(
                os.environ,
                {
                    "STUDIO_HF_HUB_CACHE_AUTO": "1",
                    "HF_HUB_CACHE": str(t / "old-auto" / "hub"),
                    "HUGGINGFACE_HUB_CACHE": str(t / "old-auto" / "hub"),
                },
                clear=True,
            ):
                keys = pipeline_tasks._sync_env_file(env_path, set())
                self.assertEqual(os.environ["HTTP_PROXY"], "http://127.0.0.1:7890")
                self.assertEqual(hexmedia.resolve_hf_cache_dir(), (hf1 / "hub").resolve())
                self.assertEqual(os.environ["HF_HUB_CACHE"], str((hf1 / "hub").resolve()))

                # Removing HTTP_PROXY and changing HF_HOME propagates on next sync.
                env_path.write_text(f"HF_HOME={hf2}\n", encoding="utf-8")
                keys = pipeline_tasks._sync_env_file(env_path, keys)
                self.assertNotIn("HTTP_PROXY", os.environ)
                self.assertEqual(os.environ["HF_HUB_CACHE"], str((hf2 / "hub").resolve()))
                self.assertEqual(keys, {"HF_HOME"})

            # Test local_editor PUT /api/settings/runtime hot-syncs auto HF_HUB_CACHE.
            root = t / "output" / "hex2077"
            with patch.dict(
                os.environ,
                {
                    "STUDIO_HF_HUB_CACHE_AUTO": "1",
                    "HF_HUB_CACHE": str(hf1 / "hub"),
                    "HUGGINGFACE_HUB_CACHE": str(hf1 / "hub"),
                    "STUDIO_CACHE_DIR": str(t / "cache"),
                },
                clear=True,
            ):
                client = TestClient(local_editor.create_app(root, env_file=env_path))
                res = client.put(
                    "/api/settings/runtime",
                    json={"hf_home": str(hf2)},
                    headers={"X-Editor": "studio"},
                )
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res.json()["hf_cache_dir"], str((hf2 / "hub").resolve()))
                self.assertEqual(os.environ["HF_HUB_CACHE"], str((hf2 / "hub").resolve()))

    def test_pluggable_tts_backends_and_hexmedia_routing(self):
        wav_sample = _wav_bytes(1.1, rate=24000)

        def tts_handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=wav_sample, headers={"content-type": "audio/wav"})

        orig_client = httpx.Client
        transport = httpx.MockTransport(tts_handler)

        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / "audio"
            # OpenAI /speech synthesis + hexmedia.anchor_audio without importing mlx
            with (
                patch.dict(
                    os.environ,
                    {
                        "STUDIO_TTS_PROVIDER": "openai",
                        "STUDIO_TTS_BASE_URL": "https://tts.example/v1",
                        "STUDIO_TTS_API_KEY": "sk-tts",
                        "STUDIO_TTS_MODEL": "tts-1-hd",
                        "STUDIO_TTS_ZH_VOICE": "alloy",
                    },
                    clear=True,
                ),
                patch(
                    "tts_backends.httpx.Client",
                    side_effect=lambda **kw: orig_client(transport=transport, **kw),
                ),
            ):
                key1 = hexmedia.voice_cache_name("第一句播报", lang="zh")
                os.environ["STUDIO_TTS_ZH_VOICE"] = "echo"
                key2 = hexmedia.voice_cache_name("第一句播报", lang="zh")
                self.assertNotEqual(key1, key2)

                paths = hexmedia.anchor_audio(["你好，世界"], cache, lang="zh")
                self.assertEqual(len(paths), 1)
                self.assertTrue(paths[0].is_file())
                self.assertTrue(media_utils.inspect_wav_file(paths[0])["valid"])

                probe = tts_backends.probe_tts_backend(
                    http_client_cls=lambda **kw: orig_client(transport=transport, **kw)
                )
                self.assertTrue(probe["ok"])
                self.assertEqual(probe["provider"], "openai")

            # Custom HTTP TTS probe
            with (
                patch.dict(
                    os.environ,
                    {
                        "STUDIO_TTS_PROVIDER": "http",
                        "STUDIO_TTS_BASE_URL": "http://127.0.0.1:9880/tts",
                    },
                    clear=True,
                ),
                patch(
                    "tts_backends.httpx.Client",
                    side_effect=lambda **kw: orig_client(transport=transport, **kw),
                ),
            ):
                out_wav = tts_backends.synthesize_to_wav("自定义合成", Path(tmp) / "http.wav")
                self.assertTrue(media_utils.inspect_wav_file(out_wav)["valid"])

            # Mocked edge-tts synthesis
            def fake_edge(text: str, voice: str, dest: Path) -> Path:
                return media_utils.decode_audio_to_pcm16_wav(wav_sample, dest)

            with (
                patch.dict(os.environ, {"STUDIO_TTS_PROVIDER": "edge"}, clear=True),
                patch("tts_backends._synthesize_edge", side_effect=fake_edge),
            ):
                probe_edge = tts_backends.probe_tts_backend()
                self.assertTrue(probe_edge["ok"])
                self.assertEqual(probe_edge["provider"], "edge")

    def test_custom_channels_ref_audio_upload_interactive_schedule_and_setup(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            root = t / "output" / "hex2077"
            cache_dir = t / "cache"
            env_file = t / ".env"
            env_file.write_text("", encoding="utf-8")
            ch_cfg = t / "channels.json"
            src_cfg = t / "sources.json"
            home_dir = t / "home"
            launch_dir = home_dir / "Library" / "LaunchAgents"
            launch_dir.mkdir(parents=True, exist_ok=True)
            headers = {"X-Editor": "studio"}

            with (
                patch.dict(
                    os.environ,
                    {
                        "STUDIO_CACHE_DIR": str(cache_dir),
                        "STUDIO_CHANNELS_CONFIG": str(ch_cfg),
                        "STUDIO_SOURCES_CONFIG": str(src_cfg),
                    },
                    clear=True,
                ),
                patch("pathlib.Path.home", return_value=home_dir),
            ):
                channels._CUSTOM_CHANNELS_CACHE["sig"] = None
                client = TestClient(local_editor.create_app(root, env_file=env_file))

                # 1. Custom channel creation, source management, and library reflection
                create_res = client.post(
                    "/api/channels",
                    json={
                        "id": "finance",
                        "label_zh": "财经前线",
                        "accent": "#0f766e",
                        "sections": ["宏观市场", "公司财报"],
                        "scope_zh": "全球财经与资本市场",
                    },
                    headers=headers,
                )
                self.assertEqual(create_res.status_code, 200)
                created = create_res.json()["channel"]
                self.assertEqual(created["id"], "finance")
                self.assertFalse(created["builtin"])

                lib = client.get("/api/library").json()
                self.assertIn("finance", {c["id"] for c in lib["channels"]})

                put_src = client.put(
                    "/api/sources/finance",
                    json={
                        "target_count": 10,
                        "custom_feeds": [
                            {
                                "url": "https://example.org/finance.xml",
                                "name": "Finance Feed",
                                "section": "宏观市场",
                                "kind": "rss",
                                "tier": "media",
                                "enabled": True,
                            }
                        ],
                    },
                    headers=headers,
                )
                self.assertEqual(put_src.status_code, 200)
                self.assertEqual(len(put_src.json()["feeds"]), 1)

                # Switch ai channel to multi_source and verify channel_metadata updates
                ai_put = client.put(
                    "/api/sources/ai",
                    json={"source_kind": "multi_source", "target_count": 12},
                    headers=headers,
                )
                self.assertEqual(ai_put.status_code, 200)
                ch_list = client.get("/api/channels").json()
                ai_meta = next(c for c in ch_list if c["id"] == "ai")
                self.assertEqual(ai_meta["source_kind"], "multi_source")
                self.assertIn("多源", ai_meta["source_label"])

                # Built-in channel cannot be deleted
                self.assertEqual(
                    client.delete("/api/channels/ai", headers=headers).status_code, 400
                )
                # Custom channel deletion succeeds
                del_res = client.delete("/api/channels/finance", headers=headers)
                self.assertEqual(del_res.status_code, 200)
                self.assertNotIn("finance", {c["id"] for c in del_res.json()["channels"]})

                # 2. Ref audio upload + preview + custom-text warning
                b64 = base64.b64encode(_wav_bytes(1.5, rate=22050)).decode("ascii")
                up_res = client.post(
                    "/api/models/ref-audio/upload",
                    json={"filename": "voice.wav", "data_base64": f"data:audio/wav;base64,{b64}"},
                    headers=headers,
                )
                self.assertEqual(up_res.status_code, 200)
                up_data = up_res.json()
                self.assertTrue(up_data["text_warning"])
                self.assertEqual(up_data["sample_rate"], 24000)
                self.assertGreaterEqual(up_data["duration_sec"], 1.0)

                preview_res = client.get("/api/models/ref-audio")
                self.assertEqual(preview_res.status_code, 200)
                self.assertGreater(len(preview_res.content), 1000)

                models_st = client.get("/api/models/status").json()
                self.assertTrue(models_st["zh_ref_is_custom"])
                self.assertTrue(models_st["zh_ref_text_warning"])
                self.assertTrue(models_st["zh_ref_audio_info"]["valid"])

                # 3. Interactive schedule install & uninstall + cron_line
                with (
                    patch.object(sys, "platform", "darwin"),
                    patch(
                        "local_editor.subprocess.run",
                        return_value=SimpleNamespace(returncode=0, stdout="", stderr=""),
                    ),
                ):
                    inst = client.post(
                        "/api/maintenance/schedule/install",
                        json={"channel": "ai", "hour": 8, "minute": 45, "mode": "daily"},
                        headers=headers,
                    )
                    self.assertEqual(inst.status_code, 200)
                    ai_sched = next(i for i in inst.json()["items"] if i["channel"] == "ai")
                    self.assertTrue(ai_sched["installed"])
                    self.assertEqual(ai_sched["time"], "08:45")
                    self.assertEqual(ai_sched["mode"], "daily")
                    self.assertIn("45 8 * * *", ai_sched["cron_line"])

                    plist_file = launch_dir / "com.newsvideostudio.daily.plist"
                    self.assertTrue(plist_file.is_file())
                    plist_data = plistlib.loads(plist_file.read_bytes())
                    self.assertIn(str(cache_dir / "logs"), plist_data["StandardOutPath"])

                    uninst = client.post(
                        "/api/maintenance/schedule/uninstall",
                        json={"channel": "ai"},
                        headers=headers,
                    )
                    self.assertEqual(uninst.status_code, 200)
                    self.assertFalse(plist_file.exists())

            # 4. studio_setup creates .env cleanly in isolated directory
            setup_root = t / "setup-proj"
            setup_root.mkdir()
            (setup_root / ".env.example").write_text("LLM_PROVIDER=openai\n", encoding="utf-8")
            with (
                patch.object(studio_setup, "ROOT", setup_root),
                patch.dict(os.environ, {"STUDIO_CACHE_DIR": str(setup_root / ".cache")}, clear=True),
            ):
                rc = studio_setup.run_setup(skip_playwright=True)
                self.assertEqual(rc, 0)
                self.assertTrue((setup_root / ".env").is_file())

    def test_frontend_no_stale_magpie_branding_and_has_new_hooks(self):
        html = (media_utils.ROOT / "editor_ui" / "index.html").read_text(encoding="utf-8")
        js = (media_utils.ROOT / "editor_ui" / "studio.js").read_text(encoding="utf-8")
        for dom_id in (
            "rt-tts-provider",
            "tts-openai-fields",
            "tts-edge-fields",
            "rt-test-tts",
            "rt-zh-ref-upload-btn",
            "rt-zh-ref-audio-player",
            "rt-zh-ref-warning",
            "src-new-channel-toggle",
            "src-new-channel-box",
            "src-delete-channel-btn",
        ):
            self.assertIn(f'id="{dom_id}"', html)
        self.assertNotIn("Magpie 模型热切换", js)
        self.assertIn("toggleTtsProviderFields", js)
        self.assertIn("setRuntimeBaseline", js)

    def test_cross_host_key_non_leak_and_custom_channel_topic_filter(self):
        # 1. Cross-host probe in llm_client must NOT reuse saved API key for another host
        called = False

        def fail_if_called(req: httpx.Request) -> httpx.Response:
            nonlocal called
            called = True
            return httpx.Response(200, json={"data": []})

        orig_client = httpx.Client
        transport = httpx.MockTransport(fail_if_called)
        with patch.dict(
            os.environ,
            {
                "LLM_PROVIDER": "openai",
                "LLM_BASE_URL": "https://saved-gateway.example/v1",
                "LLM_API_KEY": "sk-secret-saved",
                "STUDIO_TTS_PROVIDER": "openai",
                "STUDIO_TTS_BASE_URL": "https://saved-tts.example/v1",
                "STUDIO_TTS_API_KEY": "sk-tts-secret",
            },
            clear=True,
        ):
            llm_probe = llm_client.probe_llm_models(
                provider="openai",
                base_url="https://attacker-other.example/v1",
                api_key="",
                http_client_cls=lambda **kw: orig_client(transport=transport, **kw),
            )
            self.assertFalse(llm_probe["ok"])
            self.assertIn("API Key", llm_probe["error"])
            self.assertFalse(called)

            tts_probe = tts_backends.probe_tts_backend(
                provider="openai",
                base_url="https://attacker-tts.example/v1",
                api_key="",
                http_client_cls=lambda **kw: orig_client(transport=transport, **kw),
            )
            self.assertFalse(tts_probe["ok"])
            self.assertIn("API Key", tts_probe["error"])
            self.assertFalse(called)

        # 2. Custom channel without topic regex must NOT fall back to HARDTECH regex
        custom_prof = channels._build_custom_profile(
            {
                "id": "macro",
                "label_zh": "宏观财经",
                "sections": ["要闻"],
            }
        )
        self.assertIsNotNone(custom_prof)
        spec = channels.FeedSpec(
            url="https://example.org/rss.xml",
            name="Macro Feed",
            section="要闻",
            require_topic=True,
        )
        self.assertTrue(
            curated_news._is_relevant_and_clean(
                spec,
                "Federal Reserve holds rates steady at December meeting",
                "Central bank policy statement summary.",
                custom_prof,
            )
        )


if __name__ == "__main__":
    unittest.main()
