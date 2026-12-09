"""CLI entrypoint for checking scripts, auditioning voices, and building explainer episodes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

from explainer.alignment import align_and_assemble, check_script
from explainer.bilibili import (
    BilibiliPublishError,
    BilibiliUploadRequest,
    publish_explainer_to_bilibili,
)
from explainer.planner import generate_script_from_prompt, next_episode_slot
from explainer.providers import generate_voice_auditions, synthesize_script_lines
from explainer.render import render_episode_incremental
from explainer.schema import ExplainerScript, load_script

ROOT = Path(__file__).resolve().parent.parent


def cmd_check(args: argparse.Namespace) -> int:
    script = load_script(args.script)
    report = check_script(script)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2), flush=True)
    else:
        print(
            f"预检完成 ({script.episode_id}): "
            f"{report['scenes_checked']} 分镜 / {report['lines_checked']} 句 / {report['cues_checked']} 节点",
            flush=True,
        )
        for item in report["pronunciation_preview"]:
            if item["source"] != "same":
                tag = "手动覆写" if item["source"] == "explicit" else "自动注音"
                print(
                    f"  [{tag}] {item['scene_id']}/{item['line_id']}: "
                    f"{item['text']} -> {item['resolved_spoken']}",
                    flush=True,
                )
        for warn in report["warnings"]:
            print(f"  [WARN] {warn}", flush=True)
        for err in report["errors"]:
            print(f"  [ERR]  {err}", flush=True)
        if report["ok"]:
            print("检查通过（0 错误）。", flush=True)
    return 0 if report["ok"] else 1


def cmd_audition(args: argparse.Namespace) -> int:
    script = load_script(args.script)
    out_dir = (
        Path(args.out_dir)
        if args.out_dir
        else ROOT / "output" / "explainer" / script.episode_id / "auditions"
    )
    print(f"生成音色试听 ({script.episode_id}) -> {out_dir}", flush=True)
    results = generate_voice_auditions(
        script,
        out_dir,
        speakers=args.speakers,
        provider=args.provider,
        speech_rate=args.speech_rate,
        tts_context=args.tts_context,
    )
    for row in results:
        mix_note = f" | mix={row['mix_path']}" if row.get("mix_path") else ""
        print(
            f"  - [{row['provider']}] {row['speaker']}: {row['duration_sec']}s "
            f"({row['chars_per_sec']} 字/秒, RMS={row['rms']}) -> {row['path']}{mix_note}",
            flush=True,
        )
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    script: ExplainerScript = load_script(args.script)
    report = check_script(script)
    for warn in report["warnings"]:
        print(f"  [WARN] {warn}", flush=True)
    if not report["ok"]:
        for err in report["errors"]:
            print(f"  [ERR]  {err}", flush=True)
        return 1

    out_dir = (
        Path(args.out_dir)
        if args.out_dir
        else ROOT / "output" / "explainer" / script.episode_id
    ).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    print("[1/4] 合成口播语音...", flush=True)
    wav_paths, eff_provider, eff_speaker = synthesize_script_lines(
        script,
        provider=args.provider,
        speaker=args.speaker,
        speech_rate=args.speech_rate,
        tts_context=args.tts_context,
    )
    print(f"  后端={eff_provider} | 音色={eff_speaker} | 句数={len(wav_paths)}", flush=True)

    print("[2/4] 词级强制对齐与立体声混音...", flush=True)
    timeline, timeline_path, master_wav = align_and_assemble(
        script, wav_paths, out_dir, eff_speaker, bgm_path=args.bgm
    )
    print(
        f"  时间轴完成：{timeline['duration_sec']}s ({timeline['total_frames']} 帧 @ {timeline['fps']}fps)",
        flush=True,
    )

    if args.skip_render:
        print("已跳过 Remotion 视频渲染 (--skip-render)。", flush=True)
        return 0

    only_scenes = {s.strip() for s in args.scene if s.strip()} if args.scene else None
    print("[3/4] Remotion 增量渲染与封面缓存...", flush=True)
    result = render_episode_incremental(
        timeline,
        timeline_path,
        master_wav,
        out_dir,
        only_scenes=only_scenes,
        force=bool(args.force),
        verify_frames=bool(args.verify_frames),
    )

    if result["mode"] == "scene_preview":
        print(f"[4/4] 单分镜预览就绪：{', '.join(result['previews'])}", flush=True)
        return 0

    print(f"[4/4] 成片就绪：{result['final_mp4']}\n{result['probe']}", flush=True)
    if result["chapters_text"]:
        print(f"B站章节时间戳：\n{result['chapters_text']}", flush=True)
    if result["preview_frames"]:
        print(
            f"已抽帧 {len(result['preview_frames'])} 张至 {out_dir / 'preview_frames'}",
            flush=True,
        )
    return 0


def cmd_publish_bilibili(args: argparse.Namespace) -> int:
    script: ExplainerScript = load_script(args.script)
    out_dir = (
        Path(args.out_dir)
        if args.out_dir
        else ROOT / "output" / "explainer" / script.episode_id
    ).resolve()
    cfg_root = out_dir.parent
    req = BilibiliUploadRequest(
        title=args.title,
        desc=args.desc,
        tags=args.tags,
        tid=args.tid,
        publish_mode=args.publish_mode,
        dtime=args.dtime,
        dynamic=args.dynamic,
        section_id=args.section_id,
        force=bool(args.force),
        dry_run=bool(args.dry_run),
    )
    try:
        res = publish_explainer_to_bilibili(script, out_dir, cfg_root, req=req)
    except BilibiliPublishError as exc:
        print(f"[ERR] {exc}", file=sys.stderr, flush=True)
        return 1
    if args.dry_run:
        print(json.dumps(res, ensure_ascii=False, indent=2), flush=True)
    else:
        print(
            f"投稿完成：{res.get('bvid') or res.get('aid') or 'OK'} {res.get('url') or ''}",
            flush=True,
        )
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    ep_dir = (args.episodes_dir or ROOT / "explainer" / "episodes").resolve()
    ep_dir.mkdir(parents=True, exist_ok=True)
    ep_num, auto_id = next_episode_slot(ep_dir, args.prompt)
    ep_id = args.episode_id or auto_id
    print(f"[AI] 根据提示词生成剧本 ({ep_id}, 目标 {args.duration}s)...", flush=True)
    script, report = generate_script_from_prompt(
        args.prompt,
        episode_id=ep_id,
        episode_number=args.episode_number or ep_num,
        series_title=args.series_title,
        target_duration_sec=args.duration,
        speaker=args.speaker,
        tts_provider=args.provider,
    )
    dest = ep_dir / f"{ep_id.replace('-', '_')}.json"
    dest.write_text(
        json.dumps(script.model_dump(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"剧本已生成：{dest} ({report['scenes_checked']} 分镜 / {report['lines_checked']} 句)",
        flush=True,
    )
    if args.auto_build:
        build_args = argparse.Namespace(
            script=dest,
            provider=None,
            speaker=None,
            speech_rate=None,
            tts_context=None,
            bgm=None,
            out_dir=None,
            scene=None,
            force=False,
            skip_render=False,
            verify_frames=True,
        )
        return cmd_build(build_args)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m explainer.cli",
        description="暖白手记风 Audio-First 科普动画流水线",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_chk = sub.add_parser("check", help="静态预检脚本结构、触发词、组件 Props 与读音")
    p_chk.add_argument("script", type=Path, help="脚本 JSON 路径")
    p_chk.add_argument("--json", action="store_true", help="以 JSON 格式输出检查报告")
    p_chk.set_defaults(func=cmd_check)

    p_aud = sub.add_parser("audition", help="生成多音色对比试听 WAV")
    p_aud.add_argument("script", type=Path, help="脚本 JSON 路径")
    p_aud.add_argument(
        "--provider",
        choices=("volc", "mlx"),
        default=None,
        help="配音后端（volc 豆包 / mlx 本机）",
    )
    p_aud.add_argument(
        "--speakers",
        nargs="+",
        default=None,
        help="要试听的音色 ID 列表",
    )
    p_aud.add_argument(
        "--speech-rate",
        type=int,
        default=None,
        help="豆包语速参数（-50~100，默认使用脚本设置 12）",
    )
    p_aud.add_argument("--tts-context", type=str, default=None, help="豆包 2.0 风格指令文本")
    p_aud.add_argument("--out-dir", type=Path, default=None, help="试听输出目录")
    p_aud.set_defaults(func=cmd_audition)

    p_bld = sub.add_parser("build", help="构建完整音画时间轴与成片")
    p_bld.add_argument("script", type=Path, help="脚本 JSON 路径")
    p_bld.add_argument(
        "--provider",
        choices=("volc", "mlx"),
        default=None,
        help="配音后端（volc 豆包 / mlx 本机）",
    )
    p_bld.add_argument("--speaker", type=str, default=None, help="指定配音音色 ID")
    p_bld.add_argument(
        "--speech-rate",
        type=int,
        default=None,
        help="豆包语速参数（-50~100，默认使用脚本设置 12）",
    )
    p_bld.add_argument("--tts-context", type=str, default=None, help="豆包 2.0 风格指令文本")
    p_bld.add_argument("--bgm", type=Path, default=None, help="外挂自定义立体声 BGM 音频路径")
    p_bld.add_argument("--out-dir", type=Path, default=None, help="输出目录")
    p_bld.add_argument(
        "--scene",
        nargs="+",
        default=None,
        help="仅快速渲染指定分镜 ID 的带配音预览视频（可传多个）",
    )
    p_bld.add_argument(
        "--force",
        action="store_true",
        help="忽略分镜 MP4 与封面缓存，强制全量重新渲染",
    )
    p_bld.add_argument(
        "--skip-render",
        action="store_true",
        help="仅生成音频、字幕与 timeline.json，跳过 Remotion 渲染",
    )
    p_bld.add_argument(
        "--verify-frames",
        action="store_true",
        help="成片完成后自动抽取关键帧 PNG 供视觉检查",
    )
    p_bld.set_defaults(func=cmd_build)

    p_bili = sub.add_parser("publish-bilibili", help="一键投稿科普动画成片至 B 站")
    p_bili.add_argument("script", type=Path, help="脚本 JSON 路径")
    p_bili.add_argument("--out-dir", type=Path, default=None, help="成片目录")
    p_bili.add_argument("--title", type=str, default=None, help="自定义投稿标题")
    p_bili.add_argument("--desc", type=str, default=None, help="自定义简介正文")
    p_bili.add_argument("--tags", type=str, default=None, help="逗号分隔话题标签")
    p_bili.add_argument("--tid", type=int, default=None, help="B 站分区 tid（默认 231）")
    p_bili.add_argument(
        "--publish-mode",
        choices=("only_self", "scheduled", "public"),
        default=None,
        help="发布可见性",
    )
    p_bili.add_argument("--dtime", type=str, default=None, help="定时发布时间 (+4h / YYYY-MM-DD HH:MM)")
    p_bili.add_argument("--dynamic", type=str, default=None, help="空间动态文案")
    p_bili.add_argument("--section-id", type=int, default=None, help="合集小节 ID")
    p_bili.add_argument("--force", action="store_true", help="强制重复投稿当前版本")
    p_bili.add_argument("--dry-run", action="store_true", help="仅预演投稿命令不实际上传")
    p_bili.set_defaults(func=cmd_publish_bilibili)

    p_plan = sub.add_parser("plan", help="通过一句话提示词由 AI 自动编排并生成视频剧本")
    p_plan.add_argument("prompt", type=str, help="视频主题或详细指令提示词")
    p_plan.add_argument("--episode-id", type=str, default=None, help="自定义剧集 ID")
    p_plan.add_argument("--episode-number", type=str, default=None, help="自定义期号")
    p_plan.add_argument("--series-title", type=str, default="AI 黑盒手记", help="系列名")
    p_plan.add_argument("--duration", type=int, default=60, help="目标时长（秒）")
    p_plan.add_argument("--provider", choices=("volc", "mlx"), default="volc", help="配音后端")
    p_plan.add_argument("--speaker", type=str, default=None, help="默认音色 ID")
    p_plan.add_argument("--episodes-dir", type=Path, default=None, help="脚本输出目录")
    p_plan.add_argument("--auto-build", action="store_true", help="生成脚本后立即渲染 1080p 成片")
    p_plan.set_defaults(func=cmd_plan)
    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv(ROOT / ".env", override=False)
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
