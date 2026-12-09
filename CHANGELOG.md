# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **LLM Leaderboard Weekly channel (`leaderboards`)**: Multi-source ingestion (`leaderboards.py`) covering OpenRouter weekly token usage & top apps, Artificial Analysis intelligence/pricing/throughput, LMArena (`text` / `webdev` / `agent`) official Parquet snapshots, LiveBench 2.0, SWE-bench (`Verified` / `Multilingual`), and Hugging Face trending models, with zero-key default scraping, optional API key fallbacks (`OPENROUTER_API_KEY`, `ARTIFICIAL_ANALYSIS_API_KEY`), week-over-week diffs, cross-board insights, and atomic weekly archive snapshots (`weekly/<YYYY-Www>.json`).
- **Animated 16:9 leaderboard data-viz renderer (`leaderboard_charts.py`, `digest.py`)**: Four dark-cyber animated chart panels (`rank_bars`, `split_pk`, `scatter_quad`, `takeaway_grid`) integrated into `DigestShot` and `render_cover_image`.
- **Snapshot-to-video pipeline & CLI (`leaderboard_edition.py`, `studio_cli.py`)**: Added `./studio leaderboards fetch|show|history|video`, built-in `leaderboards` channel (`channels.py`, Bilibili `tid=231`), and `charts/*.png` + `coverage.json` generation for the Web Editor.
- **Web Console leaderboard integration (`local_editor.py`, `editor_ui/`)**: Added `GET /api/leaderboards/status` and `POST /api/leaderboards/fetch` routes and replaced the RSS feed manager with a dedicated multi-source leaderboard status & one-click fetch panel when viewing the `AI 大模型周榜` channel.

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
