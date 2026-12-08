"""Group independent news records into traceable, same-edition events."""

import hashlib
import re
from collections import Counter, defaultdict
from datetime import datetime
from itertools import combinations
from urllib.parse import parse_qsl, urlencode, urlsplit

from xnews import permalink

URL = re.compile(r"https?://[^\s<>\[\]\"']+")
WORDS = re.compile(r"[a-z]+(?:[-_][a-z]+)*|\d+(?:\.\d+)*")
STOP = set(
    "a an are as at be been by can for from how in into it its is new of on or our the this to today we what which will with and across available now via using you your ai model models release introducing".split()
)
LAUNCH = re.compile(
    r"\b(introduc\w*|launch\w*|announc\w*|released?|roll(?:ing|s)? out|generally available|now available|unveil\w*)\b|发布|上线|推出|开放|开源",
    re.I,
)
NON_RELEASE = re.compile(
    r"\b(price cut|price increase|outage|deprecat\w*|retir\w*|patch|tutorial|roundup|recap|compares?)\b|降价|涨价|故障|下线|召回|教程|汇总|盘点|对比",
    re.I,
)
GENERIC_PHRASES = {
    "artificial intelligence",
    "machine learning",
    "learn more",
    "read more",
    "press release",
    "find out",
    "blog post",
    "large language",
    "language model",
}
GENERIC = {
    "docs",
    "documentation",
    "news",
    "blog",
    "newsroom",
    "pricing",
    "download",
    "releases",
    "changelog",
    "models",
    "latest",
    "api",
    "research",
    "papers",
    "index.html",
}
IGNORED = {
    "t.co",
    "bit.ly",
    "goo.gle",
    "aka.ms",
    "pic.twitter.com",
    "youtube.com",
    "youtu.be",
}


def link_key(raw):
    s = urlsplit(str(raw).rstrip(".,，。);）"))
    host = (s.hostname or "").lower().removeprefix("www.")
    path = s.path.rstrip("/")
    if host in {"x.com", "twitter.com", "mobile.twitter.com"}:
        post = permalink(str(raw))
        return "x:" + post[1] if post else None
    if s.scheme not in {"https", "http"} or not host or host in IGNORED:
        return None
    if host in {"arxiv.org", "export.arxiv.org", "huggingface.co"}:
        m = re.fullmatch(
            r"/(?:abs|pdf|html|papers)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?", path
        )
        if m:
            return "arxiv:" + m[1]
    if host in {"doi.org", "dx.doi.org"} and re.fullmatch(r"/10\.\d{4,9}/.+", path):
        return "doi:" + path[1:].lower()
    if host == "github.com":
        match = re.fullmatch(r"/([^/]+/[^/]+)/releases/tag/(.+)", path)
        return "release:" + match[1].lower() + "@" + match[2] if match else None
    parts = path.strip("/").split("/")
    article_slug = host == "the-decoder.com" and parts[-1].count("-") >= 2
    if (len(parts) < 2 and not article_slug) or parts[-1].lower() in GENERIC:
        return None
    if parts[0].lower() in {
        "docs",
        "documentation",
        "guides",
        "help",
        "login",
        "search",
    } or host.startswith(("docs.", "support.")):
        return None
    qs = [
        (k, v)
        for k, v in parse_qsl(s.query, keep_blank_values=True)
        if not (k.startswith("utm_") or k in {"ref_src", "gclid", "fbclid"})
    ]
    return host + path + ("?" + urlencode(sorted(qs)) if qs else "")


def phrases(text):
    tokens = WORDS.findall(URL.sub(" ", text).lower())
    # A product may be named with its version in the press release and without it in a short post.
    tokens = [t for t in tokens if not t[0].isdigit()]
    return {
        a + " " + b
        for a, b in zip(tokens, tokens[1:], strict=False)
        if a != b and a not in STOP and b not in STOP and len(a) > 1 and len(b) > 1
    } - GENERIC_PHRASES


def features(row):
    title = row["topic"]
    body = title + " " + " ".join(row.get("facts", []))
    links = [*row.get("cited_urls", []), *URL.findall(body)]
    own = link_key(row["url"])
    keys = {k for url in links if (k := link_key(url))}
    if own:
        keys.add(own)
    # Bind a version to its product, never equate two explicitly different versions.
    versions = defaultdict(set)
    for name, version in re.findall(
        r"\b([a-z][a-z0-9]{2,})[- ]v?(\d+(?:\.\d+)*)\b", title.lower()
    ):
        if name not in STOP:
            versions[name].add(version)
    return dict(
        own=own,
        keys=keys,
        title=phrases(title),
        terms=phrases(body),
        versions=versions,
        launch=bool(LAUNCH.search(body)),
        other={m[0].casefold() for m in NON_RELEASE.finditer(title)},
    )


def signal(a, b, frequency):
    conflicts = any(
        v.isdisjoint(b["versions"][k])
        for k, v in a["versions"].items()
        if k in b["versions"]
    )
    if conflicts or a["other"] != b["other"]:
        return None
    a_refs, b_refs = a["keys"] - {a["own"]}, b["keys"] - {b["own"]}
    direct = set()
    if a["own"] == b["own"] and a["own"] is not None:
        direct.add(a["own"])
    if b_refs == {a["own"]}:
        direct.add(a["own"])
    if a_refs == {b["own"]}:
        direct.add(b["own"])
    single_reference = a_refs if len(a_refs) == 1 and a_refs == b_refs else set()
    if direct or single_reference:
        return ("原始发布链接或版本标识", sorted(direct or single_reference))
    if not a["launch"] or not b["launch"] or a["other"] or b["other"]:
        return None
    anchors = sorted(a["terms"] & b["terms"], key=lambda p: (frequency[p], p))
    for p in anchors:
        if p not in (a["title"] & b["title"]):
            continue
        for q in anchors:
            if set(p.split()).isdisjoint(q.split()):
                return ("发布动作一致，两个不同的原文短语相符", [p, q])
    return None


def identity(day, member):
    return (
        "evt-"
        + day.replace("-", "")
        + "-"
        + hashlib.sha256(member.encode()).hexdigest()[:14]
    )


def group_events(day, candidates):
    records = {s["id"]: s for s in candidates}
    ids = sorted(records)
    info = {i: features(records[i]) for i in ids}
    frequency = Counter(p for i in ids for p in info[i]["terms"])
    postings = defaultdict(list)
    for i, f in info.items():
        for k in f["keys"] | f["title"]:
            postings[k].append(i)
    pairs = {pair for bucket in postings.values() for pair in combinations(bucket, 2)}
    edges = {}
    for i, j in sorted(pairs):
        if records[i]["source"].casefold() == records[j]["source"].casefold():
            continue
        reason = signal(info[i], info[j], frequency)
        if reason:
            edges[(i, j)] = reason
    groups = {i: {i} for i in ids}
    owner = {i: i for i in ids}
    for i, j in sorted(
        edges, key=lambda k: (edges[k][0] != "原始发布链接或版本标识", k)
    ):
        a, b = owner[i], owner[j]
        if a == b:
            continue
        # Prevent a roundup or bridge post from combining two otherwise unrelated stories.
        if not all(
            tuple(sorted((x, y))) in edges for x in groups[a] for y in groups[b]
        ):
            continue
        for m in groups[b]:
            owner[m] = a
        groups[a].update(groups.pop(b))
    result = []
    for members in groups.values():
        ordered = sorted(members, key=lambda i: (records[i].get("first_seen", ""), i))
        primary = min(
            members,
            key=lambda i: (
                {"rss":0,"media":1,"x":2,"digest":3,"community":4}.get(records[i]["channel"],5),
                records[i]["published_at"],
                i,
            ),
        )
        reasons = [
            {"members": [a, b], "rule": edges[(a, b)][0], "evidence": edges[(a, b)][1]}
            for a, b in combinations(sorted(members), 2)
        ]
        signatures = [identity(str(day), i) for i in ordered]
        result.append(
            {
                "id": signatures[0],
                "aliases": signatures[1:],
                "headline": records[primary]["topic"],
                "primary_id": primary,
                "member_ids": ordered,
                "sources": [
                    {
                        "id": i,
                        "publisher": records[i]["source"],
                        "channel": records[i]["channel"],
                        "url": records[i]["url"],
                        "published_at": records[i]["published_at"],
                    }
                    for i in ordered
                ],
                "merge_reasons": reasons,
            }
        )
    return sorted(result, key=lambda e: (-len(e["member_ids"]), e["id"]))


RUMOR = re.compile(r"传闻|疑似|据传|网传|爆料|未经证实|消息称|知情人士|\b(?:rumou?rs?|allegedly|unconfirmed|reportedly|sources say|leak(?:ed|s)?)\b", re.I)
STORY_ANGLE = re.compile(r"回应|改口|反转|离职|封禁|限流|撤回|争议|叫板|翻车|\b(?:admits?|reverses?|backs? down|quits?|bans?|backlash|apologi[sz]\w*|walks? back)\b", re.I)


def review_queue(events,items):
    records = {r["id"]:r for r in items}
    queue = []
    for event in events:
        members = [records[i] for i in event["member_ids"]]
        primary = records[event["primary_id"]]
        titles = " ".join(r["topic"] for r in members)
        channels = {r["channel"] for r in members}
        discussion = max((r for r in members if r["channel"]=="community"),
                         key=lambda r:r.get("community_points") or 0,default=None)
        reasons = []
        priority = 0
        if STORY_ANGLE.search(titles):
            reasons.append("涉及公开回应、立场变化或平台动作")
            priority += 3
        if len(channels)>1:
            reasons.append("可对照多个渠道的原文")
            priority += 2
        if discussion:
            points,comments = discussion.get("community_points"),discussion.get("community_comments")
            if points is not None and comments is not None:
                reasons.append(f"Hacker News {points} 分、{comments} 条评论")
                if points>=50 or comments>=20:
                    priority += 2
        kind = {"x":"原帖说法","media":"媒体报道","digest":"中文解读","rss":"发布方订阅","community":"社区讨论"}.get(primary["channel"],"待查来源")
        risk = bool(RUMOR.search(titles))
        if risk:
            kind = "传闻待核"
            reasons.append("标题含未证实说法，需追当事方或原始材料")
        if not reasons:
            reasons.append("核对原文、发布时间与适用范围")
        queue.append({"event_id":event["id"],"headline":primary["topic"],"url":primary["url"],"kind":kind,
                      "reasons":reasons,"priority":priority,"published_at":primary["published_at"]})
    queue.sort(key=lambda e:datetime.fromisoformat(e["published_at"]),reverse=True)
    queue.sort(key=lambda e:(e["kind"]=="传闻待核",-e["priority"]))
    return queue
