"""Build a local, date-scoped editorial inbox from RSS and original X posts."""

import json
import os
import sqlite3
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import urlsplit
from xml.etree.ElementTree import ParseError
from zoneinfo import ZoneInfo

import httpx

from editorial import Brief, Source, save_json
from events import group_events, review_queue
from feeds import DEFAULT_FEEDS, NEWS_FEEDS, NEWS_CHANNELS, feed_entries
from xnews import (
    PROVIDERS,
    DAILY_RSS,
    linked_posts,
    embedded_post,
    post_time,
    recent_pages,
    vendor_pages,
    select_provider,
    watched_accounts,
)

SHANGHAI = ZoneInfo("Asia/Shanghai")
FAILURES = (httpx.HTTPError, ParseError, ValueError, KeyError)


def failure(exc):
    if isinstance(exc, httpx.HTTPStatusError):
        status = f"HTTP {exc.response.status_code}"
        reset = exc.response.headers.get("x-rate-limit-reset")
        return status + (f" / reset={reset}" if reset else "")
    return str(exc)[:160] if isinstance(exc, ValueError) else type(exc).__name__


def gather(
    client,
    day,
    now,
    feeds,
    indexes,
    accounts,
    use_api,
    max_pages,
    checkpoint=None,
    provider="official",
):
    since = datetime.combine(day, time.min, SHANGHAI)
    tomorrow = since + timedelta(days=1)
    if since > now:
        raise ValueError("采集日期不能在未来")
    rows, coverage = [], []

    def add(source, channel, route):
        source.publication_date = source.published_at.astimezone(SHANGHAI).date()
        rows.append((source, channel, route))

    def report(channel, route):
        rec = {"channel": channel, "source": route, "state": "ok", "received": 0}
        coverage.append(rec)
        return rec

    for url in feeds:
        channel = NEWS_CHANNELS.get(urlsplit(url).hostname,"rss")
        rec = report(channel, url)
        try:
            response = client.get(url)
            response.raise_for_status()
            for stamp, source in feed_entries(
                response.content, url, str(response.url), since, now, tomorrow
            ):
                source.published_at = stamp
                add(source, channel, url)
                rec["received"] += 1
        except FAILURES as exc:
            rec.update(
                state="partial" if rec["received"] else "failed", error=failure(exc)
            )

    resolved = {}
    for url in indexes:
        rec = report("x-linked", url)
        try:
            response = client.get(url)
            response.raise_for_status()
            posts = linked_posts(url, response, since, now)
            rec.update(linked_unique=len(posts), outside_window=0, errors=[])
            if not posts:
                rec.update(state="no_links", detail="页面中没有可识别的 X 原帖链接")
            for post_id, (author, routes) in posts.items():
                published = post_time(post_id)
                if not (since <= published < tomorrow and published <= now):
                    rec["outside_window"] += 1
                    continue
                try:
                    if post_id not in resolved:
                        resolved[post_id] = embedded_post(client, author, post_id)
                    for route in sorted(routes):
                        add(resolved[post_id], "x", route)
                    rec["received"] += 1
                except FAILURES as exc:
                    rec["state"] = "partial"
                    rec["errors"].append({"id": post_id, "error": failure(exc)})
        except FAILURES as exc:
            rec.update(state="failed", error=failure(exc))

    endpoint, key_name = PROVIDERS[provider]
    get_pages = recent_pages if provider == "official" else vendor_pages
    api = report("x-api", endpoint)
    api.update(accounts=list(accounts), pages=0, provider=provider)
    if use_api:
        if not os.getenv(key_name):
            api.update(state="awaiting_credentials", error=f"未配置 {key_name}")
            return rows, coverage
        end = min(tomorrow, now - timedelta(seconds=30)).replace(microsecond=0)
        if end <= since:
            api.update(detail="当天尚未进入可搜索的时间范围")
            return rows, coverage
        start, cursor = since, None
        if checkpoint:
            prev_end = datetime.fromisoformat(checkpoint["end"])
            cursor = checkpoint.get("next")
            if cursor or checkpoint.get("restart"):
                start, end = datetime.fromisoformat(checkpoint["start"]), prev_end
            elif prev_end >= end:
                api.update(through=prev_end.isoformat(), checkpoint=checkpoint)
                return rows, coverage
            else:
                start = max(since, prev_end - timedelta(minutes=2))
        api["window_start"], api["window_end"] = start.isoformat(), end.isoformat()
        try:
            for sources, next_token, errors in get_pages(
                client,
                os.getenv(key_name),
                accounts,
                start,
                end,
                max_pages,
                cursor,
            ):
                api["pages"] += 1
                api["has_more"] = bool(next_token)
                api["errors"] = api.get("errors", 0) + errors
                for source in sources:
                    add(source, "x", endpoint)
                api["received"] += len(sources)
                if not api["errors"]:
                    api["checkpoint"] = {
                        "start": start.isoformat(),
                        "end": end.isoformat(),
                        "next": next_token,
                    }
                if errors:
                    break
            if api.get("has_more") or api.get("errors"):
                api["state"] = "partial"
            elif cursor and end < min(tomorrow, now - timedelta(seconds=30)).replace(
                microsecond=0
            ):
                api.update(
                    state="partial", detail="上个窗口已补齐，再运行可追至本次时刻"
                )
        except FAILURES as exc:
            api.update(
                state="partial" if api["pages"] else "failed", error=failure(exc)
            )
            if (
                cursor
                and isinstance(exc, httpx.HTTPStatusError)
                and exc.response.status_code == 400
            ):
                api["checkpoint"] = {
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "restart": True,
                }
    else:
        api["state"] = "not_requested"
    return rows, coverage


def last_checkpoint(database, day, accounts, provider="official"):
    if not database.is_file():
        return None
    with closing(sqlite3.connect(database, timeout=30)) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='runs'"
        ).fetchone():
            return None
        for (coverage,) in db.execute(
            "SELECT coverage FROM runs WHERE day=? ORDER BY fetched DESC,id DESC",
            (str(day),),
        ):
            for row in json.loads(coverage):
                if (
                    row["channel"] == "x-api"
                    and row.get("provider", "official") == provider
                    and sorted(row["accounts"]) == sorted(accounts)
                    and row.get("checkpoint")
                ):
                    return row["checkpoint"]
    return None


def merge_post(previous, latest):
    """Keep expanded links and avoid replacing a full post with an oEmbed preview."""
    body = latest.facts[0]
    if (
        latest.text_may_be_truncated
        and previous.facts[0] != body
        and previous.facts[0].startswith(body.rstrip(".…").rstrip())
    ):
        latest = latest.model_copy(
            update={
                "facts": previous.facts,
                "topic": previous.topic,
                "text_may_be_truncated": previous.text_may_be_truncated,
            }
        )
    return latest.model_copy(
        update={
            "cited_urls": list(dict.fromkeys(previous.cited_urls + latest.cited_urls))
        }
    )


def archive(database, day, fetched, rows, coverage):
    database.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(database, timeout=30)) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
        CREATE TABLE IF NOT EXISTS items (
          id TEXT PRIMARY KEY, day TEXT NOT NULL, channel TEXT NOT NULL, source_json TEXT NOT NULL,
          first_seen TEXT NOT NULL, last_seen TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS idx_items_day ON items(day);
        CREATE TABLE IF NOT EXISTS discoveries (
          id TEXT NOT NULL, route TEXT NOT NULL, PRIMARY KEY(id, route));
        CREATE TABLE IF NOT EXISTS runs (
          id INTEGER PRIMARY KEY, day TEXT NOT NULL, fetched TEXT NOT NULL, coverage TEXT NOT NULL);
        """)
        seen = {s.id for s, _, _ in rows}
        with db:
            db.execute("BEGIN IMMEDIATE")
            for s, channel, route in rows:
                if channel == "x":
                    previous = db.execute(
                        "SELECT source_json,last_seen FROM items WHERE id=?", (s.id,)
                    ).fetchone()
                    if previous:
                        stored = Source.model_validate_json(previous["source_json"])
                        s = (
                            merge_post(stored, s)
                            if fetched >= previous["last_seen"]
                            else merge_post(s, stored)
                        )
                db.execute(
                    """
                INSERT INTO items VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                  source_json=CASE WHEN excluded.channel='x' OR excluded.last_seen>=items.last_seen THEN excluded.source_json ELSE items.source_json END,
                  first_seen=min(items.first_seen,excluded.first_seen),last_seen=max(items.last_seen,excluded.last_seen)
                """,
                    (
                        s.id,
                        str(day),
                        channel,
                        s.model_dump_json(exclude_defaults=True),
                        fetched,
                        fetched,
                    ),
                )
                db.execute(
                    "INSERT OR IGNORE INTO discoveries VALUES (?,?)", (s.id, route)
                )
            cur = db.execute(
                "INSERT INTO runs(day,fetched,coverage) VALUES(?,?,?)",
                (str(day), fetched, json.dumps(coverage, ensure_ascii=False)),
            )
            run_id = cur.lastrowid
            items = []
            for row in db.execute(
                "SELECT * FROM items WHERE day=? ORDER BY id", (str(day),)
            ):
                src = json.loads(row["source_json"])
                routes = [
                    r[0]
                    for r in db.execute(
                        "SELECT route FROM discoveries WHERE id=? ORDER BY route",
                        (row["id"],),
                    )
                ]
                items.append(
                    {
                        **src,
                        "channel": row["channel"],
                        "discovered_via": routes,
                        "first_seen": row["first_seen"],
                        "last_seen": row["last_seen"],
                        "seen_this_run": row["id"] in seen,
                    }
                )
    items.sort(key=lambda x: datetime.fromisoformat(x["published_at"]), reverse=True)
    events = group_events(str(day),items)
    return {
        "date": str(day),
        "timezone": SHANGHAI.key,
        "run_id": run_id,
        "fetched_at": fetched,
        "coverage": coverage,
        "candidates": items,
        "events": events,
        "review_queue": review_queue(events,items),
    }


def finish_previous_window(client, database, day, now, accounts, provider, pages):
    previous = day - timedelta(days=1)
    cursor = last_checkpoint(database, previous, accounts, provider)
    if not cursor or not os.getenv(PROVIDERS[provider][1]):
        return None
    midnight = datetime.combine(day, time.min, SHANGHAI)
    if (
        not cursor.get("next")
        and not cursor.get("restart")
        and datetime.fromisoformat(cursor["end"]) >= midnight
    ):
        return None
    rows, coverage = gather(
        client, previous, now, [], [], accounts, True, pages, cursor, provider
    )
    payload = archive(database, previous, now.isoformat(), rows, coverage)
    dest = database.parent / f"{previous}-run-{payload['run_id']}.json"
    save_json(dest, payload)
    return {"date": str(previous), "snapshot": str(dest.resolve()), **coverage[-1]}


def intake(args, *, monitor=False):
    now = datetime.now(timezone.utc)
    day = args.date or now.astimezone(SHANGHAI).date()
    urls = args.x_index or [f"https://daily.juya.uk/issues/{day}/", DAILY_RSS]
    accounts = tuple(
        sorted({a.lstrip("@").lower() for a in (args.x_account or watched_accounts())})
    )
    provider = select_provider(args.x_provider or os.getenv("X_PROVIDER", "auto"))
    with httpx.Client(
        timeout=12, follow_redirects=True, transport=httpx.HTTPTransport(retries=1)
    ) as client:
        previous = (
            finish_previous_window(
                client, args.database, day, now, accounts, provider, args.x_pages
            )
            if monitor and not args.date
            else None
        )
        checkpoint = (
            last_checkpoint(args.database, day, accounts, provider)
            if args.x_api
            else None
        )
        rows, coverage = gather(
            client,
            day,
            now,
            args.feed or (*DEFAULT_FEEDS,*NEWS_FEEDS),
            urls,
            accounts,
            args.x_api,
            args.x_pages,
            checkpoint,
            provider,
        )
    payload = archive(args.database, day, now.isoformat(), rows, coverage)
    if previous:
        payload["previous_day_search"] = previous
        print(f"前一天 X 查询补采 {previous['state']}，详情 {previous['snapshot']}")
    dest = args.output or args.database.parent / f"{day}-run-{payload['run_id']}.json"
    save_json(dest, payload)
    print(
        f"候选 {len(payload['candidates'])} 条，归入 {len(payload['events'])} 个事件，本轮看到 {len(set(s.id for s, _, _ in rows))} 条。{dest.resolve()}"
    )
    for entry in coverage:
        print(
            f"  {entry['channel']}  {entry['state']}  {entry['received']} 条  {entry['source']} {entry.get('error', '')}"
        )
    for row in payload["review_queue"][:5]:
        print(f"  {row['kind']} · {row['headline']}  ({row['event_id']})")
    waiting = monitor and coverage[-1]["state"] == "awaiting_credentials"
    if waiting:
        print("主动监测等待凭据。本轮已保存公开来源和事件。")
    if args.x_api and coverage[-1]["state"] != "ok" and not waiting:
        raise ValueError("主动 X 采集未完成；已保存本轮进度与具体原因")
    available = [r for r in coverage if r["state"] in {"ok","no_links"} or (r["state"]=="partial" and r["received"])]
    if not available:
        raise ValueError("本轮所有资讯渠道都不可用；快照保留了失败原因")
    if args.x_api and not any(r["channel"] in {"x-linked","x-api"} for r in available):
        raise ValueError("X 采集不完整；已保存其余结果和渠道状态")
    if previous and previous["state"] != "ok":
        raise ValueError("昨日 X 搜索仍有缺口，今日结果已保存")
    return payload


def select_candidates(inbox, ids, output):
    data = json.loads(inbox.read_bytes())
    items = {s["id"]: s for s in data["candidates"]}
    events = data.get("events") or group_events(data["date"], data["candidates"])
    by_name = {name: e for e in events for name in [e["id"], *e["aliases"]]}
    by_member = {i: e for e in events for i in e["member_ids"]}
    missing = [i for i in ids if i not in items and i not in by_name]
    if missing:
        raise ValueError("没有这些候选 ID：" + ", ".join(missing))
    stories, seen = [], set()
    for key in ids:
        event = by_name.get(key)
        members = set((event or by_member[key])["member_ids"])
        if members & seen:
            raise ValueError("所选事件与候选包含重复来源")
        seen.update(members)
        raw = dict(items[event["primary_id"] if event else key])
        if event:
            raw["event_urls"] = [
                items[i]["url"] for i in event["member_ids"] if i != raw["id"]
            ]
        stories.append(Source.model_validate(raw))
    brief = Brief(
        date=date.fromisoformat(data["date"]),
        date_basis="按北京时间归档。媒体取报道发布时间，社区取讨论提交时间，X 取原帖发布时间。",
        stories=stories,
    )
    save_json(output, brief.model_dump(mode="json", exclude_defaults=True))
    print(f"已导出 {len(ids)} 个选题到 {output.resolve()}")
