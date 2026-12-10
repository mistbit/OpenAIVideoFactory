<div align="center">
  <img src="editor_ui/logo.svg" width="68" height="68" alt="CueStudio Logo" />
  <h1>CueStudio</h1>
  <p><strong>一句话，生成生产级新闻播报与深度科普动画</strong></p>
  <p>
    把一整个本地优先、全链路自动化的 <strong>AI 视频制片厂</strong> 装进你自己的电脑里——<br />
    从自动采编取证、AI 导演编剧、词级音画咬合、广播级母带混音，到 Remotion / FFmpeg 渲染与 B 站 / YouTube 一键直传。<br />
    <strong>零抽卡、零 PPT 拼接、全流程本地闭环。</strong>
  </p>

  <p>
    <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT" /></a>
    <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.12%2B-3776AB.svg" alt="Python 3.12+" /></a>
    <a href="web/package.json"><img src="https://img.shields.io/badge/UI-React%2019%20%2B%20Tailwind%20v4-06B6D4.svg" alt="React 19 + Tailwind v4" /></a>
    <a href="explainer_studio/package.json"><img src="https://img.shields.io/badge/Engine-Remotion%204%20%2B%20FFmpeg-F97316.svg" alt="Remotion 4 + FFmpeg" /></a>
    <a href="https://github.com/mistbit/cuestudio/actions/workflows/ci.yml"><img src="https://github.com/mistbit/cuestudio/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
    <a href="https://github.com/mistbit/cuestudio/releases"><img src="https://img.shields.io/github/v/release/mistbit/cuestudio?include_prereleases" alt="Release" /></a>
    <a href="#快速开始"><img src="https://img.shields.io/badge/Platform-macOS%20Apple%20Silicon%20%7C%20Linux%20%7C%20Docker-lightgrey.svg" alt="Platform" /></a>
  </p>

  <p>
    <a href="#演示预览">演示预览</a> ·
    <a href="#为什么是-cuestudio">为什么是 CueStudio</a> ·
    <a href="#双核心制片工坊">双核心制片工坊</a> ·
    <a href="#端到端制片流水线">端到端流水线</a> ·
    <a href="#快速开始">快速开始</a> ·
    <a href="#进阶参考">进阶参考</a> ·
    <a href="#参与与交流">参与与交流</a>
  </p>

  <p>
    欢迎 <a href="https://github.com/mistbit/cuestudio/pulls">提交 PR</a> 共建新工坊与数据源，也欢迎加入 <a href="#参与与交流">QQ 交流群（1019170429）</a> 一起聊用法、想法与合作。
  </p>
</div>

---

## 演示预览

https://github.com/user-attachments/assets/e7b0de1f-3324-4240-aeb3-ca368ab7b41f

<details>
<summary>展开查看更多界面截图（稿件审阅台 · 逐条试听与来源证据）</summary>

![CueStudio 稿件审阅台](docs/editor.png)

</details>

---

## 为什么是 CueStudio

大多数「AI 视频工具」要么在抽卡碰运气（文字生视频幻觉连篇、无法连续叙事），要么只是把静态图片贴成廉价幻灯片（音画各走各的、音量忽大忽小、换一句台词整片重渲）。**CueStudio 按真实广电与制片工作流的工程标准重构了整条流水线**——每一条新闻都有出处可查，每一帧动画都咬在字音的节拍上：

| 对比维度 | 传统 AI 视频工具 / 人工剪辑 | CueStudio 生产级制片流水线 |
| :--- | :--- | :--- |
| **内容真实性** | 模型凭空编造事实，或人工翻网页截屏取证耗时 1–2 小时 | **Playwright 隔离取证截图 + 原文摘录核验**，自带来源链接与审稿证据链 |
| **音画同步精度** | 按平均语速盲猜时长，字幕漂移、动画提前或滞后数秒 | **Audio-First 词级强制对齐**，关键词毫秒级触发高亮、数据动效与 9 种拟音 |
| **长片制作与改稿效率** | 长脚本极易跑偏，改一句话往往要重新合成并重渲整支成片 | **一句话扩写 3–7 分钟科普长片 + SHA-256 分镜级增量缓存**，改哪一镜只重渲那一镜 |
| **多平台原生适配** | 16:9 横屏直接居中裁成 9:16 竖屏，字幕、标题被平台按钮遮挡 | **一次采编同步三端原生重构**：B 站 16:9 中文、YouTube 16:9 英文独立口播、抖音 9:16 安全区竖屏 |
| **母带规格与发布闭环** | 音频不均衡、无章节时间轴，手动填写标题标签、反复上传 | **`1080p 30fps BT.709`、`48 kHz`、`-14.2 / -13.2 / -13.0 LUFS` 响度与 `-1 dBTP` 限幅 + 自动质检 + B 站 / YouTube 直传** |

---

## 双核心制片工坊

### 科普动画工坊（Explainer Studio）—— 一句话，直出 3–7 分钟硬核手记科普长片

输入一句你想讲清楚的问题或技术原理，AI 导演直接完成从大纲规划、深度剧本扩写、分镜视觉组件映射、中英术语注音到音画渲染的全流程：

- **一句话 AI 导演 & 自然语言改片**：自动规划 **3–7 分钟**结构化深度科普剧本（`explainer/planner.py`），自动生成专业英文术语 `pronunciation_map` 与逐句 Cue 触发词，并支持用自然语言直接对已有分镜做局部修改。
- **Audio-First 毫秒级音画咬合**：集成 **火山引擎豆包 Seed-TTS V3** 与 **Apple Silicon 本机 MLX** 双引擎配音，经词级对齐后，在念到关键词的瞬间精确触发动画状态与 **9 种程序化文具拟音**（翻页、荧光笔划重点、铅笔圈选、打字机、轻敲等），并自动混入 **105 BPM 立体声氛围科技 BGM**。
- **Remotion 4 参数化暖白手记组件库**：内置 6 大可配置工程动画模板（`ChatBugScene` 对比翻车现场、`TitleRevealScene` 标题揭秘、`TokenSplitScene` 切块编码透视、`AlgoStepBoardScene` 算法分步流程图、`BarDistributionScene` 概率柱状分布图、`TakeawaySheetScene` 工程师总结卡）及自动高清封面生成器 `CoverStill`。
- **SHA-256 分镜级增量缓存 & 一键直传**：每个分镜独立计算 SHA-256 缓存键（组件源码变更自动失效），局部修稿秒级刷新；自动输出 B 站章节时间轴与 SRT 字幕，控制台或 CLI 一键投稿。

```sh
# 一句话让 AI 导演规划 4 分钟深度科普剧本并自动渲染 1080p 成片（也可在 Web 控制台顶部 AI 导演条直接输入）
.venv/bin/python -m explainer.cli plan "为什么大模型连 strawberry 里有几个 r 都数不对？" --duration 240 --auto-build
```

### 资讯简报与榜单工坊（News & Leaderboard Studio）—— 一次采编，三端原生，7×24 无人值守

专为高频科技日更、开发者周报与模型榜单追踪打造的工业化资讯引擎，真正实现「早上定好时间，打开电脑成片已在审稿台或草稿箱」：

- **5 大内置频道 + 无限自定义订阅**：开箱内置 **AI 科技（何夕 2077 / 多源 RSS）**、**硬核科技（`hardtech`）**、**开发者（`dev`）**、**汽车（`auto`）** 与 **AI 大模型周榜（`leaderboards`）**，并可在 Web 控制台可视化开关 RSS / X 源或新建自定义频道。
- **6 源 10 榜 AI 大模型周榜数据动画（零 Key 开箱即抓）**：原生抓取 **OpenRouter**、**Artificial Analysis**、**LMArena**（官方 Parquet）、**LiveBench 2.0**、**SWE-bench** 与 **Hugging Face**，自动归档周度快照并计算环比涨跌与跨榜洞察，直接生成含**动态排行榜、双榜反差 PK、对数性价比四象限与 2×2 抄作业网格**的暗黑赛博数据动画。
- **三端原生出片，拒绝粗暴裁切**：共享同一次选题与 Playwright 原文证据截图，同步生成 **B 站 16:9 中文完整版**（含全目录片头墙与声纹律动条）、**YouTube 16:9 英文独立口播版**（独立英文写稿、英文配音与字幕），以及 **抖音 9:16 原生竖屏快讯**（前 3 条重排构图，严格避开右侧点赞栏与底部文案遮挡区）。
- **无人值守定时出片 & 平台直传**：原生支持 macOS `launchd` / Linux Cron 每日自动备稿或三端成片；集成隔离版 `biliup` 扫码投稿 B 站（支持仅自己可见 / 定时 / 立即公开及合集选择），并支持 Google OAuth 断点续传至 YouTube 私密视频。

| 工坊 / 出口 | 内容形态与语言 | 画幅规格 | 交付物与发布 |
| :--- | :--- | :--- | :--- |
| **科普动画 · B 站** | Prompt 驱动暖白手记科普长片（中文解说 + 6 大 Remotion 动画组件 + 拟音混音） | `16:9 · 1920 × 1080` | `1080p MP4`、封面 JPG、SRT、章节时间轴、一键投稿 B 站 |
| **资讯简报 · B 站** | 完整中文日报 / 6 源 10 榜大模型周报数据动画（共享选题与原文证据） | `16:9 · 1920 × 1080` | `1080p MP4`、封面 JPG、SRT、发布文案、一键投稿 B 站 |
| **资讯简报 · YouTube** | 完整英文日报（独立英文口播稿、英文配音与英文字幕） | `16:9 · 1920 × 1080` | `1080p MP4`、英文封面/文案、SRT、OAuth 私密上传与断点续传 |
| **资讯简报 · 抖音** | 中文竖屏快讯（取中文审稿前 3 条未跳过新闻，独立竖屏安全区重构） | `9:16 · 1080 × 1920` | `1080p 竖屏 MP4`、封面 JPG、可复制发布文案 |

---

## 端到端制片流水线

```mermaid
flowchart LR
  A1["一句话主题提示词"] --> B1["AI 导演编排与自然语言改片"]
  A2["RSS / X / 日报 / 6 源 10 榜"] --> B2["自动采编与 Playwright 原文取证"]
  B1 --> C["Audio-First 语音合成与词级强制对齐"]
  B2 --> C
  C --> D1["Remotion 4 分镜增量缓存渲染"]
  C --> D2["FFmpeg 暗黑赛博与竖屏原生合成"]
  D1 --> E["BT.709 · 48kHz 响度母带与自动质检"]
  D2 --> E
  E --> F["B 站直传 / YouTube 私密上传 / 抖音成片交付"]
```

## 硬核工程底座

- **广播级视听母带与原子质检**：全线成片统一输出 **`30fps BT.709`** 视频与 **`48 kHz` 立体声**音频，资讯工坊执行 **`-14.2 LUFS`（横屏）/ `-13.2 LUFS`（抖音竖屏）**、科普工坊执行 **`-13.0 LUFS`** 响度校准及 **`-1 dBTP`** 真峰值限幅；所有成片先在临时目录编码并通过解码、规格与章节校验，合格后再原子切换指针，绝不产出半残文件。
- **Apple 专业工作室风 Web 控制台**（`React 19 + TypeScript + Tailwind CSS v4`）：支持浅色 / 深色工作室主题、`⌘K` 全局指令面板、逐句波形试听与审稿、全站统一 SQLite 持久化后台任务队列抽屉，以及可视化环境与多频道订阅管理。
- **Apple Silicon 原生满血加速 + 跨平台部署**：Mac 上本地运行 **MLX `Qwen3-TTS` / `Qwen3-ForcedAligner`** 与 **VideoToolbox** 硬件编码，零云端配音成本；Linux / Intel Mac / NAS / Windows WSL2 提供一键安装脚本与多阶段 `Docker Compose`。
- **本地优先 · 零供应商锁定**：文稿与 AI 导演支持 **OpenAI / Claude / Gemini / DeepSeek / OpenRouter / 硅基流动 / 本地 Ollama** 热切换；语音支持 **MLX / 火山引擎 Seed-TTS V3 / OpenAI / Edge-TTS / HTTP**；依赖、模型权重、Playwright 与 `biliup` 全部隔离在项目目录内。

---

## 快速开始

### 方式一：一键安装（macOS / Linux 推荐）

自动检查基础依赖（`uv` / `ffmpeg` / `node` / Chrome）、同步 `Python 3.12` 环境、构建控制台前端、初始化 `.env` 与隔离版 Playwright CLI，并自动打开本地控制台：

```sh
curl -fsSL https://raw.githubusercontent.com/mistbit/cuestudio/main/install.sh | bash
```

常见安装参数：

```sh
# 国内网络加速（启用 hf-mirror.com，并预下载本地中文 MLX 语音权重）
curl -fsSL https://raw.githubusercontent.com/mistbit/cuestudio/main/install.sh | bash -s -- --cn-mirror --with-models

# Linux / Intel Mac / 云主机（默认选用跨平台 Edge-TTS，可加 --no-open 不自启浏览器）
curl -fsSL https://raw.githubusercontent.com/mistbit/cuestudio/main/install.sh | bash -s -- --tts edge --no-open
```

安装完成后会创建快捷命令 `~/.local/bin/cuestudio` 与 `~/.local/bin/cuestudio-ui`（同时保留 `news-video-studio` 兼容别名）；已有源码目录也可直接执行 `./install.sh` 原地初始化或升级。

### 方式二：Docker Compose（Linux / NAS / 服务器 / Windows WSL2）

内置 [Dockerfile](Dockerfile) 与 [docker-compose.yml](docker-compose.yml)，多阶段构建前端静态资源并打包 Python 3.12、FFmpeg、Node.js、Chromium、Noto CJK 中文字体与 `edge-tts`：

```sh
git clone https://github.com/mistbit/cuestudio.git
cd cuestudio
docker compose up -d --build
```

> **平台说明**：Docker 运行在 Linux 容器内，默认使用 `edge`（或 `openai` / `http`）TTS 与 `libx264` 软编；如需使用 Apple Silicon 本机 **MLX Qwen3-TTS 与 VideoToolbox 硬编**，请在 macOS 宿主机使用 **方式一** 安装。

<details>
<summary>方式三：手动源码安装（开发者）</summary>

需要 **Python 3.12**、**Node.js 22+**、**FFmpeg**（推荐 `ffmpeg-full`）与 **Google Chrome / Chromium**（也支持通过 `OPENVIVIDDUB_DIR` / `STUDIO_PYTHON` 复用兄弟仓库 `OpenVividDub` 的 `.venv`）：

```sh
brew install uv ffmpeg-full node
brew install --cask google-chrome

git clone https://github.com/mistbit/cuestudio.git
cd cuestudio

# Apple Silicon macOS（包含本机 MLX Qwen3-TTS 与对齐模型）：
uv sync --frozen --extra mlx
# 若仅使用跨平台 Edge-TTS / OpenAI TTS（Linux / 云主机 / 非 Apple Silicon）：
# uv sync --frozen --extra edge-tts

# 构建 React Web 控制台（产出至 editor_ui/dist/）
npm --prefix web ci && npm --prefix web run build

# 初始化 .env、项目隔离版 Playwright CLI 与基础依赖自检（加 --with-models 可预下载 MLX 权重）：
./studio setup
./studio-ui.sh start --open
```

</details>

### 首次使用（3 步）

1. 打开控制台 [http://127.0.0.1:8740/](http://127.0.0.1:8740/)。
2. 在左侧底部进入 **「全局系统 → 环境与维护」** 填写文稿大模型 API Key 并保存（本地 Ollama 填写 `http://127.0.0.1:11434/v1` 可免 Key 使用；无 Key 也可先运行 `./studio demo` 或 `./studio hex --topics-only` 体验）。
3. 在左上角工作区切换器选择 **「资讯简报」**（点击 **「制作成片」** 或先在 **「稿件审阅台」** 核对文本与配音）或 **「科普动画」**（用顶部折叠 **AI 导演条** 一句话生成分镜并渲染成片）。

---

## 进阶参考

<details>
<summary>环境变量与配置说明（.env）</summary>

编辑根目录 `.env`（参考 [`.env.example`](.env.example)），也可直接在 Web UI **「环境与维护」** 面板可视化修改（支持热生效）：

| 变量名 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `openai` | 文稿大模型协议：`openai`（兼容 OpenAI / DeepSeek / OpenRouter / 硅基流动 / Ollama）\| `anthropic` \| `gemini` |
| `LLM_BASE_URL` | `https://api.openai.com/v1` | 接口地址（Ollama 本地可填 `http://127.0.0.1:11434/v1` 并留空 Key） |
| `LLM_API_KEY` | *(必填，本地可留空)* | 对应协议的密钥（向后兼容旧 `MAGPIE_*` 变量） |
| `LLM_MODEL` | `gpt-4.1-mini` | 写稿、AI 导演与发布文案模型名（如 `claude-sonnet-4-5`、`gemini-2.5-flash`、`deepseek-chat`） |
| `LLM_REASONING_EFFORT` | `off` | 推理/思考强度（`off` / `low` / `medium` / `high`） |
| `STUDIO_TTS_PROVIDER` | `mlx` | 语音合成引擎：`mlx`（Apple Silicon 本机）\| `openai` \| `edge` \| `http` |
| `VOLC_TTS_API_KEY` | *(可选)* | 火山引擎豆包 Seed-TTS V3 密钥（用于科普动画工坊推荐音色；未配置时可切换本机 MLX） |
| `HF_ENDPOINT` | *(官方源)* | HuggingFace 镜像（国内建议 `https://hf-mirror.com`） |
| `HF_HOME` | *(自动)* | 模型缓存根目录 |
| `STUDIO_OUTPUT_DIR` / `STUDIO_CACHE_DIR` | `./output` / `./.cache` | 自定义成片输出目录与运行缓存目录 |
| `STUDIO_VIDEO_ENCODER` | `auto` | 视频编码器（`auto` 优先 `h264_videotoolbox`，可选 `libx264`） |
| `STUDIO_WORKER_IDLE_SECONDS` | `240` | 后台 TTS Worker 空闲保活秒数（`0` 表示用完即退） |
| `STUDIO_CAPTURE_TIMEOUT_MS` | `12000` | 单页证据截图超时时间（毫秒） |
| `STUDIO_CAPTURE_SKIP_HOSTS` | *(空)* | 跳过截图的逗号分隔域名列表 |
| `STUDIO_UI_HOST` / `STUDIO_UI_PORT` | `127.0.0.1` / `8740` | Web 控制台监听地址与端口（Docker / 局域网按需配合 `STUDIO_ALLOWED_HOSTS` 放开） |
| `OPENROUTER_API_KEY` / `ARTIFICIAL_ANALYSIS_API_KEY` | *(可选)* | 大模型榜单官方 API 凭据（留空仍可零 Key 抓取全部公开榜单） |
| `HTTP_PROXY` / `HTTPS_PROXY` | *(空)* | 可选网络代理，启动脚本会自动透传 |

> AI 频道支持「何夕 2077 聚合页」或「独立多源 RSS / GitHub / HN」模式；所有频道均可在 Web UI **「环境与维护 → 资讯频道数据源」** 中开关订阅、添加自定义源或新建自定义频道。

</details>

<details>
<summary>服务管理与命令行参考（./studio-ui.sh、./studio 与科普动画 CLI）</summary>

### 服务管理（`./studio-ui.sh`）

| 命令 | 说明 |
| :--- | :--- |
| `./studio-ui.sh start [--open]` | 后台启动控制台（默认端口 `8740`），自动执行健康检查 |
| `./studio-ui.sh stop [--all]` | 优雅停止控制台；加 `--all` 一并停止后台常驻任务 Worker |
| `./studio-ui.sh restart [--all]` | 重启控制台；加 `--all` 同时重启/释放常驻 Worker |
| `./studio-ui.sh status` | 查看控制台与后台任务 Worker 的运行状态、PID、访问地址与日志路径 |
| `./studio-ui.sh logs [-f] [--worker]` | 查看最近服务日志（`-f` 实时追踪，`--worker` 查看制作任务日志） |
| `./studio-ui.sh open` | 在浏览器打开控制台（若服务未启动会自动先启动） |
| `./studio-ui.sh doctor` | 诊断 Python 环境、端口占用与服务健康状态 |

可选参数：`--host <地址>`（或 `STUDIO_UI_HOST`）、`-p / --port <端口>`（或 `STUDIO_UI_PORT`）、`--output-dir <输出目录>`。也可运行 `./studio ui` 或 `./studio --version` 查看版本。

### 资讯简报命令行（`./studio`）

| 命令 | 说明 |
| :--- | :--- |
| `./studio setup [--tts auto\|mlx\|edge] [--hf-mirror] [--with-models]` | 初始化 `.env`、安装隔离 Playwright CLI、检测依赖并可选预下载中文 TTS 权重 |
| `./studio hex` | 执行 AI 频道流水线（遵循 `sources.json` 模式设置） |
| `./studio edition --channel <id>` | 执行指定内置或自定义频道流水线（`hardtech` / `dev` / `auto` / `leaderboards` / 自定义频道） |
| `./studio leaderboards fetch\|show\|history` | 抓取、归档与查看 6 源 10 榜大模型周度快照（零 Key 默认可用，支持 `--week` / `--board` / `--json`） |
| `./studio leaderboards video [--fetch] [--target bilibili]` | 基于周度快照生成动态条形图、双榜 PK、性价比四象限与抄作业卡片视频 |
| `./studio edition --channel <id> --topics-only` | 仅采集并编审指定频道今日选题与来源链接（无 Key 时自动走离线均衡挑选） |
| `./studio edition --channel <id> --prepare` | 准备指定频道今日中文、英文口播稿及共享证据截图待审 |
| `./studio hex --target douyin` | 只制作抖音版；用 `--target bilibili` 或 `--target youtube` 指定其余版本 |
| `./studio hex --topics-only` | 仅抓取今日选题、栏目与来源链接 |
| `./studio hex --date 2026-12-03 --prepare` | 仅准备指定日期的中文、英文口播稿及共享证据截图 |
| `./studio titles [--lang zh\|en] [--style "..."]` | 为最新一期（或指定期号目录）生成 B 站中文或 YouTube 英文发布文案 |
| `./studio bilibili install\|login\|status\|renew\|seasons` | 安装隔离在 `.tools/bin/` 的 `biliup`、扫码登录 B 站、查看凭据与合集列表 |
| `./studio publish [--channel <id>] [--mode only_self\|scheduled\|public]` | 自动投稿最新一期 B 站成片、封面、标题、简介与章节时间轴（支持 `--schedule "+5h"`、`--dry-run`） |
| `./studio cleanup [--keep-renders 2]` | 清理旧成片渲染、无引用配音缓存并自动轮转超大日志 |
| `./studio ui [--host 127.0.0.1] [--port 8740]` | 前台启动 CueStudio 本地控制台 |
| `./studio demo` | 使用仓库自带样例与定稿离线生成一条演示视频 |
| `./studio draft / render / build` | 使用自备素材单步写稿、渲染或一步出片 |
| `./studio intake / monitor / shortlist` | 多源 RSS 与 X 监测、事件归并与选题导出（详见 [NEWS_INTAKE.md](NEWS_INTAKE.md)） |

### 科普动画命令行（`.venv/bin/python -m explainer.cli`）

| 命令 | 说明 |
| :--- | :--- |
| `.venv/bin/python -m explainer.cli plan "<提示词>" [--duration 240] [--provider volc\|mlx] [--auto-build]` | 一句话由 AI 导演编排剧集 JSON，可选立即渲染成片 |
| `.venv/bin/python -m explainer.cli check <script.json> [--json]` | 静态预检剧本结构、触发词、组件 Props 与英文读音表 |
| `.venv/bin/python -m explainer.cli audition <script.json> [--provider volc\|mlx] [--speakers ...]` | 生成多音色对比试听 WAV |
| `.venv/bin/python -m explainer.cli build <script.json> [--scene ...] [--force] [--verify-frames]` | 配音、词级对齐、增量 Remotion 渲染与响度母带合成（支持单分镜快速预览与关键帧抽检） |
| `.venv/bin/python -m explainer.cli publish-bilibili <script.json> [--publish-mode only_self\|scheduled\|public] [--dry-run]` | 一键将科普成片、封面与章节时间轴投稿至 B 站 |

运行 `./studio --help`、`.venv/bin/python -m explainer.cli --help` 或各子命令 `--help` 查看全部参数。

</details>

<details>
<summary>B 站投稿、YouTube 上传和每日定时制作</summary>

### B 站自动投稿

支持在 Web UI 内全流程完成安装、扫码登录与投稿，也支持命令行执行：

```sh
./studio bilibili install               # 下载独立 biliup 二进制至 .tools/bin/biliup
./studio bilibili login                 # 扫码或短信登录，凭据隔离保存在 .cache/bilibili/cookies.json
./studio bilibili status                # 查看工具版本、登录态与默认分区配置

./studio publish --dry-run              # 预览提交标题、简介、标签与完整命令行（不上传）
./studio publish                        # 默认以「仅自己可见」+ web 提交接口推送至 B 站
./studio publish --mode scheduled --schedule "+5h"   # 定时发布（需晚于当前至少 4 小时，不超过 15 天）
./studio publish --mode public          # 立即公开投稿
```

- 默认使用 `submit=web` 与 `only_self`（仅自己可见），方便核对 AI 生成自主声明后再公开；投稿回执记录在 `.editor/publishes/bilibili.json`，防止重复投稿同一渲染版本。

### YouTube 私密上传

首次配置需要自己的 Google Cloud 项目。启用 **YouTube Data API v3**，配置 Google OAuth 同意页面，然后创建类型为 **Web 应用**的 OAuth 客户端。若应用处于「测试」状态，把负责上传的 Google 账号添加为测试用户；测试模式的授权会过期，届时可从上传面板断开后重新连接。

1. 在客户端的「已获授权的重定向 URI」中添加 `http://127.0.0.1:8740/api/youtube/oauth/callback`。如果使用其他端口或通过 HTTPS 访问，配置实际地址，确保浏览器访问地址、回调 URI 的协议、主机、端口完全一致。
2. 在工作台的 `.env` 中填写 `STUDIO_YOUTUBE_CLIENT_ID` 和 `STUDIO_YOUTUBE_CLIENT_SECRET`，重启工作台。非默认地址再设置 `STUDIO_YOUTUBE_REDIRECT_URI`。Docker Compose 可直接读取宿主机 `.env` 中这三项；不要提交这些凭据。
3. 在「出片与发布」选择当前的 **YouTube 成片**，点击「上传到 YouTube」。首次按提示连接有 YouTube 频道的 Google 账号，在 Google 授权页选择要上传的频道。回到上传面板确认标题，再点「上传为私密视频」。
4. 工作台提交英文 MP4、标题、简介和标签，符合格式的章节会附在简介内，并尝试上传 JPG 封面。在任务中心查看进度，完成后可从回执打开 YouTube Studio 检查视频、受众和内容披露；独立 SRT 仍可从工作台下载，在 YouTube Studio 单独上传。工作台不会自动公开或定时发布 YouTube 视频。

授权保存在本机缓存（默认 `.cache/youtube/oauth.json`），供该工作台的所有栏目共用。上传失败可在任务中心重试，后台会尝试续传原会话；同一成片版本有回执时不会再上传。如提示无法确认最后一段是否收到，请先到 YouTube Studio 核对。不要将没有内置鉴权的工作台直接暴露到公网。

### 每日定时制作（macOS `launchd`）

```sh
./studio-schedule.sh install --hour 9 --minute 30 --mode prepare                      # 每天 09:30 自动备好 AI 日报待审
./studio-schedule.sh install --channel hardtech --hour 10 --minute 00 --mode prepare  # 每天 10:00 自动备好硬核科技频道
./studio-schedule.sh install --hour 9 --minute 30 --mode daily                        # 或每天 09:30 全自动产出三平台成片
./studio-schedule.sh status / run-now / uninstall                                     # 状态查看 / 立即执行 / 卸载
```

> `./studio` 启动包装器会自动将 Playwright、Hugging Face 与临时文件全部隔离在 `STUDIO_CACHE_DIR`（默认 `.cache/`）；可在 Web UI **「环境与维护」** 一键开关定时任务、复制 Linux Cron 或清理历史缓存。

</details>

<details>
<summary>节目设置、输出目录结构与进阶玩法（自备素材 / 多信源 / 声音专题）</summary>

### 节目与模型默认配置

- **主播配音与参考音色**：默认 `mlx` 引擎使用 `STUDIO_ZH_TTS_MODEL`（`Qwen3-TTS-12Hz-1.7B-Base-8bit`）+ `STUDIO_ZH_REF_AUDIO`（仓库内置演示测试参考音频 `assets/serena-reference.wav`；公开发布频道时建议在「环境与维护 → TTS 与本地模型」上传个人或已授权的参考音频并填写匹配参考文本）；英文使用 `STUDIO_EN_TTS_MODEL`。跨平台或非 Apple Silicon 机器可切换为 `edge` / `openai` / `http`。
- **字幕对齐**：本机已缓存 `mlx-community/Qwen3-ForcedAligner-0.6B-8bit` 时精确对齐时间戳，否则按音频时长与文本比例切分。
- **开场、收尾与声音**：开场自动报所选期号日期，可自定义开场白、结束语、语速、翻书转场音与柔和 BGM（放入 `assets/bgm.wav` 可替换背景音乐）。

### 输出目录结构

```text
output/hex2077/
├── .program-settings.json         # 节目声音与包装设置
├── .audio/                        # 按语言、音色和台词缓存配音
├── .tasks/history.sqlite3         # 任务中心与持久化队列
└── <YYYY-MM-DD>/<期号版本>/
    ├── brief.json                 # 共享素材和来源链接
    ├── screens/                   # 原文截图及日报摘录
    ├── script.json                # 中文稿
    ├── script.en.json             # 英文稿（首次制作 YouTube 时可自动补写）
    └── .editor/
        ├── scripts/               # 审定稿件与播报计划快照
        └── renders/
            ├── latest.json        # B 站成片指针
            ├── latest.en.json     # YouTube 成片指针
            ├── latest.douyin.json # 抖音成片指针
            └── <渲染版本>/        # video.mp4、captions.srt、cover.jpg、章节与质检结果
```

### 自备素材、多信源与声音专题

- **大模型榜单周报（`leaderboards` 频道）**：内置 6 大公开数据源（**OpenRouter** 周调用量与热门 Agent 应用、**Artificial Analysis** 智力/单价/吞吐、**LMArena** Text/WebDev/Agent CC BY 4.0 Parquet、**LiveBench 2.0**、**SWE-bench** Verified/Multilingual、**Hugging Face** 开源热榜），默认零 Key 抓取并归档周度快照至 `output/leaderboards/weekly/<YYYY-Www>.json`；支持直接生成含动态排行榜、双榜反差 PK、对数性价比四象限与 2×2 抄作业网格的 B 站成片（`./studio leaderboards video --fetch --target bilibili`），也可在 Web 控制台「AI 大模型周榜」频道直接一键抓榜并审阅出片。
- **自备素材与定稿**：参考 [素材示例](examples/brief.json) 与 [分镜说明](examples/briefing-2026-12-03/format.md)，直接运行 `./studio build examples/daily-2026-12-03/edition.json`。
- **多来源监测**：使用 `intake`、`monitor`、`shortlist` 订阅 RSS、归并同一事件并按需接入 X 凭据，详见 [NEWS_INTAKE.md](NEWS_INTAKE.md)。
- **声音专题路线**：支持逐句表演提示、句末留白与参考音色克隆（`--voice`），参考 [专题素材](examples/voice-report/brief.json) 与 [专题分镜稿](examples/voice-report/script.json)。

</details>

<details>
<summary>测试与前端开发</summary>

```sh
# 后端 CLI & 单元测试
./studio --help >/dev/null
PY="${STUDIO_PYTHON:-$([ -x .venv/bin/python ] && echo .venv/bin/python || echo ../OpenVividDub/.venv/bin/python)}"
RUFF="${OPENVIVIDDUB_DIR:-../OpenVividDub}/.venv/bin/ruff"
[ -x .venv/bin/ruff ] && RUFF=".venv/bin/ruff"
TMPDIR="$PWD/.cache/tmp" "$PY" -m pytest
"$RUFF" check .

# React Web 控制台开发与构建
npm --prefix web run dev       # 本地热更新开发服务器 (http://127.0.0.1:5173, 代理 /api & /media 到 8740)
npm --prefix web run typecheck # TypeScript 类型检查
npm --prefix web run build     # 构建静态产物至 editor_ui/dist/
node --check hex_evidence.cjs
```

</details>

---

## 相关文档与致谢

- **文档**：[三平台出片技术方案与 UI 设计](docs/delivery-design.md) · [资讯采集与 X 接入说明](NEWS_INTAKE.md) · [更新日志](CHANGELOG.md)
- **日报数据源**：感谢 **justlovemaki 和 Hextra-AI-Insight-Daily 的贡献者** 持续整理并开源「何夕 2077」AI 日报（[Hextra-AI-Insight-Daily](https://github.com/justlovemaki/Hextra-AI-Insight-Daily) · [何夕 2077 日报](https://hex2077.dev/)）
- **开源项目与素材**：
  - [OpenVividDub](https://github.com/mistbit/OpenVividDub)（本地音视频处理工具链）
  - [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) & [mlx-audio](https://github.com/Blaizzy/mlx-audio)（Apple Silicon 本地语音合成与字幕对齐）
  - [Kenney RPG Sound Effects](https://opengameart.org/content/50-rpg-sound-effects)（`bookFlip2` 翻书转场音效，CC0）

---

## 参与与交流

欢迎 PR，也欢迎加群交流。修 bug、补文档、加频道数据源、改进出片效果或贡献新的制片工坊都可以直接开 [Pull Request](https://github.com/mistbit/cuestudio/pulls)；使用上的问题、功能想法，或改动较大想先对一下方案，进群聊就行。如果 CueStudio 对你有帮助，也欢迎点亮右上角 **Star** 支持我们！

- **QQ 交流群**：`1019170429`（mistbit-ai 技术交流，扫码加入）
- **邮箱**：[sherlock.yin1994@gmail.com](mailto:sherlock.yin1994@gmail.com)
- **QQ**：546253846

<p align="left">
  <img src="docs/qq-group-qr.jpg" width="240" alt="mistbit-ai 技术交流 QQ 群二维码（群号 1019170429）" />
</p>
