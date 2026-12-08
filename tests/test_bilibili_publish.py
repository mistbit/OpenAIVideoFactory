import concurrent.futures
import io
import json
import os
import subprocess
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from bilibili_publish import (
    BilibiliPublishConfig,
    BilibiliPublishError,
    BilibiliQRLoginManager,
    BilibiliUploadRequest,
    _platform_asset_candidates,
    bilibili_status,
    build_biliup_command,
    build_publish_payload,
    default_bilibili_config,
    diagnose_upload_error,
    inspect_cookies,
    install_biliup,
    list_biliup_seasons_structured,
    load_bilibili_config,
    load_publish_history,
    logout_biliup,
    normalize_tags,
    parse_schedule_time,
    parse_upload_output,
    publish_to_bilibili,
    save_bilibili_config,
)
from editorial import save_json
from local_editor import create_app, latest_render_path_for
from pipeline_tasks import TaskStore, drain, sanitize_text


class _DummyProc:
    def __init__(self, lines, returncode=0):
        self.stdout = iter(lines)
        self._returncode = returncode

    def wait(self):
        return self._returncode


class BilibiliPublishTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "hex2077"
        self.eid = "2026-12-08_012345abcdef"
        self.folder = self.root / "2026-12-08" / "012345abcdef"
        self.render_ver = "a" * 24
        self.render_dir = self.folder / ".editor" / "renders" / self.render_ver
        self.render_dir.mkdir(parents=True, exist_ok=True)

        save_json(
            self.folder / "brief.json",
            {
                "date": "2026-12-08",
                "channel": "ai",
                "digest_url": "https://hex2077.dev/docs/2026-12/2026-12-08/",
                "stories": [
                    {
                        "id": "news-001",
                        "topic": "OpenAI 发布新模型",
                        "source": "OpenAI",
                        "section": "前沿模型",
                        "url": "https://example.org/news-001",
                        "facts": ["发布新模型"],
                    },
                    {
                        "id": "news-002",
                        "topic": "开源推理加速库更新",
                        "source": "GitHub",
                        "section": "开源生态",
                        "url": "https://example.org/news-002",
                        "facts": ["吞吐提升 2 倍"],
                    },
                ],
            },
        )
        save_json(
            self.folder / "script.json",
            {
                "stories": [
                    {
                        "id": "news-001",
                        "headline": "OpenAI 发布新模型",
                        "deck": "发布新模型",
                        "highlights": ["发布新模型"],
                        "narration": ["今天第一条消息。"],
                    },
                    {
                        "id": "news-002",
                        "headline": "开源推理加速库更新",
                        "deck": "吞吐提升 2 倍",
                        "highlights": ["吞吐提升"],
                        "narration": ["第二条消息。"],
                    },
                ]
            },
        )
        (self.render_dir / "video.mp4").write_bytes(b"fake-mp4-data")
        Image.new("RGB", (1920, 1080), "#102030").save(self.render_dir / "cover.jpg")
        save_json(
            self.render_dir / "quality.json",
            {"dimensions": [1920, 1080], "duration_seconds": 95.0, "target": "bilibili"},
        )
        save_json(
            self.render_dir / "chapters.json",
            [
                {"id": "opening", "kind": "opening", "title": "开场导读", "start": 0.0, "end": 8.0},
                {"id": "news-001", "kind": "story", "title": "OpenAI发布新模型", "start": 8.0, "end": 50.0},
                {"id": "news-002", "kind": "story", "title": "开源推理加速库更新", "start": 50.0, "end": 95.0},
            ],
        )
        save_json(latest_render_path_for(self.folder, "bilibili"), {"version": self.render_ver})
        save_json(
            self.folder / ".editor" / "titles.json",
            {
                "lang": "zh",
                "selected": "OpenAI 发布重磅更新，开源推理吞吐翻倍",
                "titles": [
                    {"style": "数字冲击", "title": "OpenAI 发布重磅更新，开源推理吞吐翻倍", "reason": "有数字对比"},
                    {"style": "短平快", "title": "今日 AI 两大重磅", "reason": "简明"},
                ],
                "description_long": "本期带来两条核心 AI 动态：\n· OpenAI 发布新模型。\n· 开源推理加速库实现翻倍吞吐。",
                "description_short": "本期速览 OpenAI 新模型与开源推理加速。",
                "tags": ["AI日报", "OpenAI", "开源项目"],
            },
        )

        self.fake_bin = Path(temp.name) / "biliup"
        self.fake_bin.write_text("#!/bin/sh\necho biliup-cli 1.3.8\n", encoding="utf-8")
        self.fake_bin.chmod(0o755)
        self.cookies_path = Path(temp.name) / "cookies.json"
        save_json(
            self.cookies_path,
            {
                "token_info": {"mid": 12345678, "access_token": "secret_access_abc"},
                "cookie_info": {
                    "cookies": [
                        {"name": "SESSDATA", "value": "secret_sessdata_xyz", "expires": 1893456000},
                        {"name": "bili_jct", "value": "secret_jct_999"},
                        {"name": "DedeUserID", "value": "12345678"},
                    ]
                },
            },
        )

    def test_sanitize_text_masks_bilibili_tokens_and_inspect_cookies_hides_secrets(self):
        dirty = (
            'cookies: SESSDATA=abc123def456; bili_jct="jct_secret_789"; '
            '"access_token":"tok_xyz_111" refresh_token=ref_222 csrf=c333'
        )
        clean = sanitize_text(dirty)
        for secret in ("abc123def456", "jct_secret_789", "tok_xyz_111", "ref_222", "c333"):
            self.assertNotIn(secret, clean)

        summary = inspect_cookies(self.cookies_path)
        self.assertTrue(summary["exists"])
        self.assertTrue(summary["valid_json"])
        self.assertTrue(summary["has_session"])
        self.assertEqual(summary["mid_masked"], "12***78")
        dumped = json.dumps(summary)
        self.assertNotIn("secret_sessdata_xyz", dumped)
        self.assertNotIn("secret_access_abc", dumped)
        self.assertNotIn("secret_jct_999", dumped)

    def test_channel_defaults_config_persistence_and_extra_fields_validation(self):
        self.assertEqual(default_bilibili_config("ai").tid, 231)
        self.assertEqual(default_bilibili_config("hardtech").tid, 95)
        self.assertEqual(default_bilibili_config("dev").tid, 231)
        self.assertEqual(default_bilibili_config("auto").tid, 227)

        cfg = BilibiliPublishConfig(
            tid=230,
            publish_mode="public",
            submit="web",
            line="bda2",
            limit=4,
            section_id=5566,
            extra_fields='{"is_ai": 1}',
        )
        save_bilibili_config(self.root, cfg)
        loaded = load_bilibili_config(self.root, channel="ai")
        self.assertEqual(loaded.tid, 230)
        self.assertEqual(loaded.publish_mode, "public")
        self.assertEqual(loaded.line, "bda2")
        self.assertEqual(loaded.section_id, 5566)
        self.assertEqual(loaded.extra_fields, '{"is_ai":1}')

        with self.assertRaises(ValueError):
            BilibiliPublishConfig(extra_fields="not-json")
        with self.assertRaises(ValueError):
            BilibiliPublishConfig(extra_fields="[1, 2]")

    def test_parse_schedule_time_and_normalize_tags(self):
        base = 1_765_000_000
        self.assertEqual(parse_schedule_time("+5h", now=base), base + 5 * 3600)
        self.assertEqual(parse_schedule_time(base + 6 * 3600, now=base), base + 6 * 3600)

        sh_str = "2026-12-09T12:00"
        now_before = parse_schedule_time(sh_str, now=1_796_000_000)
        self.assertGreater(now_before, 1_796_000_000 + 4 * 3600)

        with self.assertRaises(BilibiliPublishError):
            parse_schedule_time("+2h", now=base)
        with self.assertRaises(BilibiliPublishError):
            parse_schedule_time("+20d", now=base)

        tags = normalize_tags("#AI日报,  OpenAI， #AI日报, 超长标签名称超过二十个字符会被截断掉测试, a, b, c, d, e, f, g, h, i")
        self.assertEqual(len(tags), 10)
        self.assertEqual(tags[0], "AI日报")
        self.assertTrue(all(len(t) <= 20 for t in tags))
        self.assertEqual(normalize_tags([], fallback=("兜底标签",)), ["兜底标签"])

    def test_build_publish_payload_and_command(self):
        payload = build_publish_payload(
            self.folder,
            self.root,
            channel="ai",
            req=BilibiliUploadRequest(extra_fields='{"is_ai": 1}'),
        )
        self.assertEqual(payload["title"], "OpenAI 发布重磅更新，开源推理吞吐翻倍")
        self.assertIn("【章节时间轴】", payload["desc"])
        self.assertIn("00:08 OpenAI 发布新模型", payload["desc"])
        self.assertEqual(payload["publish_mode"], "only_self")
        self.assertEqual(payload["submit"], "web")

        # Calling again with existing chapter block should not duplicate it.
        payload2 = build_publish_payload(
            self.folder,
            self.root,
            channel="ai",
            req=BilibiliUploadRequest(desc=payload["desc"], desc_mode="short"),
        )
        self.assertEqual(payload2["desc"].count("【章节时间轴】"), 1)

        # Copyright 2 requires source.
        with self.assertRaises(BilibiliPublishError):
            build_publish_payload(
                self.folder,
                self.root,
                channel="ai",
                req=BilibiliUploadRequest(copyright=2, source=""),
            )

        cmd = build_biliup_command(
            self.fake_bin,
            self.cookies_path,
            payload,
            supported_flags={
                "--submit",
                "--line",
                "--limit",
                "--copyright",
                "--tid",
                "--cover",
                "--title",
                "--desc",
                "--tag",
                "--no-reprint",
                "--is-only-self",
                "--extra-fields",
            },
        )
        self.assertEqual(cmd[:4], [str(self.fake_bin), "-u", str(self.cookies_path), "upload"])
        self.assertIn("--submit", cmd)
        self.assertEqual(cmd[cmd.index("--submit") + 1], "web")
        self.assertIn("--is-only-self", cmd)
        self.assertEqual(cmd[cmd.index("--is-only-self") + 1], "1")
        self.assertIn("--no-reprint", cmd)
        self.assertIn("--extra-fields", cmd)
        self.assertEqual(json.loads(cmd[cmd.index("--extra-fields") + 1]), {"is_ai": 1})
        self.assertEqual(cmd[-1], payload["video_path"])

        # Fallback when binary lacks --is-only-self: injects into --extra-fields.
        fallback_cmd = build_biliup_command(
            self.fake_bin,
            self.cookies_path,
            payload,
            supported_flags={"--submit", "--copyright", "--tid", "--title", "--desc", "--tag", "--extra-fields"},
        )
        self.assertNotIn("--is-only-self", fallback_cmd)
        self.assertNotIn("--no-reprint", fallback_cmd)
        self.assertEqual(
            json.loads(fallback_cmd[fallback_cmd.index("--extra-fields") + 1]),
            {"is_ai": 1, "is_only_self": 1},
        )

        # Reprint (copyright=2) must NOT emit --no-reprint.
        reprint_payload = build_publish_payload(
            self.folder,
            self.root,
            channel="ai",
            req=BilibiliUploadRequest(copyright=2, source="https://example.org/orig"),
        )
        reprint_cmd = build_biliup_command(
            self.fake_bin,
            self.cookies_path,
            reprint_payload,
            supported_flags={"--submit", "--copyright", "--source", "--tid", "--title", "--desc", "--tag", "--no-reprint", "--is-only-self"},
        )
        self.assertNotIn("--no-reprint", reprint_cmd)
        self.assertIn("--source", reprint_cmd)

    def test_parse_output_and_error_diagnosis(self):
        ansi_out = '\x1b[32m投稿成功\x1b[0m {"aid": 987654321, "bvid": "BV1xx411c7mD"}'
        parsed = parse_upload_output(ansi_out)
        self.assertEqual(parsed["bvid"], "BV1xx411c7mD")
        self.assertEqual(parsed["aid"], "987654321")
        self.assertEqual(parsed["url"], "https://www.bilibili.com/video/BV1xx411c7mD")

        self.assertIn("137022", diagnose_upload_error("Error code: 137022 投稿过于频繁"))
        self.assertIn("601", diagnose_upload_error("code: 601 您上传视频过快"))
        self.assertIn("登录", diagnose_upload_error("code: -101 账号未登录"))
        self.assertIn("验证", diagnose_upload_error("geetest captcha required"))

    def test_publish_to_bilibili_dry_run_receipt_season_and_duplicate_guard(self):
        # Dry-run succeeds even without cookies/binary.
        dry = publish_to_bilibili(
            self.folder,
            self.root,
            channel="ai",
            req={"dry_run": True},
            cookies_path=self.root / "missing.json",
            binary=self.root / "missing-bin",
        )
        self.assertTrue(dry["dry_run"])
        self.assertIn("upload", dry["command"])

        # Successful upload + season add.
        with (
            patch("bilibili_publish.probe_upload_flags", return_value={"--submit", "--tid", "--title", "--desc", "--tag", "--copyright", "--cover", "--is-only-self", "--no-reprint"}),
            patch("subprocess.Popen", return_value=_DummyProc(["100% done\n", '{"aid": 112233, "bvid": "BV1ab4y1c7DE"}\n'], returncode=0)),
            patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, stdout="ok", stderr="")) as mock_run,
        ):
            res = publish_to_bilibili(
                self.folder,
                self.root,
                channel="ai",
                req={"section_id": 7788},
                cookies_path=self.cookies_path,
                binary=self.fake_bin,
            )
        self.assertEqual(res["bvid"], "BV1ab4y1c7DE")
        self.assertTrue(res["season_added"])
        self.assertEqual(res["season_warning"], "")
        mock_run.assert_called_once()
        season_cmd = mock_run.call_args[0][0]
        self.assertEqual(season_cmd[-4:], ["add", "--vid", "BV1ab4y1c7DE", "7788"])

        history = load_publish_history(self.folder)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["bvid"], "BV1ab4y1c7DE")

        # Duplicate upload without force fails.
        with self.assertRaises(BilibiliPublishError):
            publish_to_bilibili(
                self.folder,
                self.root,
                channel="ai",
                cookies_path=self.cookies_path,
                binary=self.fake_bin,
            )

        # Force re-upload where season add fails keeps upload successful with season_warning.
        with (
            patch("bilibili_publish.probe_upload_flags", return_value={"--submit", "--tid", "--title", "--desc", "--tag", "--copyright", "--cover", "--is-only-self", "--no-reprint"}),
            patch("subprocess.Popen", return_value=_DummyProc(['{"bvid": "BV1xy4y1c7ZZ"}\n'], returncode=0)),
            patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1, stdout="", stderr="section not found")),
        ):
            res2 = publish_to_bilibili(
                self.folder,
                self.root,
                channel="ai",
                req={"section_id": 9999, "force": True},
                cookies_path=self.cookies_path,
                binary=self.fake_bin,
            )
        self.assertEqual(res2["bvid"], "BV1xy4y1c7ZZ")
        self.assertFalse(res2["season_added"])
        self.assertIn("section not found", res2["season_warning"])
        self.assertEqual(len(load_publish_history(self.folder)), 2)

    def test_api_endpoints_task_queue_drain_retry_and_environment(self):
        headers = {"X-Editor": "studio"}
        with (
            patch("bilibili_publish.resolve_biliup_bin", return_value=self.fake_bin),
            patch("bilibili_publish.resolve_cookies_path", return_value=self.cookies_path),
            patch("bilibili_publish.biliup_version", return_value="biliup-cli 1.3.8"),
            patch("local_editor.resolve_biliup_bin", return_value=self.fake_bin),
            patch("local_editor.resolve_cookies_path", return_value=self.cookies_path),
        ):
            client = TestClient(create_app(self.root))

            st = client.get("/api/bilibili/status").json()
            self.assertTrue(st["ready"])
            self.assertEqual(st["cookies"]["mid_masked"], "12***78")
            self.assertNotIn("secret_sessdata_xyz", json.dumps(st))

            # Update channel config.
            put_cfg = client.put(
                "/api/bilibili/config",
                json={
                    "tid": 230,
                    "copyright": 1,
                    "submit": "web",
                    "line": "bda2",
                    "limit": 4,
                    "publish_mode": "only_self",
                    "no_reprint": True,
                    "include_chapters": True,
                    "desc_mode": "long",
                    "extra_fields": '{"is_ai": 1}',
                },
                headers=headers,
            )
            self.assertEqual(put_cfg.status_code, 200)
            self.assertEqual(put_cfg.json()["tid"], 230)

            # Renew endpoint.
            with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, stdout="ok", stderr="")):
                renew_res = client.post("/api/bilibili/renew", headers=headers)
            self.assertEqual(renew_res.status_code, 200)
            self.assertTrue(renew_res.json()["ok"])

            # Environment includes optional Bilibili card.
            env_cards = client.get("/api/environment").json()
            bili_card = next(c for c in env_cards if "biliup" in c["label"])
            self.assertTrue(bili_card["ready"])
            self.assertTrue(bili_card["optional"])

            # Invalid scheduled time rejected with 422.
            bad_job = client.post(
                "/api/jobs",
                json={
                    "kind": "publish_bilibili",
                    "edition": self.eid,
                    "publish": {"publish_mode": "scheduled", "dtime": int(time.time()) + 60},
                },
                headers=headers,
            )
            self.assertEqual(bad_job.status_code, 422)

            # Enqueue valid publish_bilibili job (wake mocked), then drain() executes it.
            with patch.object(TaskStore, "wake"):
                ok_job = client.post(
                    "/api/jobs",
                    json={"kind": "publish_bilibili", "edition": self.eid, "publish": {}},
                    headers=headers,
                )
            self.assertEqual(ok_job.status_code, 200)
            task = ok_job.json()
            self.assertEqual(list(task["steps"]), ["check", "upload", "finalize"])

            with (
                patch("bilibili_publish.probe_upload_flags", return_value={"--submit", "--line", "--limit", "--copyright", "--tid", "--cover", "--title", "--desc", "--tag", "--no-reprint", "--is-only-self", "--extra-fields"}),
                patch("subprocess.Popen", return_value=_DummyProc(['{"aid": 5566, "bvid": "BV1ok4y1c7OK"}\n'], returncode=0)),
            ):
                drain(self.root)

            done_task = TaskStore(self.root).get(task["id"])
            self.assertEqual(done_task["state"], "done")
            self.assertEqual(done_task["steps"]["check"]["state"], "done")
            self.assertEqual(done_task["steps"]["upload"]["state"], "done")
            self.assertEqual(done_task["steps"]["finalize"]["state"], "done")
            self.assertEqual(done_task["result"]["bvid"], "BV1ok4y1c7OK")

            # Edition endpoint exposes receipt and film version.
            ed = client.get(f"/api/edition/{self.eid}").json()
            bili_delivery = ed["deliveries"]["bilibili"]
            self.assertEqual(bili_delivery["film"]["version"], self.render_ver)
            self.assertEqual(bili_delivery["published"]["bvid"], "BV1ok4y1c7OK")
            self.assertEqual(len(bili_delivery["publish_history"]), 1)

            # Second submission without force returns 409.
            dup_job = client.post(
                "/api/jobs",
                json={"kind": "publish_bilibili", "edition": self.eid, "publish": {}},
                headers=headers,
            )
            self.assertEqual(dup_job.status_code, 409)

            # Failed task retry preserves `publish` payload.
            store = TaskStore(self.root)
            failed_job = store.enqueue(
                {
                    "kind": "publish_bilibili",
                    "day": "2026-12-08",
                    "edition": self.eid,
                    "target": "bilibili",
                    "publish": {"title": "自定义重试标题", "tid": 230, "force": True},
                }
            )
            store.claim()
            store.finish(failed_job["id"], error="上传失败")
            with patch.object(TaskStore, "wake"):
                retried = client.post(f"/api/tasks/{failed_job['id']}/retry", headers=headers)
            self.assertEqual(retried.status_code, 200)
            self.assertEqual(retried.json()["publish"]["title"], "自定义重试标题")
            self.assertTrue(retried.json()["publish"]["force"])

            # Missing cookies returns ready=False and HTTP 422 on jobs.
            with (
                patch("bilibili_publish.resolve_cookies_path", return_value=self.root / "missing.json"),
                patch("local_editor.resolve_cookies_path", return_value=self.root / "missing.json"),
            ):
                missing_st = client.get("/api/bilibili/status").json()
                self.assertFalse(missing_st["ready"])
                no_cookie_job = client.post(
                    "/api/jobs",
                    json={"kind": "publish_bilibili", "edition": self.eid, "publish": {}},
                    headers=headers,
                )
                self.assertEqual(no_cookie_job.status_code, 422)

    def test_structured_seasons_parser_and_logout(self):
        sample_json = json.dumps(
            [
                {
                    "season": {"id": 100, "title": "AI 日报"},
                    "sections": [
                        {"id": 2001, "title": "十二月合集"},
                        {"id": 2002, "title": "精选特辑"},
                    ],
                }
            ],
            ensure_ascii=False,
        )
        with patch(
            "subprocess.run",
            return_value=subprocess.CompletedProcess([], 0, stdout=sample_json, stderr=""),
        ):
            res = list_biliup_seasons_structured(
                cookies_path=self.cookies_path, binary=self.fake_bin
            )
        self.assertEqual(len(res["items"]), 2)
        self.assertEqual(res["items"][0]["section_id"], 2001)
        self.assertEqual(res["items"][0]["label"], "AI 日报 / 十二月合集 (2001)")

        self.assertTrue(logout_biliup(self.cookies_path))
        self.assertFalse(self.cookies_path.exists())
        self.assertFalse(logout_biliup(self.cookies_path))

    def test_qr_login_manager_lifecycle_with_mocked_pty(self):
        manager = BilibiliQRLoginManager()
        menu_bytes = "? 选择一种登录方式 ›\r\n  账号密码\r\n❯ 短信登录\r\n  扫码登录\r\n".encode("utf-8")
        fake_png = b"\x89PNG\r\n\x1a\n" + (b"0" * 128)
        target_cookies = self.cookies_path.with_name("qr-cookies.json")
        created_dirs: list[Path] = []
        r_fd, w_fd = os.pipe()
        s_r_fd, s_w_fd = os.pipe()
        os.write(w_fd, menu_bytes)

        class _FakeQRProc:
            def __init__(self, cwd, finish_on_write=False):
                self.cwd = Path(cwd)
                created_dirs.append(self.cwd)
                self.returncode = None
                self.finish_on_write = finish_on_write
                self._wrote = False

            def poll(self):
                return self.returncode

            def send_signal(self, sig):
                del sig
                self.returncode = 0 if self.finish_on_write else -2

            def wait(self, timeout=None):
                del timeout
                if self.returncode is None:
                    self.returncode = 0
                return self.returncode

            def kill(self):
                self.returncode = -9

        proc_holder = []

        def fake_popen(cmd, **kwargs):
            del cmd
            p = _FakeQRProc(kwargs["cwd"])
            proc_holder.append(p)
            return p

        orig_write = os.write

        def fake_write(fd, data):
            if fd == r_fd and proc_holder:
                (proc_holder[-1].cwd / "qrcode.png").write_bytes(fake_png)
                return len(data)
            return orig_write(fd, data)

        try:
            with (
                patch("bilibili_publish.pty.openpty", return_value=(r_fd, s_w_fd)),
                patch("bilibili_publish.subprocess.Popen", side_effect=fake_popen),
                patch("bilibili_publish.os.write", side_effect=fake_write),
            ):
                started = manager.start(cookies_path=target_cookies, binary=self.fake_bin)
            self.assertEqual(started["state"], "waiting")
            self.assertTrue(started["qr_data_url"].startswith("data:image/png;base64,"))
            self.assertEqual(manager.status()["session_id"], started["session_id"])

            cancelled = manager.cancel()
            self.assertEqual(cancelled["state"], "cancelled")
            self.assertEqual(cancelled["qr_data_url"], "")
            for _ in range(20):
                if created_dirs and not created_dirs[0].exists():
                    break
                time.sleep(0.05)
            self.assertFalse(created_dirs[0].exists())
        finally:
            for fd in (r_fd, w_fd, s_r_fd, s_w_fd):
                try:
                    os.close(fd)
                except OSError:
                    pass

    def test_new_ui_bilibili_routes_and_no_cache_headers(self):
        headers = {"X-Editor": "studio"}
        with (
            patch("bilibili_publish.resolve_biliup_bin", return_value=self.fake_bin),
            patch("bilibili_publish.resolve_cookies_path", return_value=self.cookies_path),
            patch("bilibili_publish.biliup_version", return_value="biliup-cli 1.3.8"),
            patch("local_editor.resolve_biliup_bin", return_value=self.fake_bin),
            patch("local_editor.resolve_cookies_path", return_value=self.cookies_path),
        ):
            client = TestClient(create_app(self.root))

            html_res = client.get("/")
            self.assertEqual(html_res.status_code, 200)
            self.assertEqual(html_res.headers.get("cache-control"), "no-cache")
            self.assertIn("publish-card-bili-btn", html_res.text)
            self.assertIn("env-bili-section", html_res.text)
            self.assertIn("bili-qr-box", html_res.text)
            self.assertIn("bili-season-select", html_res.text)

            js_res = client.get("/studio.js")
            self.assertEqual(js_res.status_code, 200)
            self.assertEqual(js_res.headers.get("cache-control"), "no-cache")
            self.assertIn("startBiliQrLogin", js_res.text)

            with patch("local_editor.install_biliup", return_value=self.fake_bin) as mock_install:
                ins = client.post("/api/bilibili/install", headers=headers)
            self.assertEqual(ins.status_code, 200)
            self.assertTrue(ins.json()["ok"])
            mock_install.assert_called_once()

            with patch(
                "local_editor.QR_LOGIN_MANAGER.start",
                return_value={
                    "session_id": "abc123",
                    "state": "waiting",
                    "qr_data_url": "data:image/png;base64,AAAA",
                    "message": "请扫码",
                    "started_at": "2026-12-08T10:30:00+08:00",
                },
            ):
                qstart = client.post("/api/bilibili/login/start", headers=headers)
            self.assertEqual(qstart.status_code, 200)
            self.assertEqual(qstart.json()["session_id"], "abc123")

            with patch(
                "local_editor.QR_LOGIN_MANAGER.status",
                return_value={"session_id": "abc123", "state": "done", "qr_data_url": "", "message": "成功", "started_at": ""},
            ):
                qst = client.get("/api/bilibili/login/status")
            self.assertEqual(qst.status_code, 200)
            self.assertEqual(qst.json()["state"], "done")
            self.assertIn("status", qst.json())

            with patch(
                "local_editor.QR_LOGIN_MANAGER.cancel",
                return_value={"session_id": "abc123", "state": "cancelled", "qr_data_url": "", "message": "已取消", "started_at": ""},
            ):
                qcancel = client.post("/api/bilibili/login/cancel", headers=headers)
            self.assertEqual(qcancel.status_code, 200)
            self.assertEqual(qcancel.json()["state"], "cancelled")

            with patch(
                "local_editor.list_biliup_seasons_structured",
                return_value={"items": [{"season_id": 10, "season_name": "AI", "section_id": 20, "section_name": "最新", "label": "AI / 最新 (20)"}], "raw": ""},
            ):
                seasons = client.get("/api/bilibili/seasons")
            self.assertEqual(seasons.status_code, 200)
            self.assertEqual(seasons.json()["items"][0]["section_id"], 20)

            with patch("local_editor.logout_biliup", return_value=True) as mock_logout:
                out = client.post("/api/bilibili/logout", headers=headers)
            self.assertEqual(out.status_code, 200)
            self.assertTrue(out.json()["ok"])
            mock_logout.assert_called_once()

    def test_expired_cookies_and_unrunnable_binary_mark_not_ready_in_status_and_environment(self):
        expired_cookies = self.cookies_path.with_name("expired-cookies.json")
        save_json(
            expired_cookies,
            {
                "token_info": {"mid": 12345678, "access_token": "tok_old"},
                "cookie_info": {
                    "cookies": [
                        {"name": "SESSDATA", "value": "sess_old", "expires": int(time.time()) - 3600},
                        {"name": "DedeUserID", "value": "12345678"},
                    ]
                },
            },
        )
        summary = inspect_cookies(expired_cookies)
        self.assertTrue(summary["exists"])
        self.assertTrue(summary["expired"])
        self.assertFalse(summary["has_session"])

        with (
            patch("bilibili_publish.resolve_biliup_bin", return_value=self.fake_bin),
            patch("bilibili_publish.resolve_cookies_path", return_value=expired_cookies),
            patch("bilibili_publish.biliup_version", return_value="biliup-cli 1.3.8"),
            patch("local_editor.resolve_biliup_bin", return_value=self.fake_bin),
            patch("local_editor.resolve_cookies_path", return_value=expired_cookies),
        ):
            st = bilibili_status(self.root, cookies_path=expired_cookies)
            self.assertFalse(st["ready"])
            self.assertTrue(st["binary"]["runnable"])
            self.assertTrue(st["cookies"]["expired"])

            client = TestClient(create_app(self.root))
            env_cards = client.get("/api/environment").json()
            bili_card = next(c for c in env_cards if "biliup" in c["label"])
            self.assertFalse(bili_card["ready"])

        # Valid cookies but broken/unrunnable binary must mark runnable=False and ready=False.
        with (
            patch("bilibili_publish.resolve_biliup_bin", return_value=self.fake_bin),
            patch("bilibili_publish.resolve_cookies_path", return_value=self.cookies_path),
            patch("bilibili_publish.biliup_version", return_value=""),
            patch("local_editor.resolve_biliup_bin", return_value=self.fake_bin),
            patch("local_editor.resolve_cookies_path", return_value=self.cookies_path),
        ):
            st = bilibili_status(self.root, cookies_path=self.cookies_path)
            self.assertTrue(st["binary"]["installed"])
            self.assertFalse(st["binary"]["runnable"])
            self.assertFalse(st["ready"])

            client = TestClient(create_app(self.root))
            env_cards = client.get("/api/environment").json()
            bili_card = next(c for c in env_cards if "biliup" in c["label"])
            self.assertFalse(bili_card["ready"])

    def test_install_biliup_rollback_on_bad_binary_and_intel_mac_candidates(self):
        with (
            patch("bilibili_publish.platform.system", return_value="Darwin"),
            patch("bilibili_publish.platform.machine", return_value="x86_64"),
        ):
            cands = _platform_asset_candidates()
            self.assertEqual(cands, ("x86_64-macos",))
            self.assertNotIn("aarch64-macos", cands)

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("biliup", "#!/bin/sh\nexit 1\n")
        archive_bytes = buf.getvalue()

        def handler(request: httpx.Request) -> httpx.Response:
            if "api.github.com" in str(request.url):
                return httpx.Response(
                    200,
                    json={
                        "tag_name": "v1.3.8",
                        "assets": [
                            {
                                "name": "biliupR-v1.3.8-x86_64-macos.zip",
                                "browser_download_url": "https://downloads.example/biliupR-v1.3.8-x86_64-macos.zip",
                            }
                        ],
                    },
                )
            return httpx.Response(200, content=archive_bytes)

        orig_client = httpx.Client
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "biliup"
            dest.write_bytes(b"working-existing-binary")
            with (
                patch("bilibili_publish._platform_asset_candidates", return_value=("x86_64-macos",)),
                patch("bilibili_publish.httpx.Client", side_effect=lambda **kw: orig_client(transport=httpx.MockTransport(handler), **kw)),
                patch("bilibili_publish.biliup_version", return_value=""),
            ):
                with self.assertRaises(BilibiliPublishError):
                    install_biliup(dest)
            # Original binary intact and no leftover .tmp staging files.
            self.assertEqual(dest.read_bytes(), b"working-existing-binary")
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["biliup"])

    def test_qr_login_manager_concurrent_start_serializes_without_leak(self):
        manager = BilibiliQRLoginManager()
        menu_bytes = "? 选择一种登录方式 ›\r\n  账号密码\r\n❯ 短信登录\r\n  扫码登录\r\n".encode("utf-8")
        fake_png = b"\x89PNG\r\n\x1a\n" + (b"0" * 128) + b"IEND\xaeB`\x82"
        target_cookies = self.cookies_path.with_name("concurrent-qr-cookies.json")
        created_dirs: list[Path] = []
        opened_fds: list[int] = []

        class _FakeProc:
            def __init__(self, cwd):
                self.cwd = Path(cwd)
                created_dirs.append(self.cwd)
                self.returncode = None

            def poll(self):
                return self.returncode

            def send_signal(self, sig):
                del sig
                self.returncode = -2

            def wait(self, timeout=None):
                del timeout
                if self.returncode is None:
                    self.returncode = 0
                return self.returncode

            def kill(self):
                self.returncode = -9

        proc_holder = []

        def fake_openpty():
            r_fd, w_fd = os.pipe()
            s_r_fd, s_w_fd = os.pipe()
            os.write(w_fd, menu_bytes)
            os.close(w_fd)
            opened_fds.extend([r_fd, s_r_fd])
            return r_fd, s_w_fd

        def fake_popen(cmd, **kwargs):
            del cmd
            p = _FakeProc(kwargs["cwd"])
            proc_holder.append(p)
            return p

        orig_write = os.write

        def fake_write(fd, data):
            if proc_holder and fd in opened_fds:
                time.sleep(0.08)
                (proc_holder[-1].cwd / "qrcode.png").write_bytes(fake_png)
                return len(data)
            return orig_write(fd, data)

        try:
            with (
                patch("bilibili_publish.pty.openpty", side_effect=fake_openpty),
                patch("bilibili_publish.subprocess.Popen", side_effect=fake_popen),
                patch("bilibili_publish.os.write", side_effect=fake_write),
            ):
                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                    f1 = pool.submit(manager.start, cookies_path=target_cookies, binary=self.fake_bin)
                    f2 = pool.submit(manager.start, cookies_path=target_cookies, binary=self.fake_bin)
                    r1 = f1.result(timeout=10)
                    r2 = f2.result(timeout=10)

            self.assertEqual(r1["state"], "waiting")
            self.assertEqual(r2["state"], "waiting")
            self.assertEqual(len(created_dirs), 2)
            # Wait briefly for the superseded session directory to be cleaned up.
            for _ in range(30):
                if sum(1 for d in created_dirs if d.exists()) <= 1:
                    break
                time.sleep(0.05)
            self.assertEqual(sum(1 for d in created_dirs if d.exists()), 1)

            manager.cancel()
            for _ in range(30):
                if not any(d.exists() for d in created_dirs):
                    break
                time.sleep(0.05)
            self.assertFalse(any(d.exists() for d in created_dirs))
        finally:
            for fd in opened_fds:
                try:
                    os.close(fd)
                except OSError:
                    pass


if __name__ == "__main__":
    unittest.main()
