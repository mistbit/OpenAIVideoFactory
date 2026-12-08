# AI 新闻从哪里来，以及怎样接入 X

## 三个可复核的做法

| 发布者 | 公开可见的信源和方法 | 对这套日报的启发 |
|---|---|---|
| 橘鸦 AI 早报 | 我检查了 2026 年 12 月 3 日期号的 HTML 链接，去重后有 18 个 X 原帖 ID。按 ID 时间换算，北京时间当天有 5 个，另 13 个早于当天。这统计的是页面可识别的原帖链接。作者没有在该期披露全部后台采集方式。[当期目录](https://daily.juya.uk/issues/2026-12-03/) | 跟着日报找线索，按原帖时间判断是否适合当天播报。 |
| Latent Space 的 AINews | 11 月 27 日那期写明看了 544 个 X 账号、12 个 subreddit，当期没有新增 Discord 来源。当期还交代了一条争议说法因证据不足未做头条。[当期说明](https://latent.space/p/ainews-inside-the-exploding-coding-data-market/) | 区分账号观察名单、社区反响和能写进头条的证据。 |
| 开源 AI 资讯日报 | 公开的 Cloudflare 版分别实现了 Twitter、Reddit、GitHub Trending、Hugging Face Papers、量子位、机器之心等来源适配器。仓库把现在的后端指向 PrismFlowAgent。[来源目录](https://github.com/justlovemaki/CloudFlare-AI-Insight-Daily/tree/main/src/dataSources) · [迁移说明](https://github.com/justlovemaki/CloudFlare-AI-Insight-Daily) | 收产品、代码和论文时各用原生入口，保留各自的日期语义。 |

## 主动监测怎样开通

默认观察 12 个公开账号，包括 @OpenAI、@AnthropicAI、@ClaudeDevs、@Google、@GoogleDeepMind、@GeminiApp、@MistralAI、@QwenLM、@deepseek_ai、@huggingface、@ScaleAILabs 和 @build。可在 Web UI **「制作环境 → 存储与系统」** 或 `.env` 中设置 `STUDIO_X_ACCOUNTS`（逗号分隔账号名）替换全局默认观察名单，也可在命令行传入 `--x-account` 临时指定。监测取账号的原创和引用帖，过滤原生转帖。账号发出的内容先进入候选库，是否属于 AI 新闻仍由编辑判断。

| 选用渠道 | 获取凭据 | 在项目本地 `.env` 填写 |
|---|---|---|
| X 官方 Recent Search | 登录开发者控制台并创建或选中 App，在 App 的 **Keys and Tokens → Bearer Token** 生成并复制。按用量扣除预付 credits，可以设置消费上限。[控制台](https://console.x.com/) · [获取说明](https://docs.x.com/fundamentals/authentication/oauth-2-0/bearer-tokens) · [计费](https://docs.x.com/x-api/getting-started/pricing) | `X_PROVIDER=official` 和 `X_BEARER_TOKEN` |
| TwitterAPI.io Advanced Search | 注册服务商账号，从 Dashboard 复制该服务的 API Key。按其公示价格，读取 1,000 条帖子约 0.15 美元，每次请求最低 0.00015 美元。费用及可用额度以服务商账户为准。[Dashboard](https://twitterapi.io/dashboard) · [高级搜索](https://docs.twitterapi.io/api-reference/endpoint/tweet_advanced_search) · [计费](https://twitterapi.io/pricing) | `X_PROVIDER=twitterapi-io` 和 `TWITTERAPI_IO_KEY` |

配置一种即可。`X_PROVIDER=auto` 优先使用已配置的官方 Token，只有第三方 Key 时用 TwitterAPI.io。每轮只查询选中的服务。手动指定可以用 `--x-provider official` 或 `--x-provider twitterapi-io`。

```sh
./studio monitor --x-pages 1
```

此前每 30 分钟运行的“AI 资讯源与 X 监测”现已暂停。全量节目使用 `./studio hex` 按期读取何夕2077。手动运行上述多源监测命令时，项目按北京时间归档，按服务、日期和观察账号保存分页进度。达到单轮页数上限时，报告 `partial` 并在下轮续页。追平后，下一轮对上次结尾重叠查询两分钟，按帖子 ID 去重。零点后也会尝试补齐前一天已有进度的最后窗口。官方 Recent Search 的回查范围是最近七天。[官方搜索说明](https://docs.x.com/x-api/posts/search/introduction)

## 数据如何进入候选库

- **RSS** 读 OpenAI、Hugging Face、Google DeepMind、Google 和 AWS 的正式订阅，保留带时区的发稿时间、原文链接和摘要。综合订阅按 AI 相关标题筛选。
- **被其他日报引用的 X 帖** 从橘鸦当期目录提取原帖链接，按 X ID 换算发布时间，再从公开的 oEmbed 接口核对原帖 ID、作者及可见正文。正文以省略号结束的预览会标记 `text_may_be_truncated`。相同帖子从多个渠道出现时，保存发现路径及已知引用链接。[X ID 说明](https://docs.x.com/fundamentals/x-ids)
- **主动发现的 X 帖** 由配置的服务在时间窗口内直接搜索观察名单。原帖统一保留 `x.com/账号/status/帖子ID`。未配置密钥时，`monitor` 继续采集公开来源，主动通道记录 `awaiting_credentials`。接口报错、限流和未读完的分页单独记入 `coverage`。

`./studio intake` 只采公开渠道。`./studio intake --x-api` 可用于严格验收主动通道。运行结果写入 `output/intake/news.sqlite3` 及逐轮 JSON。快照中 `candidates` 列出当日累计候选，`seen_this_run` 标识本轮实际看到的记录。依靠线索页发现的原帖，其发现次数与主动搜索的读取量可以分别核查。

## 事件怎样归并

事件限定在同一北京时间自然日。不同发布来源指向同一具体公告、同一 X 帖、同一 GitHub release、DOI 或 arXiv 论文时，记录匹配依据。没有共用链接时，系统可用两个不同的英文原文短语和一致的发布动作归并，其中至少一个短语必须出现在两边标题内。产品版本或新闻动作冲突时分别保留。公司首页、通用文档和未展开的短链接无法单独触发匹配。中英文表述差异很大且缺少共用链接的稿件可能分别保留。

每个事件包含主条目、全部成员原文、发布时间及归并理由。同一个机构在两个渠道发文只能说明该机构进行了多渠道发布。把事件 ID 交给 `shortlist`，主条目与同一事件的其他原文链接会一起进入编辑素材。也可直接选择单条候选。

**12 月 3 日实跑。** 本轮读取 6 条 RSS、5 条由公开线索页发现的 X 帖，共 11 条候选、10 个事件。Google 官博与 @Google 的帖子都提到了 Gemini Live 和智能眼镜，两条记录归入同一发布。Gemini Tasks 扩大开放范围和 14 个开发案例各自保留。主动接口等待账户凭据，已用模拟接口验证分页和错误处理。[Google 公告](https://blog.google/innovation-and-ai/models-and-research/gemini-models/gemini-4-live-gemini-4-live-translate/) · [Google 原帖](https://x.com/Google/status/2128176096277328194)

```sh
./studio monitor --date 2026-12-03 --x-pages 1 -o output/intake/2026-12-03-events.json
./studio shortlist output/intake/2026-12-03-events.json evt-20261203-0102a0a4452c82 -o output/intake/2026-12-03-merged-brief.json
```

编辑可在导出素材中标注原文段落和关键数字，再用 `./studio capture` 生成截图。评估观察名单时，可对照一周的事件记录统计首发发现时间、进入正片的选题、重复和遗漏，再决定扩充哪些账号。
