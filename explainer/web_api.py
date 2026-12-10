"""FastAPI router and background job runner for the Explainer Studio Web UI."""

from __future__ import annotations

import json
import mimetypes
import re
import tempfile
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError

from explainer.alignment import (
    align_and_assemble,
    check_script,
    format_bilibili_chapters,
)
from explainer.bilibili import (
    BilibiliPublishConfig,
    BilibiliPublishError,
    BilibiliUploadRequest,
    bilibili_status,
    build_explainer_bilibili_payload,
    load_publish_history,
    preflight_explainer_bilibili_upload,
    publish_explainer_to_bilibili,
    save_bilibili_config,
)
from explainer.planner import (
    generate_script_from_prompt,
    llm_status,
    next_episode_slot,
    revise_script_with_prompt,
)
from explainer.providers import (
    MLX_SPEAKER_CATALOG,
    VOLC_SPEAKER_CATALOG,
    generate_voice_auditions,
    is_volc_configured,
    synthesize_script_lines,
)
from explainer.render import render_episode_incremental
from explainer.schema import REGISTERED_COMPONENTS, ExplainerScript, load_script
from explainer.sfx import SUPPORTED_SFX

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EPISODES_DIR = ROOT / "explainer" / "episodes"
DEFAULT_EXPLAINER_OUTPUT_DIR = ROOT / "output" / "explainer"
TZ = ZoneInfo("Asia/Shanghai")

EPISODE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

DEFAULT_TTS_CONTEXT = (
    "请用标准大陆普通话、年轻清亮、干脆利落的硬核科技科普解说女声来讲述，语调自然克制不拖腔。"
)

SFX_LABELS: dict[str, str] = {
    "page_turn": "翻页转场",
    "pencil_circle": "手绘红圈",
    "highlighter": "荧光笔高亮",
    "wood_tick": "木质节点敲击",
    "snip": "剪刀切词",
    "muted_thud": "低沉定格",
    "chime": "清脆提示音",
    "whoosh": "卡片掠过",
    "type_clack": "键盘清脆敲击",
}


def _now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def _validate_episode_id(episode_id: str) -> str:
    clean = (episode_id or "").strip()
    if not EPISODE_ID_RE.fullmatch(clean):
        raise HTTPException(
            400,
            "episode_id 必须以字母或数字开头，仅允许字母、数字、点、下划线和连字符（1~64 位）。",
        )
    return clean


def _find_episode_file(episodes_dir: Path, episode_id: str) -> Path | None:
    if not episodes_dir.is_dir():
        return None
    for path in sorted(episodes_dir.glob("*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if str(raw.get("episode_id") or "") == episode_id:
                return path
        except Exception:
            continue
    return None


def _media_url(episode_id: str, rel_path: str, file_path: Path) -> str:
    try:
        mtime_ns = file_path.stat().st_mtime_ns
    except OSError:
        mtime_ns = 0
    return f"/media/explainer/{episode_id}/{rel_path}?t={mtime_ns}"


def _collect_episode_assets(ep_out: Path, episode_id: str) -> dict[str, Any]:
    assets: dict[str, Any] = {
        "has_timeline": False,
        "has_video": False,
        "video_size_mb": None,
        "has_cover": False,
        "has_master_audio": False,
        "has_srt": False,
        "cache_count": 0,
        "video_url": None,
        "cover_url": None,
        "master_audio_url": None,
        "srt_url": None,
        "timeline_url": None,
        "auditions": [],
        "previews": [],
        "preview_frames": [],
    }
    if not ep_out.is_dir():
        return assets

    tl_path = ep_out / "timeline.json"
    if tl_path.is_file():
        assets["has_timeline"] = True
        assets["timeline_url"] = _media_url(episode_id, "timeline.json", tl_path)

    video_path = ep_out / f"{episode_id}.mp4"
    if video_path.is_file():
        assets["has_video"] = True
        assets["video_size_mb"] = round(video_path.stat().st_size / (1024 * 1024), 2)
        assets["video_url"] = _media_url(episode_id, f"{episode_id}.mp4", video_path)

    cover_path = ep_out / "cover.jpg"
    if cover_path.is_file():
        assets["has_cover"] = True
        assets["cover_url"] = _media_url(episode_id, "cover.jpg", cover_path)

    audio_path = ep_out / "master_audio.wav"
    if audio_path.is_file():
        assets["has_master_audio"] = True
        assets["master_audio_url"] = _media_url(episode_id, "master_audio.wav", audio_path)

    srt_path = ep_out / "captions.srt"
    if srt_path.is_file():
        assets["has_srt"] = True
        assets["srt_url"] = _media_url(episode_id, "captions.srt", srt_path)

    cache_dir = ep_out / ".scene_cache"
    if cache_dir.is_dir():
        assets["cache_count"] = sum(1 for p in cache_dir.glob("*.mp4") if p.is_file())

    aud_dir = ep_out / "auditions"
    if aud_dir.is_dir():
        aud_items: list[dict[str, Any]] = []
        for wav in sorted(aud_dir.glob("*.wav")):
            aud_items.append(
                {
                    "filename": wav.name,
                    "is_bgm_mix": wav.stem.endswith("_bgm"),
                    "url": _media_url(episode_id, f"auditions/{wav.name}", wav),
                }
            )
        assets["auditions"] = aud_items

    preview_items: list[dict[str, Any]] = []
    for mp4 in sorted(ep_out.glob("preview_*.mp4")):
        sid = mp4.stem[len("preview_") :]
        preview_items.append(
            {
                "scene_id": sid,
                "filename": mp4.name,
                "url": _media_url(episode_id, mp4.name, mp4),
            }
        )
    assets["previews"] = preview_items

    frames_dir = ep_out / "preview_frames"
    if frames_dir.is_dir():
        assets["preview_frames"] = [
            {
                "filename": png.name,
                "url": _media_url(episode_id, f"preview_frames/{png.name}", png),
            }
            for png in sorted(frames_dir.glob("*.png"))
        ]

    bili_history = load_publish_history(ep_out)
    assets["bilibili_history"] = bili_history
    assets["latest_bilibili"] = bili_history[0] if bili_history else None
    return assets


def _build_episode_summary(
    script_path: Path, script: ExplainerScript, output_dir: Path
) -> dict[str, Any]:
    ep_out = output_dir / script.episode_id
    assets = _collect_episode_assets(ep_out, script.episode_id)
    duration_sec: float | None = None
    if assets["has_timeline"]:
        try:
            tl = json.loads((ep_out / "timeline.json").read_text(encoding="utf-8"))
            duration_sec = float(tl.get("duration_sec")) if tl.get("duration_sec") is not None else None
        except Exception:
            duration_sec = None

    mtime_iso = datetime.fromtimestamp(script_path.stat().st_mtime, tz=TZ).isoformat(
        timespec="seconds"
    )
    return {
        "episode_id": script.episode_id,
        "file_name": script_path.name,
        "series_title": script.series_title,
        "episode_number": script.episode_number,
        "title": script.title,
        "tts_provider": script.tts_provider,
        "default_speaker": script.default_speaker,
        "speech_rate": script.speech_rate,
        "scenes_count": len(script.scenes),
        "lines_count": sum(len(s.lines) for s in script.scenes),
        "duration_sec": duration_sec,
        "updated_at": mtime_iso,
        "assets": assets,
    }


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        tmp_file = Path(tmp) / path.name
        tmp_file.write_text(text, encoding="utf-8")
        tmp_file.replace(path)


class CreateEpisodeRequest(BaseModel):
    episode_id: str = Field(min_length=1, max_length=64)
    episode_number: str = Field(default="02", min_length=1, max_length=12)
    series_title: str = Field(default="AI 黑盒手记", min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=160)


class AuditionRequest(BaseModel):
    speakers: list[str] | None = None
    provider: str | None = None
    speech_rate: int | None = Field(default=None, ge=-50, le=100)
    tts_context: str | None = None
    with_bgm: bool = True


class BuildRequest(BaseModel):
    scenes: list[str] | None = None
    force: bool = False
    skip_render: bool = False
    verify_frames: bool = True
    provider: str | None = None
    speaker: str | None = None
    speech_rate: int | None = Field(default=None, ge=-50, le=100)
    tts_context: str | None = None


class GenerateEpisodeRequest(BaseModel):
    prompt: str = Field(min_length=2, max_length=2000)
    mode: Literal["new", "revise"] = "new"
    episode_id: str | None = None
    series_title: str = Field(default="AI 黑盒手记", min_length=1, max_length=64)
    target_duration_sec: int = Field(default=60, ge=20, le=600)
    speaker: str | None = None
    tts_provider: Literal["volc", "mlx"] | None = None
    auto_build: bool = True


def _default_starter_script(req: CreateEpisodeRequest) -> dict[str, Any]:
    return {
        "episode_id": req.episode_id.strip(),
        "series_title": req.series_title.strip(),
        "episode_number": req.episode_number.strip(),
        "title": req.title.strip(),
        "cover_headline": req.title.strip(),
        "cover_highlight": req.title.strip()[:4],
        "cover_badge": f"{req.series_title.strip()} · EP{req.episode_number.strip()}",
        "fps": 30,
        "width": 1920,
        "height": 1080,
        "tts_provider": "volc",
        "default_speaker": "zh_female_tianmeixiaoyuan_uranus_bigtts",
        "speech_rate": 12,
        "tts_context": DEFAULT_TTS_CONTEXT,
        "bgm_enabled": True,
        "bgm_gain": 0.22,
        "pronunciation_map": {},
        "scenes": [
            {
                "id": "s01_hook",
                "component": "TitleRevealScene",
                "chapter": "01 · 核心问题",
                "title": "先抛出反常识现象",
                "subtitle": "从日常现象引出底层机制",
                "transition_sfx": None,
                "lead_in": 0.12,
                "tail_out": 0.24,
                "props": dict(REGISTERED_COMPONENTS["TitleRevealScene"]["default_props"]),
                "lines": [
                    {
                        "id": "l1",
                        "text": "今天我们花两分钟，彻底拆解这个问题背后的核心原理。",
                        "direction": "",
                        "hold": 0.22,
                        "cues": [
                            {"id": "highlight_letters", "match": "两分钟", "sfx": "wood_tick"},
                            {"id": "open_cover", "match": "核心原理", "sfx": "chime"},
                        ],
                    }
                ],
            },
            {
                "id": "s02_steps",
                "component": "AlgoStepBoardScene",
                "chapter": "02 · 机制拆解",
                "title": "三步看懂底层执行流",
                "subtitle": "输入 -> 映射 -> 输出",
                "transition_sfx": "page_turn",
                "lead_in": 0.12,
                "tail_out": 0.24,
                "props": dict(REGISTERED_COMPONENTS["AlgoStepBoardScene"]["default_props"]),
                "lines": [
                    {
                        "id": "l2",
                        "text": "第一步先把原始输入切成结构单元，第二步完成查表映射，第三步交给网络做推理。",
                        "direction": "",
                        "hold": 0.22,
                        "cues": [
                            {"id": "step_1", "match": "第一步", "sfx": "wood_tick"},
                            {"id": "step_2", "match": "第二步", "sfx": "pencil_circle"},
                            {"id": "step_3", "match": "第三步", "sfx": "chime"},
                        ],
                    }
                ],
            },
            {
                "id": "s03_takeaway",
                "component": "TakeawaySheetScene",
                "chapter": "03 · 工程小结",
                "title": "三条关键直觉",
                "subtitle": "理解边界才能用好工具",
                "transition_sfx": "whoosh",
                "lead_in": 0.12,
                "tail_out": 0.36,
                "props": dict(REGISTERED_COMPONENTS["TakeawaySheetScene"]["default_props"]),
                "lines": [
                    {
                        "id": "l3",
                        "text": "记住这三条直觉，下次遇到大模型边界问题，你就能一眼看出症结所在。",
                        "direction": "",
                        "hold": 0.26,
                        "cues": [
                            {"id": "takeaway_1", "match": "三条直觉", "sfx": "wood_tick"},
                            {"id": "takeaway_2", "match": "边界问题", "sfx": "highlighter"},
                            {"id": "takeaway_outro", "match": "症结所在", "sfx": "chime"},
                        ],
                    }
                ],
            },
        ],
    }


class ExplainerJobManager:
    """In-memory background job runner for explainer builds and voice auditions."""

    def __init__(self, *, max_jobs: int = 40) -> None:
        self._lock = threading.RLock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._order: list[str] = []
        self._max_jobs = max_jobs

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(self._jobs[jid]) for jid in reversed(self._order) if jid in self._jobs]

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job is not None else None

    def has_active_job(self, episode_id: str) -> bool:
        with self._lock:
            return any(
                j["episode_id"] == episode_id and j["state"] in ("queued", "running")
                for j in self._jobs.values()
            )

    def submit(self, episode_id: str, kind: str, fn: Any) -> dict[str, Any]:
        with self._lock:
            if self.has_active_job(episode_id):
                raise HTTPException(
                    409, f"剧集 '{episode_id}' 已有进行中的后台任务，请等待其完成。"
                )
            job_id = f"exp_{uuid.uuid4().hex[:10]}"
            job: dict[str, Any] = {
                "job_id": job_id,
                "episode_id": episode_id,
                "kind": kind,
                "state": "running",
                "progress": {"stage": "starting", "current": 0, "total": 1},
                "logs": [f"[{_now_iso()}] 启动 {kind} 任务：{episode_id}"],
                "result": None,
                "error": None,
                "created_at": _now_iso(),
                "updated_at": _now_iso(),
            }
            self._jobs[job_id] = job
            self._order.append(job_id)
            while len(self._order) > self._max_jobs:
                oldest = self._order.pop(0)
                self._jobs.pop(oldest, None)

        def append_log(msg: str) -> None:
            with self._lock:
                target = self._jobs.get(job_id)
                if not target:
                    return
                lines = target["logs"]
                lines.append(msg)
                if len(lines) > 300:
                    del lines[: len(lines) - 300]
                target["updated_at"] = _now_iso()

        def set_progress(prog: dict[str, Any]) -> None:
            with self._lock:
                target = self._jobs.get(job_id)
                if not target:
                    return
                target["progress"] = dict(prog)
                target["updated_at"] = _now_iso()

        def _runner() -> None:
            try:
                result = fn(append_log, set_progress)
                with self._lock:
                    target = self._jobs.get(job_id)
                    if target:
                        target["state"] = "done"
                        target["result"] = result
                        target["progress"] = {"stage": "done", "current": 1, "total": 1}
                        target["logs"].append(f"[{_now_iso()}] 任务完成")
                        target["updated_at"] = _now_iso()
            except Exception as exc:
                with self._lock:
                    target = self._jobs.get(job_id)
                    if target:
                        target["state"] = "failed"
                        target["error"] = str(exc)
                        target["progress"] = {"stage": "failed", "current": 0, "total": 1}
                        target["logs"].append(f"[{_now_iso()}] [ERROR] {exc}")
                        target["updated_at"] = _now_iso()

        t = threading.Thread(target=_runner, daemon=True, name=f"explainer-{job_id}")
        t.start()
        return dict(job)


def build_explainer_router(
    *,
    episodes_dir: Path | None = None,
    output_dir: Path | None = None,
) -> APIRouter:
    """Create the FastAPI APIRouter for the 科普动画工坊 studio endpoints."""
    ep_dir = (episodes_dir or DEFAULT_EPISODES_DIR).resolve()
    out_dir = (output_dir or DEFAULT_EXPLAINER_OUTPUT_DIR).resolve()
    jobs = ExplainerJobManager()
    router = APIRouter()

    @router.get("/api/explainer/meta")
    def explainer_meta() -> dict[str, Any]:
        return {
            "components": REGISTERED_COMPONENTS,
            "sfx_list": [
                {"id": sfx, "label": SFX_LABELS.get(sfx, sfx)}
                for sfx in sorted(SUPPORTED_SFX)
            ],
            "volc_speakers": VOLC_SPEAKER_CATALOG,
            "mlx_speakers": MLX_SPEAKER_CATALOG,
            "volc_configured": is_volc_configured(),
            "default_tts_context": DEFAULT_TTS_CONTEXT,
            "llm": llm_status(),
        }

    @router.get("/api/explainer/episodes")
    def list_episodes() -> dict[str, Any]:
        ep_dir.mkdir(parents=True, exist_ok=True)
        items: list[dict[str, Any]] = []
        for path in sorted(ep_dir.glob("*.json")):
            try:
                script = load_script(path)
                items.append(_build_episode_summary(path, script, out_dir))
            except Exception:
                continue
        return {"episodes": items, "jobs": jobs.list_jobs()[:12]}

    @router.post("/api/explainer/episodes", status_code=201)
    def create_episode(body: CreateEpisodeRequest) -> dict[str, Any]:
        eid = _validate_episode_id(body.episode_id)
        if _find_episode_file(ep_dir, eid) is not None:
            raise HTTPException(409, f"剧集 ID '{eid}' 已存在。")
        safe_slug = eid.replace("-", "_")
        dest = ep_dir / f"{safe_slug}.json"
        if dest.exists():
            raise HTTPException(409, f"脚本文件 '{dest.name}' 已存在。")

        raw_script = _default_starter_script(body)
        script = ExplainerScript.model_validate(raw_script)
        _atomic_write_json(dest, script.model_dump())
        return {
            "episode": _build_episode_summary(dest, script, out_dir),
            "script": script.model_dump(),
            "check": check_script(script),
        }

    @router.post("/api/explainer/generate")
    def generate_episode_by_prompt(body: GenerateEpisodeRequest) -> dict[str, Any]:
        if not llm_status()["ready"]:
            raise HTTPException(
                422,
                "尚未配置文稿大模型 API Key，请先到左侧「环境与维护 → 文稿大模型」或 .env 中配置。",
            )
        ep_dir.mkdir(parents=True, exist_ok=True)
        if body.mode == "revise":
            if not body.episode_id:
                raise HTTPException(422, "改写模式必须指定 target episode_id。")
            target_id, script_path, existing_script = _load_or_404(body.episode_id)
            ep_num = existing_script.episode_number
        else:
            existing_script = None
            auto_num, auto_id = next_episode_slot(ep_dir, body.prompt)
            ep_num = auto_num
            target_id = (
                _validate_episode_id(body.episode_id)
                if body.episode_id and body.episode_id.strip()
                else auto_id
            )
            if _find_episode_file(ep_dir, target_id) is not None:
                raise HTTPException(409, f"剧集 ID '{target_id}' 已存在。")
            script_path = ep_dir / f"{target_id.replace('-', '_')}.json"

        def _work(log_fn: Any, set_progress: Any) -> dict[str, Any]:
            set_progress(
                {"stage": "ai_plan", "current": 1, "total": 4 if body.auto_build else 1}
            )
            if body.mode == "revise":
                assert existing_script is not None
                log_fn(f"[AI] 根据提示词改写剧本 ({target_id})...")
                script, report = revise_script_with_prompt(
                    existing_script,
                    body.prompt,
                    target_duration_sec=body.target_duration_sec,
                )
            else:
                log_fn(f"[AI] 根据提示词编排分镜与口播 ({target_id}, 目标 {body.target_duration_sec}s)...")
                script, report = generate_script_from_prompt(
                    body.prompt,
                    episode_id=target_id,
                    episode_number=ep_num,
                    series_title=body.series_title,
                    target_duration_sec=body.target_duration_sec,
                    speaker=body.speaker,
                    tts_provider=body.tts_provider or "volc",
                )
            _atomic_write_json(script_path, script.model_dump())
            log_fn(
                f"  已保存剧本：{len(script.scenes)} 分镜 / {sum(len(s.lines) for s in script.scenes)} 句"
            )

            ep_out = out_dir / target_id
            render_res: dict[str, Any] | None = None
            if body.auto_build:
                ep_out.mkdir(parents=True, exist_ok=True)
                set_progress({"stage": "tts", "current": 2, "total": 4})
                log_fn("[1/4] 合成口播语音...")
                wav_paths, eff_provider, eff_speaker = synthesize_script_lines(script)
                log_fn(f"  后端={eff_provider} | 音色={eff_speaker} | 句数={len(wav_paths)}")

                set_progress({"stage": "align", "current": 3, "total": 4})
                log_fn("[2/4] 词级对齐与立体声混音...")
                timeline, timeline_path, master_wav = align_and_assemble(
                    script, wav_paths, ep_out, eff_speaker
                )
                log_fn(f"  时间轴完成：{timeline['duration_sec']}s ({timeline['total_frames']} 帧)")

                set_progress({"stage": "render_scenes", "current": 4, "total": 4})
                log_fn("[3/4] Remotion 增量渲染成片...")
                render_res = render_episode_incremental(
                    timeline,
                    timeline_path,
                    master_wav,
                    ep_out,
                    verify_frames=True,
                    on_progress=set_progress,
                    on_log=log_fn,
                )

            return {
                "mode": "full" if body.auto_build else "script_only",
                "episode_id": target_id,
                "script": script.model_dump(),
                "check": report,
                "render": render_res,
                "assets": _collect_episode_assets(ep_out, target_id),
            }

        return jobs.submit(target_id, "ai_generate", _work)

    def _load_or_404(episode_id: str) -> tuple[str, Path, ExplainerScript]:
        clean = _validate_episode_id(episode_id)
        script_path = _find_episode_file(ep_dir, clean)
        if script_path is None:
            raise HTTPException(404, f"找不到剧集 '{clean}'")
        script = load_script(script_path)
        return clean, script_path, script

    @router.get("/api/explainer/episodes/{episode_id}")
    def get_episode(episode_id: str) -> dict[str, Any]:
        clean, script_path, script = _load_or_404(episode_id)
        ep_out = out_dir / clean
        timeline: dict[str, Any] | None = None
        chapters_text = ""
        tl_path = ep_out / "timeline.json"
        if tl_path.is_file():
            try:
                timeline = json.loads(tl_path.read_text(encoding="utf-8"))
                chapters_text = format_bilibili_chapters(timeline)
            except Exception:
                timeline = None

        srt_text = ""
        srt_path = ep_out / "captions.srt"
        if srt_path.is_file():
            srt_text = srt_path.read_text(encoding="utf-8")

        return {
            "episode": _build_episode_summary(script_path, script, out_dir),
            "script": script.model_dump(),
            "check": check_script(script),
            "timeline": timeline,
            "chapters_text": chapters_text,
            "srt_text": srt_text,
        }

    @router.put("/api/explainer/episodes/{episode_id}")
    def update_episode(episode_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        clean, script_path, _ = _load_or_404(episode_id)
        merged = dict(payload)
        merged["episode_id"] = clean
        try:
            script = ExplainerScript.model_validate(merged)
        except ValidationError as exc:
            raise HTTPException(422, detail=exc.errors()) from exc

        _atomic_write_json(script_path, script.model_dump())
        return {
            "episode": _build_episode_summary(script_path, script, out_dir),
            "script": script.model_dump(),
            "check": check_script(script),
        }

    @router.post("/api/explainer/episodes/{episode_id}/check")
    def check_episode(
        episode_id: str, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        clean, _, saved_script = _load_or_404(episode_id)
        if payload and "script" in payload and isinstance(payload["script"], dict):
            draft = dict(payload["script"])
            draft["episode_id"] = clean
            try:
                script = ExplainerScript.model_validate(draft)
            except ValidationError as exc:
                raise HTTPException(422, detail=exc.errors()) from exc
        else:
            script = saved_script
        return check_script(script)

    @router.post("/api/explainer/episodes/{episode_id}/audition")
    def start_audition(
        episode_id: str, body: AuditionRequest | None = None
    ) -> dict[str, Any]:
        clean, script_path, _ = _load_or_404(episode_id)
        req = body or AuditionRequest()

        def _work(log_fn: Any, set_progress: Any) -> dict[str, Any]:
            script = load_script(script_path)
            ep_out = out_dir / clean
            aud_dir = ep_out / "auditions"
            set_progress({"stage": "audition_tts", "current": 0, "total": 1})
            log_fn(f"开始生成试听音色 ({req.speakers or '默认音色列表'})...")
            results = generate_voice_auditions(
                script,
                aud_dir,
                speakers=req.speakers,
                provider=req.provider,
                speech_rate=req.speech_rate,
                tts_context=req.tts_context,
                with_bgm=req.with_bgm,
            )
            items = []
            for row in results:
                wav_p = Path(row["path"])
                mix_p = Path(row["mix_path"]) if row.get("mix_path") else None
                log_fn(
                    f"  试听完成：{row['speaker']} ({row['duration_sec']}s, {row['chars_per_sec']} 字/秒)"
                )
                items.append(
                    {
                        **row,
                        "url": _media_url(clean, f"auditions/{wav_p.name}", wav_p),
                        "mix_url": (
                            _media_url(clean, f"auditions/{mix_p.name}", mix_p)
                            if mix_p and mix_p.is_file()
                            else None
                        ),
                    }
                )
            return {"auditions": items}

        return jobs.submit(clean, "audition", _work)

    @router.post("/api/explainer/episodes/{episode_id}/build")
    def start_build(
        episode_id: str, body: BuildRequest | None = None
    ) -> dict[str, Any]:
        clean, script_path, script = _load_or_404(episode_id)
        report = check_script(script)
        if not report["ok"]:
            raise HTTPException(
                422,
                detail={"message": "脚本预检未通过", "errors": report["errors"]},
            )
        req = body or BuildRequest()

        def _work(log_fn: Any, set_progress: Any) -> dict[str, Any]:
            fresh_script = load_script(script_path)
            ep_out = out_dir / clean
            ep_out.mkdir(parents=True, exist_ok=True)

            set_progress({"stage": "tts", "current": 1, "total": 4})
            log_fn("[1/4] 合成口播语音...")
            wav_paths, eff_provider, eff_speaker = synthesize_script_lines(
                fresh_script,
                provider=req.provider,
                speaker=req.speaker,
                speech_rate=req.speech_rate,
                tts_context=req.tts_context,
            )
            log_fn(f"  后端={eff_provider} | 音色={eff_speaker} | 句数={len(wav_paths)}")

            set_progress({"stage": "align", "current": 2, "total": 4})
            log_fn("[2/4] 强制时间对齐与立体声混音...")
            timeline, timeline_path, master_wav = align_and_assemble(
                fresh_script, wav_paths, ep_out, eff_speaker
            )
            log_fn(
                f"  时间轴完成：{timeline['duration_sec']}s ({timeline['total_frames']} 帧)"
            )

            if req.skip_render:
                return {
                    "mode": "audio_only",
                    "duration_sec": timeline["duration_sec"],
                    "chapters_text": format_bilibili_chapters(timeline),
                    "assets": _collect_episode_assets(ep_out, clean),
                }

            only_scenes = (
                {s.strip() for s in req.scenes if s.strip()} if req.scenes else None
            )
            set_progress({"stage": "render_scenes", "current": 3, "total": 4})
            log_fn(
                f"[3/4] Remotion {'单分镜预览' if only_scenes else '增量渲染与封面缓存'}..."
            )
            render_res = render_episode_incremental(
                timeline,
                timeline_path,
                master_wav,
                ep_out,
                only_scenes=only_scenes,
                force=req.force,
                verify_frames=req.verify_frames,
                on_progress=set_progress,
                on_log=log_fn,
            )
            render_res["assets"] = _collect_episode_assets(ep_out, clean)
            return render_res

        return jobs.submit(clean, "build", _work)

    @router.get("/api/explainer/episodes/{episode_id}/bilibili/preview")
    def bilibili_preview(episode_id: str) -> dict[str, Any]:
        clean, _, script = _load_or_404(episode_id)
        ep_out = out_dir / clean
        status = bilibili_status(out_dir, channel="explainer")
        history = load_publish_history(ep_out)
        preview: dict[str, Any] | None = None
        missing_reason = ""
        try:
            preview = build_explainer_bilibili_payload(script, ep_out, out_dir)
        except BilibiliPublishError as exc:
            missing_reason = str(exc)
        return {
            "status": status,
            "ready_to_publish": bool(status.get("ready") and preview is not None),
            "missing_reason": missing_reason,
            "preview": preview,
            "history": history,
        }

    @router.put("/api/explainer/bilibili/config")
    def update_bilibili_config(body: BilibiliPublishConfig) -> dict[str, Any]:
        saved = save_bilibili_config(out_dir, body)
        return {
            "config": saved.model_dump(),
            "status": bilibili_status(out_dir, channel="explainer"),
        }

    @router.post("/api/explainer/episodes/{episode_id}/bilibili/publish")
    def start_bilibili_publish(
        episode_id: str, body: BilibiliUploadRequest | None = None
    ) -> dict[str, Any]:
        clean, script_path, script = _load_or_404(episode_id)
        ep_out = out_dir / clean
        req = body or BilibiliUploadRequest()
        try:
            preflight_explainer_bilibili_upload(script, ep_out, out_dir, req=req)
        except BilibiliPublishError as exc:
            raise HTTPException(422, str(exc)) from exc

        if req.dry_run:
            try:
                return publish_explainer_to_bilibili(script, ep_out, out_dir, req=req)
            except BilibiliPublishError as exc:
                raise HTTPException(422, str(exc)) from exc

        def _work(log_fn: Any, set_progress: Any) -> dict[str, Any]:
            fresh_script = load_script(script_path)
            res = publish_explainer_to_bilibili(
                fresh_script,
                ep_out,
                out_dir,
                req=req,
                on_log=log_fn,
                on_progress=set_progress,
            )
            res["assets"] = _collect_episode_assets(ep_out, clean)
            return res

        return jobs.submit(clean, "bilibili_publish", _work)

    @router.get("/api/explainer/jobs")
    def list_jobs() -> dict[str, Any]:
        return {"jobs": jobs.list_jobs()}

    @router.get("/api/explainer/jobs/{job_id}")
    def get_job(job_id: str) -> dict[str, Any]:
        job = jobs.get_job(job_id)
        if job is None:
            raise HTTPException(404, f"找不到任务 '{job_id}'")
        return job

    @router.get("/media/explainer/{episode_id}/{asset_path:path}")
    def get_explainer_media(episode_id: str, asset_path: str) -> FileResponse:
        clean = _validate_episode_id(episode_id)
        if not asset_path or "\\" in asset_path:
            raise HTTPException(403, "非法媒体路径")
        parts = Path(asset_path).parts
        if any(p in ("", ".", "..") or p.startswith(".") for p in parts):
            raise HTTPException(403, "非法媒体路径")

        base = (out_dir / clean).resolve()
        target = (base / asset_path).resolve()
        if not target.is_relative_to(base):
            raise HTTPException(403, "禁止越界访问路径")
        if not target.is_file():
            raise HTTPException(404, "媒体文件不存在")

        ext_types = {
            ".srt": "text/plain; charset=utf-8",
            ".wav": "audio/wav",
            ".mp4": "video/mp4",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".png": "image/png",
            ".json": "application/json; charset=utf-8",
        }
        media_type = ext_types.get(target.suffix.lower()) or mimetypes.guess_type(str(target))[0]
        return FileResponse(target, media_type=media_type or "application/octet-stream")

    return router
