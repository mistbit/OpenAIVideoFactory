"""Tests for release packaging, one-click installer, Docker files, and host/setup options."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from dotenv import dotenv_values
from fastapi.testclient import TestClient

import local_editor
import media_utils
import studio_setup

ROOT = Path(__file__).resolve().parent.parent


class ReleaseAndInstallTests(unittest.TestCase):
    def test_packaging_metadata_and_lockfile(self) -> None:
        pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(pyproject["project"]["license"], "MIT")
        self.assertEqual(pyproject["tool"]["uv"]["package"], False)
        self.assertNotIn("build-system", pyproject)

        py_ver = (ROOT / ".python-version").read_text(encoding="utf-8").strip()
        self.assertEqual(py_ver, "3.12")

        lock_path = ROOT / "uv.lock"
        self.assertTrue(lock_path.is_file())
        lock_text = lock_path.read_text(encoding="utf-8")
        self.assertGreater(len(lock_text), 1000)
        lock_data = tomllib.loads(lock_text)
        self.assertIn("package", lock_data)

    def test_install_script_syntax_help_and_dry_run(self) -> None:
        install_sh = ROOT / "install.sh"
        self.assertTrue(install_sh.is_file())
        self.assertTrue(os.access(install_sh, os.X_OK))

        syntax = subprocess.run(
            ["bash", "-n", str(install_sh)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(syntax.returncode, 0, syntax.stderr)

        help_res = subprocess.run(
            ["bash", str(install_sh), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(help_res.returncode, 0, help_res.stderr)
        self.assertIn("--cn-mirror", help_res.stdout)
        self.assertIn("--dry-run", help_res.stdout)

        in_place = subprocess.run(
            ["bash", str(install_sh), "--dry-run"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(in_place.returncode, 0, in_place.stderr)
        self.assertIn("in-place", in_place.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "custom-nvs"
            custom = subprocess.run(
                [
                    "bash",
                    str(install_sh),
                    "--dry-run",
                    "--dir",
                    str(target),
                    "--tts",
                    "edge",
                    "--cn-mirror",
                    "--with-models",
                    "--no-start",
                    "--no-bin",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(custom.returncode, 0, custom.stderr)
            self.assertIn(str(target.resolve()), custom.stdout)
            self.assertIn("--extra edge-tts", custom.stdout)
            self.assertIn("--hf-mirror", custom.stdout)
            self.assertIn("https://hf-mirror.com", custom.stdout)
            self.assertFalse(target.exists())

    def test_studio_setup_platform_tts_defaults_and_existing_env_preservation(self) -> None:
        template = (ROOT / ".env.example").read_text(encoding="utf-8")

        # Linux x86_64 auto-selects edge
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "linux-proj"
            proj.mkdir()
            (proj / ".env.example").write_text(template, encoding="utf-8")
            with (
                patch.object(studio_setup, "ROOT", proj),
                patch.object(studio_setup.sys, "platform", "linux"),
                patch.object(studio_setup.platform, "machine", return_value="x86_64"),
                patch.dict(os.environ, {"STUDIO_CACHE_DIR": str(proj / ".cache")}, clear=True),
            ):
                rc = studio_setup.run_setup(skip_playwright=True)
                self.assertEqual(rc, 0)
            vals = dotenv_values(proj / ".env")
            self.assertEqual(vals.get("STUDIO_TTS_PROVIDER"), "edge")

        # Apple Silicon macOS auto-selects mlx and honors hf_endpoint
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "mac-proj"
            proj.mkdir()
            (proj / ".env.example").write_text(template, encoding="utf-8")
            with (
                patch.object(studio_setup, "ROOT", proj),
                patch.object(studio_setup.sys, "platform", "darwin"),
                patch.object(studio_setup.platform, "machine", return_value="arm64"),
                patch.dict(os.environ, {"STUDIO_CACHE_DIR": str(proj / ".cache")}, clear=True),
            ):
                rc = studio_setup.run_setup(
                    skip_playwright=True,
                    hf_endpoint="https://hf-mirror.com",
                )
                self.assertEqual(rc, 0)
            vals = dotenv_values(proj / ".env")
            self.assertEqual(vals.get("STUDIO_TTS_PROVIDER"), "mlx")
            self.assertEqual(vals.get("HF_ENDPOINT"), "https://hf-mirror.com")

        # Existing .env is never overwritten even when explicit tts_provider is passed
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "existing-proj"
            proj.mkdir()
            (proj / ".env.example").write_text(template, encoding="utf-8")
            custom_env = "LLM_API_KEY=secret-keep\nSTUDIO_TTS_PROVIDER=openai\n"
            (proj / ".env").write_text(custom_env, encoding="utf-8")
            with (
                patch.object(studio_setup, "ROOT", proj),
                patch.dict(os.environ, {"STUDIO_CACHE_DIR": str(proj / ".cache")}, clear=True),
            ):
                rc = studio_setup.run_setup(skip_playwright=True, tts_provider="edge")
                self.assertEqual(rc, 0)
            self.assertEqual((proj / ".env").read_text(encoding="utf-8"), custom_env)

    def test_allowed_hosts_and_trusted_host_middleware(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                local_editor.resolve_allowed_hosts(),
                ["localhost", "127.0.0.1", "testserver"],
            )

        with patch.dict(
            os.environ,
            {"STUDIO_ALLOWED_HOSTS": "nas.local, 192.168.1.50 , localhost"},
            clear=True,
        ):
            self.assertEqual(
                local_editor.resolve_allowed_hosts(),
                ["localhost", "127.0.0.1", "testserver", "nas.local", "192.168.1.50"],
            )

        with patch.dict(os.environ, {"STUDIO_ALLOWED_HOSTS": "*"}, clear=True):
            self.assertEqual(local_editor.resolve_allowed_hosts(), ["*"])

        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {}, clear=True):
                app_default = local_editor.create_app(Path(tmp) / "out1", env_file=Path(tmp) / ".env1")
                client_default = TestClient(app_default)
                denied = client_default.get("/api/library", headers={"Host": "nas.local:8740"})
                self.assertEqual(denied.status_code, 400)

            with patch.dict(os.environ, {"STUDIO_ALLOWED_HOSTS": "nas.local"}, clear=True):
                app_lan = local_editor.create_app(Path(tmp) / "out2", env_file=Path(tmp) / ".env2")
                client_lan = TestClient(app_lan)
                allowed = client_lan.get("/api/library", headers={"Host": "nas.local:8740"})
                self.assertEqual(allowed.status_code, 200)

    def test_cli_version_matches_pyproject(self) -> None:
        pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        expected = pyproject["project"]["version"]
        res = subprocess.run(
            [sys.executable, str(ROOT / "studio_cli.py"), "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(expected, res.stdout)

    def test_detect_browser_recognizes_google_chrome_stable(self) -> None:
        with (
            patch.object(Path, "is_dir", return_value=False),
            patch.object(
                media_utils.shutil,
                "which",
                side_effect=lambda cmd: (
                    "/usr/bin/google-chrome-stable" if cmd == "google-chrome-stable" else None
                ),
            ),
        ):
            ok, pw, label = media_utils.detect_browser()
            self.assertEqual((ok, pw, label), (True, "chrome", "Google Chrome"))

    def test_release_assets_and_docker_files_present_with_invariants(self) -> None:
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertIn("uv sync --frozen", dockerfile)
        self.assertIn("fonts-noto-cjk", dockerfile)
        self.assertIn("STUDIO_TTS_PROVIDER=edge", dockerfile)
        self.assertIn("STUDIO_VIDEO_ENCODER=libx264", dockerfile)
        self.assertIn("STUDIO_UI_HOST=0.0.0.0", dockerfile)

        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("127.0.0.1:8740:8740", compose)
        self.assertIn("./output:/app/output", compose)
        self.assertIn("./.cache:/app/.cache", compose)

        dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
        self.assertIn(".env", dockerignore)
        self.assertIn("!.env.example", dockerignore)

        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("0.1.0", changelog)

        release_wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn("softprops/action-gh-release@v2", release_wf)
        self.assertIn("ghcr.io/", release_wf)

        self.assertTrue((ROOT / ".github" / "ISSUE_TEMPLATE" / "bug_report.yml").is_file())
        self.assertTrue((ROOT / ".github" / "ISSUE_TEMPLATE" / "feature_request.yml").is_file())

        # Ensure shutil remains exercised cleanly in shell checks
        if shutil.which("sh"):
            self.assertEqual(
                subprocess.run(["sh", "-n", str(ROOT / "studio")], check=False).returncode,
                0,
            )


if __name__ == "__main__":
    unittest.main()
