# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-08

### Added
- **One-click installer (`install.sh`)**: Supports `curl ... | bash` and local execution across Apple Silicon macOS (auto-selecting `mlx`) and Linux / Intel macOS (auto-selecting `edge`), with `--cn-mirror`, `--with-models`, `--dry-run`, idempotent updates, and `~/.local/bin/news-video-studio` global shortcuts.
- **Docker & Docker Compose (`Dockerfile`, `docker-compose.yml`, `.dockerignore`)**: Multi-stage image bundling Python 3.12, FFmpeg, Node.js, Chromium, Noto CJK fonts, isolated `@playwright/cli`, and `edge-tts` for headless Linux / NAS / WSL2 deployment.
- **Lockfile & Python pin (`uv.lock`, `.python-version`)**: Reproducible dependency installs via `uv sync --frozen`.
- **Configurable UI bind host & TrustedHost**: Added `--host` / `STUDIO_UI_HOST` and `STUDIO_ALLOWED_HOSTS` in `local_editor.py`, `studio_cli.py`, `studio`, and `studio-ui.sh`.
- **CLI version & setup options**: Added `./studio --version`, `./studio setup --tts <mode>`, and `./studio setup --hf-mirror` with platform-aware defaults.
- **Open-source release automation**: Added `.github/workflows/release.yml` for GitHub Releases and multi-arch GHCR Docker builds, plus `.github/ISSUE_TEMPLATE/` forms.
- **Three-platform video factory & Web Console**: Complete Bilibili (16:9 ZH), YouTube (16:9 EN), and Douyin (9:16 top-3 ZH) production pipeline, multi-protocol LLM client, pluggable TTS backends (`mlx` / `openai` / `edge` / `http`), custom RSS/X channels, and integrated `biliup` publishing.

### Fixed
- **Fresh `uv sync` flat-layout packaging blocker**: Removed setuptools flat-layout auto-discovery from `pyproject.toml` and configured `[tool.uv] package = false` with SPDX `license = "MIT"`.
- **Symlink wrapper resolution**: Resolved symlink targets in `studio` and `studio-ui.sh` so `~/.local/bin/news-video-studio` and `~/.local/bin/news-video-studio-ui` work from any working directory.
- **Linux browser detection**: Extended `media_utils.detect_browser()` to detect `google-chrome-stable`.
