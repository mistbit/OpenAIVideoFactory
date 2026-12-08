"""One-command interactive/non-interactive environment setup for News Video Studio."""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys

from dotenv import load_dotenv

from llm_client import resolve_llm_config
from media_utils import (
    ROOT,
    detect_browser,
    resolve_cache_dir,
    resolve_ffmpeg,
    resolve_ffprobe,
)
from tts_backends import resolve_tts_config


def is_apple_silicon() -> bool:
    """Return True when running natively on Apple Silicon macOS."""
    return sys.platform == "darwin" and platform.machine().lower() in ("arm64", "aarch64")


def default_tts_provider_for_platform() -> str:
    """Choose the default TTS backend for the host platform."""
    return "mlx" if is_apple_silicon() else "edge"


def run_setup(
    *,
    with_models: bool = False,
    skip_playwright: bool = False,
    tts_provider: str = "auto",
    hf_endpoint: str | None = None,
) -> int:
    """Prepare .env, isolated Playwright CLI, dependency diagnostics, and optional TTS weights."""
    cache_dir = resolve_cache_dir(ROOT)
    cache_dir.mkdir(parents=True, exist_ok=True)

    print("=== News Video Studio 环境初始化 ===")

    # 1. Create .env from .env.example if missing
    env_file = ROOT / ".env"
    example_file = ROOT / ".env.example"
    if env_file.is_file():
        print(f"[OK] 配置文件已存在：{env_file}")
    elif example_file.is_file():
        content = example_file.read_text(encoding="utf-8")
        eff_tts = (
            default_tts_provider_for_platform()
            if tts_provider == "auto"
            else tts_provider.strip().lower()
        )
        if re.search(r"^STUDIO_TTS_PROVIDER=", content, flags=re.M):
            content = re.sub(
                r"^STUDIO_TTS_PROVIDER=.*$",
                lambda _m: f"STUDIO_TTS_PROVIDER={eff_tts}",
                content,
                count=1,
                flags=re.M,
            )
        clean_hf = (hf_endpoint or "").strip()
        if clean_hf and re.search(r"^HF_ENDPOINT=", content, flags=re.M):
            content = re.sub(
                r"^HF_ENDPOINT=.*$",
                lambda _m: f"HF_ENDPOINT={clean_hf}",
                content,
                count=1,
                flags=re.M,
            )
        env_file.write_text(content, encoding="utf-8")
        try:
            os.chmod(env_file, 0o600)
        except OSError:
            pass
        print(f"[OK] 已从模板创建 .env：{env_file}")
    else:
        print("[WARN] 未找到 .env.example，跳过创建 .env")

    if env_file.is_file():
        load_dotenv(env_file, override=False)

    # 2. Check FFmpeg / FFprobe
    try:
        ff = resolve_ffmpeg()
        fp = resolve_ffprobe()
        print(f"[OK] FFmpeg 就绪：{ff}")
        print(f"[OK] FFprobe 就绪：{fp}")
    except FileNotFoundError as exc:
        print(f"[WARN] FFmpeg/FFprobe 不可用：{exc}")

    # 3. Check Google Chrome / Chromium
    has_chrome, _, browser_label = detect_browser()
    if has_chrome:
        print(f"[OK] 已检测到 {browser_label} 浏览器")
    else:
        install_hint = (
            "brew install --cask google-chrome"
            if sys.platform == "darwin"
            else "sudo apt-get install -y chromium"
        )
        print(f"[WARN] 未检测到 Google Chrome / Chromium（可执行 {install_hint}）")

    # 4. Install isolated Playwright CLI under .tools/playwright-cli if requested
    pw_bin = ROOT / ".tools" / "playwright-cli" / "node_modules" / ".bin" / "playwright-cli"
    if pw_bin.is_file():
        print(f"[OK] 隔离版 Playwright CLI 已安装：{pw_bin}")
    elif skip_playwright:
        print("[INFO] 已按 --skip-playwright 跳过 Playwright CLI 安装")
    else:
        npm = shutil.which("npm")
        if not npm:
            print("[WARN] 未检测到 npm，跳过 Playwright CLI 安装（请先安装 Node.js）")
        else:
            prefix = ROOT / ".tools" / "playwright-cli"
            prefix.mkdir(parents=True, exist_ok=True)
            pw_env = os.environ.copy()
            pw_env["npm_config_cache"] = str(cache_dir / "npm")
            pw_env["PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD"] = "1"
            print(f"[INFO] 正在安装项目隔离版 Playwright CLI 至 {prefix} ...")
            proc = subprocess.run(
                [npm, "install", "--no-save", "--prefix", str(prefix), "@playwright/cli"],
                env=pw_env,
                check=False,
            )
            if proc.returncode == 0 and pw_bin.is_file():
                print(f"[OK] Playwright CLI 安装完成：{pw_bin}")
            else:
                print("[WARN] Playwright CLI 安装失败，运行时将尝试回退 npx")

    # 5. Check LLM & TTS configuration
    llm_cfg = resolve_llm_config()
    if llm_cfg["ready"]:
        print(
            f"[OK] 文稿大模型已配置：{llm_cfg['provider']} · {llm_cfg['model']} ({llm_cfg['base_url']})"
        )
    else:
        print("[WARN] 文稿大模型尚未配置 Key：启动后可在 Web UI「制作环境 → 文稿大模型」中填写，或编辑 .env")

    tts_cfg = resolve_tts_config()
    print(f"[INFO] 当前 TTS 引擎：{tts_cfg['provider']} — {tts_cfg['status_hint']}")

    # 6. Optionally download required MLX weights
    if with_models:
        if tts_cfg["provider"] != "mlx":
            print("[INFO] 当前未启用 mlx 本地推理模式，跳过 HuggingFace 权重下载")
        else:
            from huggingface_hub import snapshot_download

            from hexmedia import (
                resolve_cached_hf_model,
                resolve_hf_cache_dir,
                zh_tts_spec,
            )

            zh_repo, zh_rev = zh_tts_spec()
            cached = resolve_cached_hf_model(
                zh_repo,
                ("model.safetensors", "speech_tokenizer/model.safetensors"),
                revision=zh_rev,
            )
            if cached:
                print(f"[OK] 中文 TTS 模型已缓存：{cached}")
            else:
                hf_cache = resolve_hf_cache_dir()
                hf_cache.mkdir(parents=True, exist_ok=True)
                endpoint = os.getenv("HF_ENDPOINT", "").strip() or None
                print(f"[INFO] 正在下载中文 TTS 模型：{zh_repo} -> {hf_cache} ...")
                snapshot_download(
                    repo_id=zh_repo,
                    revision=zh_rev,
                    cache_dir=str(hf_cache),
                    endpoint=endpoint,
                )
                print("[OK] 中文 TTS 模型下载完成")

    print("\n[NEXT] 运行 ./studio-ui.sh start --open 启动本地新闻编辑室，或在界面查看与调整全部设置。")
    return 0
