#!/usr/bin/env python3
"""Build a local, Chinese-language news bulletin from an editorial brief."""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import uuid
import wave
from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path

from dotenv import load_dotenv
from openai import APIConnectionError, APIStatusError
from open_vivid_dub.atoms.render import SubtitleCue, write_srt_file
from open_vivid_dub.media_tools import resolve_ffmpeg

from artwork import PALETTES, caption_frame, card
from editorial import Brief, Script, draft, save_json
from narration import perform, read_pcm
from broadcast import export_broadcast, video_encoder_args
from channels import CHANNELS, get_channel
from video_targets import TARGETS, daily_targets

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "output"
FPS = 25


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
    parser = argparse.ArgumentParser(description="从同一期 AI 日报制作 B 站、YouTube 和抖音成片")
    sub = parser.add_subparsers(dest="command", required=True)
    local = sub.add_parser("ui", help="启动本地新闻编辑室")
    local.add_argument("--port", type=int, default=8740)
    local.add_argument("--channel", choices=list(CHANNELS), default="ai", help="默认打开的频道目录")
    local.add_argument("--output-dir", type=Path, default=None)
    clean = sub.add_parser("cleanup", help="清理旧成片版本、无引用配音缓存并轮转大日志")
    clean.add_argument("--keep-renders", type=int, default=2, help="每期保留的最新渲染版本数")
    clean.add_argument("--no-prune-audio", action="store_true", help="跳过无引用音频缓存清理")
    clean.add_argument("--max-log-mb", type=float, default=10.0, help="日志超过多少 MB 时自动轮转")
    clean.add_argument("--channel", choices=list(CHANNELS), default="ai", help="清理指定频道输出目录")
    clean.add_argument("--output-dir", type=Path, default=None)
    titler = sub.add_parser("titles", help="为指定期号（默认最新一期）生成 5 个高点击率发布标题与标签")
    titler.add_argument("edition", nargs="?", type=Path, help="期号目录路径，默认自动选择最新一期")
    titler.add_argument("--lang", choices=["zh", "en"], default="zh", help="发布文案语言：zh（中文）或 en（英文 YouTube）")
    titler.add_argument("--style", default="", help="额外风格偏好，例如：偏B站硬核、YouTube tech deep-dive")
    titler.add_argument("--channel", choices=list(CHANNELS), default="ai", help="指定频道（默认 ai）")
    titler.add_argument("--output-dir", type=Path, default=None)
    edition_cmd = sub.add_parser("edition", help="按频道制作日报（支持 ai / hardtech 等多频道）")
    edition_cmd.add_argument("--channel", choices=list(CHANNELS), default="ai", help="选择资讯频道（默认 ai）")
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
    hexi.add_argument("--output-dir", type=Path, default=OUTPUT/"hex2077")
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
    for name, help_text in [("build","Magpie 写稿并生成影片"), ("draft","只用 Magpie 写稿"),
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
        return OUTPUT / get_channel(channel_id).storage_subdir

    if args.command == "ui":
        from local_editor import serve
        return serve(resolve_channel_dir(args.channel, args.output_dir), args.port)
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
                raise ValueError("尚未找到已生成的期号，请先运行 ./factory edition --prepare")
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
        out_dir = resolve_channel_dir(args.channel, args.output_dir)
        selected = daily_targets({"targets": args.target})
        languages = tuple(dict.fromkeys(TARGETS[key].lang for key in selected))
        if args.channel == "ai":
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
        from hexnews import run_edition
        selected = daily_targets({"targets": args.target, "lang": args.lang})
        languages = tuple(dict.fromkeys(TARGETS[key].lang for key in selected))
        folder = run_edition(args, languages=languages if args.prepare else ())
        if args.topics_only or args.prepare:
            return
        from local_editor import render_dir
        from pipeline_tasks import DeliveryError, render_deliveries
        from program_audio import load_program

        try:
            result = render_deliveries(folder, selected, load_program(args.output_dir, channel="ai"))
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
        print("正在调用 Magpie 写稿…", flush=True)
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
    try:
        main()
    except APIStatusError as exc:
        sys.exit(f"Magpie 写稿失败（HTTP {exc.status_code}），请检查 .env 中的凭据、模型及额度")
    except APIConnectionError:
        sys.exit("无法连接 Magpie，请检查网关地址或网络")
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
