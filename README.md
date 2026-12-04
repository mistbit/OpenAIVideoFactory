# OpenAIVideoFactory

专为 Apple Silicon Mac 打造的 **中文 AI 日报视频自动化生产工作台**。

从每日 AI 资讯抓取、原文取证截图、口语化撰稿、本地 Qwen3-TTS 语音合成、Apple 硬件加速渲染（16:9 横屏 / 9:16 竖屏），到一键生成爆款发布标题、双平台简介与章节时间轴，全流程在本地闭环完成。

![本地 AI 新闻编辑室：左侧栏目搜索与选题队列，右侧支持画面标题编辑、口播稿修改、Serena 波形试听与来源证据核对](docs/editor.png)

*上图为 2026 年 12 月 3 日实跑期号：5 个栏目、20 条资讯、成片 4 分 19 秒（实际时长随当日选题、语速和录音自动决定）。*

![成片预览与爆款发布标题简介生成：一键生成 5 种风格标题、B站/YouTube 详细简介、短视频精简简介与话题标签](docs/publish.png)

---

## 核心特性

- **全链路日报流水线**：按北京时间自动抓取「何夕 2077」当期全部栏目与来源链接 → Magpie 撰写自然中文口播稿 → Playwright + Chrome 截取原文证据（不可访问时自动降级为日报摘录并标注）→ 本地 MLX Qwen3-TTS 配音 → FFmpeg 合成并自动解码校验。
- **本地编辑室工作台**：
  - 逐条审稿、修改**画面标题**与**口播正文**、实时波形试听、核对原文证据大图。
  - 支持**上下调整播报顺序**、**跳过/恢复单条选题**、**单条重配**与**批量补齐配音**。
  - 内置**任务中心**（查看排队顺序、实时阶段进度、失败原因、一键取消运行中任务）与**制作环境**（在线检测与热更新模型/编码/超时等配置）。
- **播报与视听优化**：
  - **自然口播清洗**：自动将英文缩写、单位与数字转为更顺口的中文读法，支持 **0.85x–1.25x 语速调节**、**动态开场钩子**（从当日头条自动提炼）与**栏目过场衔接卡**。
  - **双版式成片**：支持 **16:9 横屏（1920 × 1080，B站 / YouTube）** 与 **9:16 竖屏（1080 × 1920，视频号 / 抖音 / 小红书）**，25 fps H.264 / AAC。
  - **画面与音频增强**：关键数字/指标高亮徽章、中英文混排自动留白、标点与断句字幕优化、丝滑叠化转场、翻书转场音效、柔和背景音乐与**人声自动闪避（BGM Ducking）**。
- **中英双语全链路（含 YouTube 英文版）**：
  - 同一期素材与原文截图一键复用，支持在编辑室顶部自由切换 **中文版** 与 **English · YouTube**。
  - 英文版由 Magpie 改写为地道美式科技口播，内置 **Qwen3-TTS CustomVoice** 本地英文主播（`Ryan` / `Aiden` / `Serena` / `Vivian`）、`Helvetica Neue` 英文排版、英文 ForcedAligner 字幕对齐，以及 YouTube 英文标题、简介、章节时间轴与 SEO 标签生成。
- **单条爆点短视频切分（抖音 / 视频号 / 小红书 / YouTube Shorts）**：
  - 支持 **AI 爆点选题推荐**（自动评估最具讨论度与传播力的单条话题），将单条新闻改写为高完播 **4 段结构**（`开场钩子 → 核心事实 → 深度影响 → 互动讨论`，约 35–50 秒）。
  - 9:16 竖屏自动预留底部安全区（避开抖音/视频号/Shorts 底部 UI 遮挡），结合原文证据图与 Apple 风格三要点卡片交替呈现，同步生成短视频标题、文案与话题标签。
- **爆款发布标题与双平台简介**：
  - 基于当期有效选题一键生成 5 种高点击率标题风格（`数字冲击`、`头条合集`、`悬念反差`、`极客聚焦`、`短平快`），支持自定义风格偏好与「换一批」。
  - 同时生成 **详细版简介（B站 / YouTube，复制完整文案时自动拼接全片章节时间轴）** 与 **精简版简介（视频号 / 抖音 / 小红书）**，支持在线编辑保存；选定主标题后，下载的 MP4 与 SRT 文件名自动同步。
- **高性能与存储隔离**：
  - Apple Silicon `h264_videotoolbox` 硬件加速编码 + 零拷贝帧管线 + 常驻预热 TTS Worker。
  - Playwright 浏览器配置、Hugging Face 模型权重、npm 缓存与临时文件全部隔离在项目及 `OpenVividDub` 目录内，适合外置 SSD 部署，不占用系统盘空间。

---

## 快速开始

### 1. 环境准备

需要一台 **Apple Silicon Mac**、**Python 3.12** 和 **Google Chrome**。本项目复用 [OpenVividDub](https://github.com/mistbit/OpenVividDub) 的 Python 环境与本地音视频工具，推荐将两个仓库放在同一父目录（或外置磁盘目录）下：

```sh
brew install uv ffmpeg-full node
brew install --cask google-chrome

git clone https://github.com/mistbit/OpenVividDub.git
git clone https://github.com/mistbit/OpenAIVideoFactory.git

cd OpenVividDub
uv sync --frozen --python 3.12 --extra dub-local --extra translate --extra ui --extra eval --extra erase
uv pip install --python .venv/bin/python Pillow

cd ../OpenAIVideoFactory
cp -n .env.example .env
```

> 若两个仓库不在同一父目录，可将环境变量 `OPENVIVIDDUB_DIR` 指向 `OpenVividDub` 目录，或将 `FACTORY_PYTHON` 指向已安装依赖的 Python 解释器路径。

### 2. 配置 `.env`

编辑项目根目录的 `.env`（参考 [`.env.example`](.env.example)），至少填写 `MAGPIE_API_KEY`：

| 变量名 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `MAGPIE_API_KEY` | *(必填)* | 写稿与标题/简介生成所用 OpenAI 兼容网关密钥 |
| `MAGPIE_BASE_URL` | `https://magpie.5111online.uk/v1` | OpenAI 兼容 API 地址 |
| `MAGPIE_MODEL` | `river/deepseek-ai/DeepSeek-V4.1-Flash-1017` | 写稿与发布文案模型名称 |
| `MAGPIE_REASONING_EFFORT` | `low` | 推理强度（`low` / `medium` / `off`） |
| `FACTORY_VIDEO_ENCODER` | `auto` | 视频编码器（`auto` 优先 `h264_videotoolbox`，可选 `libx264`） |
| `FACTORY_WORKER_IDLE_SECONDS` | `240` | 后台 TTS Worker 空闲保活秒数（`0` 表示用完即退） |
| `FACTORY_CAPTURE_TIMEOUT_MS` | `12000` | 单页证据截图超时时间（毫秒） |
| `FACTORY_CAPTURE_SKIP_HOSTS` | *(空)* | 跳过截图的逗号分隔域名列表 |
| `HTTP_PROXY` / `HTTPS_PROXY` | *(空)* | 可选网络代理，启动脚本会自动透传 |

> 日报模式直接读取「何夕 2077」收录的原文与 X 线索，无需配置 X API。如仅预览当日选题，无需 Key 即可运行 `./factory hex --topics-only`。

### 3. 启动本地编辑室

使用内置启停管理脚本一键后台启动并在浏览器打开：

```sh
./factory-ui.sh start --open
```

访问 [http://127.0.0.1:8740/](http://127.0.0.1:8740/)：
1. **一键全自动**：点击右上角 **开始今日流水线**，在 **任务中心** 查看实时进度直至成片。
2. **先审稿再合成**：在期号菜单选择 **载入日报** → 在 **编辑台** 修改画面标题、口播稿、调序或重配音 → 点击 **合成整期**。
3. **发布准备**：切到 **成片预览**，点击 **生成标题与简介**，选择主标题（下载 MP4 / SRT 文件名自动同步），一键复制带章节时间轴的完整发布文案。

---

## 服务管理（`./factory-ui.sh`）

| 命令 | 说明 |
| :--- | :--- |
| `./factory-ui.sh start [--open]` | 后台启动编辑室（默认端口 `8740`），自动执行健康检查 |
| `./factory-ui.sh stop [--all]` | 优雅停止编辑室；加 `--all` 一并停止后台常驻任务 Worker |
| `./factory-ui.sh restart [--all]` | 重启编辑室；加 `--all` 同时重启/释放常驻 Worker |
| `./factory-ui.sh status` | 查看编辑室与后台任务 Worker 的运行状态、PID、访问地址与日志路径 |
| `./factory-ui.sh logs [-f] [--worker]` | 查看最近服务日志（`-f` 实时追踪，`--worker` 查看制作任务日志） |
| `./factory-ui.sh open` | 在浏览器打开编辑室（若服务未启动会自动先启动） |
| `./factory-ui.sh doctor` | 诊断 Python 环境、端口占用与服务健康状态 |

可选参数：`-p / --port <端口>`（或环境变量 `FACTORY_UI_PORT`）、`--output-dir <输出目录>`。也可运行 `./factory ui` 在前台启动。

---

## 节目设置与本地模型

编辑室右上角 **节目设置** 与命令行共用输出根目录的 `.program-settings.json`，修改保存后对后续整期任务生效：

| 模块 | 默认配置与说明 |
| :--- | :--- |
| **写稿与文案** | 使用 `.env`（或「制作环境」面板热更新）中配置的 OpenAI 兼容模型；选题抓取、已定稿配音与视频合成可完全离线运行。 |
| **主播配音** | 中文版使用 `mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit` + `assets/serena-reference.wav` 合成女声 Serena；英文版使用 `mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit`（支持 `Ryan` / `Aiden` / `Serena` / `Vivian`），按语言和音色独立缓存。 |
| **字幕对齐** | 如本机已缓存 `mlx-community/Qwen3-ForcedAligner-0.6B-8bit`，中英文均按模型精确对齐时间戳；否则按音频时长与文本比例切分。 |
| **开场与收尾** | 支持中英文独立配置开场白与结束语（留空可跳过），并支持**动态开场钩子**与**栏目过场卡**。 |
| **画面与声音** | 支持 **16:9 / 9:16** 版式切换、**0.85x–1.25x** 语速调节、翻书转场音（默认 50%）与柔和 BGM（支持自动人声闪避；放入 `assets/bgm.wav` 可替换为自定义背景音乐）。 |

---

## 命令行参考（`./factory`）

| 命令 | 说明 |
| :--- | :--- |
| `./factory hex [--lang zh\|en\|both]` | 完整执行今日「何夕 2077」日报流水线直至校验成片（`--lang en` 生成 YouTube 英文版，`--lang both` 生成中英双版） |
| `./factory hex --topics-only` | 仅抓取今日全部选题、栏目与来源链接 |
| `./factory hex --date 2026-12-03 --prepare` | 仅准备指定日期的口播稿与证据截图，方便在编辑室人工审改 |
| `./factory clip [--story ID \| --pick N] [--lang zh\|en\|both] [--aspect 9:16\|16:9]` | 单条爆点短视频切分（抖音 / 视频号 / 小红书 / YouTube Shorts），支持 AI 自动挑爆点或指定条目，`--prepare` 仅出脚本 |
| `./factory titles [--lang zh\|en] [--style "..."]` | 为最新一期（或指定期号目录）生成 5 个高点击率中文或 YouTube 英文标题、双版本简介与标签 |
| `./factory cleanup [--keep-renders 2]` | 清理旧成片渲染、无引用配音缓存并自动轮转超大日志 |
| `./factory ui [--port 8740]` | 前台启动本地编辑室 |
| `./factory demo` | 使用仓库自带样例与定稿离线生成一条演示视频 |
| `./factory draft <素材.json> -o <稿件.json>` | 根据自备素材单独生成口播稿 |
| `./factory render <素材.json> <稿件.json>` | 根据已审定稿件直接配音并合成成片 |
| `./factory build <素材.json>` | 从自备素材一步完成写稿与视频合成 |
| `./factory intake` / `monitor` / `shortlist` | 多源 RSS 与 X 监测、事件归并与选题导出（详见 [NEWS_INTAKE.md](NEWS_INTAKE.md)） |

运行 `./factory --help` 或 `./factory <子命令> --help` 查看全部参数。

---

## 定时自动化与磁盘维护

### 每日定时制作（macOS `launchd`）

通过 [`./factory-schedule.sh`](factory-schedule.sh) 注册系统级每日定时任务：

```sh
./factory-schedule.sh install --hour 9 --minute 30 --mode prepare  # 每天 09:30 自动备好稿件与截图待审
./factory-schedule.sh install --hour 9 --minute 30 --mode daily    # 或每天 09:30 全自动产出成片
./factory-schedule.sh status                                       # 查看定时任务状态
./factory-schedule.sh run-now                                      # 立即触发执行一次
./factory-schedule.sh uninstall                                    # 卸载定时任务
```

### 自动清理与缓存隔离

- `./factory` 启动包装器会自动将 Playwright、Hugging Face、uv、pip、npm 与临时目录全部定向到项目 `.cache/` 与 `OpenVividDub/.cache/`，避免写入 `~/Library/Caches` 或 `/tmp`。
- 定期执行 `./factory cleanup`（或在编辑室「制作环境」面板点击一键清理），即可回收历史重复渲染与过期音频缓存。

---

## 输出目录结构

```text
output/hex2077/
├── .program-settings.json          # 全局节目包装设置（横竖屏、语速、BGM、开场白等）
├── .tasks/history.sqlite3          # 任务中心历史与队列数据库
└── <YYYY-MM-DD>/<期号版本>/
    ├── brief.json                  # 当期全量选题与来源链接
    ├── script.json                 # 口播稿件
    ├── watch.html                  # 本地章节回看与证据核对页
    ├── video.mp4                   # 最终成片（H.264 / AAC）
    ├── captions.srt                # 对齐字幕文件
    ├── sources.txt                 # 带时间点的来源清单
    └── .editor/
        ├── titles.json             # 生成的 5 个发布标题、双版本简介与标签
        └── renders/<渲染哈希>/     # 编辑室重渲染的历史成片版本
```

---

## 自备素材、多信源与声音专题

- **自备素材与定稿**：可参考 [素材示例](examples/brief.json) 与 [成片分镜与剪辑说明](examples/briefing-2026-12-03/format.md)，直接运行 `./factory build examples/daily-2026-12-03/edition.json` 体验完整构建。
- **多来源监测**：使用 `intake`、`monitor`、`shortlist` 订阅 RSS、归并同一事件并按需接入 X 凭据，详见 [资讯采集与 X 接入说明](NEWS_INTAKE.md)。
- **声音专题路线**：支持逐句表演提示、句末留白与参考音色克隆（`--voice`），默认使用 Qwen3-TTS CustomVoice 的 Vivian。参考 [专题素材](examples/voice-report/brief.json) 与 [专题分镜稿](examples/voice-report/script.json)。

---

## 测试与开发

```sh
# 运行全部单元测试
./factory --help >/dev/null
TMPDIR="$PWD/.cache/tmp" "${FACTORY_PYTHON:-../OpenVividDub/.venv/bin/python}" -m unittest discover -s tests -v

# 静态语法检查
node --check editor_ui/studio.js
"${OPENVIVIDDUB_DIR:-../OpenVividDub}/.venv/bin/ruff" check --select F .
```

---

## 致谢

- 感谢 **justlovemaki 和 Hextra-AI-Insight-Daily 的贡献者** 持续整理并开源「何夕 2077」AI 日报，本项目默认流水线基于其每日精选构建并在每期回看页完整保留原文链接：[Hextra-AI-Insight-Daily](https://github.com/justlovemaki/Hextra-AI-Insight-Daily) · [何夕 2077 日报](https://hex2077.dev/)
- 感谢以下优秀开源项目与素材：
  - [OpenVividDub](https://github.com/mistbit/OpenVividDub)（本地音视频处理工具链）
  - [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) & [mlx-audio](https://github.com/Blaizzy/mlx-audio)（Apple Silicon 本地语音合成与字幕对齐）
  - [Kenney RPG Sound Effects](https://opengameart.org/content/50-rpg-sound-effects)（`bookFlip2` 翻书转场音效，CC0）
