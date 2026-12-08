"""Tests covering all non-security reliability, cross-platform, and UI/API fixes."""

from __future__ import annotations

import dataclasses
import json
import os
import plistlib
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import unittest
import wave
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

import httpx
from fastapi.testclient import TestClient
from openai import BadRequestError
from PIL import Image, ImageFont

import artwork
import bilibili_publish
import broadcast
import channels
import curated_news
import hexmedia
import hexnews
import llm_client
import maintenance
import media_utils
import model_hub
import paper
import pipeline_tasks
import program_audio
import studio
import tts_backends
from editorial import Brief, Copy, Script, Source
from local_editor import create_app

ROOT = Path(__file__).resolve().parent.parent
SHANGHAI = ZoneInfo("Asia/Shanghai")
EDITOR_HEADERS = {"X-Editor": "studio"}


def _write_pcm16_wav(path: Path, sample_rate: int, duration_sec: float = 0.08) -> None:
    frames = max(1, int(sample_rate * duration_sec))
    pcm = (b"\x10\x00" * frames)[: frames * 2]
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm)


class PackagingAndCrossPlatformTests(unittest.TestCase):
    def test_pyproject_declares_required_deps_and_ruff_rules(self) -> None:
        data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        deps = "\n".join(data["project"]["dependencies"]).lower()
        self.assertIn("scipy", deps)
        self.assertIn("opencv-python-headless", deps)
        lint_cfg = data["tool"]["ruff"]["lint"]
        self.assertEqual(lint_cfg["select"], ["F", "B", "UP", "I", "PLW1510"])
        self.assertEqual(lint_cfg["ignore"], ["E501"])

    def test_detect_browser_linux_and_missing_fallback(self) -> None:
        with (
            patch.object(Path, "is_dir", return_value=False),
            patch.object(
                media_utils.shutil,
                "which",
                side_effect=lambda cmd: "/usr/bin/chromium" if cmd == "chromium" else None,
            ),
        ):
            ok, pw, label = media_utils.detect_browser()
            self.assertEqual((ok, pw, label), (True, "chromium", "Chromium"))

        with (
            patch.object(Path, "is_dir", return_value=False),
            patch.object(media_utils.shutil, "which", return_value=None),
        ):
            ok, pw, label = media_utils.detect_browser()
            self.assertEqual((ok, pw, label), (False, "chrome", ""))

    def test_cross_platform_font_fallbacks_never_fail(self) -> None:
        with patch.object(Path, "is_file", return_value=False):
            for fnt in (
                artwork.font(24),
                artwork.mono_font(22),
                artwork.metric_font(26),
                paper.latin(20),
                studio.digits(28),
            ):
                self.assertIsNotNone(fnt)
                self.assertIsInstance(
                    fnt,
                    (ImageFont.FreeTypeFont, ImageFont.ImageFont),
                )


class BroadcastAndAudioTests(unittest.TestCase):
    def test_master_filter_handles_non_json_and_inf_loudness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "mix.wav"
            _write_pcm16_wav(wav, 24000, 0.05)

            non_json = subprocess.CompletedProcess(
                args=["ffmpeg"], returncode=0, stdout="", stderr="no loudness block"
            )
            with patch.object(broadcast.subprocess, "run", return_value=non_json):
                chain = broadcast.master_filter("ffmpeg", wav)
            self.assertIn("volume=0.000dB", chain)
            self.assertNotIn("nan", chain.lower())

            inf_json = subprocess.CompletedProcess(
                args=["ffmpeg"],
                returncode=0,
                stdout="",
                stderr='[Parsed_loudnorm_0] {"input_i": "-inf", "input_tp": "-inf"}',
            )
            with patch.object(broadcast.subprocess, "run", return_value=inf_json):
                chain2 = broadcast.master_filter("ffmpeg", wav, portrait=True)
            self.assertIn("volume=0.000dB", chain2)
            self.assertNotIn("inf", chain2.lower())

    def test_export_broadcast_resamples_mismatched_rates_without_mlx(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "ed"
            folder.mkdir(parents=True, exist_ok=True)
            img = Image.new("RGB", (640, 360), (24, 28, 36))
            img_path = folder / "ref.png"
            img.save(img_path)

            src = Source(
                id="s1",
                source="Example News",
                url="https://example.com/news/1",
                topic="测试新闻标题",
                facts=["事实一", "事实二"],
                section="AI",
            )
            brief = Brief(date="2026-12-08", stories=[src], edition_style="paper")
            copy = Copy(
                id="s1",
                headline="测试新闻标题",
                deck="导语摘要",
                highlights=["亮点一", "亮点二"],
                narration=["第一句新闻播报。"],
                section="AI",
            )
            script = Script(stories=[copy])

            prog = program_audio.ProgramSettings(opening="开场白", closing="")
            paths = [folder / "seg0.wav", folder / "seg1.wav"]
            _write_pcm16_wav(paths[0], 24000, 0.08)
            _write_pcm16_wav(paths[1], 16000, 0.08)

            materials = {
                "s1": {
                    "original": str(img_path),
                    "image": str(img_path),
                    "caption": "",
                }
            }

            class _FakeProc:
                def __init__(self, out_video: Path) -> None:
                    self.stdin = open(os.devnull, "wb")
                    self._out = out_video

                def __enter__(self):
                    return self

                def __exit__(self, *_args):
                    self.stdin.close()
                    return False

                def wait(self) -> int:
                    self._out.write_bytes(b"fake-mp4")
                    return 0

            with (
                patch.dict(
                    sys.modules,
                    {"mlx": None, "mlx.core": None, "mlx_audio": None, "mlx_audio.stt": None},
                ),
                patch.object(
                    broadcast,
                    "try_to_load_from_cache",
                    return_value="/tmp/fake/model.safetensors",
                ),
                patch.object(broadcast, "resolve_ffmpeg", return_value="ffmpeg"),
                patch.object(
                    broadcast,
                    "master_filter",
                    return_value="aresample=48000,volume=0.000dB",
                ),
                patch.object(
                    broadcast.subprocess,
                    "Popen",
                    side_effect=lambda cmd, **_kw: _FakeProc(Path(cmd[-1])),
                ),
            ):
                dur = broadcast.export_broadcast(
                    brief,
                    script,
                    paths,
                    folder,
                    materials,
                    program=prog,
                    lang="zh",
                )

            self.assertGreater(dur, 0.0)
            self.assertTrue((folder / "narration.wav").is_file())
            self.assertTrue((folder / "video.mp4").is_file())
            with wave.open(str(folder / "narration.wav"), "rb") as nw:
                self.assertEqual(nw.getframerate(), 24000)


class TtsCacheAndSecurityEscapeTests(unittest.TestCase):
    def test_external_voice_ignores_mlx_speaker_presets_and_updates_render_key(self) -> None:
        cfg_edge = {
            "provider": "edge",
            "edge_zh_voice": "zh-CN-XiaoxiaoNeural",
            "edge_en_voice": "en-US-AriaNeural",
            "zh_voice": "",
            "en_voice": "",
            "model": "",
            "base_url": "",
        }
        self.assertEqual(
            tts_backends.resolve_external_voice(cfg_edge, "zh", "Serena"),
            "zh-CN-XiaoxiaoNeural",
        )
        self.assertEqual(
            tts_backends.resolve_external_voice(cfg_edge, "en", "zh-CN-XiaoyiNeural"),
            "zh-CN-XiaoyiNeural",
        )

        script = Script(
            stories=[
                Copy(
                    id="s1",
                    headline="标题",
                    deck="导语",
                    highlights=["亮点"],
                    narration=["正文"],
                )
            ]
        )
        prog = program_audio.ProgramSettings()
        with patch.dict(os.environ, {"STUDIO_TTS_PROVIDER": "mlx"}, clear=False):
            os.environ.pop("STUDIO_TTS_VOICE", None)
            os.environ.pop("STUDIO_TTS_MODEL", None)
            os.environ.pop("STUDIO_TTS_BASE_URL", None)
            k_mlx = prog.render_key(script, lang="zh", issue_date=date(2026, 12, 8), channel="ai")

        with patch.dict(
            os.environ,
            {
                "STUDIO_TTS_PROVIDER": "edge",
                "STUDIO_TTS_EDGE_ZH_VOICE": "zh-CN-XiaoxiaoNeural",
                "STUDIO_TTS_VOICE": "Serena",
            },
            clear=False,
        ):
            k_edge_1 = prog.render_key(script, lang="zh", issue_date=date(2026, 12, 8), channel="ai")
            cache_1 = hexmedia.voice_cache_name("测试文本", lang="zh", voice="Serena")

        with patch.dict(
            os.environ,
            {
                "STUDIO_TTS_PROVIDER": "edge",
                "STUDIO_TTS_EDGE_ZH_VOICE": "zh-CN-YunxiNeural",
                "STUDIO_TTS_VOICE": "Serena",
            },
            clear=False,
        ):
            k_edge_2 = prog.render_key(script, lang="zh", issue_date=date(2026, 12, 8), channel="ai")
            cache_2 = hexmedia.voice_cache_name("测试文本", lang="zh", voice="Serena")

        self.assertNotEqual(k_mlx, k_edge_1)
        self.assertNotEqual(k_edge_1, k_edge_2)
        self.assertNotEqual(cache_1, cache_2)

    def test_watch_page_escapes_html_in_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            src = Source(
                id="s1",
                source="Src",
                url="https://example.com/story",
                topic="Topic",
                facts=["Fact"],
            )
            brief = Brief(
                date="2026-12-08",
                digest_url='https://example.com/?a=1"<script>alert(1)</script>',
                stories=[src],
            )
            fake_img = folder / "card.png"
            fake_img.write_bytes(b"png")
            hexmedia.watch_page(
                brief,
                folder,
                chapters=[{"start": 0.0, "kind": "opening", "title": "<b>Intro</b>"}],
                evidence=[{"file": str(fake_img), "original": str(fake_img), "note": ""}],
                lang="zh",
            )
            html = (folder / "watch.html").read_text(encoding="utf-8")
            self.assertNotIn("<script>alert(1)</script>", html)
            self.assertNotIn("<b>Intro</b>", html)
            self.assertIn("&lt;b&gt;Intro&lt;/b&gt;", html)

            raw_brief = SimpleNamespace(
                date="2026-12-08",
                channel="ai",
                is_daily=True,
                stories=[src],
                digest_url='https://example.com/?q="<script>alert(2)</script>',
            )
            hexmedia.watch_page(
                raw_brief,
                folder,
                chapters=[{"start": 0.0, "kind": "opening", "title": "Intro"}],
                evidence=[{"file": str(fake_img), "original": str(fake_img), "note": ""}],
                lang="zh",
            )
            html_raw = (folder / "watch.html").read_text(encoding="utf-8")
            self.assertNotIn("<script>alert(2)</script>", html_raw)
            self.assertIn("&lt;script&gt;alert(2)&lt;/script&gt;", html_raw)


class LlmClientAndHexnewsTests(unittest.TestCase):
    def test_is_local_endpoint_supports_lan_and_docker_hosts(self) -> None:
        for url in (
            "http://127.0.0.1:8000/v1",
            "http://localhost:11434/v1",
            "http://192.168.1.50:8000/v1",
            "http://10.0.0.8:8000/v1",
            "http://host.docker.internal:11434/v1",
            "http://vllm:8000/v1",
            "http://studio.local:8080/v1",
        ):
            self.assertTrue(llm_client.is_local_endpoint(url), msg=url)

        for url in ("https://api.openai.com/v1", "https://openrouter.ai/api/v1"):
            self.assertFalse(llm_client.is_local_endpoint(url), msg=url)

    def test_post_with_retry_retries_429_and_503(self) -> None:
        attempts = {"n": 0}

        def handler(_request: httpx.Request) -> httpx.Response:
            attempts["n"] += 1
            if attempts["n"] == 1:
                return httpx.Response(429, headers={"retry-after": "0.1"}, json={"error": "rate"})
            if attempts["n"] == 2:
                return httpx.Response(503, json={"error": "busy"})
            return httpx.Response(200, json={"ok": True})

        with (
            patch.object(llm_client.time, "sleep") as sleep_mock,
            httpx.Client(transport=httpx.MockTransport(handler)) as client,
        ):
            res = llm_client._post_with_retry(
                client,
                "https://example.com/v1/messages",
                json_payload={"hello": "world"},
                headers={},
                max_retries=2,
                label="Test",
            )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(attempts["n"], 3)
        self.assertEqual(sleep_mock.call_count, 2)

    def test_gemini_thinking_budget_and_safety_error(self) -> None:
        captured: list[dict] = []

        def ok_handler(request: httpx.Request) -> httpx.Response:
            captured.append(json.loads(request.content))
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {"parts": [{"text": '{"ok": true}'}]},
                        }
                    ]
                },
            )

        with (
            patch.dict(
                os.environ,
                {
                    "LLM_PROVIDER": "gemini",
                    "LLM_API_KEY": "test-key",
                    "LLM_MODEL": "gemini-2.5-flash",
                    "LLM_BASE_URL": "https://generativelanguage.googleapis.com/v1beta",
                    "LLM_REASONING_EFFORT": "medium",
                },
                clear=False,
            ),
            patch.object(
                llm_client.httpx,
                "Client",
                return_value=httpx.Client(transport=httpx.MockTransport(ok_handler)),
            ),
        ):
            text, _ = llm_client.complete_json(
                [{"role": "user", "content": "hi"}], max_tokens=1000
            )
        self.assertEqual(json.loads(text), {"ok": True})
        gen_cfg = captured[0]["generationConfig"]
        self.assertGreater(gen_cfg["maxOutputTokens"], 1000)
        self.assertIn("thinkingConfig", gen_cfg)

        def safety_handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"candidates": [{"finishReason": "SAFETY", "content": {"parts": []}}]},
            )

        with (
            patch.dict(
                os.environ,
                {
                    "LLM_PROVIDER": "gemini",
                    "LLM_API_KEY": "test-key",
                    "LLM_MODEL": "gemini-2.5-flash",
                    "LLM_BASE_URL": "https://generativelanguage.googleapis.com/v1beta",
                    "LLM_REASONING_EFFORT": "none",
                },
                clear=False,
            ),
            patch.object(
                llm_client.httpx,
                "Client",
                return_value=httpx.Client(transport=httpx.MockTransport(safety_handler)),
            ),
            self.assertRaises(llm_client.LLMError),
        ):
            llm_client.complete_json(
                [{"role": "user", "content": "hi"}], max_tokens=500, max_retries=0
            )

    def test_openai_adapts_reasoning_max_completion_and_response_format(self) -> None:
        calls: list[dict] = []

        class _FakeCompletions:
            def create(self, **kwargs):
                calls.append(dict(kwargs))
                req = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
                resp = httpx.Response(400, request=req)
                if "reasoning_effort" in kwargs:
                    raise BadRequestError(
                        "Unsupported parameter: reasoning_effort", response=resp, body=None
                    )
                if "max_tokens" in kwargs:
                    raise BadRequestError(
                        "Use max_completion_tokens instead of max_tokens",
                        response=resp,
                        body=None,
                    )
                if "response_format" in kwargs:
                    raise BadRequestError(
                        "response_format json_object is not supported",
                        response=resp,
                        body=None,
                    )
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": 1}'))]
                )

        class _FakeOpenAI:
            def __init__(self, **_kwargs) -> None:
                self.chat = SimpleNamespace(completions=_FakeCompletions())

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

        with patch.dict(
            os.environ,
            {
                "LLM_PROVIDER": "openai",
                "LLM_API_KEY": "sk-test",
                "LLM_MODEL": "o3-mini",
                "LLM_BASE_URL": "https://api.openai.com/v1",
                "LLM_REASONING_EFFORT": "medium",
            },
            clear=False,
        ):
            text, _ = llm_client.complete_json(
                [{"role": "user", "content": "test"}],
                max_tokens=800,
                openai_cls=_FakeOpenAI,
            )

        self.assertEqual(text, '{"ok": 1}')
        self.assertEqual(len(calls), 4)
        self.assertNotIn("reasoning_effort", calls[-1])
        self.assertNotIn("max_tokens", calls[-1])
        self.assertEqual(calls[-1].get("max_completion_tokens"), 800)
        self.assertNotIn("response_format", calls[-1])

    def test_hexnews_write_script_alternates_roles_on_retry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            src = Source(
                id="s1",
                source="Src",
                url="https://example.com/1",
                topic="测试新闻",
                facts=["事实一", "事实二"],
            )
            brief = Brief(date="2026-12-08", stories=[src])
            sent_histories: list[list[dict[str, str]]] = []
            attempt = {"n": 0}
            valid_json = json.dumps(
                {
                    "items": [
                        {
                            "id": "s1",
                            "title": "测试新闻标题",
                            "spoken": "这是一段用于测试重试角色交替的中文口播播报，表达自然清晰。",
                        }
                    ]
                },
                ensure_ascii=False,
            )

            def fake_complete(messages, **_kwargs):
                sent_histories.append(list(messages))
                attempt["n"] += 1
                if attempt["n"] == 1:
                    return "", "mock-model"
                return valid_json, "mock-model"

            with (
                patch.dict(os.environ, {"LLM_API_KEY": "test-key"}, clear=False),
                patch.object(hexnews, "complete_json", side_effect=fake_complete),
            ):
                script = hexnews.write_script(brief, folder, lang="zh")

            self.assertEqual(len(script.stories), 1)
            self.assertEqual(len(sent_histories), 2)
            roles = [m["role"] for m in sent_histories[1]]
            self.assertEqual(roles, ["system", "user", "assistant", "user"])
            self.assertTrue(sent_histories[1][2]["content"].strip())


class PipelineTasksReliabilityTests(unittest.TestCase):
    def test_wal_mode_explain_messages_and_sigkill_escalation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = pipeline_tasks.TaskStore(Path(tmp))
            with store.connection() as db:
                mode = db.execute("PRAGMA journal_mode").fetchone()[0]
            self.assertEqual(str(mode).lower(), "wal")

            self.assertIn(
                "配额耗尽",
                pipeline_tasks.explain(tts_backends.TTSError("配额耗尽"), {}),
            )
            self.assertEqual(
                pipeline_tasks.explain(TimeoutError("worker timed out"), {}),
                "worker timed out",
            )
            self.assertIn(
                "超时",
                pipeline_tasks.explain(TimeoutError(""), {}),
            )

            class _StubbornProc:
                def __init__(self) -> None:
                    self.pid = 424242
                    self.killed = False

                def poll(self):
                    return 0 if self.killed else None

                def wait(self, timeout=None):
                    if not self.killed:
                        raise subprocess.TimeoutExpired(cmd="worker", timeout=timeout or 3)
                    return -9

            proc = _StubbornProc()
            store._process = proc
            killpg_calls: list[tuple[int, int]] = []
            escalate_threads: list[threading.Thread] = []
            orig_thread = threading.Thread

            def capture_escalate(*args, **kwargs):
                t = orig_thread(*args, **kwargs)
                escalate_threads.append(t)
                return t

            ticks = iter([0.0, 0.5, 4.0, 5.0])
            with (
                patch.object(pipeline_tasks.os, "getpgid", return_value=424242),
                patch.object(pipeline_tasks.os, "kill"),
                patch.object(pipeline_tasks.time, "sleep"),
                patch.object(
                    pipeline_tasks.time,
                    "monotonic",
                    side_effect=lambda: next(ticks, 10.0),
                ),
                patch.object(
                    pipeline_tasks.threading,
                    "Thread",
                    side_effect=capture_escalate,
                ),
                patch.object(
                    pipeline_tasks.os,
                    "killpg",
                    side_effect=lambda pgid, sig: (
                        killpg_calls.append((pgid, sig)),
                        setattr(proc, "killed", True) if sig == signal.SIGKILL else None,
                    ),
                ),
            ):
                store._terminate_worker()
            for t in escalate_threads:
                t.join(timeout=2.0)
            sigs = [s for _, s in killpg_calls]
            self.assertEqual(sigs, [signal.SIGTERM, signal.SIGKILL])

    def test_reap_missing_db_and_crash_loop_breaker(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = pipeline_tasks.TaskStore(root)
            task = store.enqueue({"kind": "daily", "date": "2026-12-08"})
            tid = task["id"]

            reap_threads: list[threading.Thread] = []

            def make_fake_popen(*_args, **_kwargs):
                class _CrashingProc:
                    pid = 11111

                    def poll(self):
                        return 1

                    def wait(self, timeout=None):
                        return 1

                return _CrashingProc()

            orig_thread = threading.Thread

            def tracking_thread(*args, **kwargs):
                t = orig_thread(*args, **kwargs)
                reap_threads.append(t)
                return t

            with (
                patch.object(pipeline_tasks.time, "sleep"),
                patch.object(pipeline_tasks.subprocess, "Popen", side_effect=make_fake_popen),
                patch.object(pipeline_tasks.threading, "Thread", side_effect=tracking_thread),
            ):
                store.wake()
                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline:
                    cur = store.get(tid)
                    if cur and cur["state"] == "failed":
                        break
                    for t in list(reap_threads):
                        t.join(timeout=0.05)
                    time.sleep(0.01)

            for t in reap_threads:
                t.join(timeout=1.0)
            final = store.get(tid)
            self.assertIsNotNone(final)
            self.assertEqual(final["state"], "failed")
            self.assertGreater(store._crash_streak, store._max_crashes)

            # Deleting DB before reap finishes must not raise unhandled exception
            errors: list[BaseException] = []
            root2 = Path(tmp) / "deleted"
            store2 = pipeline_tasks.TaskStore(root2)
            store2.enqueue({"kind": "daily", "date": "2026-12-08"})
            release_wait = threading.Event()
            reap2_threads: list[threading.Thread] = []

            def make_gated_popen(*_args, **_kwargs):
                class _GatedProc:
                    pid = 11112

                    def poll(self):
                        return None

                    def wait(self, timeout=None):
                        release_wait.wait(timeout=2.0)
                        return 1

                return _GatedProc()

            def track_reap2(*args, **kwargs):
                t = orig_thread(*args, **kwargs)
                reap2_threads.append(t)
                return t

            def _hook(args):
                errors.append(args.exc_value)

            with (
                patch.object(threading, "excepthook", side_effect=_hook),
                patch.object(
                    pipeline_tasks.subprocess,
                    "Popen",
                    side_effect=make_gated_popen,
                ),
                patch.object(
                    pipeline_tasks.threading,
                    "Thread",
                    side_effect=track_reap2,
                ),
            ):
                store2.wake()
                shutil.rmtree(root2)
                release_wait.set()
                for t in reap2_threads:
                    t.join(timeout=2.0)
            self.assertEqual(errors, [])


class ChannelsAndCuratedNewsTests(unittest.TestCase):
    def test_custom_channel_validation_and_crud_routes(self) -> None:
        with self.assertRaises(ValueError):
            channels.CustomChannelCreate(
                id="intake", label_zh="占用", sections=["要闻"]
            )
        with self.assertRaises(ValueError):
            channels.CustomChannelCreate(
                id="mynews",
                label_zh="测试",
                sections=["要闻"],
                topic_pattern_en="[invalid(",
            )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "out" / "ai"
            fake_home = Path(tmp) / "home"
            launch_dir = fake_home / "Library" / "LaunchAgents"
            launch_dir.mkdir(parents=True, exist_ok=True)
            cfg_path = Path(tmp) / "channels.json"
            src_cfg = Path(tmp) / "sources.json"
            plist_path = launch_dir / "com.newsvideostudio.daily.mytech.plist"
            plist_path.write_bytes(plistlib.dumps({"Label": "com.newsvideostudio.daily.mytech"}))

            with (
                patch.dict(
                    os.environ,
                    {
                        "STUDIO_CHANNELS_CONFIG": str(cfg_path),
                        "STUDIO_SOURCES_CONFIG": str(src_cfg),
                    },
                    clear=False,
                ),
                patch.object(Path, "home", return_value=fake_home),
                patch.object(subprocess, "run"),
            ):
                channels._CUSTOM_CHANNELS_CACHE["sig"] = None
                app = create_app(root, env_file=Path(tmp) / ".env")
                client = TestClient(app)

                rt = client.get("/api/settings/runtime")
                self.assertEqual(rt.status_code, 200)
                self.assertEqual(rt.json()["channels_config"], str(cfg_path))
                self.assertEqual(rt.json()["effective_channels_config"], str(cfg_path))

                created = client.post(
                    "/api/channels",
                    headers=EDITOR_HEADERS,
                    json={
                        "id": "mytech",
                        "label_zh": "前沿硬件",
                        "sections": ["芯片", "终端"],
                        "scope_zh": "硬件追踪",
                    },
                )
                self.assertEqual(created.status_code, 200)

                updated = client.put(
                    "/api/channels/mytech",
                    headers=EDITOR_HEADERS,
                    json={"label_zh": "硬核芯片", "sections": ["算力芯片", "端侧硬件"]},
                )
                self.assertEqual(updated.status_code, 200)
                self.assertEqual(updated.json()["channel"]["label"], "硬核芯片")
                self.assertEqual(channels.get_channel("mytech").storage_subdir, "mytech")

                deleted = client.delete("/api/channels/mytech", headers=EDITOR_HEADERS)
                self.assertEqual(deleted.status_code, 200)
                self.assertFalse(plist_path.exists())

    def test_curated_news_rdf_github_token_and_cross_day_dedupe(self) -> None:
        rdf_xml = b"""<?xml version="1.0" encoding="utf-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns="http://purl.org/rss/1.0/"
         xmlns:dc="http://purl.org/dc/elements/1.1/">
  <channel rdf:about="https://example.com/">
    <title>RDF Feed</title>
  </channel>
  <item rdf:about="https://example.com/rdf-1">
    <title>Open Source Chip Runtime Release v2</title>
    <link>https://example.com/rdf-1</link>
    <description>Major open source release for inference.</description>
    <dc:date>2026-12-08T02:00:00Z</dc:date>
  </item>
</rdf:RDF>
"""
        spec = channels.FeedSpec(
            url="https://example.com/feed.rdf",
            name="RDF Test",
            section="开源",
            kind="rss",
        )
        start = datetime(2026, 12, 7, 0, 0, tzinfo=SHANGHAI)
        end = datetime(2026, 12, 8, 23, 59, tzinfo=SHANGHAI)
        rows = curated_news._parse_rss_feed(spec, rdf_xml, spec.url, start, end)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["url"], "https://example.com/rdf-1")

        # Test GITHUB_TOKEN header forwarding on github_repos_api
        seen_auth: list[str] = []
        gh_spec = channels.FeedSpec(
            url="https://api.github.com/search/repositories",
            name="GH",
            section="开源",
            kind="github_repos_api",
        )

        def gh_handler(request: httpx.Request) -> httpx.Response:
            seen_auth.append(request.headers.get("authorization", ""))
            return httpx.Response(200, json={"items": []})

        with (
            patch.dict(os.environ, {"GITHUB_TOKEN": "ghp_secret123"}, clear=False),
            httpx.Client(transport=httpx.MockTransport(gh_handler)) as client,
        ):
            _, rec = curated_news._fetch_feed(client, gh_spec, start, end)
        self.assertEqual(rec["state"], "ok")
        self.assertEqual(seen_auth, ["Bearer ghp_secret123"])

        # Test cross-day URL exclusion with <3 fallback
        sample_rows = [
            {
                "id": f"r{i}",
                "topic": f"Story {i} Benchmark Release",
                "facts": [f"Summary {i}"],
                "url": f"https://example.com/s/{i}",
                "norm_url": f"https://example.com/s/{i}",
                "cited_urls": [],
                "source": f"Src {i}",
                "channel": "media",
                "tier": "media",
                "section": "前沿",
                "feed_url": "https://example.com/feed.rdf",
                "published_at": "2026-12-08T09:00:00+08:00",
                "publication_date": "2026-12-08",
                "first_seen": "2026-12-08T09:00:00+08:00",
            }
            for i in range(5)
        ]
        mock_ch = dataclasses.replace(
            channels.get_channel("ai"),
            id="test_curated",
            label_zh="测试",
            label_en="Test",
            storage_subdir="test_curated",
            source_kind="curated_news",
            feeds=(spec,),
            sections=("前沿",),
            section_short={"前沿": "前沿"},
            section_en={"前沿": "Frontier"},
        )
        with (
            patch("sources_config.effective_channel_profile", return_value=mock_ch),
            patch.object(
                curated_news,
                "_fetch_feed",
                return_value=(sample_rows, {"source": "S", "state": "ok", "received": 5}),
            ),
            httpx.Client() as client,
        ):
            cands_3, _ = curated_news.collect_candidates(
                "test_curated",
                date(2026, 12, 8),
                now=datetime(2026, 12, 8, 12, 0, tzinfo=SHANGHAI),
                client=client,
                exclude_urls={"https://example.com/s/0", "https://example.com/s/1"},
            )
            self.assertEqual(len(cands_3), 3)

            cands_fb, _ = curated_news.collect_candidates(
                "test_curated",
                date(2026, 12, 8),
                now=datetime(2026, 12, 8, 12, 0, tzinfo=SHANGHAI),
                client=client,
                exclude_urls={
                    "https://example.com/s/0",
                    "https://example.com/s/1",
                    "https://example.com/s/2",
                },
            )
            self.assertEqual(len(cands_fb), 5)


class MaintenanceAndEditorFixesTests(unittest.TestCase):
    def test_cleanup_per_target_and_disk_summary_sibling_exclusion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proj = base / "proj"
            out_root = base / "output" / "ai"
            out_root.mkdir(parents=True, exist_ok=True)
            sibling = base / "output" / "unrelated_archive"
            sibling.mkdir(parents=True, exist_ok=True)
            (sibling / "big.bin").write_bytes(b"x" * 65536)

            summary = maintenance.disk_summary(out_root, proj)
            self.assertLess(summary["all_output_bytes"], 65536)

            renders = out_root / "2026-12-08" / "2026-12-08-ai" / ".editor" / "renders"
            for idx, (target, mtime) in enumerate(
                [
                    ("bilibili_16x9", 100),
                    ("bilibili_16x9", 200),
                    ("douyin_9x16", 110),
                    ("douyin_9x16", 210),
                ]
            ):
                rdir = renders / f"v{idx}"
                rdir.mkdir(parents=True, exist_ok=True)
                (rdir / "quality.json").write_text(
                    json.dumps({"target": target}), encoding="utf-8"
                )
                (rdir / "video.mp4").write_bytes(b"v" * 2048)
                os.utime(rdir / "video.mp4", ns=(mtime * 10**9, mtime * 10**9))
                os.utime(rdir, ns=(mtime * 10**9, mtime * 10**9))

            maintenance.cleanup_storage(
                out_root,
                proj,
                keep_renders=1,
                prune_audio=False,
                max_log_mb=100.0,
                clean_tmp=False,
            )
            self.assertFalse((renders / "v0").exists())
            self.assertTrue((renders / "v1").exists())
            self.assertFalse((renders / "v2").exists())
            self.assertTrue((renders / "v3").exists())

    def test_model_download_cancel_and_en_edit_limits_and_bili_cache(self) -> None:
        mgr = model_hub.ModelDownloadManager()
        started = threading.Event()
        release = threading.Event()
        finished = threading.Event()

        def blocking_download(**kwargs):
            try:
                cls = kwargs["tqdm_class"]
                bar = cls(total=1000, unit="B", unit_scale=True)
                bar.update(250)
                started.set()
                release.wait(timeout=2.0)
                return "/tmp/fake-model"
            finally:
                finished.set()

        with (
            patch.object(model_hub, "MODEL_DOWNLOAD_MANAGER", mgr),
            patch("huggingface_hub.snapshot_download", side_effect=blocking_download),
        ):
            mgr.start("all_required")
            self.assertTrue(started.wait(timeout=2.0))
            st_mid = mgr.status()
            self.assertEqual(st_mid["bytes_downloaded"], 250)
            self.assertEqual(st_mid["bytes_total"], 1000)
            self.assertGreater(st_mid["progress_pct"], 0.0)

            with tempfile.TemporaryDirectory() as tmp:
                app = create_app(Path(tmp) / "out", env_file=Path(tmp) / ".env")
                client = TestClient(app)
                cancel_res = client.post(
                    "/api/models/download/cancel", headers=EDITOR_HEADERS
                )
                self.assertEqual(cancel_res.status_code, 200)
                self.assertEqual(cancel_res.json()["state"], "cancelled")
            release.set()
            self.assertTrue(finished.wait(timeout=2.0))

        with tempfile.TemporaryDirectory() as tmp:
            out_root = Path(tmp) / "out" / "ai"
            eid = "2026-12-08_abcdef012345"
            ed_dir = out_root / "2026-12-08" / "abcdef012345"
            ed_dir.mkdir(parents=True, exist_ok=True)
            (ed_dir / "brief.json").write_text(
                json.dumps(
                    {
                        "date": "2026-12-08",
                        "channel": "ai",
                        "stories": [
                            {
                                "id": "s1",
                                "source": "Src",
                                "url": "https://example.com/1",
                                "topic": "Topic",
                                "facts": ["f1"],
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (ed_dir / "script.en.json").write_text(
                json.dumps(
                    {
                        "stories": [
                            {
                                "id": "s1",
                                "headline": "Initial Headline",
                                "deck": "Deck",
                                "highlights": ["H1"],
                                "narration": ["Original English text"],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            app = create_app(out_root, env_file=Path(tmp) / ".env")
            client = TestClient(app)
            ok_edit = client.put(
                f"/api/edition/{eid}/s1",
                headers=EDITOR_HEADERS,
                json={
                    "text": "a" * 350,
                    "previous": "Original English text",
                    "lang": "en",
                    "title": "T" * 90,
                },
            )
            self.assertEqual(ok_edit.status_code, 200)

            too_long = client.put(
                f"/api/edition/{eid}/s1",
                headers=EDITOR_HEADERS,
                json={
                    "text": "b" * 401,
                    "previous": "a" * 350,
                    "lang": "en",
                },
            )
            self.assertEqual(too_long.status_code, 422)

        with tempfile.TemporaryDirectory() as tmp:
            custom_cache = Path(tmp) / "custom-cache"
            with (
                patch.dict(os.environ, {"STUDIO_CACHE_DIR": str(custom_cache)}, clear=False),
                patch.object(bilibili_publish, "_platform_asset_candidates", return_value=[]),
            ):
                with self.assertRaises(bilibili_publish.BilibiliPublishError):
                    bilibili_publish.install_biliup(dest=Path(tmp) / "bin" / "biliup")
            self.assertTrue((custom_cache / "tmp").is_dir())
