"""Discover public X posts via cited permalinks, or poll watched accounts with X API v2."""

import re
import os
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from editorial import Source
from feeds import timestamp

ACCOUNTS = (
    "OpenAI",
    "AnthropicAI",
    "ClaudeDevs",
    "Google",
    "GoogleDeepMind",
    "GeminiApp",
    "MistralAI",
    "QwenLM",
    "deepseek_ai",
    "huggingface",
    "ScaleAILabs",
    "build",
)


def watched_accounts() -> tuple[str, ...]:
    raw = os.getenv("STUDIO_X_ACCOUNTS", "").strip()
    if not raw:
        return ACCOUNTS
    cleaned = [
        item.strip().lstrip("@")
        for item in re.split(r"[,，\s]+", raw)
        if item.strip().lstrip("@")
    ]
    return tuple(dict.fromkeys(cleaned)) or ACCOUNTS
RECENT = "https://api.x.com/2/tweets/search/recent"
THIRD_PARTY_SEARCH = "https://api.twitterapi.io/twitter/tweet/advanced_search"
PROVIDERS = {
    "official": (RECENT, "X_BEARER_TOKEN"),
    "twitterapi-io": (THIRD_PARTY_SEARCH, "TWITTERAPI_IO_KEY"),
}
POST = re.compile(r"/([A-Za-z0-9_]{1,15})/status/(\d{1,19})(?:/)?$")
DAILY_RSS = "https://anymesgs.com/daily.xml"


def permalink(link):
    url = urlsplit(link)
    if url.scheme not in {"http", "https"} or url.hostname not in {
        "x.com",
        "www.x.com",
        "twitter.com",
        "www.twitter.com",
        "mobile.twitter.com",
    }:
        return None
    match = POST.fullmatch(url.path)
    return match.groups() if match else None


def post_time(post_id):
    milliseconds = (int(post_id) >> 22) + 1288834974657
    return datetime.fromtimestamp(milliseconds / 1000, timezone.utc)


class PostLinks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.posts = {}

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            pair = permalink(dict(attrs).get("href") or "")
            if pair:
                author, post_id = pair
                self.posts.setdefault(post_id, author)


def linked_posts(url, response, since, now):
    """Map each original post to the issues in which editors linked to it."""
    if url == DAILY_RSS:
        rss = ET.fromstring(response.content)
        if rss.find("channel") is None:
            raise ValueError("日报订阅缺少 RSS channel")
        issues = []
        for item in rss.findall("./channel/item"):
            stamp = timestamp(item.findtext("pubDate"))
            if stamp and since <= stamp <= now:
                issues.append((item.findtext("link") or url,
                               item.findtext("{*}encoded") or item.findtext("description") or ""))
    else:
        issues = [(url, response.text)]
    posts = {}
    for issue, html in issues:
        parser = PostLinks()
        parser.feed(html)
        for pid, author in parser.posts.items():
            _, routes = posts.setdefault(pid, (author,set()))
            routes.add(issue)
    return posts


class EmbedText(HTMLParser):
    """Read only the post paragraph; the surrounding footer has an author and date."""

    def __init__(self):
        super().__init__()
        self.in_post = False
        self.parts = []
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self.in_post = True
        elif tag == "br" and self.in_post:
            self.parts.append(" ")
        elif tag == "a" and self.in_post:
            self.links.append(dict(attrs).get("href") or "")

    def handle_endtag(self, tag):
        if tag == "p":
            self.in_post = False

    def handle_data(self, data):
        if self.in_post:
            self.parts.append(data)


def x_source(author, post_id, published, original, links=()):
    body = " ".join(original.split())
    if not body:
        raise ValueError("X 原帖缺少可核对的正文")
    url = f"https://x.com/{author}/status/{post_id}"
    return Source(
        id="x-" + post_id,
        source="@" + author,
        url=url,
        topic=body[:150],
        facts=[body],
        cited_urls=list(
            dict.fromkeys(
                u
                for u in links
                if isinstance(u, str)
                and u.startswith(("https://", "http://"))
                and urlsplit(u).hostname
            )
        ),
        feed_url=url,
        published_at=published,
    )


def embedded_post(client, author, post_id):
    url = f"https://x.com/{author}/status/{post_id}"
    response = client.get(
        "https://publish.twitter.com/oembed",
        params={"url": url, "omit_script": "1", "hide_thread": "1"},
    )
    response.raise_for_status()
    obj = response.json()
    returned = permalink(obj.get("url") or "")
    author_url = urlsplit(obj.get("author_url") or "")
    handle = author_url.path.strip("/")
    if (
        not returned
        or returned[1] != post_id
        or not re.fullmatch(r"[a-zA-Z0-9_]{1,15}", handle)
        or returned[0].casefold() != handle.casefold()
    ):
        raise ValueError("X 返回的原帖 ID 或账号无法核对")
    parser = EmbedText()
    parser.feed(obj.get("html") or "")
    source = x_source(
        handle, post_id, post_time(post_id), "".join(parser.parts), parser.links
    )
    source.text_may_be_truncated = source.facts[0].endswith(("…", "..."))
    return source


def select_provider(name):
    if name == "auto":
        return (
            "twitterapi-io"
            if not os.getenv("X_BEARER_TOKEN") and os.getenv("TWITTERAPI_IO_KEY")
            else "official"
        )
    if name not in PROVIDERS:
        raise ValueError("X_PROVIDER 可选 auto、official、twitterapi-io")
    return name


def entity_links(item):
    return [
        u.get("unwound_url")
        or u.get("expanded_url")
        or u.get("expandedUrl")
        or u.get("url")
        for u in (item.get("entities") or {}).get("urls", [])
        if isinstance(u, dict)
    ]


def account_query(accounts):
    if not accounts or any(
        not re.fullmatch(r"[A-Za-z0-9_]{1,15}", a) for a in accounts
    ):
        raise ValueError("X 账号应填写用户名")
    return "(" + " OR ".join("from:" + a for a in accounts) + ")"


def vendor_pages(client, key, accounts, since, end, max_pages, cursor=None):
    if not key:
        raise ValueError("未配置 TWITTERAPI_IO_KEY")
    if end <= since:
        raise ValueError("结束时间必须晚于开始时间")
    query = account_query(accounts)
    watched = {a.lower() for a in accounts}
    params = {
        "query": f"{query} -filter:retweets since_time:{int(since.timestamp())} until_time:{int(end.timestamp())}",
        "queryType": "Latest",
    }
    if len(params["query"]) > 512:
        raise ValueError("账号查询超长，请缩短本次名单")
    if cursor:
        params["cursor"] = cursor
    for _ in range(max_pages):
        response = client.get(
            THIRD_PARTY_SEARCH,
            params=params,
            headers={"X-API-Key": key},
            follow_redirects=False,
        )
        response.raise_for_status()
        body = response.json()
        if (
            not isinstance(body, dict)
            or body.get("status") == "error"
            or not isinstance(body.get("tweets"), list)
            or not isinstance(body.get("has_next_page"), bool)
        ):
            raise ValueError("TwitterAPI.io 未返回有效的搜索结果")
        stories, errors = [], 0
        for obj in body["tweets"]:
            if not isinstance(obj, dict) or not isinstance(obj.get("author"), dict):
                errors += 1
                continue
            author = (obj.get("author") or {}).get("userName")
            published = timestamp(obj.get("createdAt"))
            pid = str(obj.get("id") or "")
            if not author or not published or not pid.isdigit() or not obj.get("text"):
                errors += 1
                continue
            if (
                since <= published < end
                and author.lower() in watched
                and not obj.get("isRetweet")
            ):
                stories.append(
                    x_source(author, pid, published, obj["text"], entity_links(obj))
                )
        next_cursor = body.get("next_cursor") if body["has_next_page"] else None
        if body["has_next_page"] and (
            not next_cursor or next_cursor == params.get("cursor")
        ):
            errors += 1
        yield stories, next_cursor, errors
        if not next_cursor or errors:
            break
        params["cursor"] = next_cursor


def recent_pages(client, token, accounts, since, end, max_pages, cursor=None):
    if not token:
        raise ValueError("未配置 X_BEARER_TOKEN")
    query = account_query(accounts) + " -is:retweet"
    watched = {a.casefold() for a in accounts}
    if len(query) > 512:
        raise ValueError("账号查询超长，请缩短本次名单")
    now = datetime.now(timezone.utc)
    end = min(end, now - timedelta(seconds=30))
    if since < now - timedelta(days=7) or end <= since:
        raise ValueError("所选窗口超出 recent search 可查询范围")
    utc = lambda t: t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    params = {
        "query": query,
        "start_time": utc(since),
        "end_time": utc(end),
        "max_results": 100,
        "tweet.fields": "author_id,created_at,note_tweet,entities",
        "expansions": "author_id",
        "user.fields": "username",
    }
    if cursor:
        params["next_token"] = cursor
    for _ in range(max_pages):
        response = client.get(
            RECENT,
            params=params,
            headers={"Authorization": "Bearer " + token},
            follow_redirects=False,
        )
        response.raise_for_status()
        data = response.json()
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("meta"), dict)
            or not isinstance(data.get("data", []), list)
            or ("data" not in data and data["meta"].get("result_count") != 0)
        ):
            raise ValueError("X API 未返回有效的搜索结果")
        authors = {
            u["id"]: u["username"] for u in data.get("includes", {}).get("users", [])
        }
        stories = []
        errors = len(data.get("errors", []))
        for item in data.get("data", []):
            author = authors.get(item.get("author_id"))
            published = timestamp(item.get("created_at"))
            body = (item.get("note_tweet") or {}).get("text") or item.get("text")
            if not (
                author and published and body and str(item.get("id") or "").isdigit()
            ):
                errors += 1
                continue
            if author.casefold() in watched and since <= published < end:
                stories.append(
                    x_source(
                        author,
                        str(item["id"]),
                        published,
                        body,
                        entity_links(item) + entity_links(item.get("note_tweet") or {}),
                    )
                )
        next_token = data.get("meta", {}).get("next_token")
        if next_token and next_token == params.get("next_token"):
            errors += 1
        yield stories, next_token, errors
        if not next_token or errors:
            break
        params["next_token"] = next_token
