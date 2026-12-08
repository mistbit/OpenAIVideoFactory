<p align="left">
  <img src="editor_ui/logo.svg" width="52" height="52" alt="News Video Studio Logo" />
</p>

# News Video Studio

在 Apple Silicon Mac 上，把同一期 AI 日报制作成三个可下载的视频版本。

| 平台 | 内容 | 规格 |
| :--- | :--- | :--- |
| **B 站** | 完整中文日报 | 16:9 · 1920 × 1080 |
| **YouTube** | 完整英文日报，独立英文稿、配音和字幕 | 16:9 · 1920 × 1080 |
| **抖音** | 中文竖屏快讯，取中文审稿顺序中前 3 条未跳过的新闻 | 9:16 · 1080 × 1920 |

三版共用选题、原文和证据截图；B 站和抖音复用中文配音。各版依次播报本期日期、审定顺序的新闻和结束语。抖音在首末条新闻画面上播报开场和收尾，不另插包装卡、不裁切横屏视频或截断口播。默认仅本地制作；如需投稿，支持通过本机 `biliup` 按需一键推送至 B 站。

详见[三平台出片技术方案与 UI 设计](docs/delivery-design.md)。

## 快速开始

### 1. 环境准备

需要一台 **Apple Silicon Mac**、**Python 3.12** 和 **Google Chrome**。本项目复用 [OpenVividDub](https://github.com/mistbit/OpenVividDub) 的 Python 环境与本地音视频工具，推荐将两个仓库放在同一父目录（或外置磁盘目录）下：

```sh
brew install uv ffmpeg-full node
brew install --cask google-chrome

git clone https://github.com/mistbit/OpenVividDub.git
git clone https://github.com/mistbit/news-video-studio.git

cd OpenVividDub
uv sync --frozen --python 3.12 --extra dub-local --extra translate --extra ui --extra eval --extra erase
uv pip install --python .venv/bin/python Pillow

cd ../news-video-studio
cp -n .env.example .env
```

> 若两个仓库不在同一父目录，可将环境变量 `OPENVIVIDDUB_DIR` 指向 `OpenVividDub` 目录，或将 `STUDIO_PYTHON` 指向已安装依赖的 Python 解释器路径。

### 2. 配置 `.env`

编辑项目根目录的 `.env`（参考 [`.env.example`](.env.example)），至少填写 `MAGPIE_API_KEY`：

| 变量名 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `MAGPIE_API_KEY` | *(必填)* | 写稿与标题/简介生成所用 OpenAI 兼容网关密钥 |
| `MAGPIE_BASE_URL` | `https://magpie.5111online.uk/v1` | OpenAI 兼容 API 地址 |
| `MAGPIE_MODEL` | `river/deepseek-ai/DeepSeek-V4.1-Flash-1017` | 写稿与发布文案模型名称 |
| `MAGPIE_REASONING_EFFORT` | `low` | 推理强度（`low` / `medium` / `off`） |
| `STUDIO_VIDEO_ENCODER` | `auto` | 视频编码器（`auto` 优先 `h264_videotoolbox`，可选 `libx264`） |
| `STUDIO_WORKER_IDLE_SECONDS` | `240` | 后台 TTS Worker 空闲保活秒数（`0` 表示用完即退） |
| `STUDIO_CAPTURE_TIMEOUT_MS` | `12000` | 单页证据截图超时时间（毫秒） |
| `STUDIO_CAPTURE_SKIP_HOSTS` | *(空)* | 跳过截图的逗号分隔域名列表 |
| `HTTP_PROXY` / `HTTPS_PROXY` | *(空)* | 可选网络代理，启动脚本会自动透传 |

> 日报模式直接读取「何夕 2077」收录的原文与 X 线索，无需配置 X API。如仅预览当日选题，无需 Key 即可运行 `./studio hex --topics-only`。

### 3. 启动本地编辑室

使用内置启停管理脚本一键后台启动并在浏览器打开：

```sh
./studio-ui.sh start --open
```

访问 [http://127.0.0.1:8740/](http://127.0.0.1:8740/)：
1. **直接制作**：点击「制作成片」，选择期号日期，勾选要出片的平台（默认三版全选）。任务中心按平台显示进度和失败原因。
2. **先审稿**：用「选择期号」中的「载入日报」准备素材；在审稿台修改中文或英文标题、口播、顺序或跳过项，保存后再制作。调整中文播报顺序也会更新抖音版的收录范围。
3. **查看并下载**：在出片台切换平台，预览和下载对应成片、字幕与封面。可为 B 站、YouTube 生成标题和简介；抖音提供从实际播报内容生成的发布文案。

---

## 服务管理（`./studio-ui.sh`）

| 命令 | 说明 |
| :--- | :--- |
| `./studio-ui.sh start [--open]` | 后台启动编辑室（默认端口 `8740`），自动执行健康检查 |
| `./studio-ui.sh stop [--all]` | 优雅停止编辑室；加 `--all` 一并停止后台常驻任务 Worker |
| `./studio-ui.sh restart [--all]` | 重启编辑室；加 `--all` 同时重启/释放常驻 Worker |
| `./studio-ui.sh status` | 查看编辑室与后台任务 Worker 的运行状态、PID、访问地址与日志路径 |
| `./studio-ui.sh logs [-f] [--worker]` | 查看最近服务日志（`-f` 实时追踪，`--worker` 查看制作任务日志） |
| `./studio-ui.sh open` | 在浏览器打开编辑室（若服务未启动会自动先启动） |
| `./studio-ui.sh doctor` | 诊断 Python 环境、端口占用与服务健康状态 |

可选参数：`-p / --port <端口>`（或环境变量 `STUDIO_UI_PORT`）、`--output-dir <输出目录>`。也可运行 `./studio ui` 在前台启动。

---

## 节目设置与本地模型

编辑室右上角 **节目设置** 与命令行共用输出根目录的 `.program-settings.json`，修改保存后对后续整期任务生效：

| 模块 | 默认配置与说明 |
| :--- | :--- |
| **写稿与文案** | 使用 `.env`（或「制作环境」面板热更新）中配置的 OpenAI 兼容模型；配音与渲染可使用已缓存模型和已审定稿件在本机完成。 |
| **主播配音** | 中文版使用 `mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit` + `assets/serena-reference.wav` 合成女声 Serena；英文版使用 `mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit`（支持 `Ryan` / `Aiden` / `Serena` / `Vivian`），按语言和音色独立缓存。 |
| **字幕对齐** | 如本机已缓存 `mlx-community/Qwen3-ForcedAligner-0.6B-8bit`，中英文均按模型精确对齐时间戳；否则按音频时长与文本比例切分。 |
| **开场与收尾** | 开场自动报所选期号的年、月、日（重做旧期也使用该期日期）。节目设置可自定义日期后的开场白和结束语，留空即跳过对应口播。横屏版可选动态导语或栏目过场，竖屏不加这些过场。 |
| **画面与声音** | 画幅由平台固定，可调整语速；横屏版可加翻书转场音，三版均支持柔和 BGM（支持自动人声闪避；放入 `assets/bgm.wav` 可替换为自定义背景音乐）。 |

---

## 命令行参考（`./studio`）

| 命令 | 说明 |
| :--- | :--- |
| `./studio hex` | 完整执行当日何夕 2077 日报流水线，默认生成 B 站、YouTube、抖音三版。 |
| `./studio edition --channel hardtech` | 完整执行当日「硬核科技」频道多源精选流水线（芯片、消费电子、新能源与智驾、机器人航天），输出至 `output/hardtech/`。 |
| `./studio edition --channel dev` | 完整执行当日「开发者资讯」频道多源精选流水线（开源与热门仓库、语言与框架、云原生与基建、开发工具），输出至 `output/dev/`。 |
| `./studio edition --channel auto` | 完整执行当日「汽车资讯」频道多源精选流水线（新车发布与评测、新能源与三电、智驾与座舱、车企与销量），输出至 `output/auto/`。 |
| `./studio edition --channel <id> --topics-only` | 仅采集并编审指定频道（`hardtech` / `dev` / `auto`）今日选题与来源链接（无 Key 时自动走离线均衡挑选）。 |
| `./studio edition --channel <id> --prepare` | 准备指定频道今日中文、英文口播稿及共享证据截图待审。 |
| `./studio hex --target douyin` | 只制作抖音版；用 `--target bilibili` 或 `--target youtube` 指定其余版本，参数可重复。 |
| `./studio hex --topics-only` | 仅抓取今日选题、栏目与来源链接。 |
| `./studio hex --date 2026-12-03 --prepare` | 仅准备指定日期的中文、英文口播稿及共享证据截图。 |
| `./studio titles [--lang zh\|en] [--style "..."]` | 为最新一期（或指定期号目录）生成 B 站中文或 YouTube 英文发布文案。 |
| `./studio bilibili install\|login\|status\|renew\|seasons` | 安装隔离在 `.tools/bin/` 的 `biliup`、扫码登录 B 站、查看或续期凭据及合集列表。 |
| `./studio publish [--channel <id>] [--mode only_self\|scheduled\|public]` | 将最新一期（或指定目录）的 B 站成片连同封面、标题、简介与章节时间轴自动投稿至 B 站（支持 `--schedule "+5h"`、`--dry-run`）。 |
| `./studio cleanup [--keep-renders 2]` | 清理旧成片渲染、无引用配音缓存并自动轮转超大日志 |
| `./studio ui [--port 8740]` | 前台启动本地编辑室 |
| `./studio demo` | 使用仓库自带样例与定稿离线生成一条演示视频 |
| `./studio draft <素材.json> -o <稿件.json>` | 根据自备素材单独生成口播稿 |
| `./studio render <素材.json> <稿件.json>` | 根据已审定稿件直接配音并合成成片 |
| `./studio build <素材.json>` | 从自备素材一步完成写稿与视频合成 |
| `./studio intake` / `monitor` / `shortlist` | 多源 RSS 与 X 监测、事件归并与选题导出（详见 [NEWS_INTAKE.md](NEWS_INTAKE.md)） |

运行 `./studio --help` 或 `./studio <子命令> --help` 查看全部参数。

---

## B 站自动投稿（`biliup`）

项目支持在本地编辑室 Web UI 内全流程完成安装、扫码登录与投稿（无需打开终端），也支持通过命令行执行：

- **Web UI 一站式操作**：在右上角「制作环境」或「出片台 → B 站」点击 **「一键安装 biliup」**、**「浏览器内扫码登录」**、**「拉取合集」** 并点击 **「投稿到 B 站」**（也会在「发布标题与简介」卡片右上角提供快捷投稿按钮）。
- **命令行方式**：

```sh
./studio bilibili install               # 下载独立 biliup 二进制至 .tools/bin/biliup
./studio bilibili login                 # 扫码或短信登录 B 站，凭据隔离保存在 .cache/bilibili/cookies.json
./studio bilibili status                # 查看工具版本、登录态与当前频道默认分区/接口配置

./studio publish --dry-run              # 预览将提交的标题、简介、标签与完整命令行（不上传）
./studio publish                        # 默认以「仅自己可见」+ web 提交接口推送最新一期 B 站成片
./studio publish --mode scheduled --schedule "+5h"   # 定时发布（需晚于当前至少 4 小时，不超过 15 天）
./studio publish --mode public          # 立即公开投稿
```

- **安全与隔离**：`biliup` 可执行文件保存在 `.tools/bin/biliup`，`cookies.json` 保存在 `.cache/bilibili/cookies.json`（均在 `.gitignore` 中，且不会被 `./studio cleanup` 删除）。
- **防误发与风控**：默认使用 `submit=web` 与 `only_self`（仅自己可见）模式，方便在 B 站创作中心核对 AI 生成自主声明或微调后再公开；每次投稿回执记录在对应期号 `.editor/publishes/bilibili.json` 中，防止重复投稿同一渲染版本。

---

## 定时自动化与磁盘维护

### 每日定时制作（macOS `launchd`）

通过 [`./studio-schedule.sh`](studio-schedule.sh) 注册系统级每日定时任务：

```sh
./studio-schedule.sh install --hour 9 --minute 30 --mode prepare                      # 每天 09:30 自动备好 AI 日报稿件与截图待审
./studio-schedule.sh install --channel hardtech --hour 10 --minute 00 --mode prepare  # 每天 10:00 自动备好硬核科技频道稿件与截图
./studio-schedule.sh install --channel dev --hour 10 --minute 15 --mode prepare       # 每天 10:15 自动备好开发者资讯稿件与截图
./studio-schedule.sh install --channel auto --hour 10 --minute 30 --mode prepare      # 每天 10:30 自动备好汽车资讯稿件与截图
./studio-schedule.sh install --hour 9 --minute 30 --mode daily                        # 或每天 09:30 全自动产出 AI 三平台成片
./studio-schedule.sh status                                                           # 查看定时任务状态
./studio-schedule.sh run-now                                                          # 立即触发执行一次
./studio-schedule.sh uninstall                                                        # 卸载定时任务
```

### 自动清理与缓存隔离

- `./studio` 启动包装器会自动将 Playwright、Hugging Face、uv、pip、npm 与临时目录全部定向到项目 `.cache/` 与 `OpenVividDub/.cache/`，避免写入 `~/Library/Caches` 或 `/tmp`。
- 定期执行 `./studio cleanup`（或在编辑室「制作环境」面板点击一键清理），即可回收历史重复渲染与过期音频缓存。

---

## 输出目录结构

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

---

## 自备素材、多信源与声音专题

- **自备素材与定稿**：可参考 [素材示例](examples/brief.json) 与 [成片分镜与剪辑说明](examples/briefing-2026-12-03/format.md)，直接运行 `./studio build examples/daily-2026-12-03/edition.json` 体验完整构建。
- **多来源监测**：使用 `intake`、`monitor`、`shortlist` 订阅 RSS、归并同一事件并按需接入 X 凭据，详见 [资讯采集与 X 接入说明](NEWS_INTAKE.md)。
- **声音专题路线**：支持逐句表演提示、句末留白与参考音色克隆（`--voice`），默认使用 Qwen3-TTS CustomVoice 的 Vivian。参考 [专题素材](examples/voice-report/brief.json) 与 [专题分镜稿](examples/voice-report/script.json)。

---

## 测试与开发

```sh
# 运行全部单元测试
./studio --help >/dev/null
TMPDIR="$PWD/.cache/tmp" "${STUDIO_PYTHON:-../OpenVividDub/.venv/bin/python}" -m unittest discover -s tests -v

# 静态语法检查
node --check editor_ui/studio.js
"${OPENVIVIDDUB_DIR:-../OpenVividDub}/.venv/bin/ruff" check --select F .
```

---

## 致谢

- 感谢 **justlovemaki 和 Hextra-AI-Insight-Daily 的贡献者** 持续整理并开源「何夕 2077」AI 日报，本项目默认流水线基于其每日精选构建并在审稿台和来源清单保留原文链接：[Hextra-AI-Insight-Daily](https://github.com/justlovemaki/Hextra-AI-Insight-Daily) · [何夕 2077 日报](https://hex2077.dev/)
- 感谢以下优秀开源项目与素材：
  - [OpenVividDub](https://github.com/mistbit/OpenVividDub)（本地音视频处理工具链）
  - [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) & [mlx-audio](https://github.com/Blaizzy/mlx-audio)（Apple Silicon 本地语音合成与字幕对齐）
  - [Kenney RPG Sound Effects](https://opengameart.org/content/50-rpg-sound-effects)（`bookFlip2` 翻书转场音效，CC0）
