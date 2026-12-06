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
    kind: Literal["rss", "spaceflight_api"] = "rss"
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
    sections: tuple[str, ...] = ()
    section_en: dict[str, str] = field(default_factory=dict)
    section_short: dict[str, str] = field(default_factory=dict)
    title_role_zh: str = ""
    title_role_en: str = ""
    example_tags_zh: tuple[str, ...] = ()
    example_tags_en: tuple[str, ...] = ()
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
        feeds=HARDTECH_FEEDS,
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
        "accent": ch.palette[0],
        "douyin_tags": ch.douyin_tags,
        "sections": list(ch.sections),
    }
