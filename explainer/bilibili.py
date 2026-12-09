"""Bilibili publishing bridge for explainer episodes via shared local `biliup` CLI."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from bilibili_publish import (
    DEFAULT_BINARY,
    SHANGHAI_TZ,
    BilibiliPublishConfig,
    BilibiliPublishError,
    BilibiliUploadRequest,
    _add_to_season,
    bilibili_status,
    build_biliup_command,
    diagnose_upload_error,
    load_bilibili_config,
    load_publish_history,
    normalize_tags,
    parse_schedule_time,
    parse_upload_output,
    record_publish_receipt,
    resolve_biliup_bin,
    resolve_cookies_path,
    save_bilibili_config,
    strip_ansi,
)
from explainer.alignment import format_bilibili_chapters
from explainer.schema import ExplainerScript
from pipeline_tasks import sanitize_text


def explainer_render_version(video_path: Path) -> str:
    """Compute a fast fingerprint for `video_path` so re-renders clear the duplicate guard."""
    target = Path(video_path)
    st = target.stat()
    h = hashlib.sha256()
    h.update(f"{st.st_size}:{st.st_mtime_ns}:".encode())
    with target.open("rb") as fh:
        h.update(fh.read(65536))
        if st.st_size > 65536:
            fh.seek(max(0, st.st_size - 65536))
            h.update(fh.read(65536))
    return f"v_{h.hexdigest()[:12]}"


def _default_explainer_title(script: ExplainerScript) -> str:
    raw = f"【{script.series_title} EP{script.episode_number}】{script.title}".strip()
    return raw[:80].strip()


def _default_explainer_desc(script: ExplainerScript) -> str:
    parts: list[str] = [script.title.strip()]
    highlights = [
        f"· {sc.title.strip()}" if sc.title.strip() else f"· {sc.chapter.strip()}"
        for sc in script.scenes
        if sc.title.strip() or sc.chapter.strip()
    ]
    if highlights:
        parts.append("本期拆解内容：\n" + "\n".join(highlights))
    return "\n\n".join(parts)


def build_explainer_bilibili_payload(
    script: ExplainerScript,
    ep_out: Path,
    cfg_root: Path,
    *,
    req: BilibiliUploadRequest | dict[str, Any] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Assemble and validate all metadata required to publish an explainer episode."""
    parsed_req = (
        req
        if isinstance(req, BilibiliUploadRequest)
        else BilibiliUploadRequest.model_validate(req or {})
    )
    out_dir = Path(ep_out).resolve()
    video_path = out_dir / f"{script.episode_id}.mp4"
    if not video_path.is_file():
        raise BilibiliPublishError("请先增量渲染生成完整成片 MP4 后再投稿 B 站。")

    cover_candidate = out_dir / "cover.jpg"
    cover_path = str(cover_candidate) if cover_candidate.is_file() else ""

    chapters_text = ""
    tl_path = out_dir / "timeline.json"
    if tl_path.is_file():
        try:
            tl = json.loads(tl_path.read_text(encoding="utf-8"))
            chapters_text = format_bilibili_chapters(tl)
        except Exception:
            chapters_text = ""

    config = load_bilibili_config(Path(cfg_root), channel="explainer")
    render_version = explainer_render_version(video_path)

    title = (
        parsed_req.title
        if parsed_req.title is not None and parsed_req.title.strip()
        else _default_explainer_title(script)
    ).strip()
    if not title:
        raise BilibiliPublishError("投稿标题不能为空")
    if len(title) > 80:
        raise BilibiliPublishError(f"投稿标题不能超过 80 字（当前 {len(title)} 字）")

    base_desc = (
        parsed_req.desc
        if parsed_req.desc is not None and parsed_req.desc.strip()
        else _default_explainer_desc(script)
    ).strip()
    include_chapters = (
        config.include_chapters
        if parsed_req.include_chapters is None
        else parsed_req.include_chapters
    )
    desc = base_desc
    if include_chapters and chapters_text and chapters_text not in desc:
        block = f"章节时间轴：\n{chapters_text}"
        combined = f"{desc}\n\n{block}" if desc else block
        if len(combined) <= 2000:
            desc = combined
        else:
            remaining = 2000 - len(block) - 2
            if remaining >= 40:
                desc = f"{desc[:remaining].rstrip()}\n\n{block}"
    if len(desc) > 2000:
        raise BilibiliPublishError(f"视频简介不能超过 2000 字（当前 {len(desc)} 字）")

    fallback_tags = ("科普动画", "人工智能", "计算机科普", script.series_title, "AI原理")
    tags = normalize_tags(parsed_req.tags, fallback=fallback_tags)
    if not tags:
        raise BilibiliPublishError("至少需要 1 个视频标签")

    tid = parsed_req.tid if parsed_req.tid is not None else config.tid
    tid_v2 = parsed_req.tid_v2 if parsed_req.tid_v2 is not None else config.tid_v2
    copyright_val = (
        parsed_req.copyright if parsed_req.copyright is not None else config.copyright
    )
    source = (
        parsed_req.source if parsed_req.source is not None else config.source
    ).strip()
    if copyright_val == 2 and not source:
        raise BilibiliPublishError("转载稿件必须填写转载来源 URL 或出处")

    publish_mode = parsed_req.publish_mode or config.publish_mode
    if parsed_req.dtime is not None and parsed_req.publish_mode is None:
        publish_mode = "scheduled"
    dtime: int | None = None
    if publish_mode == "scheduled":
        if parsed_req.dtime is None or str(parsed_req.dtime).strip() == "":
            raise BilibiliPublishError("定时发布模式必须指定发布时间（晚于当前至少 4 小时）")
        dtime = parse_schedule_time(parsed_req.dtime, now=now)

    dynamic = (
        parsed_req.dynamic if parsed_req.dynamic is not None else config.dynamic_template
    ).strip()
    no_reprint = (
        config.no_reprint if parsed_req.no_reprint is None else parsed_req.no_reprint
    )
    submit = parsed_req.submit or config.submit
    line = parsed_req.line or config.line
    limit = parsed_req.limit if parsed_req.limit is not None else config.limit
    section_id = (
        parsed_req.section_id if parsed_req.section_id is not None else config.section_id
    )

    merged_extra: dict[str, Any] = {}
    for raw_extra in (config.extra_fields, parsed_req.extra_fields):
        if raw_extra:
            merged_extra.update(json.loads(raw_extra))

    history = load_publish_history(out_dir)
    existing_receipt = next(
        (item for item in history if item.get("render_version") == render_version),
        None,
    )

    return {
        "episode_id": script.episode_id,
        "render_version": render_version,
        "video_path": str(video_path),
        "cover_path": cover_path,
        "title": title,
        "desc": desc,
        "base_desc": base_desc,
        "chapters_text": chapters_text,
        "tags": tags,
        "tid": tid,
        "tid_v2": tid_v2,
        "copyright": copyright_val,
        "source": source if copyright_val == 2 else "",
        "publish_mode": publish_mode,
        "dtime": dtime,
        "dynamic": dynamic,
        "no_reprint": bool(no_reprint),
        "include_chapters": bool(include_chapters),
        "submit": submit,
        "line": line,
        "limit": limit,
        "section_id": section_id,
        "extra_fields": (
            json.dumps(merged_extra, ensure_ascii=False, separators=(",", ":"))
            if merged_extra
            else ""
        ),
        "extra_fields_dict": merged_extra,
        "existing_receipt": existing_receipt,
        "history": history,
    }


def preflight_explainer_bilibili_upload(
    script: ExplainerScript,
    ep_out: Path,
    cfg_root: Path,
    *,
    req: BilibiliUploadRequest | dict[str, Any] | None = None,
    cookies_path: Path | None = None,
    binary: Path | None = None,
) -> tuple[BilibiliUploadRequest, dict[str, Any], Path, Path, list[str]]:
    """Validate payload, duplicate guard, binary & cookie presence before executing or queueing."""
    parsed_req = (
        req
        if isinstance(req, BilibiliUploadRequest)
        else BilibiliUploadRequest.model_validate(req or {})
    )
    payload = build_explainer_bilibili_payload(
        script, ep_out, cfg_root, req=parsed_req
    )
    if payload["existing_receipt"] and not parsed_req.force and not parsed_req.dry_run:
        prev_vid = payload["existing_receipt"].get("bvid") or "已有记录"
        raise BilibiliPublishError(
            f"当前成片版本已投稿至 B 站（{prev_vid}）。如需重复投稿，请勾选“确认重复投稿此成片”或传入 --force。"
        )
    bin_path = binary or resolve_biliup_bin()
    cpath = resolve_cookies_path(cookies_path)
    if not parsed_req.dry_run:
        if not bin_path:
            raise BilibiliPublishError("未检测到 biliup，请在弹窗中一键安装或运行 ./studio bilibili install")
        if not cpath.is_file():
            raise BilibiliPublishError(
                "尚未找到 B 站登录凭据，请先扫码登录或运行 ./studio bilibili login"
            )
    eff_bin = bin_path or DEFAULT_BINARY
    cmd = build_biliup_command(eff_bin, cpath, payload)
    return parsed_req, payload, eff_bin, cpath, cmd


def publish_explainer_to_bilibili(
    script: ExplainerScript,
    ep_out: Path,
    cfg_root: Path,
    *,
    req: BilibiliUploadRequest | dict[str, Any] | None = None,
    cookies_path: Path | None = None,
    binary: Path | None = None,
    on_log: Callable[[str], None] | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Execute `biliup upload` (or dry-run) for an explainer episode and save receipt."""
    parsed_req, payload, bin_path, cpath, cmd = preflight_explainer_bilibili_upload(
        script,
        ep_out,
        cfg_root,
        req=req,
        cookies_path=cookies_path,
        binary=binary,
    )
    if parsed_req.dry_run:
        return {
            "dry_run": True,
            "episode_id": script.episode_id,
            "target": "bilibili",
            "payload": payload,
            "command": cmd,
        }

    def _emit(msg: str) -> None:
        if on_log is not None:
            on_log(msg)
        else:
            print(msg, flush=True)

    if on_progress:
        on_progress({"stage": "bili_upload", "current": 0, "total": 100})
    _emit(f"[Bilibili] 开始上传 {script.episode_id}.mp4 -> tid={payload['tid']} ({payload['publish_mode']})")

    output_lines: list[str] = []
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )
    assert proc.stdout is not None
    last_pct = -1
    for raw_line in proc.stdout:
        clean_line = strip_ansi(raw_line).rstrip()
        if not clean_line:
            continue
        safe_line = sanitize_text(clean_line, max_len=500)
        output_lines.append(safe_line)
        _emit(f"  {safe_line}")
        pct_match = re.search(r"(\d{1,3})%", safe_line)
        if pct_match and on_progress is not None:
            pct = min(100, int(pct_match.group(1)))
            if pct >= last_pct + 5 or pct == 100:
                last_pct = pct
                on_progress({"stage": "bili_upload", "current": pct, "total": 100})

    returncode = proc.wait()
    combined = "\n".join(output_lines)
    if returncode != 0:
        reason = diagnose_upload_error(combined)
        tail = sanitize_text("\n".join(output_lines[-6:]), max_len=400)
        detail = f"{reason}\n{tail}" if tail else reason
        raise BilibiliPublishError(detail)

    parsed_ids = parse_upload_output(combined)
    season_added = False
    season_warning = ""
    vid = parsed_ids["bvid"] or (f"av{parsed_ids['aid']}" if parsed_ids["aid"] else "")
    if payload.get("section_id") and vid:
        season_added, season_warning = _add_to_season(
            bin_path, cpath, int(payload["section_id"]), vid
        )
        if season_warning:
            _emit(f"  [提示] 加入合集小节失败（不影响已投稿稿件）：{season_warning}")
    elif payload.get("section_id") and not vid:
        season_warning = "未从投稿输出中解析到 BV/AV 号，跳过自动加入合集。"

    receipt = {
        "target": "bilibili",
        "episode_id": script.episode_id,
        "render_version": payload["render_version"],
        "bvid": parsed_ids["bvid"],
        "aid": parsed_ids["aid"],
        "url": parsed_ids["url"],
        "title": payload["title"],
        "tid": payload["tid"],
        "tid_v2": payload["tid_v2"],
        "publish_mode": payload["publish_mode"],
        "dtime": payload["dtime"],
        "copyright": payload["copyright"],
        "published_at": datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds"),
        "section_id": payload["section_id"],
        "season_added": season_added,
        "season_warning": season_warning,
    }
    record_publish_receipt(Path(ep_out), receipt)
    if on_progress:
        on_progress({"stage": "done", "current": 100, "total": 100})
    _emit(f"[Bilibili] 投稿完成：{parsed_ids['bvid'] or parsed_ids['aid'] or '已提交'}")

    return {
        "episode_id": script.episode_id,
        "target": "bilibili",
        **receipt,
    }


__all__ = [
    "BilibiliPublishConfig",
    "BilibiliPublishError",
    "BilibiliUploadRequest",
    "bilibili_status",
    "build_explainer_bilibili_payload",
    "explainer_render_version",
    "load_bilibili_config",
    "load_publish_history",
    "preflight_explainer_bilibili_upload",
    "publish_explainer_to_bilibili",
    "save_bilibili_config",
]
