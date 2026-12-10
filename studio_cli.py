#!/usr/bin/env python3
"""Build a local, Chinese-language news bulletin from an editorial brief."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import uuid
import wave
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from openai import APIConnectionError, APIStatusError

from artwork import PALETTES, caption_frame, card
from broadcast import export_broadcast, video_encoder_args
from channels import get_channel
from editorial import Brief, Script, draft, save_json
from media_utils import SubtitleCue, resolve_ffmpeg, write_srt_file
from narration import perform, read_pcm
from video_targets import TARGETS, daily_targets

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "output"
FPS = 25


def _project_version() -> str:
    try:
        data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        ver = str(data.get("project", {}).get("version") or "").strip()
        if ver:
            return ver
    except OSError:
        pass
    return "0.2.0"


def export(brief, script, paths, folder, materials):
    """Measure in samples, then round absolute scene boundaries to video frames."""
    folder = folder.resolve()
    count = sum(len(s.narration) for s in script.stories)
    cues, cuts, chapters = [], [], []
    cursor, frame_end = 0, 0
    rate, _ = read_pcm(paths[0])
    with tempfile.TemporaryDirectory(dir=folder) as name, wave.open(str(folder / "narration.wav"), "wb") as wav:
        scratch = Path(name)
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        for n, story in enumerate(script.stories):
            base = card(brief, n, story, materials)
            chapters.append((cursor/rate, story.headline))
            for j, line in enumerate(story.narration):
                idx = len(cues)
                sr, raw = read_pcm(paths[idx])
                if sr != rate:
                    raise ValueError("各语音片段的采样率不一致")
                start = frame_end / FPS
                wav.writeframesraw(raw)
                cursor += len(raw) // 2
                pause = .38 if j == len(story.narration)-1 else .14
                silence = round(pause*rate)
                wav.writeframesraw(b"\x00\x00" * silence)
                cursor += silence
                image = caption_frame(base, line, (idx+1)/count, PALETTES[n % len(PALETTES)][1])
                file = f"frame-{idx:03d}.png"
                image.save(scratch / file)
                if not idx:
                    image.save(folder / "cover.jpg", quality=92)
                end = round(cursor * FPS / rate)
                cues.append(SubtitleCue(idx+1, start, end/FPS, [line]))
                cuts.extend([f"file '{file}'", f"duration {(end-frame_end)/FPS:.6f}"])
                frame_end = end
        # Finalize the WAV header before FFmpeg opens it.
        wav.close()
        cuts.append(f"file '{file}'")
        (scratch / "frames.txt").write_text("\n".join(cuts)+"\n")
        ff = resolve_ffmpeg()
        command = [ff, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "concat", "-safe", "1", "-i", "frames.txt", "-i", str(folder / "narration.wav"),
            "-map", "0:v", "-map", "1:a", "-r", str(FPS), "-t", f"{cursor/rate:.6f}",
            *video_encoder_args(ff, crf="19"),
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "video.mp4"]
        subprocess.run(command, cwd=scratch, check=True)
        (scratch / "video.mp4").replace(folder / "video.mp4")

    write_srt_file(cues, folder / "captions.srt")
    entries = []
    for (start, title), source in zip(chapters, brief.stories, strict=True):
        m, s = divmod(int(start), 60)
        entries.append(f"{m:02}:{s:02}  {title}\n{source.source}  {source.url}")
    (folder / "sources.txt").write_text("\n\n".join(entries)+"\n", encoding="utf-8")
    return cursor/rate


def main():
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description="CueStudio：本地优先的多工坊 AI 视频制片工作室（资讯简报 / 大模型周榜 / Remotion 科普动画）")
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {_project_version()}",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    local = sub.add_parser("ui", help="启动 CueStudio 本地制片控制台")
    local.add_argument("--host", default=None, help="监听地址（默认 127.0.0.1 或 $STUDIO_UI_HOST）")
    local.add_argument("--port", type=int, default=8740)
    local.add_argument("--channel", default="ai", help="默认打开的频道目录")
    local.add_argument("--output-dir", type=Path, default=None)
    setup_cmd = sub.add_parser("setup", help="初始化 .env、隔离版 Playwright CLI 与基础依赖检测")
    setup_cmd.add_argument("--with-models", action="store_true", help="一并下载必需的本地中文 TTS 模型权重")
    setup_cmd.add_argument("--skip-playwright", action="store_true", help="跳过安装项目隔离版 Playwright CLI")
    setup_cmd.add_argument(
        "--tts",
        choices=["auto", "mlx", "volc", "edge", "openai", "http"],
        default="auto",
        help="首次创建 .env 时的默认 TTS 引擎（auto 在 Apple Silicon 选 mlx，其余平台选 edge）",
    )
    setup_cmd.add_argument(
        "--hf-mirror",
        action="store_true",
        help="首次创建 .env 时将 HF_ENDPOINT 设为 https://hf-mirror.com",
    )
    clean = sub.add_parser("cleanup", help="清理旧成片版本、无引用配音缓存并轮转大日志")
    clean.add_argument("--keep-renders", type=int, default=2, help="每期保留的最新渲染版本数")
    clean.add_argument("--no-prune-audio", action="store_true", help="跳过无引用音频缓存清理")
    clean.add_argument("--max-log-mb", type=float, default=10.0, help="日志超过多少 MB 时自动轮转")
    clean.add_argument("--channel", default="ai", help="清理指定频道输出目录")
    clean.add_argument("--output-dir", type=Path, default=None)
    titler = sub.add_parser("titles", help="为指定期号（默认最新一期）生成 5 个高点击率发布标题与标签")
    titler.add_argument("edition", nargs="?", type=Path, help="期号目录路径，默认自动选择最新一期")
    titler.add_argument("--lang", choices=["zh", "en"], default="zh", help="发布文案语言：zh（中文）或 en（英文 YouTube）")
    titler.add_argument("--style", default="", help="额外风格偏好，例如：偏B站硬核、YouTube tech deep-dive")
    titler.add_argument("--channel", default="ai", help="指定频道（默认 ai）")
    titler.add_argument("--output-dir", type=Path, default=None)

    bili_cmd = sub.add_parser("bilibili", help="管理 B 站投稿工具 biliup 与登录态")
    bili_sub = bili_cmd.add_subparsers(dest="bilibili_action", required=True)
    bili_status_cmd = bili_sub.add_parser("status", help="查看 biliup 工具、登录状态与频道默认投稿配置")
    bili_status_cmd.add_argument("--channel", default="ai", help="指定频道（默认 ai）")
    bili_status_cmd.add_argument("--output-dir", type=Path, default=None)
    bili_status_cmd.add_argument("--cookies", type=Path, default=None, help="自定义 cookies.json 路径")
    bili_install_cmd = bili_sub.add_parser("install", help="自动下载并安装 biliup 到项目 .tools/bin/")
    bili_install_cmd.add_argument("--version", default=None, help="指定 Release 版本号（如 v1.3.8），默认下载最新版")
    bili_login_cmd = bili_sub.add_parser("login", help="扫码或短信登录 B 站并保存 cookies.json")
    bili_login_cmd.add_argument("--cookies", type=Path, default=None, help="自定义 cookies.json 路径")
    bili_renew_cmd = bili_sub.add_parser("renew", help="验证并续期 B 站登录凭据")
    bili_renew_cmd.add_argument("--cookies", type=Path, default=None, help="自定义 cookies.json 路径")
    bili_seasons_cmd = bili_sub.add_parser("seasons", help="列出当前账号下的 B 站合集与小节 ID")
    bili_seasons_cmd.add_argument("--cookies", type=Path, default=None, help="自定义 cookies.json 路径")

    pub_cmd = sub.add_parser("publish", help="将已制作完成的成片自动投稿到目标平台（目前支持 B 站）")
    pub_cmd.add_argument("edition", nargs="?", type=Path, help="期号目录路径，默认自动选择最新一期")
    pub_cmd.add_argument("--target", choices=["bilibili"], default="bilibili", help="目标平台（默认 bilibili）")
    pub_cmd.add_argument("--channel", default="ai", help="指定频道（默认 ai）")
    pub_cmd.add_argument("--output-dir", type=Path, default=None)
    pub_cmd.add_argument("--cookies", type=Path, default=None, help="自定义 cookies.json 路径")
    pub_cmd.add_argument("--title", default=None, help="覆盖投稿标题（默认使用审定选中的发布标题）")
    pub_cmd.add_argument("--desc", default=None, help="覆盖视频简介")
    pub_cmd.add_argument("--desc-mode", choices=["long", "short"], default=None, help="使用详细版或精简版简介")
    pub_cmd.add_argument("--tags", default=None, help="覆盖标签（英文逗号分隔，最多 10 个）")
    pub_cmd.add_argument("--tid", type=int, default=None, help="覆盖 B 站分区 ID")
    pub_cmd.add_argument("--tid-v2", type=int, default=None, help="指定新版分区 tid_v2")
    pub_cmd.add_argument("--copyright", type=int, choices=[1, 2], default=None, help="1-自制，2-转载")
    pub_cmd.add_argument("--source", default=None, help="转载来源 URL（--copyright 2 时必填）")
    pub_cmd.add_argument("--mode", dest="publish_mode", choices=["only_self", "scheduled", "public"], default=None, help="发布可见模式（默认 only_self 仅自己可见）")
    pub_cmd.add_argument("--schedule", default=None, help="定时发布时间（支持 +5h / 2026-12-08 20:00 / 10位时间戳）")
    pub_cmd.add_argument("--dynamic", default=None, help="同步发布的空间动态文案")
    pub_cmd.add_argument("--line", default=None, help="指定上传线路（如 auto / bda2 / bldsa / tx）")
    pub_cmd.add_argument("--submit", choices=["web", "app", "b-cut-android"], default=None, help="提交接口（默认 web）")
    pub_cmd.add_argument("--limit", type=int, default=None, help="单文件上传并发数（1-8）")
    pub_cmd.add_argument("--section-id", type=int, default=None, help="投稿完成后自动加入的合集小节 ID")
    pub_cmd.add_argument("--no-chapters", action="store_true", help="不在简介末尾自动附带章节时间轴")
    pub_cmd.add_argument("--extra-fields", default=None, help="透传给 biliup 的扩展 JSON 参数")
    pub_cmd.add_argument("--force", action="store_true", help="即使当前成片已有投稿记录也强制再次投稿")
    pub_cmd.add_argument("--dry-run", action="store_true", help="仅校验参数并打印最终执行的 biliup 命令，不实际上传")

    lb_cmd = sub.add_parser("leaderboards", help="抓取、归档与查看大模型跑分及调用量周榜")
    lb_sub = lb_cmd.add_subparsers(dest="lb_action", required=True)
    lb_fetch = lb_sub.add_parser("fetch", help="抓取最新多源榜单并保存每周快照")
    lb_fetch.add_argument("--sources", default=None, help="逗号分隔的数据源（openrouter,aa,lmarena,livebench,swebench,hf）")
    lb_fetch.add_argument("--week", default=None, help="指定快照周次（如 2026-W50），默认当前北京时间 ISO 周")
    lb_fetch.add_argument("--output-dir", type=Path, default=None, help="输出根目录或 leaderboards 目录")
    lb_fetch.add_argument("--no-diff", action="store_true", help="跳过与上一周快照的升降对比")
    lb_fetch.add_argument("--json", action="store_true", help="输出完整结构化 JSON")

    lb_show = lb_sub.add_parser("show", help="查看已归档的大模型榜单快照")
    lb_show.add_argument("--week", default=None, help="指定周次（如 2026-W50），默认最新一期")
    lb_show.add_argument("--board", default=None, help="仅查看指定榜单 ID（如 openrouter_usage / artificial_analysis）")
    lb_show.add_argument("--top", type=int, default=10, help="每个榜单展示前几名（默认 10）")
    lb_show.add_argument("--output-dir", type=Path, default=None, help="输出根目录或 leaderboards 目录")
    lb_show.add_argument("--json", action="store_true", help="输出结构化 JSON")

    lb_hist = lb_sub.add_parser("history", help="列出本地已归档的所有周度快照")
    lb_hist.add_argument("--output-dir", type=Path, default=None, help="输出根目录或 leaderboards 目录")
    lb_hist.add_argument("--json", action="store_true", help="输出 JSON 格式历史索引")

    lb_video = lb_sub.add_parser("video", help="基于周度榜单快照制作动态数据可视化视频（默认 B 站 16:9）")
    lb_video.add_argument("--week", default=None, help="指定周次（如 2026-W50），默认最新一期")
    lb_video.add_argument("--fetch", action="store_true", help="出片前先联网抓取最新一期榜单")
    lb_video.add_argument("--target", action="append", choices=TARGETS, help="指定出片平台（默认仅 bilibili）")
    lb_video.add_argument("--prepare", action="store_true", help="仅准备稿件与图表数据，不合成配音与视频")
    lb_video.add_argument("--no-llm", action="store_true", help="使用纯数据确定性口播稿，不调用大模型润色")
    lb_video.add_argument("--output-dir", type=Path, default=None, help="输出根目录或 leaderboards 目录")

    edition_cmd = sub.add_parser("edition", help="按频道制作日报（支持内置与自定义频道）")
    edition_cmd.add_argument("--channel", default="ai", help="选择资讯频道（默认 ai）")
    edition_cmd.add_argument("--date", type=date.fromisoformat, help="北京时间期号，默认今天")
    edition_cmd.add_argument("--html", type=Path, help="回放已保存的原始日报网页（仅适用于 ai 频道）")
    ed_dest = edition_cmd.add_mutually_exclusive_group()
    ed_dest.add_argument("--target", action="append", choices=TARGETS, help="指定出片平台（可重复）；默认制作 B 站、YouTube、抖音三版")
    ed_stage = edition_cmd.add_mutually_exclusive_group()
    ed_stage.add_argument("--topics-only", action="store_true", help="只导出完整选题单和全部来源链接")
    ed_stage.add_argument("--prepare", action="store_true", help="准备编辑所需的稿件和证据截图")
    edition_cmd.add_argument("--output-dir", type=Path, default=None)
    hexi = sub.add_parser("hex", help="何夕2077 全量日报，从选题、截图到配音和 MP4")
    hexi.add_argument("--date", type=date.fromisoformat, help="北京时间期号，默认今天")
    hexi.add_argument("--html", type=Path, help="回放已保存的原始日报网页")
    destination = hexi.add_mutually_exclusive_group()
    destination.add_argument("--target", action="append", choices=TARGETS, help="指定出片平台（可重复）；默认制作 B 站、YouTube、抖音三版")
    destination.add_argument("--lang", choices=["zh", "en", "both"], help=argparse.SUPPRESS)  # Old automation
    stage = hexi.add_mutually_exclusive_group()
    stage.add_argument("--topics-only", action="store_true", help="只导出完整选题单和全部来源链接")
    stage.add_argument("--prepare", action="store_true", help="准备编辑所需的稿件和证据截图")
    hexi.add_argument("--output-dir", type=Path, default=None)
    inbox = sub.add_parser("intake", aliases=["monitor"], help="采集并归并新闻；monitor 会主动查询 X")
    inbox.add_argument("--date", type=date.fromisoformat, help="北京时间日期，默认今天")
    inbox.add_argument("--feed", action="append", help="RSS 地址，可重复，默认使用项目订阅")
    inbox.add_argument("--x-index", action="append", help="含 X 原帖链接的公开线索页，可重复，默认橘鸦和听说了吗")
    inbox.add_argument("--x-api", action="store_true", help="使用已选的 X 服务主动查询账号名单")
    inbox.add_argument("--x-provider", choices=["auto", "official", "twitterapi-io"], help="主动 X 读取服务，默认使用 .env 的 X_PROVIDER 或 auto")
    inbox.add_argument("--x-account", action="append", help="主动查询的 X 账号，可重复，默认使用内置观察名单")
    inbox.add_argument("--x-pages", type=int, choices=range(1, 11), default=2, help="每个查询窗口最多读取的页数")
    inbox.add_argument("--database", type=Path, default=OUTPUT/"intake"/"news.sqlite3")
    inbox.add_argument("-o", "--output", type=Path, help="候选 JSON，默认按日期与运行编号生成")
    choose = sub.add_parser("shortlist", help="按事件或候选 ID 生成编辑素材，保留所选事件的原文链接")
    choose.add_argument("inbox", type=Path)
    choose.add_argument("ids", nargs="+")
    choose.add_argument("-o", "--output", required=True, type=Path)
    fetch = sub.add_parser("collect", help="从 RSS 或 Atom 收集可编辑的新闻素材")
    fetch.add_argument("feeds", nargs="*", help="订阅地址，默认采用五个公开订阅")
    window = fetch.add_mutually_exclusive_group()
    window.add_argument("--hours", type=int, help="滚动时间窗口（小时）")
    window.add_argument("--date", type=date.fromisoformat, help="北京时间自然日，YYYY-MM-DD，默认今天")
    fetch.add_argument("--limit", type=int, choices=range(1,9), default=3)
    fetch.add_argument("-o", "--output", type=Path, default=OUTPUT/"brief.json")
    grab = sub.add_parser("capture", help="实截原文标题和佐证段落，输出带图素材")
    grab.add_argument("brief",type=Path)
    grab.add_argument("-o","--output",type=Path,required=True)
    for name, help_text in [("build","大模型写稿并生成影片"), ("draft","只用大模型写稿"),
                            ("render","用已审过的稿件生成影片"), ("demo","用随附的真实稿件离线生成样片")]:
        cmd = sub.add_parser(name, help=help_text)
        if name != "demo":
            cmd.add_argument("brief", type=Path, help="素材 JSON")
        if name == "render":
            cmd.add_argument("script", type=Path, help="口播稿 JSON")
        if name == "draft":
            cmd.add_argument("-o", "--output", type=Path, default=OUTPUT/"script.json")
        else:
            cmd.add_argument("--voice", type=Path, help="使用参考 WAV 克隆音色，默认使用可导演的预设音色")
            cmd.add_argument("--classic", action="store_true", help="使用第一版静态新闻卡片")
            cmd.add_argument("--output-dir", type=Path, default=OUTPUT, help="成片输出根目录")
    args = parser.parse_args()
    def resolve_channel_dir(channel_id, out_dir):
        if out_dir is not None:
            return out_dir
        subdir = get_channel(channel_id).storage_subdir
        env_out = os.getenv("STUDIO_OUTPUT_DIR", "").strip()
        if env_out:
            cand = Path(env_out).expanduser()
            base = cand if cand.is_absolute() else (ROOT / cand)
            if base.name == subdir:
                return base
            return base / subdir
        return OUTPUT / subdir

    if args.command == "setup":
        from studio_setup import run_setup

        raise SystemExit(
            run_setup(
                with_models=args.with_models,
                skip_playwright=args.skip_playwright,
                tts_provider=args.tts,
                hf_endpoint="https://hf-mirror.com" if args.hf_mirror else None,
            )
        )
    if args.command == "ui":
        from local_editor import serve
        return serve(
            resolve_channel_dir(args.channel, args.output_dir),
            args.port,
            host=args.host,
        )
    if args.command == "bilibili":
        from bilibili_publish import (
            bilibili_status,
            install_biliup,
            list_biliup_seasons,
            renew_biliup_login,
            run_biliup_login,
        )

        if args.bilibili_action == "install":
            installed = install_biliup(version=args.version)
            from bilibili_publish import biliup_version

            print(f"已安装 biliup：{installed} ({biliup_version(installed)})")
            return
        if args.bilibili_action == "login":
            code = run_biliup_login(cookies_path=args.cookies)
            if code != 0:
                raise SystemExit(code)
            return
        if args.bilibili_action == "renew":
            res = renew_biliup_login(cookies_path=args.cookies)
            print(res["message"])
            if not res["ok"]:
                raise SystemExit(1)
            return
        if args.bilibili_action == "seasons":
            out = list_biliup_seasons(cookies_path=args.cookies)
            print(out or "当前账号下暂无合集")
            return
        out_dir = resolve_channel_dir(args.channel, args.output_dir).resolve()
        st = bilibili_status(out_dir, channel=args.channel, cookies_path=args.cookies)
        b_info = st["binary"]
        c_info = st["cookies"]
        cfg = st["config"]
        print("=== B 站自动投稿状态 ===")
        print(f"biliup 工具: {'已安装 ' + b_info['version'] + ' (' + b_info['path'] + ')' if b_info['installed'] else '未安装（运行 ./studio bilibili install）'}")
        if c_info["has_session"]:
            acct = f"账号 {c_info['mid_masked']}" if c_info["mid_masked"] else "已登录"
            exp = f"，有效期至 {c_info['expires_at']}" if c_info["expires_at"] else ""
            print(f"登录凭据: 已就绪（{acct}{exp}，路径 {c_info['path']}）")
        elif c_info["exists"]:
            print(f"登录凭据: 文件异常或已失效（{c_info['path']}，建议运行 ./studio bilibili login）")
        else:
            print(f"登录凭据: 未登录（运行 ./studio bilibili login，保存路径 {c_info['path']}）")
        print(
            f"频道默认配置 [{args.channel}]: 分区 tid={cfg['tid']}"
            + (f" / tid_v2={cfg['tid_v2']}" if cfg.get("tid_v2") else "")
            + f"，模式={cfg['publish_mode']}，接口={cfg['submit']}，线路={cfg['line']}"
            + (f"，合集小节={cfg['section_id']}" if cfg.get("section_id") else "")
        )
        return
    if args.command == "publish":
        import shlex

        from bilibili_publish import parse_schedule_time, publish_to_bilibili
        from local_editor import editions

        out_dir = resolve_channel_dir(args.channel, args.output_dir).resolve()
        folder = args.edition.resolve() if args.edition else None
        if folder is None:
            found = editions(out_dir)
            if not found:
                raise ValueError("尚未找到已生成的期号，请先运行 ./studio edition")
            folder = found[0]
        ch_root = (
            args.output_dir.resolve()
            if args.output_dir is not None
            else (folder.parents[1] if args.edition is not None and len(folder.parents) >= 2 else out_dir)
        )
        req_dict: dict = {
            "force": args.force,
            "dry_run": args.dry_run,
        }
        if args.title is not None:
            req_dict["title"] = args.title
        if args.desc is not None:
            req_dict["desc"] = args.desc
        if args.desc_mode is not None:
            req_dict["desc_mode"] = args.desc_mode
        if args.tags is not None:
            req_dict["tags"] = args.tags
        if args.tid is not None:
            req_dict["tid"] = args.tid
        if args.tid_v2 is not None:
            req_dict["tid_v2"] = args.tid_v2
        if args.copyright is not None:
            req_dict["copyright"] = args.copyright
        if args.source is not None:
            req_dict["source"] = args.source
        if args.schedule is not None:
            if args.publish_mode not in (None, "scheduled"):
                raise ValueError("--schedule 仅能用于定时发布模式（--mode scheduled）")
            req_dict["publish_mode"] = "scheduled"
            req_dict["dtime"] = parse_schedule_time(args.schedule)
        elif args.publish_mode is not None:
            req_dict["publish_mode"] = args.publish_mode
        if args.dynamic is not None:
            req_dict["dynamic"] = args.dynamic
        if args.line is not None:
            req_dict["line"] = args.line
        if args.submit is not None:
            req_dict["submit"] = args.submit
        if args.limit is not None:
            req_dict["limit"] = args.limit
        if args.section_id is not None:
            req_dict["section_id"] = args.section_id
        if args.no_chapters:
            req_dict["include_chapters"] = False
        if args.extra_fields is not None:
            req_dict["extra_fields"] = args.extra_fields

        result = publish_to_bilibili(
            folder,
            ch_root,
            channel=args.channel,
            req=req_dict,
            cookies_path=args.cookies,
        )
        if result.get("dry_run"):
            p = result["payload"]
            print("=== B 站投稿 Dry-Run 预览 ===")
            print(f"期号: {p['edition']} (成片版本 {p['render_version']})")
            print(f"视频: {p['video_path']}")
            if p["cover_path"]:
                print(f"封面: {p['cover_path']}")
            print(f"标题: {p['title']}")
            print(f"分区: tid={p['tid']}" + (f" / tid_v2={p['tid_v2']}" if p.get("tid_v2") else ""))
            print(f"标签: {', '.join(p['tags'])}")
            print(
                f"模式: {p['publish_mode']}"
                + (
                    f" (dtime={p['dtime']} / {datetime.fromtimestamp(p['dtime'], ZoneInfo('Asia/Shanghai')).strftime('%Y-%m-%d %H:%M:%S')})"
                    if p.get("dtime")
                    else ""
                )
            )
            print(f"接口/线路: submit={p['submit']}, line={p['line']}, limit={p['limit']}")
            print(f"简介:\n{p['desc']}")
            print(f"\n执行命令:\n{shlex.join(result['command'])}")
            return
        print("B 站投稿已完成！")
        print(f"标题: {result['title']}")
        if result.get("bvid"):
            print(f"BV号: {result['bvid']}")
        if result.get("url"):
            print(f"链接: {result['url']}")
        print(f"模式: {result['publish_mode']}")
        if result.get("season_added") and result.get("section_id"):
            print(f"合集: 已加入小节 {result['section_id']}")
        if result.get("season_warning"):
            print(f"合集提示: {result['season_warning']}")
        return
    if args.command == "cleanup":
        from maintenance import cleanup_storage

        result = cleanup_storage(
            resolve_channel_dir(args.channel, args.output_dir),
            ROOT,
            keep_renders=args.keep_renders,
            prune_audio=not args.no_prune_audio,
            max_log_mb=args.max_log_mb,
        )
        print(
            f"清理完成：删除旧成片 {result['removed_renders']} 个，"
            f"无引用配音 {result['removed_audio']} 个，轮转日志 {result['rotated_logs']} 个，"
            f"释放 {result['freed_human']}（磁盘剩余 {result['summary']['volume_free_human']}）"
        )
        return
    if args.command == "titles":
        from hexnews import write_script
        from local_editor import (
            apply_plan,
            editions,
            ensure_publish_titles,
            load_copy,
            load_plan,
            script_path_for,
        )

        out_dir = resolve_channel_dir(args.channel, args.output_dir)
        folder = args.edition.resolve() if args.edition else None
        if folder is None:
            found = editions(out_dir.resolve())
            if not found:
                raise ValueError("尚未找到已生成的期号，请先运行 ./studio edition --prepare")
            folder = found[0]
        raw_brief = Brief.model_validate_json((folder / "brief.json").read_bytes())
        if not script_path_for(folder, args.lang).is_file():
            write_script(raw_brief, folder, lang=args.lang)
        raw_script, _ = load_copy(folder, lang=args.lang)
        plan = load_plan(folder, [s.id for s in raw_brief.stories], lang=args.lang)
        active_brief, active_script = apply_plan(raw_brief, raw_script, plan, drop_excluded=True)
        pack = ensure_publish_titles(
            folder,
            active_brief,
            active_script,
            lang=args.lang,
            refresh=True,
            style_hint=args.style,
        )
        lang_tag = "EN · YouTube" if args.lang == "en" else "ZH"
        print(f"=== {raw_brief.date} [{lang_tag}] 推荐发布标题 ===")
        for i, opt in enumerate(pack["titles"], 1):
            print(f"{i}. [{opt['style']}] {opt['title']}")
            if opt.get("reason"):
                print(f"   抓手: {opt['reason']}")
        if pack.get("description_long"):
            print("\n=== 详细版简介（YouTube / B站）===\n" + pack["description_long"])
        if pack.get("description_short"):
            print("\n=== 精简版简介 ===\n" + pack["description_short"])
        if pack.get("tags"):
            print("\n标签: " + " ".join(f"#{t}" for t in pack["tags"]))
        return
    if args.command == "edition":
        from sources_config import effective_channel_profile

        out_dir = resolve_channel_dir(args.channel, args.output_dir)
        selected = daily_targets({"targets": args.target})
        languages = tuple(dict.fromkeys(TARGETS[key].lang for key in selected))
        eff_ch = effective_channel_profile(args.channel)
        if args.channel == "leaderboards":
            if args.html:
                raise ValueError("--html 仅适用于 ai 频道")
            from leaderboard_edition import ensure_and_prepare_leaderboard_edition

            folder = ensure_and_prepare_leaderboard_edition(
                day=args.date,
                output_dir=out_dir,
            )
            if args.topics_only:
                print(f"榜单期号素材：{folder / 'brief.json'}")
                return
        elif eff_ch.source_kind == "hex2077":
            from hexnews import run_edition

            args.output_dir = out_dir
            folder = run_edition(args, languages=languages if args.prepare else ())
        else:
            if args.html:
                raise ValueError("--html 仅适用于 ai 频道")
            from curated_news import run_channel_edition

            folder = run_channel_edition(
                args.channel,
                day=args.date,
                output_dir=out_dir,
                topics_only=args.topics_only,
                languages=languages if args.prepare else (),
            )
        if args.topics_only or args.prepare:
            return
        from local_editor import render_dir
        from pipeline_tasks import DeliveryError, render_deliveries
        from program_audio import load_program

        try:
            result = render_deliveries(
                folder,
                selected,
                load_program(out_dir, channel=args.channel),
                channel=args.channel,
            )
        except DeliveryError as exc:
            result = exc.result
        for key, film in result["deliveries"].items():
            print(f"{TARGETS[key].label} 成片：{render_dir(folder, film['version']) / 'video.mp4'}", flush=True)
        if result["failures"]:
            raise SystemExit("未完成：" + "、".join(TARGETS[key].label for key in result["failures"]))
        return
    if args.command == "hex":
        from sources_config import effective_channel_profile

        out_dir = resolve_channel_dir("ai", args.output_dir)
        selected = daily_targets({"targets": args.target, "lang": args.lang})
        languages = tuple(dict.fromkeys(TARGETS[key].lang for key in selected))
        eff_ch = effective_channel_profile("ai")
        if eff_ch.source_kind == "multi_source" and not args.html:
            from curated_news import run_channel_edition

            folder = run_channel_edition(
                "ai",
                day=args.date,
                output_dir=out_dir,
                topics_only=args.topics_only,
                languages=languages if args.prepare else (),
            )
        else:
            from hexnews import run_edition

            args.output_dir = out_dir
            folder = run_edition(args, languages=languages if args.prepare else ())
        if args.topics_only or args.prepare:
            return
        from local_editor import render_dir
        from pipeline_tasks import DeliveryError, render_deliveries
        from program_audio import load_program

        try:
            result = render_deliveries(folder, selected, load_program(out_dir, channel="ai"))
        except DeliveryError as exc:
            result = exc.result
        for key, film in result["deliveries"].items():
            print(f"{TARGETS[key].label} 成片：{render_dir(folder, film['version']) / 'video.mp4'}", flush=True)
        if result["failures"]:
            raise SystemExit("未完成：" + "、".join(TARGETS[key].label for key in result["failures"]))
        return
    if args.command in {"intake", "monitor"}:
        from intake import intake
        if args.command == "monitor":
            args.x_api = True
        return intake(args, monitor=args.command == "monitor")
    if args.command == "shortlist":
        from intake import select_candidates
        return select_candidates(args.inbox, args.ids, args.output)
    if args.command == "capture":
        from capture import capture
        capture(args.brief,args.output,OUTPUT/"playwright")
        return
    if args.command == "leaderboards":
        from leaderboards import (
            compute_snapshot_diff,
            fetch_weekly_snapshot,
            format_snapshot_report,
            load_latest_snapshot,
            load_snapshot,
            resolve_leaderboards_dir,
            save_weekly_snapshot,
        )

        store_dir = resolve_leaderboards_dir(args.output_dir)
        if args.lb_action == "fetch":
            sources = (
                [s.strip() for s in args.sources.split(",") if s.strip()]
                if args.sources
                else None
            )
            snap = fetch_weekly_snapshot(sources=sources, week=args.week)
            if not args.no_diff:
                prev = load_latest_snapshot(store_dir, before_week=snap.week)
                compute_snapshot_diff(snap, prev)
            saved_path = save_weekly_snapshot(snap, store_dir)
            if args.json:
                print(snap.model_dump_json(indent=2))
            else:
                print(format_snapshot_report(snap, top=5))
                print(f"\n已归档每周快照：{saved_path}")
            if snap.summary.get("ok_count", 0) == 0 and snap.summary.get("failed_count", 0) > 0:
                raise SystemExit("所有榜单数据源均抓取失败，请检查网络连接或稍后重试")
            return
        if args.lb_action == "show":
            if args.week:
                target_path = store_dir / "weekly" / f"{args.week}.json"
                if not target_path.is_file():
                    raise ValueError(f"未找到 {args.week} 的榜单快照：{target_path}")
                snap = load_snapshot(target_path)
            else:
                snap = load_latest_snapshot(store_dir)
                if snap is None:
                    raise ValueError("尚未抓取过榜单快照，请先运行 ./studio leaderboards fetch")
            if args.json:
                if args.board:
                    if args.board not in snap.boards:
                        raise ValueError(f"未找到榜单 '{args.board}'")
                    print(snap.boards[args.board].model_dump_json(indent=2))
                else:
                    print(snap.model_dump_json(indent=2))
            else:
                print(format_snapshot_report(snap, board_filter=args.board, top=args.top))
            return
        if args.lb_action == "history":
            index_path = store_dir / "index.json"
            records = (
                json.loads(index_path.read_text(encoding="utf-8"))
                if index_path.is_file()
                else []
            )
            if args.json:
                print(json.dumps(records, ensure_ascii=False, indent=2))
                return
            if not records:
                print(f"暂无归档快照（目录：{store_dir}），请运行 ./studio leaderboards fetch")
                return
            print(f"=== 大模型榜单周度历史索引 ({store_dir}) ===")
            for rec in records:
                ok_n = len(rec.get("ok_boards") or [])
                fail_n = len(rec.get("failed_boards") or [])
                prev_w = rec.get("previous_week") or "-"
                print(
                    f"• {rec.get('week')} ({rec.get('snapshot_date')}) | "
                    f"成功 {ok_n} 榜 / 失败 {fail_n} 榜 | 基线 {prev_w}"
                )
            return
        if args.lb_action == "video":
            from leaderboard_edition import (
                prepare_leaderboard_edition,
                render_leaderboard_edition,
            )
            from local_editor import render_dir
            from pipeline_tasks import DeliveryError

            if args.fetch:
                snap = fetch_weekly_snapshot(week=args.week)
                prev = load_latest_snapshot(store_dir, before_week=snap.week)
                compute_snapshot_diff(snap, prev)
                save_weekly_snapshot(snap, store_dir)
            elif args.week:
                target_path = store_dir / "weekly" / f"{args.week}.json"
                if not target_path.is_file():
                    raise ValueError(f"未找到 {args.week} 的榜单快照：{target_path}")
                snap = load_snapshot(target_path)
            else:
                snap = load_latest_snapshot(store_dir)
                if snap is None:
                    raise ValueError("尚未抓取过榜单快照，请先运行 ./studio leaderboards fetch")

            folder = prepare_leaderboard_edition(
                snap,
                output_dir=store_dir,
                use_llm=not args.no_llm,
            )
            print(f"榜单期号目录：{folder}", flush=True)
            if args.prepare:
                return

            selected = daily_targets({"targets": args.target or ["bilibili"]})
            try:
                result = render_leaderboard_edition(
                    folder,
                    targets=selected,
                    output_dir=store_dir,
                )
            except DeliveryError as exc:
                result = exc.result
            for key, film in result["deliveries"].items():
                rdir = render_dir(folder, film["version"])
                q_path = rdir / "quality.json"
                dur = ""
                if q_path.is_file():
                    q_data = json.loads(q_path.read_text(encoding="utf-8"))
                    dur = f" ({q_data.get('duration_seconds', 0):.1f} 秒)"
                print(f"{TARGETS[key].label} 成片{dur}：{rdir / 'video.mp4'}", flush=True)
                print(f"  封面：{rdir / 'cover.jpg'}", flush=True)
                print(f"  字幕：{rdir / 'captions.srt'}", flush=True)
                ch_path = rdir / "chapters.json"
                if ch_path.is_file():
                    chs = json.loads(ch_path.read_text(encoding="utf-8"))
                    for ch_item in chs:
                        sec = float(ch_item.get("start") or 0.0)
                        print(f"  [{int(sec) // 60:02d}:{int(sec) % 60:02d}] {ch_item.get('title')}", flush=True)
            if result["failures"]:
                raise SystemExit("未完成：" + "、".join(TARGETS[key].label for key in result["failures"]))
            return

    if args.command == "collect":
        from feeds import DEFAULT_FEEDS, collect
        if args.hours is not None and args.hours < 1:
            raise ValueError("--hours 必须大于零")
        day = args.date or (None if args.hours else datetime.now(ZoneInfo("Asia/Shanghai")).date())
        brief = collect(args.feeds or DEFAULT_FEEDS, args.hours, args.limit, day)
        save_json(args.output, brief.model_dump(mode="json"))
        print(f"已收集 {len(brief.stories)} 条新闻：{args.output.resolve()}")
        return
    example = ROOT/"examples/briefing-2026-12-03"
    brief_file = example/"edition.json" if args.command == "demo" else args.brief.resolve()
    brief = Brief.model_validate_json(brief_file.read_bytes())
    if args.command in {"build","draft"}:
        print("正在调用大模型写稿…", flush=True)
        document = draft(brief)
    else:
        script_file = example/"script.json" if args.command == "demo" else args.script
        document = json.loads(script_file.read_bytes())
    if args.command == "draft":
        save_json(args.output, document)
        print(args.output.resolve())
        return
    if document.get("date", brief.date.isoformat()) != brief.date.isoformat():
        raise ValueError("口播稿与素材的日期不一致")
    script = Script.model_validate(document).check_sources(brief)
    dirname = f"{brief.date}_{datetime.now():%H%M%S}_{uuid.uuid4().hex[:6]}"
    folder = (args.output_dir / dirname).resolve()
    folder.mkdir(parents=True)
    save_json(folder/"script.json", document)
    stored_brief = brief.model_dump(mode="json")
    for index, source in enumerate(brief.stories):
        if source.image:
            src = brief_file.parent / source.image
            dest = folder / f"source-{index+1}{src.suffix}"
            shutil.copyfile(src, dest)
            stored_brief["stories"][index]["image"] = dest.name
        if source.evidence_image:
            src = brief_file.parent / source.evidence_image
            dest = folder / f"evidence-{index+1}{src.suffix}"
            shutil.copyfile(src, dest)
            stored_brief["stories"][index]["evidence_image"] = dest.name
        if source.supporting_image:
            src = brief_file.parent / source.supporting_image
            dest = folder / f"supporting-{index+1}{src.suffix}"
            shutil.copyfile(src, dest)
            stored_brief["stories"][index]["supporting_image"] = dest.name
    save_json(folder / "brief.json", stored_brief)
    print(f"本期工程：{folder}", flush=True)
    from broadcast import chapter_groups
    from program_audio import load_program

    daily = bool(brief.digest_url) and not args.classic
    edition_root = (
        brief_file.parent.parents[1]
        if (brief_file.parent / ".edition.lock").exists()
        else OUTPUT / "hex2077"
    )
    program = load_program(edition_root) if daily else None
    groups = chapter_groups(brief, script, program)
    lines, beats = zip(
        *(pair for _, _, _, _, segments in groups for pair in segments), strict=True
    )
    if daily and not args.voice:
        from hexmedia import anchor_audio

        paths = anchor_audio(lines, edition_root / ".audio")
    else:
        paths = perform(
            lines,
            beats,
            args.output_dir.resolve() / ".audio-cache",
            args.voice.resolve() if args.voice else None,
        )
    if args.classic:
        duration = export(brief, script, paths, folder, brief_file.parent)
    else:
        duration = export_broadcast(
            brief, script, paths, folder, brief_file.parent, program=program
        )
    if daily:
        from hexmedia import verify_film, watch_page

        chapters = json.loads((folder / "chapters.json").read_bytes())
        manifest = brief_file.parent / "evidence.json"
        if manifest.is_file():
            records = json.loads(manifest.read_bytes())
            if isinstance(records, list):
                for record, source in zip(
                    records, stored_brief["stories"], strict=True
                ):
                    record["file"] = source["evidence_image"]
                watch_page(brief, folder, chapters, records)
        save_json(folder / "quality.json", verify_film(folder, chapters, duration))
    elif any(s.evidence_image for s in brief.stories) and not brief.digest_url:
        from capture import export_sources

        export_sources(brief, brief_file.parent, folder)
    print(f"完成，时长 {duration:.1f} 秒\n{folder / 'video.mp4'}")


if __name__ == "__main__":
    from llm_client import LLMError

    try:
        main()
    except (APIStatusError, LLMError) as exc:
        sys.exit(f"大模型写稿失败（{exc}），请检查 .env 中的协议、凭据、模型及额度")
    except APIConnectionError:
        sys.exit("无法连接大模型网关，请检查网关地址或网络")
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
