"""Turn dated RSS/Atom summaries into an editable source brief."""

import hashlib
import re
import sys
from datetime import UTC, datetime, time, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

import httpx

from editorial import Brief, Source

DEFAULT_FEEDS = ("https://openai.com/news/rss.xml", "https://huggingface.co/blog/feed.xml",
                 "https://deepmind.google/blog/rss.xml", "https://blog.google/rss/",
                 "https://aws.amazon.com/about-aws/whats-new/recent/feed/")

AI_HEADLINE = re.compile(r"\b(AI|agents?|Gemini|Gemma|Bedrock|SageMaker|Anthropic|OpenAI|machine learning|language model)\b", re.I)

# The video workflow also keeps its original five-feed collection command.
NEWS_FEEDS = {
    "https://www.ithome.com/rss/": "media",
    "https://techcrunch.com/category/artificial-intelligence/feed/": "media",
    "https://the-decoder.com/feed/": "media",
    "https://anymesgs.com/rss.xml": "digest",
    "https://hnrss.org/frontpage": "community",
}
NEWS_CHANNELS = {urlsplit(url).hostname:channel for url,channel in NEWS_FEEDS.items()}
TOPIC = re.compile(r"(?<![a-z0-9])(?:AI|AGI|LLMs?|GPT(?:[- ]?\d+)?|ChatGPT|Claude|Gemini|Qwen|DeepSeek|OpenAI|Anthropic|Mistral|Grok|Llama|Codex|artificial intelligence|language models?|machine learning|coding agents?)(?![a-z0-9])|人工智能|大模型|智能体|深度求索|通义千问|豆包|智谱|生成式|具身智能", re.I)
DEAL = re.compile(r"领券|优惠券|国补直降|叠加.*券|元小瓶|买贵双倍赔|折上折|限时秒杀|京东.*到手|元包邮")


def community_story(item, feed_url, title, summary, article):
    discussion = item.findtext("comments") or item.findtext("guid") or ""
    match = re.fullmatch(r"https://news\.ycombinator\.com/item\?id=(\d+)", discussion)
    if not match:
        return None
    score = re.search(r"\bPoints:\s*(\d+)", summary)
    comments = re.search(r"#\s*Comments:\s*(\d+)", summary)
    return Source(id="hn-"+match[1], source="Hacker News", url=discussion, topic=title,
                  facts=["Hacker News 当天提交的讨论题目：" + title], feed_url=feed_url,
                  cited_urls=[article] if article != discussion else [],
                  community_points=int(score[1]) if score else None,
                  community_comments=int(comments[1]) if comments else None)


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.append(dict(attrs).get("href") or "")

    def handle_data(self, data):
        self.parts.append(data)


def clean(value):
    html = PlainText()
    html.feed(value or "")
    html.close()
    return " ".join(" ".join(html.parts).split())


class ArticleText(HTMLParser):
    """Read paragraphs inside semantic article/main elements, skipping menus and scripts."""
    def __init__(self):
        super().__init__()
        self.article_depth = self.ignored = 0
        self.buffer = None
        self.paragraphs = []

    def handle_starttag(self, tag, attrs):
        if tag in {"article", "main"}:
            self.article_depth += 1
        elif tag in {"nav", "script", "style", "aside", "footer"}:
            self.ignored += 1
        elif tag == "p" and self.article_depth and not self.ignored:
            self.buffer = []

    def handle_data(self, data):
        if self.buffer is not None and not self.ignored:
            self.buffer.append(data)

    def handle_endtag(self, tag):
        if tag in {"article", "main"}:
            self.article_depth = max(0, self.article_depth-1)
        elif tag in {"nav", "script", "style", "aside", "footer"}:
            self.ignored = max(0, self.ignored-1)
        elif tag == "p" and self.buffer is not None:
            text = " ".join("".join(self.buffer).split())
            if len(text) >= 60 and text not in self.paragraphs:
                self.paragraphs.append(text)
            self.buffer = None


def enrich(story, client):
    try:
        page = client.get(str(story.url))
        page.raise_for_status()
        parser = ArticleText()
        if "html" in page.headers.get("content-type", ""):
            parser.feed(page.text)
            story.facts.extend(p[:700] for p in parser.paragraphs[:4] if p not in story.facts)
    except httpx.HTTPError:
        pass  # The timestamped RSS summary and original link are still usable.


def timestamp(raw):
    if not raw:
        return None
    try:
        stamp = parsedate_to_datetime(raw)
    except (ValueError, TypeError):
        try:
            stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)


def feed_entries(content, url, resolved_feed_url, since, now, until, allow_updated=False):
    feed = ET.fromstring(content)
    if feed.tag.rsplit("}", 1)[-1] not in {"rss", "feed", "RDF"}:
        raise ET.ParseError("响应不是 RSS/Atom 订阅")
    items = feed.findall("./channel/item") + feed.findall("{*}entry")
    if not items:
        items = feed.findall("{*}item")
    for item in items:
        published = timestamp(item.findtext("pubDate") or item.findtext("{*}published")
                              or (item.findtext("{*}updated") if allow_updated else None))
        if not published or not since <= published <= now or (until and published >= until):
            continue
        link = item.findtext("link")
        if not link:
            link = next((node.get("href") for node in item.findall("{*}link")
                         if node.get("rel", "alternate") == "alternate"), "")
        link = urljoin(resolved_feed_url, link) if link else ""
        title = clean(item.findtext("{*}title"))
        if urlsplit(url).hostname in {"blog.google","aws.amazon.com"} and not AI_HEADLINE.search(title):
            continue
        if urlsplit(url).hostname in {"hnrss.org","www.ithome.com"} and (not TOPIC.search(title) or DEAL.search(title)):
            continue
        markup = item.findtext("description") or item.findtext("{*}summary") or item.findtext("{*}content") or item.findtext("{*}encoded") or ""
        snippet = PlainText()
        snippet.feed(markup)
        summary = " ".join(" ".join(snippet.parts).split())
        citations = [urljoin(link, href) for href in snippet.links if href and not href.startswith("#")]
        parts = urlsplit(link)
        if parts.scheme not in {"http","https"} or not (title and parts.hostname):
            continue
        if urlsplit(url).hostname == "hnrss.org":
            story = community_story(item,url,title,summary,link)
            if story:
                yield published, story
            continue
        story = Source(id=hashlib.sha256(link.encode()).hexdigest()[:12], source=parts.hostname,
                       url=link, topic=title, facts=[summary[:1600] or title], feed_url=url,
                       cited_urls=list(dict.fromkeys(u for u in citations if u.startswith(("https://","http://")) and urlsplit(u).hostname)))
        yield published, story


def collect(urls, hours, limit, day=None):
    now = datetime.now(ZoneInfo("Asia/Shanghai"))
    since = datetime.combine(day, time.min, now.tzinfo) if day else now - timedelta(hours=hours)
    until = since + timedelta(days=1) if day else None
    items = {}
    with httpx.Client(timeout=15, follow_redirects=True, transport=httpx.HTTPTransport(retries=2)) as client:
        for url in urls:
            try:
                response = client.get(url)
                response.raise_for_status()
                for published, story in feed_entries(response.content, url, str(response.url), since, now, until, allow_updated=not day):
                    link = str(story.url)
                    if link not in items or published > items[link][0]:
                        items[link] = published, story
            except (httpx.HTTPError, ET.ParseError) as exc:
                print(f"跳过订阅 {url}（{type(exc).__name__}）", file=sys.stderr)
    candidates = sorted(items.values(), key=lambda row: row[0], reverse=True)
    latest, overflow, seen_sources, seen_titles = [], [], set(), set()
    for row in candidates:
        title = " ".join(row[1].topic.casefold().split())
        if title not in seen_titles:
            (overflow if row[1].source in seen_sources else latest).append(row)
            seen_sources.add(row[1].source)
            seen_titles.add(title)
    latest = sorted((latest+overflow)[:limit], key=lambda row:row[0], reverse=True)
    if not latest:
        raise ValueError(f"{day or str(hours)+' 小时'} 内未找到带发布时间的条目，请检查订阅")
    first_party = {urlsplit(u).hostname for u in urls}
    with httpx.Client(timeout=12, follow_redirects=True) as client:
        for stamp, story in latest:
            story.published_at = stamp
            story.publication_date = stamp.astimezone(now.tzinfo).date()
            if story.url.host in first_party:
                enrich(story, client)
    return Brief(date=day or now.date(), date_basis="北京时间（UTC+8）按首发时间归档" if day else "",
                 stories=[story for _, story in latest])
