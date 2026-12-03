# OpenAIVideoFactory

在 Apple Silicon Mac 上，把一天的 AI 新闻做成一档中文视频播报。编辑室按栏目列出当天日报的全部选题。你可以逐条核对原文和截图，修改口播稿、试听女主播 Serena 的配音，然后导出带字幕和章节的 1080p 视频。

![本地 AI 新闻编辑室，左侧列出当期选题，右侧可试听、修改口播稿并查看来源截图](docs/editor.png)

图中是 2026 年 12 月 3 日的一期实跑，共 5 个栏目、20 条资讯，成片 4 分 47 秒。每期长度由当天选题和实际录音决定。

## 一期节目怎么做出来

1. **读取日报。** 按北京时间读取何夕 2077 当期的全部栏目和选题，保留日报引用的 X 原帖、论文和公告等链接。期号采用日报收录日，可确定的原帖发布时间单独记录。
2. **写稿、取证。** Magpie 按选题材料起草中文口播，Playwright 在 Chrome 中截取原文。原页无法读取时，画面使用当期日报的对应摘录，并标记「日报转述」。
3. **编辑、配音。** 编辑台支持逐条审稿、试听和重配。本机 Qwen3-TTS Base 使用同一份 Serena 参考录音生成新闻、开场白和结束语。相邻两条资讯之间播放短促的翻书声。
4. **合成、校验。** 按实际语音时长编排画面、字幕与章节，FFmpeg 导出 1920 × 1080、25 fps 的 H.264 / AAC 视频。程序核对音画时长和章节起点，再完整解码一次。

## 快速开始

准备一台 Apple Silicon Mac 和 Python 3.12。项目复用 OpenVividDub 的 Python 环境和音视频工具。下面的命令将两个仓库放在同一目录。如果已有可用的 OpenVividDub 环境，直接克隆本仓库并配置写稿密钥即可。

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

在 `.env` 中填写自己的 `MAGPIE_API_KEY`。`MAGPIE_BASE_URL` 和 `MAGPIE_MODEL` 决定写稿所用的网关与模型，请按账号可用的配置填写。只想先看选题，可以直接运行 `./factory hex --topics-only`。日报模式从上游已收录的链接读取 X 线索，无需配置 X API。

```sh
./factory ui
```

打开本地编辑室，点击 **开始今日流水线**。在 **任务中心** 可以查看排队顺序、各阶段进度、失败原因和成片。希望先审稿时，选择 **切换期号 → 载入日报**，保存修改后再点 **合成整期**。[打开本地编辑室](http://127.0.0.1:8740/)

### 模型和节目设置

| 项目 | 用法 |
| --- | --- |
| 写稿 | Magpie 使用自己的 API Key。选题抓取、已写好稿件的本地配音和合成可以独立运行。 |
| 正文与首尾配音 | 首次配音会从 Hugging Face 下载 `mlx-community/Qwen3-TTS-12Hz-1.7B-Base-8bit`，之后复用本机权重和录音缓存。 |
| 字幕对齐 | 本机如已缓存 `mlx-community/Qwen3-ForcedAligner-0.6B-8bit`，会用模型对齐短句。否则按录音时长和文本比例定位。 |
| 节目包装 | 在 **节目设置** 里编辑开场白、结束语，或留空跳过。翻书声可试听、关闭或调音量，默认 50%。保存后对新提交的整期任务生效。 |

默认开场白为「每天5分钟，了解最新的AI资讯。」，结束语为「谢谢大家收听，我们明天见。」。当天只有一条新闻时，节目直接进入收尾。编辑室与命令行共享输出根目录中的 `.program-settings.json`。**制作环境** 面板可以查看密钥配置、模型缓存、浏览器和编码工具的状态。

若两个仓库不在同一目录，可将 `OPENVIVIDDUB_DIR` 指向 OpenVividDub 目录，或将 `FACTORY_PYTHON` 指向装好上述依赖的解释器。

## 命令行与输出

| 命令 | 得到什么 |
| --- | --- |
| `./factory hex --topics-only` | 当天全部选题、栏目和来源链接 |
| `./factory hex --date 2026-12-03 --prepare` | 指定日期的稿件与证据截图，可在编辑室继续加工 |
| `./factory hex` | 从当天日报到校验完成的整期视频 |
| `./factory demo` | 用仓库自带的五条新闻和定稿体验成片，使用专题配音路线 |
| `./factory --help` | 查看完整命令和参数 |

命令行日报写入 `output/hex2077/<日期>/<期号版本>/`。`watch.html` 可按章节回看和核对证据，`video.mp4` 是成片，`captions.srt` 是字幕，`sources.txt` 是带时间点的来源清单。在编辑室重新合成的版本位于当期的 `.editor/renders/`，也可从任务详情直接播放或下载。历史任务保存在输出根目录的 `.tasks/history.sqlite3`。

### 自备素材与其他信源

- **已有素材或定稿**可以分步运行 `./factory draft 素材.json -o 稿件.json` 和 `./factory render 素材.json 稿件.json`。也可运行 `./factory build examples/daily-2026-12-03/edition.json`，从在线写稿直接生成视频。素材中的每条新闻包含唯一 ID、来源、原文 URL、主题和事实。[素材示例](examples/brief.json) · [成片分镜与剪辑说明](examples/briefing-2026-12-03/format.md)
- **多来源监测**可通过 `intake`、`monitor` 和 `shortlist` 采集 RSS、归并同一事件，并导出候选。主动搜索 X 时再配置官方或第三方凭据。[资讯采集与 X 接入说明](NEWS_INTAKE.md)
- **声音专题**支持逐句表演提示、句末留白、A/B 盲听和波形对照。专题路线默认使用 Qwen3-TTS CustomVoice 的 Vivian，也可通过 `--voice` 传入参考录音。[专题素材](examples/voice-report/brief.json) · [专题分镜稿](examples/voice-report/script.json)

## 致谢

感谢 **justlovemaki 和 Hextra-AI-Insight-Daily 的贡献者**持续整理和发布「何夕 2077」AI 日报。OpenAIVideoFactory 的默认流水线从当期网页读取栏目、选题和原文线索，再制作中文口播、截图与视频。每期回看页保留当期日报和逐条来源链接，方便观众回到原文。[Hextra-AI-Insight-Daily 项目](https://github.com/justlovemaki/Hextra-AI-Insight-Daily) · [何夕 2077 日报](https://hex2077.dev/)

感谢 OpenVividDub 提供本地音视频工具，Qwen3-TTS 和 mlx-audio 提供 Apple Silicon 上的语音合成。新闻转场采用 Kenney 的 `bookFlip2` 翻书音效（CC0）。[OpenVividDub](https://github.com/mistbit/OpenVividDub) · [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) · [mlx-audio](https://github.com/Blaizzy/mlx-audio) · [Kenney RPG Sound Effects](https://opengameart.org/content/50-rpg-sound-effects)
