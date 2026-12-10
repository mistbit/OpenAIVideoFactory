#!/usr/bin/env bash
# One-click installer / upgrader for CueStudio (macOS & Linux).
# Supports both:
#   curl -fsSL https://raw.githubusercontent.com/mistbit/cuestudio/main/install.sh | bash
#   ./install.sh [options]
set -euo pipefail

DEFAULT_REPO="https://github.com/mistbit/cuestudio.git"
REPO_URL="${STUDIO_REPO_URL:-$DEFAULT_REPO}"
INSTALL_DIR=""
EXPLICIT_DIR=0
GIT_REF=""
TTS_ARG="auto"
WITH_MODELS=0
CN_MIRROR=0
SKIP_DEPS=0
SKIP_BROWSER=0
SKIP_PLAYWRIGHT=0
NO_BIN=0
NO_START=0
NO_OPEN=0
DRY_RUN=0

usage() {
  cat <<'EOF'
CueStudio 一键安装 / 升级脚本

用法:
  curl -fsSL https://raw.githubusercontent.com/mistbit/cuestudio/main/install.sh | bash
  curl -fsSL https://raw.githubusercontent.com/mistbit/cuestudio/main/install.sh | bash -s -- [选项]
  ./install.sh [选项]

选项:
  --dir <path>         指定安装目录（默认：若在仓库内运行则原地安装，否则为 ~/cuestudio）
  --repo <url>         指定 Git 仓库地址（默认：https://github.com/mistbit/cuestudio.git）
  --ref <branch|tag>   安装或切换到指定分支 / 标签（如 v0.2.0）
  --tts <mode>         默认 TTS 引擎：auto | mlx | edge | openai | http（默认：auto）
                       auto 在 Apple Silicon macOS 上选用 mlx，在 Intel Mac / Linux 上选用 edge
  --with-models        预下载本地中文 MLX TTS 权重（仅 mlx 模式有效）
  --cn-mirror          启用国内 HuggingFace 镜像（HF_ENDPOINT=https://hf-mirror.com）
  --skip-deps          跳过系统依赖检查与安装（Homebrew / apt / uv）
  --skip-browser       跳过 Chrome / Chromium 浏览器检查与安装
  --skip-playwright    跳过安装项目隔离版 Playwright CLI
  --no-bin             不向 ~/.local/bin 写入快捷命令包装器
  --no-start           安装完成后不自动启动编辑室 Web 服务
  --no-open            启动编辑室但不自动打开浏览器
  --dry-run            仅输出环境识别与计划执行的命令，不修改磁盘
  -h, --help           显示本帮助信息

常用示例:
  # Apple Silicon Mac（完整本地 MLX 配音 + 自动拉起界面）
  curl -fsSL https://raw.githubusercontent.com/mistbit/cuestudio/main/install.sh | bash

  # 国内网络加速 + 预下载本地中文配音权重
  curl -fsSL https://raw.githubusercontent.com/mistbit/cuestudio/main/install.sh | bash -s -- --cn-mirror --with-models

  # Linux / Intel Mac（使用跨平台 Edge-TTS，不自启浏览器）
  ./install.sh --tts edge --no-open
EOF
}

log_info() {
  printf '[INFO] %s\n' "$*"
}

log_ok() {
  printf '[OK]   %s\n' "$*"
}

log_warn() {
  printf '[WARN] %s\n' "$*" >&2
}

log_err() {
  printf '[ERR]  %s\n' "$*" >&2
}

prepend_path_if_dir() {
  local dir="$1"
  if [[ -d "$dir" ]] && [[ ":$PATH:" != *":$dir:"* ]]; then
    export PATH="$dir:$PATH"
  fi
}

resolve_abs_path() {
  local p="$1"
  case "$p" in
    "~") p="$HOME" ;;
    "~/"*) p="$HOME/${p#\~/}" ;;
  esac
  if [[ "$p" != /* ]]; then
    p="$PWD/$p"
  fi
  if command -v python3 >/dev/null 2>&1; then
    python3 -c 'import os, sys; print(os.path.abspath(sys.argv[1]))' "$p"
  else
    printf '%s' "${p%/}"
  fi
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dir)
      INSTALL_DIR="${2:?--dir 需要指定路径}"
      EXPLICIT_DIR=1
      shift 2
      ;;
    --repo)
      REPO_URL="${2:?--repo 需要指定仓库地址}"
      shift 2
      ;;
    --ref)
      GIT_REF="${2:?--ref 需要指定分支或标签}"
      shift 2
      ;;
    --tts)
      TTS_ARG="${2:?--tts 需要指定模式 (auto|mlx|edge|openai|http)}"
      shift 2
      ;;
    --with-models)
      WITH_MODELS=1
      shift
      ;;
    --cn-mirror)
      CN_MIRROR=1
      shift
      ;;
    --skip-deps)
      SKIP_DEPS=1
      shift
      ;;
    --skip-browser)
      SKIP_BROWSER=1
      shift
      ;;
    --skip-playwright)
      SKIP_PLAYWRIGHT=1
      shift
      ;;
    --no-bin)
      NO_BIN=1
      shift
      ;;
    --no-start)
      NO_START=1
      shift
      ;;
    --no-open)
      NO_OPEN=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      log_err "未知参数: $1"
      usage >&2
      exit 2
      ;;
  esac
done

case "$TTS_ARG" in
  auto|mlx|edge|openai|http)
    ;;
  *)
    log_err "不支持的 --tts 值: $TTS_ARG（可选：auto | mlx | edge | openai | http）"
    exit 2
    ;;
esac

# Ensure common user/package-manager tool paths are searchable.
prepend_path_if_dir "$HOME/.cargo/bin"
prepend_path_if_dir "$HOME/.local/bin"
prepend_path_if_dir "/usr/local/bin"
prepend_path_if_dir "/opt/homebrew/bin"

OS_NAME="$(uname -s)"
ARCH_NAME="$(uname -m)"

case "$OS_NAME" in
  Darwin|Linux)
    ;;
  *)
    log_err "暂不支持在当前系统 ($OS_NAME) 直接运行本脚本。"
    log_err "Windows 用户请在 WSL2 (Ubuntu) 中运行本脚本，或使用根目录的 Docker Compose 启动。"
    exit 1
    ;;
esac

IS_APPLE_SILICON=0
if [[ "$OS_NAME" == "Darwin" && ( "$ARCH_NAME" == "arm64" || "$ARCH_NAME" == "aarch64" ) ]]; then
  IS_APPLE_SILICON=1
fi

if [[ "$TTS_ARG" == "auto" ]]; then
  if [[ "$IS_APPLE_SILICON" -eq 1 ]]; then
    TTS_MODE="mlx"
  else
    TTS_MODE="edge"
  fi
else
  TTS_MODE="$TTS_ARG"
fi

if [[ "$TTS_MODE" == "mlx" && "$IS_APPLE_SILICON" -eq 0 ]]; then
  log_warn "当前环境 ($OS_NAME / $ARCH_NAME) 不是 Apple Silicon macOS，mlx-audio 仅支持 Apple Silicon。"
fi

UV_EXTRA=""
case "$TTS_MODE" in
  mlx) UV_EXTRA="mlx" ;;
  edge) UV_EXTRA="edge-tts" ;;
  openai|http) UV_EXTRA="" ;;
esac

# Determine installation directory and mode (in-place vs clone/update).
SCRIPT_PATH="${BASH_SOURCE[0]:-}"
SCRIPT_DIR=""
if [[ -n "$SCRIPT_PATH" && -f "$SCRIPT_PATH" ]]; then
  SCRIPT_DIR="$(cd "$(dirname "$SCRIPT_PATH")" && pwd)"
fi

IN_PLACE=0
if [[ "$EXPLICIT_DIR" -eq 0 ]]; then
  if [[ -f "$PWD/studio_cli.py" && -f "$PWD/pyproject.toml" ]]; then
    IN_PLACE=1
    INSTALL_DIR="$PWD"
  elif [[ -n "$SCRIPT_DIR" && -f "$SCRIPT_DIR/studio_cli.py" && -f "$SCRIPT_DIR/pyproject.toml" ]]; then
    IN_PLACE=1
    INSTALL_DIR="$SCRIPT_DIR"
  else
    INSTALL_DIR="$(resolve_abs_path "${STUDIO_INSTALL_DIR:-$HOME/cuestudio}")"
  fi
else
  INSTALL_DIR="$(resolve_abs_path "$INSTALL_DIR")"
fi

UV_SYNC_ARGS=(sync --python 3.12)
if [[ -f "$INSTALL_DIR/uv.lock" ]] || [[ "$IN_PLACE" -eq 0 ]]; then
  UV_SYNC_ARGS+=(--frozen)
fi
if [[ -n "$UV_EXTRA" ]]; then
  UV_SYNC_ARGS+=(--extra "$UV_EXTRA")
fi

SETUP_ARGS=(setup --tts "$TTS_MODE")
if [[ "$CN_MIRROR" -eq 1 ]]; then
  export HF_ENDPOINT="https://hf-mirror.com"
  SETUP_ARGS+=(--hf-mirror)
fi
if [[ "$WITH_MODELS" -eq 1 ]]; then
  if [[ "$TTS_MODE" == "mlx" ]]; then
    SETUP_ARGS+=(--with-models)
  else
    log_info "当前 TTS 模式为 ${TTS_MODE}，无需预下载 MLX 权重（已忽略 --with-models）。"
  fi
fi
if [[ "$SKIP_PLAYWRIGHT" -eq 1 ]]; then
  SETUP_ARGS+=(--skip-playwright)
fi

START_ARGS=(start)
if [[ "$NO_OPEN" -eq 0 ]]; then
  if [[ "$OS_NAME" == "Darwin" || -n "${DISPLAY:-}" || -n "${WAYLAND_DISPLAY:-}" ]]; then
    START_ARGS+=(--open)
  fi
fi

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "=== CueStudio 安装计划 (--dry-run) ==="
  echo "  操作系统 / 架构 : $OS_NAME / $ARCH_NAME"
  echo "  安装模式        : $([[ "$IN_PLACE" -eq 1 ]] && echo "原地初始化 (in-place)" || echo "克隆/更新安装 (clone/update)")"
  echo "  安装目录        : $INSTALL_DIR"
  echo "  仓库地址        : $REPO_URL${GIT_REF:+ (ref: $GIT_REF)}"
  echo "  TTS 模式        : $TTS_MODE${UV_EXTRA:+ (uv extra: $UV_EXTRA)}"
  echo "  HuggingFace 镜像: ${HF_ENDPOINT:-官方源}"
  echo "  计划同步命令    : (cd \"$INSTALL_DIR\" && uv ${UV_SYNC_ARGS[*]})"
  echo "  计划初始化命令  : \"$INSTALL_DIR/studio\" ${SETUP_ARGS[*]}"
  if [[ "$NO_BIN" -eq 0 ]]; then
    echo "  快捷命令包装器  : $HOME/.local/bin/cuestudio, $HOME/.local/bin/cuestudio-ui (兼容别名: news-video-studio)"
  else
    echo "  快捷命令包装器  : 跳过 (--no-bin)"
  fi
  if [[ "$NO_START" -eq 0 ]]; then
    echo "  安装后启动      : \"$INSTALL_DIR/studio-ui.sh\" ${START_ARGS[*]}"
  else
    echo "  安装后启动      : 跳过 (--no-start)"
  fi
  exit 0
fi

has_ffmpeg() {
  command -v ffmpeg >/dev/null 2>&1 \
    || [[ -x /opt/homebrew/opt/ffmpeg-full/bin/ffmpeg ]] \
    || [[ -x /usr/local/opt/ffmpeg-full/bin/ffmpeg ]]
}

has_browser() {
  [[ -d "/Applications/Google Chrome.app" ]] \
    || command -v google-chrome >/dev/null 2>&1 \
    || command -v google-chrome-stable >/dev/null 2>&1 \
    || command -v chromium >/dev/null 2>&1 \
    || command -v chromium-browser >/dev/null 2>&1
}

has_cjk_fonts() {
  if [[ "$OS_NAME" == "Darwin" ]]; then
    return 0
  fi
  local d
  for d in /usr/share/fonts/opentype/noto /usr/share/fonts/noto-cjk /usr/share/fonts/truetype/wqy; do
    if [[ -d "$d" ]]; then
      return 0
    fi
  done
  if command -v fc-list >/dev/null 2>&1 && [[ -n "$(fc-list :lang=zh 2>/dev/null | head -n 1)" ]]; then
    return 0
  fi
  return 1
}

install_system_deps_macos() {
  local need_formulae=()
  local need_chrome=0

  command -v git >/dev/null 2>&1 || need_formulae+=(git)
  command -v uv >/dev/null 2>&1 || need_formulae+=(uv)
  has_ffmpeg || need_formulae+=(ffmpeg-full)
  if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
    need_formulae+=(node)
  fi
  if [[ "$SKIP_BROWSER" -eq 0 ]] && ! has_browser; then
    need_chrome=1
  fi

  if [[ ${#need_formulae[@]} -eq 0 && "$need_chrome" -eq 0 ]]; then
    log_ok "macOS 系统依赖已就绪 (git / uv / ffmpeg / node / 浏览器)。"
    return 0
  fi

  if ! command -v brew >/dev/null 2>&1; then
    log_err "缺少依赖 (${need_formulae[*]}$([[ "$need_chrome" -eq 1 ]] && echo " google-chrome"))，且未检测到 Homebrew。"
    log_err "请先执行以下命令安装 Homebrew，然后重新运行本脚本："
    log_err '  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'
    exit 1
  fi

  if [[ ${#need_formulae[@]} -gt 0 ]]; then
    log_info "通过 Homebrew 安装缺少的基础依赖：${need_formulae[*]} ..."
    HOMEBREW_NO_AUTO_UPDATE=1 brew install "${need_formulae[@]}" </dev/null
    prepend_path_if_dir "/opt/homebrew/opt/ffmpeg-full/bin"
    prepend_path_if_dir "/usr/local/opt/ffmpeg-full/bin"
  fi

  if [[ "$need_chrome" -eq 1 ]]; then
    log_info "通过 Homebrew Cask 安装 Google Chrome ..."
    if ! HOMEBREW_NO_AUTO_UPDATE=1 brew install --cask google-chrome </dev/null; then
      log_warn "Google Chrome 自动安装失败，您可稍后手动安装 Chrome 或继续纯 API / 跳过截图流程。"
    fi
  fi
}

install_system_deps_linux() {
  if ! command -v uv >/dev/null 2>&1; then
    if ! command -v curl >/dev/null 2>&1; then
      log_err "缺少 uv 与 curl，无法自动安装 uv。请先安装 curl 或 uv（https://docs.astral.sh/uv/）。"
      exit 1
    fi
    log_info "正在安装 uv 包管理器 ..."
    curl -fsSL https://astral.sh/uv/install.sh | sh </dev/null
    prepend_path_if_dir "$HOME/.local/bin"
    prepend_path_if_dir "$HOME/.cargo/bin"
    if ! command -v uv >/dev/null 2>&1; then
      log_err "uv 安装完成后未在 PATH 中找到，请重启终端或执行 export PATH=\"\$HOME/.local/bin:\$PATH\" 后重试。"
      exit 1
    fi
  fi

  local missing_apt=()
  local missing_critical=()
  local missing_optional=()

  if [[ "$IN_PLACE" -eq 0 ]] && ! command -v git >/dev/null 2>&1; then
    missing_apt+=(git)
    missing_critical+=(git)
  fi
  if ! has_ffmpeg; then
    missing_apt+=(ffmpeg)
    missing_critical+=(ffmpeg)
  fi
  if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
    missing_apt+=(nodejs npm)
    missing_optional+=(nodejs/npm)
  fi
  if [[ "$SKIP_BROWSER" -eq 0 ]] && ! has_browser; then
    missing_apt+=(chromium)
    missing_optional+=(chromium)
  fi
  if ! has_cjk_fonts; then
    missing_apt+=(fonts-noto-cjk)
    missing_optional+=(fonts-noto-cjk)
  fi

  if [[ ${#missing_apt[@]} -eq 0 ]]; then
    log_ok "Linux 系统依赖已就绪。"
    return 0
  fi

  if [[ "${EUID:-$(id -u)}" -eq 0 ]] && command -v apt-get >/dev/null 2>&1; then
    log_info "以 root 权限自动安装缺少的系统包：${missing_apt[*]} ..."
    DEBIAN_FRONTEND=noninteractive apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends "${missing_apt[@]}"
    return 0
  fi

  if [[ ${#missing_critical[@]} -gt 0 ]]; then
    log_err "缺少必要系统依赖：${missing_critical[*]}"
    if command -v apt-get >/dev/null 2>&1; then
      log_err "请先执行以下命令安装依赖后再运行本脚本："
      log_err "  sudo apt-get update && sudo apt-get install -y ${missing_apt[*]}"
    elif command -v dnf >/dev/null 2>&1; then
      log_err "请先通过 dnf 安装缺少的软件包：${missing_apt[*]}"
    elif command -v pacman >/dev/null 2>&1; then
      log_err "请先通过 pacman 安装缺少的软件包：${missing_apt[*]}"
    else
      log_err "请使用系统包管理器安装：${missing_apt[*]}"
    fi
    exit 1
  fi

  if [[ ${#missing_optional[@]} -gt 0 ]]; then
    log_warn "缺少增强依赖（不影响基础启动，但影响网页证据截图或中文字体渲染）：${missing_optional[*]}"
    if command -v apt-get >/dev/null 2>&1; then
      log_warn "建议执行：sudo apt-get update && sudo apt-get install -y ${missing_apt[*]}"
    fi
  fi
}

echo "=== CueStudio 一键安装 ($OS_NAME / $ARCH_NAME · TTS: $TTS_MODE) ==="

if [[ "$SKIP_DEPS" -eq 0 ]]; then
  if [[ "$OS_NAME" == "Darwin" ]]; then
    install_system_deps_macos
  else
    install_system_deps_linux
  fi
else
  log_info "已按 --skip-deps 跳过系统依赖检查。"
fi

if ! command -v uv >/dev/null 2>&1; then
  log_err "未找到 uv 命令。请先安装 uv（https://docs.astral.sh/uv/）或去掉 --skip-deps。"
  exit 1
fi

# Clone or update target repository cleanly.
if [[ "$IN_PLACE" -eq 1 ]]; then
  log_info "检测到本地源码仓库，原地初始化：$INSTALL_DIR"
else
  if [[ ! -e "$INSTALL_DIR" ]]; then
    if ! command -v git >/dev/null 2>&1; then
      log_err "需要 git 克隆仓库，请先安装 git。"
      exit 1
    fi
    log_info "正在克隆仓库至 $INSTALL_DIR ..."
    clone_args=(clone --depth 1)
    if [[ -n "$GIT_REF" ]]; then
      clone_args+=(--branch "$GIT_REF")
    fi
    git "${clone_args[@]}" "$REPO_URL" "$INSTALL_DIR"
  elif [[ -d "$INSTALL_DIR/.git" ]]; then
    if [[ -n "$(git -C "$INSTALL_DIR" status --porcelain 2>/dev/null || true)" ]]; then
      log_info "检测到 $INSTALL_DIR 存在未提交本地修改，保留现有文件并跳过 git 拉取。"
    else
      log_info "正在更新已有仓库：$INSTALL_DIR ..."
      if [[ -n "$GIT_REF" ]]; then
        git -C "$INSTALL_DIR" fetch --tags origin
        git -C "$INSTALL_DIR" checkout "$GIT_REF"
        git -C "$INSTALL_DIR" pull --ff-only origin "$GIT_REF" 2>/dev/null || true
      else
        git -C "$INSTALL_DIR" pull --ff-only
      fi
    fi
  elif [[ -f "$INSTALL_DIR/studio_cli.py" ]]; then
    log_info "检测到已有源码目录（非 Git 工作区）：$INSTALL_DIR"
  else
    log_err "目标目录 $INSTALL_DIR 已存在且不是 CueStudio 仓库，为防误覆盖已中止。请通过 --dir 指定新路径。"
    exit 1
  fi
fi

# Recompute --frozen flag after clone/update so freshly cloned uv.lock is respected.
UV_SYNC_ARGS=(sync --python 3.12)
if [[ -f "$INSTALL_DIR/uv.lock" ]]; then
  UV_SYNC_ARGS+=(--frozen)
fi
if [[ -n "$UV_EXTRA" ]]; then
  UV_SYNC_ARGS+=(--extra "$UV_EXTRA")
fi

log_info "正在同步 Python 3.12 虚拟环境（uv ${UV_SYNC_ARGS[*]}）..."
(cd "$INSTALL_DIR" && uv "${UV_SYNC_ARGS[@]}")

if [[ -f "$INSTALL_DIR/web/package.json" && ! -f "$INSTALL_DIR/editor_ui/dist/index.html" ]]; then
  if command -v npm >/dev/null 2>&1; then
    log_info "正在构建 CueStudio Web 控制台前端资源 ..."
    npm --prefix "$INSTALL_DIR/web" ci --no-audit --no-fund
    npm --prefix "$INSTALL_DIR/web" run build
  else
    log_warn "未检测到 npm，跳过 Web 前端构建；请安装 Node.js 后执行 npm --prefix web ci && npm --prefix web run build。"
  fi
fi

if [[ -f "$INSTALL_DIR/explainer_studio/package.json" && ! -d "$INSTALL_DIR/explainer_studio/node_modules" ]]; then
  if command -v npm >/dev/null 2>&1; then
    log_info "正在安装科普动画工坊 Remotion 渲染依赖 ..."
    npm --prefix "$INSTALL_DIR/explainer_studio" ci --no-audit --no-fund
  else
    log_warn "未检测到 npm，跳过 Remotion 依赖安装；如需渲染科普动画请执行 npm --prefix explainer_studio ci。"
  fi
fi

chmod +x "$INSTALL_DIR/studio" "$INSTALL_DIR/studio-ui.sh" "$INSTALL_DIR/studio-schedule.sh" "$INSTALL_DIR/install.sh" 2>/dev/null || true

log_info "正在初始化 .env、隔离工具与依赖自检 ..."
"$INSTALL_DIR/studio" "${SETUP_ARGS[@]}"

if [[ "$NO_BIN" -eq 0 ]]; then
  BIN_DIR="$HOME/.local/bin"
  mkdir -p "$BIN_DIR"
  cat >"$BIN_DIR/cuestudio" <<EOF
#!/bin/sh
exec "$INSTALL_DIR/studio" "\$@"
EOF
  cat >"$BIN_DIR/cuestudio-ui" <<EOF
#!/bin/sh
exec "$INSTALL_DIR/studio-ui.sh" "\$@"
EOF
  cat >"$BIN_DIR/news-video-studio" <<EOF
#!/bin/sh
exec "$INSTALL_DIR/studio" "\$@"
EOF
  cat >"$BIN_DIR/news-video-studio-ui" <<EOF
#!/bin/sh
exec "$INSTALL_DIR/studio-ui.sh" "\$@"
EOF
  chmod +x "$BIN_DIR/cuestudio" "$BIN_DIR/cuestudio-ui" "$BIN_DIR/news-video-studio" "$BIN_DIR/news-video-studio-ui"
  log_ok "已写入全局快捷命令：$BIN_DIR/cuestudio / cuestudio-ui（保留兼容别名 news-video-studio）"
  if [[ ":$PATH:" != *":$BIN_DIR:"* ]]; then
    log_warn "$BIN_DIR 尚未加入 PATH，如需在任意目录直接调用，请添加：export PATH=\"\$HOME/.local/bin:\$PATH\""
  fi
fi

if [[ "$NO_START" -eq 0 ]]; then
  log_info "正在启动 CueStudio 制片控制台 ..."
  "$INSTALL_DIR/studio-ui.sh" "${START_ARGS[@]}"
fi

echo ""
echo "=== 安装完成 ==="
echo "  安装目录 : $INSTALL_DIR"
echo "  访问地址 : http://127.0.0.1:8740/"
echo "  启停管理 : $INSTALL_DIR/studio-ui.sh start|stop|status|doctor"
echo "  命令行   : $INSTALL_DIR/studio --help"
echo "  下一步   : 打开控制台「环境与维护 → 文稿大模型」填写 API Key（或编辑 $INSTALL_DIR/.env），无 Key 也可先运行 ./studio demo 或 ./studio hex --topics-only 体验。"
