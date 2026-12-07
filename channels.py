"""Declarative channel registry for multi-vertical daily video briefings."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

DEFAULT_CHANNEL = "ai"


@dataclass(frozen=True)
class FeedSpec:
    """One RSS/Atom or JSON API source belonging to a curated channel."""

    url: str
    name: str
    section: str
    kind: Literal["rss", "spaceflight_api", "github_repos_api", "hn_api"] = "rss"
    tier: Literal["official", "media"] = "media"
    require_topic: bool = False
    exclude_deals: bool = False


@dataclass(frozen=True)
class ChannelProfile:
    """Configuration for a single daily news channel."""

    id: str
    storage_subdir: str
    label_zh: str
    label_en: str
    bookend_title_zh: str
    bookend_title_en: str
    source_label_zh: str
    source_label_en: str
    source_kind: Literal["hex2077", "multi_source"]
    palette: tuple[str, ...]
    default_opening: str
    default_closing: str
    default_opening_en: str
    default_closing_en: str
    dynamic_topic_zh: str
    dynamic_topic_en: str
    default_en_voice: Literal["Ryan", "Aiden", "Serena", "Vivian"]
    douyin_tags: str
    ui_accent: str = ""
    cyber_palette: tuple[str, ...] = ()
    section_colors: dict[str, str] = field(default_factory=dict)
    sections: tuple[str, ...] = ()
    section_en: dict[str, str] = field(default_factory=dict)
    section_short: dict[str, str] = field(default_factory=dict)
    title_role_zh: str = ""
    title_role_en: str = ""
    example_tags_zh: tuple[str, ...] = ()
    example_tags_en: tuple[str, ...] = ()
    topic_pattern_en: str = ""
    topic_pattern_zh: str = ""
    exclude_pattern: str = ""
    scope_zh: str = ""
    scope_en: str = ""
    curation_rules_zh: str = ""
    spoken_units_example_zh: str = ""
    spoken_units_example_en: str = ""
    feeds: tuple[FeedSpec, ...] = ()


HARDTECH_FEEDS: tuple[FeedSpec, ...] = (
    # 芯片与算力硬件
    FeedSpec(
        url="https://nvidianews.nvidia.com/releases.xml",
        name="NVIDIA Newsroom",
        section="芯片与算力硬件",
        tier="official",
    ),
    FeedSpec(
        url="https://semiengineering.com/feed/",
        name="Semiconductor Engineering",
        section="芯片与算力硬件",
    ),
    FeedSpec(
        url="https://www.tomshardware.com/feeds/rss2/all.xml",
        name="Tom's Hardware",
        section="芯片与算力硬件",
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://videocardz.com/rss-feed",
        name="VideoCardz",
        section="芯片与算力硬件",
    ),
    # 消费电子与终端
    FeedSpec(
        url="https://www.apple.com/newsroom/rss-feed.rss",
        name="Apple Newsroom",
        section="消费电子与终端",
        tier="official",
    ),
    FeedSpec(
        url="https://www.theverge.com/rss/index.xml",
        name="The Verge",
        section="消费电子与终端",
        require_topic=True,
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://9to5mac.com/feed/",
        name="9to5Mac",
        section="消费电子与终端",
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://9to5google.com/feed/",
        name="9to5Google",
        section="消费电子与终端",
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://www.ithome.com/rss/",
        name="IT之家",
        section="消费电子与终端",
        require_topic=True,
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://www.ifanr.com/feed",
        name="爱范儿",
        section="消费电子与终端",
        require_topic=True,
        exclude_deals=True,
    ),
    # 新能源与智驾
    FeedSpec(
        url="https://cnevpost.com/feed/",
        name="CnEVPost",
        section="新能源与智驾",
    ),
    FeedSpec(
        url="https://electrek.co/feed/",
        name="Electrek",
        section="新能源与智驾",
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://insideevs.com/rss/news/all/",
        name="InsideEVs",
        section="新能源与智驾",
    ),
    # 机器人与航天
    FeedSpec(
        url="https://spectrum.ieee.org/feeds/feed.rss",
        name="IEEE Spectrum",
        section="机器人与航天",
        require_topic=True,
    ),
    FeedSpec(
        url="https://www.nasa.gov/feed/",
        name="NASA",
        section="机器人与航天",
        tier="official",
    ),
    FeedSpec(
        url="https://api.spaceflightnewsapi.net/v4/articles/",
        name="Spaceflight News",
        section="机器人与航天",
        kind="spaceflight_api",
    ),
)

DEV_FEEDS: tuple[FeedSpec, ...] = (
    # 开源与热门仓库
    FeedSpec(
        url="https://api.github.com/search/repositories",
        name="GitHub Trending",
        section="开源与热门仓库",
        kind="github_repos_api",
        tier="official",
    ),
    FeedSpec(
        url="https://github.blog/feed/",
        name="GitHub Blog",
        section="开源与热门仓库",
        tier="official",
    ),
    FeedSpec(
        url="https://hn.algolia.com/api/v1/search_by_date",
        name="Hacker News",
        section="开源与热门仓库",
        kind="hn_api",
        require_topic=True,
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://www.oschina.net/news/rss",
        name="开源中国",
        section="开源与热门仓库",
        require_topic=True,
        exclude_deals=True,
    ),
    # 语言与框架发布
    FeedSpec(
        url="https://feed.infoq.com/",
        name="InfoQ",
        section="语言与框架发布",
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://blog.rust-lang.org/feed.xml",
        name="Rust Blog",
        section="语言与框架发布",
        tier="official",
    ),
    FeedSpec(
        url="https://nodejs.org/en/feed/blog.xml",
        name="Node.js Blog",
        section="语言与框架发布",
        tier="official",
    ),
    FeedSpec(
        url="https://blog.python.org/feeds/posts/default?alt=rss",
        name="Python Insider",
        section="语言与框架发布",
        tier="official",
    ),
    FeedSpec(
        url="https://vercel.com/atom",
        name="Vercel Blog",
        section="语言与框架发布",
        tier="official",
    ),
    # 云原生与基础设施
    FeedSpec(
        url="https://www.cncf.io/blog/feed/",
        name="CNCF Blog",
        section="云原生与基础设施",
        tier="official",
    ),
    FeedSpec(
        url="https://blog.cloudflare.com/rss/",
        name="Cloudflare Blog",
        section="云原生与基础设施",
        tier="official",
    ),
    FeedSpec(
        url="https://thenewstack.io/feed/",
        name="The New Stack",
        section="云原生与基础设施",
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://www.phoronix.com/rss.php",
        name="Phoronix",
        section="云原生与基础设施",
    ),
    FeedSpec(
        url="https://lwn.net/headlines/rss",
        name="LWN.net",
        section="云原生与基础设施",
    ),
    # 开发工具与工程实践
    FeedSpec(
        url="https://github.blog/changelog/feed/",
        name="GitHub Changelog",
        section="开发工具与工程实践",
        tier="official",
    ),
    FeedSpec(
        url="https://code.visualstudio.com/feed.xml",
        name="VS Code Blog",
        section="开发工具与工程实践",
        tier="official",
    ),
    FeedSpec(
        url="https://blog.jetbrains.com/feed/",
        name="JetBrains Blog",
        section="开发工具与工程实践",
        tier="official",
    ),
    FeedSpec(
        url="https://lobste.rs/rss",
        name="Lobsters",
        section="开发工具与工程实践",
    ),
    FeedSpec(
        url="https://www.theregister.com/software/headlines.atom",
        name="The Register",
        section="开发工具与工程实践",
        exclude_deals=True,
    ),
)

AUTO_FEEDS: tuple[FeedSpec, ...] = (
    # 新车发布与评测
    FeedSpec(
        url="https://www.motor1.com/rss/news/all/",
        name="Motor1",
        section="新车发布与评测",
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://www.carscoops.com/feed/",
        name="Carscoops",
        section="新车发布与评测",
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://www.caranddriver.com/rss/all.xml/",
        name="Car and Driver",
        section="新车发布与评测",
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://www.autocar.co.uk/rss",
        name="Autocar",
        section="新车发布与评测",
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://feeds.arstechnica.com/arstechnica/cars",
        name="Ars Technica Cars",
        section="新车发布与评测",
        exclude_deals=True,
    ),
    # 新能源与三电技术
    FeedSpec(
        url="https://cnevpost.com/feed/",
        name="CnEVPost",
        section="新能源与三电技术",
    ),
    FeedSpec(
        url="https://carnewschina.com/feed/",
        name="CarNewsChina",
        section="新能源与三电技术",
    ),
    FeedSpec(
        url="https://insideevs.com/rss/news/all/",
        name="InsideEVs",
        section="新能源与三电技术",
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://www.electrive.com/feed/",
        name="electrive",
        section="新能源与三电技术",
        require_topic=True,
    ),
    FeedSpec(
        url="https://electrek.co/feed/",
        name="Electrek",
        section="新能源与三电技术",
        require_topic=True,
        exclude_deals=True,
    ),
    # 智驾与智能座舱
    FeedSpec(
        url="https://waymo.com/blog/rss.xml",
        name="Waymo Blog",
        section="智驾与智能座舱",
        tier="official",
    ),
    FeedSpec(
        url="https://www.theverge.com/rss/transportation/index.xml",
        name="The Verge Auto",
        section="智驾与智能座舱",
        require_topic=True,
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://techcrunch.com/category/transportation/feed/",
        name="TechCrunch Mobility",
        section="智驾与智能座舱",
        require_topic=True,
    ),
    FeedSpec(
        url="https://www.ithome.com/rss/",
        name="IT之家",
        section="智驾与智能座舱",
        require_topic=True,
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://www.ifanr.com/feed",
        name="爱范儿",
        section="智驾与智能座舱",
        require_topic=True,
        exclude_deals=True,
    ),
    # 车企动态与市场销量
    FeedSpec(
        url="https://pressroom.toyota.com/feed/",
        name="Toyota Pressroom",
        section="车企动态与市场销量",
        tier="official",
    ),
    FeedSpec(
        url="https://media.stellantisnorthamerica.com/rss.do",
        name="Stellantis Media",
        section="车企动态与市场销量",
        tier="official",
    ),
    FeedSpec(
        url="https://www.automotiveworld.com/feed/",
        name="Automotive World",
        section="车企动态与市场销量",
    ),
    FeedSpec(
        url="https://www.thedrive.com/feed/",
        name="The Drive",
        section="车企动态与市场销量",
        require_topic=True,
        exclude_deals=True,
    ),
    FeedSpec(
        url="https://www.roadandtrack.com/rss/all.xml/",
        name="Road & Track",
        section="车企动态与市场销量",
        require_topic=True,
        exclude_deals=True,
    ),
)


CHANNELS: dict[str, ChannelProfile] = {
    "ai": ChannelProfile(
        id="ai",
        storage_subdir="hex2077",
        label_zh="AI 快讯",
        label_en="AI Daily",
        bookend_title_zh="AI 新闻速报",
        bookend_title_en="AI News Briefing",
        source_label_zh="何夕 2077 日报",
        source_label_en="Hex2077 Daily Digest",
        source_kind="hex2077",
        palette=("#4056cd", "#007b71", "#583bc2", "#a24225", "#3756be"),
        ui_accent="#0071e3",
        default_opening="欢迎收看 AI 日报，我们从第一条消息说起。",
        default_closing="今天的 AI 日报就到这里。感谢收看，我们下期再见。",
        default_opening_en="Welcome to AI Daily. Let's get to the news.",
        default_closing_en="That's it for today's briefing. Thanks for watching. See you next time.",
        dynamic_topic_zh="AI资讯",
        dynamic_topic_en="AI",
        default_en_voice="Ryan",
        douyin_tags="#AI快讯 #科技资讯",
        sections=("产品与功能更新", "前沿研究", "行业展望与社会影响", "开源TOP项目"),
        section_en={
            "产品与功能更新": "Product Updates",
            "前沿研究": "AI Research",
            "行业展望与社会影响": "Industry & Policy",
            "开源TOP项目": "Open Source",
            "开源项目": "Open Source",
            "模型进展": "Models",
            "模型发布": "Models",
            "社区与观点": "Community",
            "投融资与商业": "Business",
            "硬件与算力": "Hardware",
            "工具与应用": "Tools & Apps",
            "要闻": "Top Stories",
        },
        section_short={
            "产品与功能更新": "产品更新",
            "行业展望与社会影响": "行业展望",
            "开源TOP项目": "开源项目",
            "Product Updates": "Products",
            "Industry & Policy": "Industry",
            "AI Research": "Research",
        },
        title_role_zh="B 站的中文科技日报",
        title_role_en="a top YouTube tech & AI channel strategist",
        example_tags_zh=("AI日报", "OpenAI"),
        example_tags_en=("AI News", "OpenAI"),
    ),
    "hardtech": ChannelProfile(
        id="hardtech",
        storage_subdir="hardtech",
        label_zh="硬核科技",
        label_en="Hard Tech",
        bookend_title_zh="硬核科技速报",
        bookend_title_en="Hard Tech Briefing",
        source_label_zh="多源精选科技日报",
        source_label_en="Curated Hard Tech Digest",
        source_kind="multi_source",
        palette=("#0f6d6a", "#1e4fa3", "#c2561a", "#3f4f99", "#0b7a53"),
        ui_accent="#0f766e",
        cyber_palette=("#2dd4bf", "#38bdf8", "#fb923c", "#818cf8", "#34d399"),
        section_colors={
            "芯片与算力硬件": "#2dd4bf",
            "Chips & Silicon": "#2dd4bf",
            "消费电子与终端": "#38bdf8",
            "Consumer Hardware": "#38bdf8",
            "新能源与智驾": "#34d399",
            "EVs & Autonomy": "#34d399",
            "机器人与航天": "#fb923c",
            "Robotics & Space": "#fb923c",
        },
        default_opening="欢迎收看硬核科技日报，一起关注芯片、硬件与前沿制造动态。",
        default_closing="今天的硬核科技日报就到这里。感谢收看，我们下期再见。",
        default_opening_en="Welcome to Hard Tech Daily, covering chips, hardware, EVs, robotics, and space.",
        default_closing_en="That's today's Hard Tech briefing. Thanks for watching, and see you next time.",
        dynamic_topic_zh="硬科技资讯",
        dynamic_topic_en="Hard Tech",
        default_en_voice="Aiden",
        douyin_tags="#硬核科技 #芯片半导体 #新能源汽车 #机器人",
        sections=("芯片与算力硬件", "消费电子与终端", "新能源与智驾", "机器人与航天"),
        section_en={
            "芯片与算力硬件": "Chips & Silicon",
            "消费电子与终端": "Consumer Hardware",
            "新能源与智驾": "EVs & Autonomy",
            "机器人与航天": "Robotics & Space",
            "硬件与算力": "Hardware",
            "要闻": "Top Stories",
        },
        section_short={
            "芯片与算力硬件": "芯片硬件",
            "消费电子与终端": "消费电子",
            "新能源与智驾": "新能源",
            "机器人与航天": "机器人航天",
            "Chips & Silicon": "Chips",
            "Consumer Hardware": "Hardware",
            "EVs & Autonomy": "EVs",
            "Robotics & Space": "Robotics",
        },
        title_role_zh="B 站的中文硬核科技日报（覆盖芯片半导体、消费电子、新能源汽车与机器人航天）",
        title_role_en="a top YouTube hardware, semiconductors, EV, robotics, and space news channel strategist",
        example_tags_zh=("硬核科技", "芯片半导体", "新能源汽车"),
        example_tags_en=("Hard Tech", "Semiconductors", "EV News"),
        topic_pattern_en=r"\b(?:chip|chips|semiconductor|gpu|cpu|npu|tpu|asic|wafer|fab|foundry|tsmc|intel|amd|nvidia|qualcomm|broadcom|arm|risc-v|apple|iphone|ipad|mac|macbook|vision\s+pro|pixel|galaxy|android|hardware|laptop|pc|display|oled|battery|ev|evs|electric\s+vehicle|tesla|byd|nio|xpeng|li\s+auto|autonomous|lidar|robot|robots|robotics|humanoid|drone|space|rocket|spacex|starship|falcon|satellite|nasa|orbit|quantum|fusion|photonics|memory|hbm|dram|ssd|usb|wi-fi|5g|6g)\b",
        topic_pattern_zh=r"芯片|半导体|晶圆|光刻|制程|纳米|nm|显卡|GPU|CPU|NPU|算力|英伟达|台积电|英特尔|AMD|高通|苹果|iPhone|iPad|Mac|华为|小米|三星|索尼|硬件|折叠屏|电池|固态电池|新能源|电动车|智驾|自动驾驶|激光雷达|比亚迪|特斯拉|蔚来|小鹏|理想|机器人|具身|宇树|航天|火箭|卫星|星舰|SpaceX|NASA|量子|超算|服务器|存储|HBM|内存",
        scope_zh="芯片半导体、消费电子、新能源与智驾、机器人与航天",
        scope_en="semiconductors, consumer hardware, EVs, robotics, and spaceflight",
        spoken_units_example_zh="「3 纳米」「500 公里续航」「24 G 显存」「5000 毫安时」「80 瓦时」",
        spoken_units_example_en='"3 nanometers", "450 kilometers of range", "1.2 billion dollars"',
        feeds=HARDTECH_FEEDS,
    ),
    "dev": ChannelProfile(
        id="dev",
        storage_subdir="dev",
        label_zh="开发者资讯",
        label_en="Dev Daily",
        bookend_title_zh="开发者速报",
        bookend_title_en="Dev & Open Source Briefing",
        source_label_zh="多源开源与开发者日报",
        source_label_en="Curated Dev & Open Source Digest",
        source_kind="multi_source",
        palette=("#5b34c9", "#0e7490", "#1d4ed8", "#047857", "#7c3aed"),
        ui_accent="#6d28d9",
        cyber_palette=("#a78bfa", "#34d399", "#38bdf8", "#fbbf24", "#c084fc"),
        section_colors={
            "开源与热门仓库": "#34d399",
            "Open Source": "#34d399",
            "语言与框架发布": "#a78bfa",
            "Languages & Frameworks": "#a78bfa",
            "云原生与基础设施": "#38bdf8",
            "Cloud & Infra": "#38bdf8",
            "开发工具与工程实践": "#fbbf24",
            "DevTools & Engineering": "#fbbf24",
        },
        default_opening="欢迎收看开发者日报，一起速览全球开源项目、语言框架与工程基础设施新动态。",
        default_closing="今天的开发者日报就到这里。感谢收看，我们下期再见。",
        default_opening_en="Welcome to Dev Daily, covering open source repos, language releases, cloud infra, and developer tools.",
        default_closing_en="That's today's Dev Daily briefing. Thanks for watching, and happy coding.",
        dynamic_topic_zh="开源与开发资讯",
        dynamic_topic_en="Developer & Open Source",
        default_en_voice="Vivian",
        douyin_tags="#程序员 #开源项目 #GitHub #软件开发",
        sections=("开源与热门仓库", "语言与框架发布", "云原生与基础设施", "开发工具与工程实践"),
        section_en={
            "开源与热门仓库": "Open Source",
            "语言与框架发布": "Languages & Frameworks",
            "云原生与基础设施": "Cloud & Infra",
            "开发工具与工程实践": "DevTools & Engineering",
            "要闻": "Top Stories",
        },
        section_short={
            "开源与热门仓库": "开源仓库",
            "语言与框架发布": "语言框架",
            "云原生与基础设施": "云与基建",
            "开发工具与工程实践": "开发工具",
            "Open Source": "Open Source",
            "Languages & Frameworks": "Frameworks",
            "Cloud & Infra": "Infra",
            "DevTools & Engineering": "DevTools",
        },
        title_role_zh="B 站的中文开源与开发者日报（覆盖 GitHub 热门开源仓库、编程语言与框架更新、云原生基础设施与开发工具）",
        title_role_en="a top YouTube software engineering, open-source, and developer tools channel strategist",
        example_tags_zh=("开源项目", "GitHub", "程序员"),
        example_tags_en=("Open Source", "GitHub", "Software Engineering"),
        topic_pattern_en=r"\b(?:open[- ]source|github|git|repo|repository|rust|golang|python|typescript|javascript|node\.?js|java|jdk|kotlin|swift|c\+\+|zig|wasm|webassembly|linux|kernel|compiler|llvm|gcc|docker|kubernetes|k8s|cloud[- ]native|serverless|postgres|postgresql|sqlite|redis|database|sql|api|sdk|cli|ide|vscode|jetbrains|neovim|devtools?|framework|react|vue|svelte|next\.?js|tailwind|webgpu|browser|runtime|benchmark|release|v\d+\.\d+)\b",
        topic_pattern_zh=r"开源|GitHub|仓库|代码|编程|开发|框架|编译器|内核|Linux|数据库|云原生|容器|Kubernetes|Docker|前端|后端|全栈|Rust|Python|Java|Go语言|TypeScript|架构|命令行|终端|IDE|插件|发布|版本",
        exclude_pattern=r"\b(?:webinar\s+registration|sponsored\s+post|career\s+fair)\b|训练营报名|限时免费领课|软考培训",
        scope_zh="开源项目与热门仓库、编程语言与框架发布、云原生基础设施、开发工具与工程实践",
        scope_en="open-source repositories, programming languages and frameworks, cloud-native infrastructure, and developer tools",
        curation_rules_zh=(
            "2. section 必须严格从以下栏目中选一个：{sections}。4 个栏目尽量均衡分配，每个栏目尽量选 2 至 4 条（GitHub 飙升仓库、开源软件重要动态归入「开源与热门仓库」；编程语言、编译器、运行时、前后端框架新版本与特性提案归入「语言与框架发布」；Linux 内核、数据库、容器、网络与云基础设施归入「云原生与基础设施」；IDE、CLI、调试与大型工程架构实践归入「开发工具与工程实践」）。单个来源（source）最多选 4 条。\n"
            "3. 剔除纯活动报名/营销软文、无实质技术内容的职场鸡汤、纯加密货币炒作及零星小补丁流水账；优先挑选官方版本发布、高星开源仓库、底层性能基准测试与一手工程复盘。"
        ),
        spoken_units_example_zh="「3.2 版本」「上千颗星」「延迟降低 40%」「每秒十万次请求」",
        spoken_units_example_en='"version 3.2", "over 1,500 GitHub stars", "40 percent lower latency"',
        feeds=DEV_FEEDS,
    ),
    "auto": ChannelProfile(
        id="auto",
        storage_subdir="auto",
        label_zh="汽车资讯",
        label_en="Auto Daily",
        bookend_title_zh="汽车资讯速报",
        bookend_title_en="Auto & Mobility Briefing",
        source_label_zh="多源精选汽车日报",
        source_label_en="Curated Auto & Mobility Digest",
        source_kind="multi_source",
        palette=("#c2410c", "#1d4ed8", "#0f766e", "#b45309", "#334155"),
        ui_accent="#c2410c",
        cyber_palette=("#fb923c", "#38bdf8", "#34d399", "#fbbf24", "#f87171"),
        section_colors={
            "新车发布与评测": "#fb923c",
            "New Cars & Reviews": "#fb923c",
            "新能源与三电技术": "#34d399",
            "EVs & Powertrains": "#34d399",
            "智驾与智能座舱": "#38bdf8",
            "Autonomy & Cockpit": "#38bdf8",
            "车企动态与市场销量": "#fbbf24",
            "Industry & Market": "#fbbf24",
        },
        default_opening="欢迎收看汽车资讯日报，一起关注全球新车发布、三电技术、智能驾驶与车市动态。",
        default_closing="今天的汽车资讯日报就到这里。感谢收看，我们下期再见。",
        default_opening_en="Welcome to Auto Daily, covering new car launches, EV powertrains, autonomous driving, and the global auto market.",
        default_closing_en="That's today's Auto Daily briefing. Thanks for watching, and drive safe.",
        dynamic_topic_zh="汽车资讯",
        dynamic_topic_en="Automotive",
        default_en_voice="Aiden",
        douyin_tags="#汽车资讯 #新能源汽车 #新车发布 #智能驾驶",
        sections=("新车发布与评测", "新能源与三电技术", "智驾与智能座舱", "车企动态与市场销量"),
        section_en={
            "新车发布与评测": "New Cars & Reviews",
            "新能源与三电技术": "EVs & Powertrains",
            "智驾与智能座舱": "Autonomy & Cockpit",
            "车企动态与市场销量": "Industry & Market",
            "要闻": "Top Stories",
        },
        section_short={
            "新车发布与评测": "新车发布",
            "新能源与三电技术": "新能源三电",
            "智驾与智能座舱": "智驾座舱",
            "车企动态与市场销量": "车企市场",
            "New Cars & Reviews": "New Cars",
            "EVs & Powertrains": "EVs",
            "Autonomy & Cockpit": "Autonomy",
            "Industry & Market": "Industry",
        },
        title_role_zh="B 站的中文汽车资讯日报（覆盖海内外新车发布、新能源与三电技术、自动驾驶与智能座舱、车企销量与战略动态）",
        title_role_en="a top YouTube automotive, EV, autonomous driving, and car industry news channel strategist",
        example_tags_zh=("汽车资讯", "新能源汽车", "新车发布"),
        example_tags_en=("Car News", "EV News", "Auto Industry"),
        topic_pattern_en=r"\b(?:car|cars|auto|automotive|automaker|vehicle|vehicles|ev|evs|electric\s+vehicle|phev|hybrid|erev|suv|sedan|coupe|hatchback|pickup|truck|supercar|powertrain|battery|solid[- ]state|charging|supercharger|autonomous|self[- ]driving|robotaxi|adas|fsd|lidar|cockpit|carplay|tesla|byd|xiaomi|nio|xpeng|li\s+auto|zeekr|geely|chery|toyota|honda|nissan|hyundai|kia|ford|gm|chevrolet|cadillac|stellantis|vw|volkswagen|audi|bmw|mercedes|porsche|ferrari|volvo|polestar|rivian|lucid|waymo)\b",
        topic_pattern_zh=r"汽车|新车|车型|车企|乘用车|轿车|SUV|MPV|跑车|皮卡|新能源车|电动车|纯电|混动|插混|增程|动力电池|固态电池|三电|充电|超充|换电|智驾|自动驾驶|辅助驾驶|高阶智驾|FSD|NOA|Robotaxi|无人驾驶|激光雷达|智能座舱|车机|CarPlay|鸿蒙智行|问界|智界|享界|尊界|比亚迪|方程豹|腾势|仰望|特斯拉|小米汽车|SU7|YU7|蔚来|乐道|小鹏|理想|极氪|吉利|领克|奇瑞|长安|阿维塔|深蓝|长城|坦克|零跑|广汽|埃安|上汽|一汽|大众|宝马|奔驰|奥迪|保时捷|丰田|本田|日产|现代|福特|通用|沃尔沃|路特斯|法拉利|召回|交付量|销量",
        exclude_pattern=r"\b(?:e-?bike|electric\s+bike|electric\s+scooter|lawn\s*mower|rooftop\s+solar|home\s+solar|portable\s+power\s+station)\b|电动自行车|电瓶车|滑板车|平衡车",
        scope_zh="海内外新车发布与实测、新能源与三电技术、智能驾驶与智能座舱、车企战略与市场销量",
        scope_en="new car launches and reviews, EV batteries and powertrains, autonomous driving and smart cockpits, and automaker industry news",
        curation_rules_zh=(
            "2. section 必须严格从以下栏目中选一个：{sections}。4 个栏目尽量均衡分配，每个栏目尽量选 2 至 4 条（全新或改款车型亮相、定价上市、实测体验归入「新车发布与评测」；纯电/插混/增程平台、动力电池、电机电控与超充换电网络归入「新能源与三电技术」；自动驾驶、FSD/NOA、Robotaxi、激光雷达、车机系统与 OTA 归入「智驾与智能座舱」；车企交付与销量、工厂产能、合作并购、关税出口与召回归入「车企动态与市场销量」）。单个来源（source）最多选 4 条。\n"
            "3. 剔除两轮电动自行车/滑板车、家用屋顶光伏、经销商促销广告、二手车拍卖猎奇轶事及与汽车无关的泛消费数码新闻；优先挑选车企官方发布、重磅新车参数定价、关键三电/智驾技术突破与权威销量市场动态。"
        ),
        spoken_units_example_zh="「700 公里续航」「800 伏架构」「100 千瓦时电池」「零百加速 3.2 秒」「起售价 22 万元」",
        spoken_units_example_en='"450 miles of range", "100 kilowatt-hour battery", "800-volt architecture", "starting at 35,000 dollars"',
        feeds=AUTO_FEEDS,
    ),
}


def get_channel(channel_id: str | None = None) -> ChannelProfile:
    """Return a registered channel profile or raise ValueError for unknown IDs."""
    cid = (channel_id or DEFAULT_CHANNEL).strip() or DEFAULT_CHANNEL
    if cid not in CHANNELS:
        raise ValueError(f"未知频道：{cid}（可选：{', '.join(CHANNELS)}）")
    return CHANNELS[cid]


def channel_for_brief(brief) -> ChannelProfile:
    """Resolve the ChannelProfile referenced by a Brief instance or mapping."""
    cid = (
        brief.get("channel")
        if isinstance(brief, dict)
        else getattr(brief, "channel", None)
    )
    if cid in CHANNELS:
        return CHANNELS[cid]
    return CHANNELS[DEFAULT_CHANNEL]


def channel_for_root(root: Path | str) -> ChannelProfile:
    """Infer the channel profile from an output root directory name."""
    name = Path(root).resolve().name
    for ch in CHANNELS.values():
        if name in (ch.storage_subdir, ch.id):
            return ch
    return CHANNELS[DEFAULT_CHANNEL]


def channel_metadata(ch: ChannelProfile) -> dict:
    """Serialize channel display metadata for the local editor API."""
    return {
        "id": ch.id,
        "label": ch.label_zh,
        "label_en": ch.label_en,
        "source_label": ch.source_label_zh,
        "source_kind": ch.source_kind,
        "accent": ch.ui_accent or ch.palette[0],
        "douyin_tags": ch.douyin_tags,
        "sections": list(ch.sections),
    }
