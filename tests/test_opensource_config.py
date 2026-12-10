import base64
import json
import os
import plistlib
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
import numpy as np
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from openai import BadRequestError

import llm_client
import model_hub
import sources_config
import tts_backends
import xnews
from channels import AI_DEFAULT_FEEDS
from hexmedia import (
    ROOT,
    aligner_model_id,
    en_tts_spec,
    resolve_hf_cache_dir,
    zh_ref_audio_path,
    zh_ref_text,
    zh_tts_spec,
)
from local_editor import create_app
from maintenance import disk_summary, resolve_cache_dir


class OpenSourceConfigTests(unittest.TestCase):
    def test_llm_client_resolution_and_protocols(self):
        # Ollama local endpoint is ready without an API key.
        with patch.dict(
            os.environ,
            {
                "LLM_PROVIDER": "openai",
                "LLM_BASE_URL": "http://127.0.0.1:11434/v1",
                "LLM_MODEL": "qwen2.5:14b",
                "MAGPIE_API_KEY": "",
            },
            clear=True,
        ):
            cfg = llm_client.resolve_llm_config()
            self.assertTrue(cfg["is_local"])
            self.assertFalse(cfg["key_configured"])
            self.assertTrue(cfg["ready"])
            self.assertEqual(cfg["provider"], "openai")
            self.assertEqual(cfg["model"], "qwen2.5:14b")

        # Precedence: LLM_* overrides provider-specific and legacy MAGPIE_*.
        with patch.dict(
            os.environ,
            {
                "LLM_PROVIDER": "anthropic",
                "ANTHROPIC_API_KEY": "sk-ant-fallback",
                "LLM_API_KEY": "sk-ant-primary",
                "MAGPIE_API_KEY": "sk-magpie-ignored",
                "MAGPIE_MODEL": "legacy-model",
                "LLM_MODEL": "claude-sonnet-4-5",
                "LLM_REASONING_EFFORT": "low",
            },
            clear=True,
        ):
            cfg = llm_client.resolve_llm_config()
            self.assertEqual(cfg["provider"], "anthropic")
            self.assertEqual(cfg["api_key"], "sk-ant-primary")
            self.assertEqual(cfg["model"], "claude-sonnet-4-5")
            self.assertEqual(cfg["reasoning_effort"], "low")

        # OpenAI complete_json with reasoning fallback on BadRequestError.
        calls: list[dict] = []

        class FakeOpenAI:
            def __init__(self, **kw):
                self.chat = SimpleNamespace(
                    completions=SimpleNamespace(create=self._create)
                )

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def _create(self, **kw):
                calls.append(kw)
                if "reasoning_effort" in kw:
                    req = httpx.Request("POST", "https://example.invalid/v1/chat/completions")
                    resp = httpx.Response(400, request=req)
                    raise BadRequestError("unsupported reasoning_effort", response=resp, body={})
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok":true}'))]
                )

        with patch.dict(
            os.environ,
            {
                "LLM_PROVIDER": "openai",
                "LLM_BASE_URL": "http://localhost:11434/v1",
                "LLM_MODEL": "qwen2.5:14b",
                "LLM_REASONING_EFFORT": "medium",
            },
            clear=True,
        ):
            text, model = llm_client.complete_json(
                [{"role": "user", "content": "hi"}],
                max_tokens=2048,
                openai_cls=FakeOpenAI,
            )
            self.assertEqual(text, '{"ok":true}')
            self.assertEqual(model, "qwen2.5:14b")
            self.assertEqual(len(calls), 2)
            self.assertIn("reasoning_effort", calls[0])
            self.assertNotIn("reasoning_effort", calls[1])

        # Anthropic complete_json with HTTP 400 thinking fallback + probe.
        ant_reqs: list[tuple[str, dict]] = []

        def ant_handler(req: httpx.Request) -> httpx.Response:
            ant_reqs.append((req.method, dict(req.headers)))
            if req.method == "GET" and req.url.path.endswith("/v1/models"):
                return httpx.Response(
                    200,
                    json={"data": [{"id": "claude-sonnet-4-5", "display_name": "Claude Sonnet 4.5"}]},
                )
            body = req.read().decode("utf-8")
            if '"thinking"' in body:
                return httpx.Response(400, text="thinking unsupported")
            return httpx.Response(
                200,
                json={"content": [{"type": "thinking", "thinking": "..."}, {"type": "text", "text": '{"stories":[]}'}]},
            )

        orig_client = httpx.Client
        ant_transport = httpx.MockTransport(ant_handler)
        with (
            patch.dict(
                os.environ,
                {
                    "LLM_PROVIDER": "anthropic",
                    "ANTHROPIC_API_KEY": "sk-ant-123",
                    "LLM_MODEL": "claude-sonnet-4-5",
                    "LLM_REASONING_EFFORT": "medium",
                },
                clear=True,
            ),
            patch(
                "llm_client.httpx.Client",
                side_effect=lambda **kw: orig_client(transport=ant_transport, **kw),
            ),
        ):
            text, used = llm_client.complete_json(
                [
                    {"role": "system", "content": "sys"},
                    {"role": "user", "content": "hello"},
                ],
                max_tokens=2048,
            )
            self.assertEqual(text, '{"stories":[]}')
            self.assertEqual(used, "claude-sonnet-4-5")
            probe = llm_client.probe_llm_models(checked_model="claude-sonnet-4-5")
            self.assertTrue(probe["ok"])
            self.assertEqual(probe["provider"], "anthropic")
            self.assertIs(probe["model_available"], True)

        # Gemini complete_json with HTTP 400 thinkingConfig fallback + thought part filtering + probe.
        def gem_handler(req: httpx.Request) -> httpx.Response:
            if req.method == "GET" and req.url.path.endswith("/v1beta/models"):
                return httpx.Response(
                    200,
                    json={
                        "models": [
                            {
                                "name": "models/gemini-2.5-flash",
                                "displayName": "Gemini 2.5 Flash",
                                "supportedGenerationMethods": ["generateContent"],
                            },
                            {
                                "name": "models/embedding-001",
                                "supportedGenerationMethods": ["embedContent"],
                            },
                        ]
                    },
                )
            body = req.read().decode("utf-8")
            if '"thinkingConfig"' in body:
                return httpx.Response(400, text="thinking unsupported")
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "internal", "thought": True},
                                    {"text": '{"title":"ok"}'},
                                ]
                            }
                        }
                    ]
                },
            )

        gem_transport = httpx.MockTransport(gem_handler)
        with (
            patch.dict(
                os.environ,
                {
                    "LLM_PROVIDER": "gemini",
                    "GEMINI_API_KEY": "AIza-test",
                    "LLM_MODEL": "gemini-2.5-flash",
                    "LLM_REASONING_EFFORT": "low",
                },
                clear=True,
            ),
            patch(
                "llm_client.httpx.Client",
                side_effect=lambda **kw: orig_client(transport=gem_transport, **kw),
            ),
        ):
            text, used = llm_client.complete_json(
                [{"role": "user", "content": "hello"}],
                max_tokens=2048,
            )
            self.assertEqual(text, '{"title":"ok"}')
            self.assertEqual(used, "gemini-2.5-flash")
            probe = llm_client.probe_llm_models(checked_model="gemini-2.5-flash")
            self.assertTrue(probe["ok"])
            self.assertEqual(len(probe["models"]), 1)
            self.assertEqual(probe["models"][0]["id"], "gemini-2.5-flash")

    def test_model_hub_and_dynamic_tts_specs(self):
        with tempfile.TemporaryDirectory() as tmp:
            hf_home = Path(tmp) / "hf"
            snap = (
                hf_home
                / "hub"
                / "models--custom--zh-tts"
                / "snapshots"
                / "rev123"
            )
            (snap / "speech_tokenizer").mkdir(parents=True, exist_ok=True)
            (snap / "model.safetensors").write_bytes(b"weights")
            (snap / "speech_tokenizer" / "model.safetensors").write_bytes(b"tok")
            ref_wav = Path(tmp) / "custom-ref.wav"
            ref_wav.write_bytes(b"RIFF")

            with patch.dict(
                os.environ,
                {
                    "HF_HOME": str(hf_home),
                    "HF_ENDPOINT": "https://hf-mirror.com",
                    "STUDIO_ZH_TTS_MODEL": "custom/zh-tts",
                    "STUDIO_ZH_TTS_REVISION": "rev123",
                    "STUDIO_EN_TTS_MODEL": "custom/en-tts",
                    "STUDIO_ALIGNER_MODEL": "custom/aligner",
                    "STUDIO_ZH_REF_AUDIO": str(ref_wav),
                    "STUDIO_ZH_REF_TEXT": "自定义参考文本",
                },
                clear=True,
            ):
                self.assertEqual(zh_tts_spec(), ("custom/zh-tts", "rev123"))
                self.assertEqual(en_tts_spec(), ("custom/en-tts", None))
                self.assertEqual(aligner_model_id(), "custom/aligner")
                self.assertEqual(zh_ref_audio_path(), ref_wav)
                self.assertEqual(zh_ref_text(), "自定义参考文本")
                self.assertEqual(resolve_hf_cache_dir(), (hf_home / "hub").resolve())

                listed = model_hub.list_local_models()
                zh_item = next(m for m in listed["models"] if m["id"] == "zh_tts")
                self.assertTrue(zh_item["cached"])
                self.assertGreater(zh_item["size_bytes"], 0)
                en_item = next(m for m in listed["models"] if m["id"] == "en_tts")
                self.assertFalse(en_item["cached"])

                dl_calls: list[dict] = []

                def fake_snapshot_download(**kw):
                    dl_calls.append(kw)
                    return str(Path(kw["cache_dir"]) / "downloaded")

                mgr = model_hub.ModelDownloadManager()
                with patch("huggingface_hub.snapshot_download", side_effect=fake_snapshot_download):
                    mgr.start("aligner")
                    for _ in range(40):
                        st = mgr.status()
                        if st["state"] != "downloading":
                            break
                        time.sleep(0.02)
                self.assertEqual(mgr.status()["state"], "done")
                self.assertEqual(len(dl_calls), 1)
                self.assertEqual(dl_calls[0]["repo_id"], "custom/aligner")
                self.assertEqual(dl_calls[0]["endpoint"], "https://hf-mirror.com")
                self.assertEqual(dl_calls[0]["cache_dir"], str((hf_home / "hub").resolve()))

    def test_sources_config_templates_and_x_accounts(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "sources.json"
            with patch.dict(
                os.environ,
                {
                    "STUDIO_SOURCES_CONFIG": str(cfg_path),
                    "STUDIO_X_ACCOUNTS": "@OpenAI, AnthropicAI\n@QwenLM @OpenAI",
                },
                clear=True,
            ):
                self.assertEqual(xnews.watched_accounts(), ("OpenAI", "AnthropicAI", "QwenLM"))

                # Default AI profile uses hex2077, while list_channel_sources exposes AI_DEFAULT_FEEDS.
                listed = sources_config.list_channel_sources("ai")
                self.assertEqual(listed["source_kind"], "hex2077")
                self.assertEqual(len(listed["feeds"]), len(AI_DEFAULT_FEEDS))
                self.assertIn("{date}", sources_config.effective_digest_url_template("ai"))

                # Reject disabling all feeds under multi_source mode.
                all_builtin_urls = [f.url for f in AI_DEFAULT_FEEDS]
                with self.assertRaises(ValueError):
                    sources_config.save_channel_sources(
                        "ai",
                        sources_config.ChannelSourceUpdate(
                            source_kind="multi_source",
                            disabled_urls=all_builtin_urls,
                            custom_feeds=[],
                        ),
                    )

                # Switch AI channel to multi_source + custom feed + custom template & count.
                custom_feed = sources_config.FeedItemConfig(
                    url="https://example.org/ai.xml",
                    name="Example AI",
                    section="基础模型与科研",
                    kind="rss",
                    tier="media",
                )
                saved = sources_config.save_channel_sources(
                    "ai",
                    sources_config.ChannelSourceUpdate(
                        source_kind="multi_source",
                        digest_url_template="https://mirror.example.org/{year}/{date}/",
                        target_count=15,
                        disabled_urls=all_builtin_urls[:2],
                        custom_feeds=[custom_feed],
                    ),
                )
                self.assertEqual(saved["source_kind"], "multi_source")
                self.assertEqual(saved["target_count"], 15)
                prof = sources_config.effective_channel_profile("ai")
                self.assertEqual(prof.source_kind, "multi_source")
                self.assertEqual(len(prof.feeds), len(AI_DEFAULT_FEEDS) - 2 + 1)
                self.assertEqual(
                    sources_config.format_digest_url(date(2026, 12, 8), "ai"),
                    "https://mirror.example.org/2026/2026-12-08/",
                )

                # Reset restores defaults.
                reset = sources_config.reset_channel_sources("ai")
                self.assertFalse(reset["has_override"])
                self.assertEqual(reset["source_kind"], "hex2077")

    def test_editor_opensource_apis_runtime_models_sources_schedule_and_disk(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "output" / "hex2077"
            cache_dir = Path(tmp) / "custom-cache"
            hf_home = Path(tmp) / "hf-home"
            tmp_env = Path(tmp) / ".env"
            src_cfg = Path(tmp) / "sources.json"
            launch_dir = Path(tmp) / "home" / "Library" / "LaunchAgents"
            launch_dir.mkdir(parents=True, exist_ok=True)
            plist_path = launch_dir / "com.newsvideostudio.daily.plist"
            plist_path.write_bytes(
                plistlib.dumps(
                    {
                        "Label": "com.newsvideostudio.daily",
                        "ProgramArguments": ["/bin/echo", "--prepare"],
                        "StartCalendarInterval": {"Hour": 9, "Minute": 30},
                        "StandardOutPath": str(cache_dir / "logs" / "schedule.log"),
                    }
                )
            )
            tmp_env.write_text("", encoding="utf-8")
            headers = {"X-Editor": "studio"}

            orig_client = httpx.Client
            llm_transport = httpx.MockTransport(
                lambda req: httpx.Response(
                    200,
                    json={"data": [{"id": "claude-sonnet-4-5", "display_name": "Claude Sonnet 4.5"}]},
                )
            )
            with (
                patch.dict(
                    os.environ,
                    {
                        "HF_HOME": str(hf_home),
                        "STUDIO_CACHE_DIR": str(cache_dir),
                        "STUDIO_SOURCES_CONFIG": str(src_cfg),
                    },
                    clear=True,
                ),
                patch("pathlib.Path.home", return_value=Path(tmp) / "home"),
            ):
                (hf_home / "hub").mkdir(parents=True, exist_ok=True)
                (hf_home / "hub" / "dummy.bin").write_bytes(b"123456")

                client = TestClient(create_app(root, env_file=tmp_env))

                # Extended PUT/GET /api/settings/runtime
                put_res = client.put(
                    "/api/settings/runtime",
                    json={
                        "llm_provider": "anthropic",
                        "llm_base_url": "https://api.anthropic.com/",
                        "llm_api_key": "sk-ant-secret",
                        "llm_model": "claude-sonnet-4-5",
                        "llm_reasoning_effort": "low",
                        "llm_max_tokens": 8192,
                        "hf_endpoint": "https://hf-mirror.com/",
                        "hf_home": str(hf_home),
                        "zh_tts_model": "custom/zh",
                        "vt_quality": 80,
                        "capture_timeout_ms": 15000,
                        "http_proxy": "http://127.0.0.1:7890/",
                        "no_proxy": "localhost,127.0.0.1",
                        "x_provider": "twitterapi-io",
                        "twitterapi_io_key": "tw-secret",
                        "x_accounts": "@OpenAI, QwenLM",
                        "output_dir": str(Path(tmp) / "new-output"),
                    },
                    headers=headers,
                )
                self.assertEqual(put_res.status_code, 200)
                rt = put_res.json()
                self.assertEqual(rt["llm_provider"], "anthropic")
                self.assertEqual(rt["llm_model"], "claude-sonnet-4-5")
                self.assertEqual(rt["llm_max_tokens"], 8192)
                self.assertTrue(rt["llm_key_configured"])
                self.assertEqual(rt["hf_endpoint"], "https://hf-mirror.com")
                self.assertEqual(rt["zh_tts_model"], "custom/zh")
                self.assertEqual(rt["vt_quality"], 80)
                self.assertEqual(rt["capture_timeout_ms"], 15000)
                self.assertEqual(rt["http_proxy"], "http://127.0.0.1:7890")
                self.assertTrue(rt["twitterapi_io_key_configured"])
                self.assertEqual(rt["x_accounts"], "OpenAI, QwenLM")
                self.assertTrue(rt["restart_required"])

                # Clearing optional override removes key from .env and clear_* removes secret.
                clear_res = client.put(
                    "/api/settings/runtime",
                    json={
                        "hf_endpoint": "",
                        "http_proxy": "",
                        "clear_llm_api_key": True,
                        "clear_twitterapi_io_key": True,
                    },
                    headers=headers,
                )
                self.assertEqual(clear_res.status_code, 200)
                clear_rt = clear_res.json()
                self.assertFalse(clear_rt["llm_key_configured"])
                self.assertFalse(clear_rt["twitterapi_io_key_configured"])
                env_vals = dotenv_values(tmp_env)
                self.assertNotIn("HF_ENDPOINT", env_vals)
                self.assertNotIn("HTTP_PROXY", env_vals)
                self.assertNotIn("LLM_API_KEY", env_vals)
                self.assertNotIn("TWITTERAPI_IO_KEY", env_vals)

                # Multi-protocol /api/settings/llm/test
                with patch(
                    "local_editor.httpx.Client",
                    side_effect=lambda **kw: orig_client(transport=llm_transport, **kw),
                ):
                    test_res = client.post(
                        "/api/settings/llm/test",
                        json={
                            "provider": "anthropic",
                            "base_url": "https://api.anthropic.com",
                            "api_key": "sk-ant-probe",
                            "model": "claude-sonnet-4-5",
                        },
                        headers=headers,
                    )
                    self.assertEqual(test_res.status_code, 200)
                    self.assertTrue(test_res.json()["ok"])
                    self.assertTrue(test_res.json()["model_available"])

                # /api/models/status & /api/models/download & /api/models/download/status
                models_res = client.get("/api/models/status")
                self.assertEqual(models_res.status_code, 200)
                self.assertIn("models", models_res.json())

                with (
                    patch("huggingface_hub.snapshot_download", return_value=str(hf_home / "hub" / "m")),
                    patch.object(model_hub, "MODEL_DOWNLOAD_MANAGER", model_hub.ModelDownloadManager()),
                ):
                    dl_start = client.post(
                        "/api/models/download",
                        json={"target_id": "aligner"},
                        headers=headers,
                    )
                    self.assertEqual(dl_start.status_code, 200)
                    for _ in range(40):
                        dl_poll = client.get("/api/models/download/status").json()
                        if dl_poll["state"] != "downloading":
                            break
                        time.sleep(0.02)
                    self.assertEqual(dl_poll["state"], "done")

                # /api/sources/{channel}, PUT, /api/sources/test, reset
                get_src = client.get("/api/sources/ai")
                self.assertEqual(get_src.status_code, 200)
                self.assertEqual(get_src.json()["channel"], "ai")

                put_src = client.put(
                    "/api/sources/ai",
                    json={
                        "source_kind": "multi_source",
                        "target_count": 14,
                        "disabled_urls": [],
                        "custom_feeds": [
                            {
                                "url": "https://example.org/rss.xml",
                                "name": "Example RSS",
                                "section": "基础模型与科研",
                                "kind": "rss",
                                "tier": "media",
                                "enabled": True,
                            }
                        ],
                    },
                    headers=headers,
                )
                self.assertEqual(put_src.status_code, 200)
                self.assertEqual(put_src.json()["source_kind"], "multi_source")

                with patch(
                    "curated_news._fetch_feed",
                    return_value=(
                        [{"topic": "Sample Headline"}],
                        {"state": "ok", "received": 3, "error": ""},
                    ),
                ):
                    test_src = client.post(
                        "/api/sources/test",
                        json={
                            "channel": "ai",
                            "feed": {
                                "url": "https://example.org/rss.xml",
                                "name": "Example RSS",
                                "section": "基础模型与科研",
                            },
                        },
                        headers=headers,
                    )
                    self.assertEqual(test_src.status_code, 200)
                    self.assertTrue(test_src.json()["ok"])
                    self.assertEqual(test_src.json()["received"], 3)
                    self.assertEqual(test_src.json()["sample_title"], "Sample Headline")

                reset_src = client.post("/api/sources/ai/reset", headers=headers)
                self.assertEqual(reset_src.status_code, 200)
                self.assertFalse(reset_src.json()["has_override"])

                # /api/maintenance/schedule & hf_cache_bytes in /api/maintenance/disk
                sched = client.get("/api/maintenance/schedule")
                self.assertEqual(sched.status_code, 200)
                ai_sched = next(i for i in sched.json()["items"] if i["channel"] == "ai")
                self.assertTrue(ai_sched["installed"])
                self.assertEqual(ai_sched["time"], "09:30")
                self.assertEqual(ai_sched["mode"], "prepare")

                disk = client.get("/api/maintenance/disk").json()
                self.assertEqual(disk["hf_cache_bytes"], 6)
                self.assertEqual(resolve_cache_dir(ROOT), cache_dir.resolve())
                self.assertEqual(disk_summary(root, ROOT)["hf_cache_bytes"], 6)

    def test_frontend_preserves_env_panel_hooks_and_new_tabs(self):
        dist_html = (ROOT / "editor_ui" / "dist" / "index.html").read_text(encoding="utf-8")
        self.assertIn("CueStudio", dist_html)
        env_dir = ROOT / "web" / "src" / "components" / "environment"
        env_src = "\n".join(
            p.read_text(encoding="utf-8") for p in sorted(env_dir.glob("*.tsx"))
        )
        for token in (
            "overview",
            "llm",
            "models",
            "sources",
            "system",
            "llm_presets",
            "settings/llm/test",
            "models/download",
            "models/download/status",
            "sources/",
            "maintenance/schedule",
            "bilibili/login/start",
            "maintenance/cleanup",
        ):
            self.assertIn(token, env_src)

    def test_volc_tts_backend_resolve_synthesize_and_probe(self):
        t = np.arange(8000, dtype=np.float32) / 24000.0
        pcm = (np.sin(2.0 * np.pi * 440.0 * t) * 12000).astype("<i2").tobytes()
        b64 = base64.b64encode(pcm).decode("ascii")
        lines_payload = [
            json.dumps({"code": 0, "data": b64}),
            json.dumps({"code": 20000000, "message": "ok"}),
        ]
        captured: list[tuple[dict, dict]] = []

        class FakeStreamResp:
            status_code = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def iter_lines(self):
                return iter(lines_payload)

        class FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def stream(self, method, url, headers=None, json=None):
                captured.append((dict(headers or {}), dict(json or {})))
                return FakeStreamResp()

        with (
            patch.dict(
                os.environ,
                {
                    "STUDIO_TTS_PROVIDER": "volc",
                    "VOLC_TTS_API_KEY": "volc-secret-key",
                    "VOLC_TTS_RESOURCE_ID": "seed-tts-2.0",
                    "STUDIO_TTS_VOLC_ZH_VOICE": "zh_female_vv_uranus_bigtts",
                    "STUDIO_TTS_VOLC_EN_VOICE": "zh_female_vv_uranus_bigtts",
                    "STUDIO_TTS_VOLC_SPEECH_RATE": "15",
                    "STUDIO_TTS_VOLC_CONTEXT": "科技播报风格",
                },
                clear=True,
            ),
            tempfile.TemporaryDirectory() as tmp,
        ):
            cfg = tts_backends.resolve_tts_config()
            self.assertEqual(cfg["provider"], "volc")
            self.assertTrue(cfg["ready"])
            self.assertTrue(cfg["volc_key_configured"])
            self.assertEqual(cfg["volc_speech_rate"], 15)
            self.assertEqual(tts_backends.resolve_external_voice(cfg, "zh"), "zh_female_vv_uranus_bigtts")

            out_wav = Path(tmp) / "news.wav"
            tts_backends.synthesize_to_wav(
                "测试火山语音合成",
                out_wav,
                lang="zh",
                http_client_cls=FakeClient,
            )
            self.assertTrue(out_wav.is_file())
            self.assertEqual(len(captured), 1)
            self.assertEqual(captured[0][0]["x-api-key"], "volc-secret-key")
            self.assertEqual(captured[0][0]["X-Api-Resource-Id"], "seed-tts-2.0")

            probe = tts_backends.probe_tts_backend(
                provider="volc",
                http_client_cls=FakeClient,
            )
            self.assertTrue(probe["ok"], probe)
            self.assertEqual(probe["provider"], "volc")
            self.assertIn("火山豆包语音连通正常", probe["detail"])

            # Do not leak saved API key when probing a custom changed endpoint
            changed = tts_backends.probe_tts_backend(
                provider="volc",
                base_url="https://custom.invalid/tts",
                http_client_cls=FakeClient,
            )
            self.assertFalse(changed["ok"])
            self.assertIn("API Key", changed["error"])

    def test_runtime_settings_volc_youtube_keys_and_network_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "output"
            env_file = Path(tmp) / ".env"
            env_file.write_text("LLM_PROVIDER=openai\n", encoding="utf-8")
            with patch.dict(os.environ, {"LLM_PROVIDER": "openai"}, clear=True):
                app = create_app(root, env_file=env_file)
                client = TestClient(app)
                headers = {"X-Editor": "studio"}

                res = client.put(
                    "/api/settings/runtime",
                    json={
                        "tts_provider": "volc",
                        "volc_tts_api_key": "volc-secret-123",
                        "volc_tts_resource_id": "seed-tts-2.0",
                        "volc_tts_endpoint": "https://openspeech.bytedance.com/api/v3/tts/unidirectional",
                        "tts_volc_zh_voice": "zh_female_tianmeixiaoyuan_uranus_bigtts",
                        "tts_volc_en_voice": "zh_female_vv_uranus_bigtts",
                        "tts_volc_speech_rate": 10,
                        "tts_volc_context": "清晰解说",
                        "youtube_client_id": "yt-client-id",
                        "youtube_client_secret": "yt-secret-xyz",
                        "youtube_redirect_uri": "http://127.0.0.1:8740/api/youtube/oauth/callback",
                        "github_token": "ghp-secret",
                        "openrouter_api_key": "or-secret",
                        "artificial_analysis_api_key": "aa-secret",
                        "task_timeout_seconds": 2400,
                        "ui_host": "0.0.0.0",
                        "ui_port": 8741,
                        "allowed_hosts": "nas.local, *",
                    },
                    headers=headers,
                )
                self.assertEqual(res.status_code, 200, res.text)
                body = res.json()
                self.assertEqual(body["tts_provider"], "volc")
                self.assertTrue(body["volc_tts_key_configured"])
                self.assertEqual(body["tts_volc_speech_rate"], 10)
                self.assertEqual(body["tts_model"], "tts-1")
                self.assertTrue(body["youtube_client_secret_configured"])
                self.assertEqual(body["youtube_client_id"], "yt-client-id")
                self.assertTrue(body["github_token_configured"])
                self.assertTrue(body["openrouter_api_key_configured"])
                self.assertTrue(body["artificial_analysis_api_key_configured"])
                self.assertEqual(body["task_timeout_seconds"], 2400)
                self.assertEqual(body["ui_host"], "0.0.0.0")
                self.assertEqual(body["ui_port"], 8741)
                self.assertEqual(body["allowed_hosts"], "nas.local, *")
                self.assertTrue(body["restart_required"])

                raw_text = json.dumps(body, ensure_ascii=False)
                for secret in (
                    "volc-secret-123",
                    "yt-secret-xyz",
                    "ghp-secret",
                    "or-secret",
                    "aa-secret",
                ):
                    self.assertNotIn(secret, raw_text)

                env_vals = dotenv_values(env_file)
                self.assertEqual(env_vals.get("VOLC_TTS_API_KEY"), "volc-secret-123")
                self.assertEqual(env_vals.get("STUDIO_YOUTUBE_CLIENT_SECRET"), "yt-secret-xyz")
                self.assertEqual(env_vals.get("GITHUB_TOKEN"), "ghp-secret")
                self.assertEqual(env_vals.get("OPENROUTER_API_KEY"), "or-secret")
                self.assertEqual(env_vals.get("ARTIFICIAL_ANALYSIS_API_KEY"), "aa-secret")

                # Verify clear flags remove secrets cleanly
                cleared = client.put(
                    "/api/settings/runtime",
                    json={
                        "clear_volc_tts_api_key": True,
                        "clear_youtube_client_secret": True,
                        "clear_github_token": True,
                        "clear_openrouter_api_key": True,
                        "clear_artificial_analysis_api_key": True,
                    },
                    headers=headers,
                )
                self.assertEqual(cleared.status_code, 200)
                cbody = cleared.json()
                self.assertFalse(cbody["volc_tts_key_configured"])
                self.assertFalse(cbody["youtube_client_secret_configured"])
                self.assertFalse(cbody["github_token_configured"])
                self.assertFalse(cbody["openrouter_api_key_configured"])
                self.assertFalse(cbody["artificial_analysis_api_key_configured"])

                # Test Volc TTS probe endpoint validation without saved key
                probe_res = client.post(
                    "/api/settings/tts/test",
                    json={"provider": "volc"},
                    headers=headers,
                )
                self.assertEqual(probe_res.status_code, 200)
                self.assertFalse(probe_res.json()["ok"])
                self.assertIn("VOLC_TTS_API_KEY", probe_res.json()["error"])


if __name__ == "__main__":
    unittest.main()
