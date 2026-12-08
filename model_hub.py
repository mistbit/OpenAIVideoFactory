"""Local HuggingFace TTS / ForcedAligner model inspection and background downloader."""

from __future__ import annotations

import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from hexmedia import (
    aligner_model_id,
    en_tts_spec,
    resolve_cached_hf_model,
    resolve_hf_cache_dir,
    zh_tts_spec,
)
from maintenance import dir_size_bytes, format_bytes

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")


def _model_specs() -> list[dict[str, Any]]:
    zh_repo, zh_rev = zh_tts_spec()
    en_repo, en_rev = en_tts_spec()
    align_repo = aligner_model_id()
    return [
        {
            "id": "zh_tts",
            "label": "Serena 中文配音",
            "description": "Qwen3-TTS Base（中文口播与参考音色克隆）",
            "optional": False,
            "repo_id": zh_repo,
            "revision": zh_rev,
            "required_files": ("model.safetensors", "speech_tokenizer/model.safetensors"),
        },
        {
            "id": "en_tts",
            "label": "英文主播配音",
            "description": "Qwen3-TTS CustomVoice（YouTube 英文横屏播报）",
            "optional": True,
            "repo_id": en_repo,
            "revision": en_rev,
            "required_files": ("model.safetensors", "speech_tokenizer/model.safetensors"),
        },
        {
            "id": "aligner",
            "label": "字幕精确对齐",
            "description": "Qwen3-ForcedAligner（词级时间轴对齐）",
            "optional": True,
            "repo_id": align_repo,
            "revision": None,
            "required_files": ("model.safetensors",),
        },
    ]


def list_local_models() -> dict[str, Any]:
    """Inspect cache status and disk size for configured TTS and aligner models."""
    cache_dir = resolve_hf_cache_dir()
    endpoint = os.getenv("HF_ENDPOINT", "").strip()
    rows: list[dict[str, Any]] = []
    for spec in _model_specs():
        local_path = resolve_cached_hf_model(
            spec["repo_id"],
            spec["required_files"],
            revision=spec["revision"],
        )
        size_bytes = dir_size_bytes(Path(local_path)) if local_path else 0
        rows.append(
            {
                "id": spec["id"],
                "label": spec["label"],
                "description": spec["description"],
                "optional": spec["optional"],
                "repo_id": spec["repo_id"],
                "revision": spec["revision"] or "",
                "required_files": list(spec["required_files"]),
                "cached": bool(local_path),
                "local_path": local_path or "",
                "size_bytes": size_bytes,
                "size_human": format_bytes(size_bytes) if local_path else "未下载",
            }
        )
    return {
        "hf_cache_dir": str(cache_dir),
        "hf_endpoint": endpoint,
        "models": rows,
    }


class _DownloadCancelled(RuntimeError):
    """Internal signal raised when a HuggingFace download is cancelled."""


def _make_tqdm_class(manager: ModelDownloadManager, cancel_event: threading.Event):
    from huggingface_hub import utils as hf_utils

    base_cls = hf_utils.tqdm

    class _ProgressTracker(base_cls):  # type: ignore[misc, valid-type]
        def __init__(self, *args, **kwargs):
            if cancel_event.is_set():
                raise _DownloadCancelled()
            name = kwargs.get("name")
            unit = kwargs.get("unit")
            unit_scale = kwargs.get("unit_scale")
            self._track_bytes = (
                (unit == "B" or unit_scale is True)
                and name != "huggingface_hub.snapshot_download"
            )
            kwargs["disable"] = True
            super().__init__(*args, **kwargs)
            if self._track_bytes:
                total = int(kwargs.get("total") or 0)
                initial = int(kwargs.get("initial") or 0)
                manager._add_progress_totals(total, initial)

        def update(self, n=1):
            if cancel_event.is_set():
                raise _DownloadCancelled()
            res = super().update(n)
            if self._track_bytes and n and n > 0:
                manager._add_progress_bytes(int(n))
            return res

        def close(self):
            try:
                super().close()
            except Exception:
                pass

    return _ProgressTracker


class ModelDownloadManager:
    """Manage a single background HuggingFace snapshot download task."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._state = "idle"
        self._target_id = ""
        self._current_model = ""
        self._message = ""
        self._started_at = ""
        self._finished_at = ""
        self._completed = 0
        self._total = 0
        self._bytes_downloaded = 0
        self._bytes_total = 0
        self._progress_pct = 0.0
        self._cancel_event: threading.Event | None = None

    def _add_progress_totals(self, total: int, initial: int) -> None:
        with self._lock:
            if total > 0:
                self._bytes_total += total
            if initial > 0:
                self._bytes_downloaded += initial
            if self._bytes_total > 0:
                self._progress_pct = min(
                    100.0, (self._bytes_downloaded / self._bytes_total) * 100.0
                )

    def _add_progress_bytes(self, delta: int) -> None:
        with self._lock:
            self._bytes_downloaded += delta
            if self._bytes_total > 0:
                self._progress_pct = min(
                    100.0, (self._bytes_downloaded / self._bytes_total) * 100.0
                )

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "state": self._state,
                "target_id": self._target_id,
                "current_model": self._current_model,
                "message": self._message,
                "started_at": self._started_at,
                "finished_at": self._finished_at,
                "completed": self._completed,
                "total": self._total,
                "bytes_downloaded": self._bytes_downloaded,
                "bytes_total": self._bytes_total,
                "bytes_downloaded_human": format_bytes(self._bytes_downloaded),
                "bytes_total_human": (
                    format_bytes(self._bytes_total) if self._bytes_total > 0 else ""
                ),
                "progress_pct": round(self._progress_pct, 1),
            }

    def is_downloading(self) -> bool:
        with self._lock:
            return self._state == "downloading"

    def cancel(self) -> dict[str, Any]:
        with self._lock:
            if self._state == "downloading":
                if self._cancel_event is not None:
                    self._cancel_event.set()
                self._state = "cancelled"
                self._current_model = ""
                self._finished_at = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
                self._message = "已取消模型下载"
            return self.status()

    def _run(
        self,
        specs: list[dict[str, Any]],
        cache_dir: Path,
        endpoint: str | None,
        cancel_event: threading.Event,
    ) -> None:
        from huggingface_hub import snapshot_download

        from pipeline_tasks import sanitize_text

        cache_dir.mkdir(parents=True, exist_ok=True)
        try:
            tqdm_cls = _make_tqdm_class(self, cancel_event)
        except Exception:
            tqdm_cls = None
        try:
            for idx, spec in enumerate(specs, 1):
                if cancel_event.is_set():
                    raise _DownloadCancelled()
                with self._lock:
                    self._current_model = spec["repo_id"]
                    self._message = f"正在下载 ({idx}/{len(specs)}) {spec['label']}：{spec['repo_id']}"
                local_dir = Path(spec["repo_id"]).expanduser()
                if not local_dir.is_dir():
                    try:
                        if tqdm_cls is not None:
                            snapshot_download(
                                repo_id=spec["repo_id"],
                                revision=spec["revision"],
                                cache_dir=str(cache_dir),
                                endpoint=endpoint,
                                tqdm_class=tqdm_cls,
                            )
                        else:
                            snapshot_download(
                                repo_id=spec["repo_id"],
                                revision=spec["revision"],
                                cache_dir=str(cache_dir),
                                endpoint=endpoint,
                            )
                    except TypeError as exc:
                        if "tqdm_class" not in str(exc):
                            raise
                        snapshot_download(
                            repo_id=spec["repo_id"],
                            revision=spec["revision"],
                            cache_dir=str(cache_dir),
                            endpoint=endpoint,
                        )
                if cancel_event.is_set():
                    raise _DownloadCancelled()
                with self._lock:
                    self._completed = idx
            with self._lock:
                if cancel_event.is_set():
                    self._state = "cancelled"
                    self._current_model = ""
                    self._finished_at = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
                    self._message = "已取消模型下载"
                else:
                    self._state = "done"
                    self._current_model = ""
                    if self._bytes_total > 0:
                        self._progress_pct = 100.0
                    self._finished_at = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
                    self._message = f"已完成 {len(specs)} 个模型权重下载并就绪"
        except _DownloadCancelled:
            with self._lock:
                self._state = "cancelled"
                self._current_model = ""
                self._finished_at = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
                self._message = "已取消模型下载"
        except Exception as exc:
            with self._lock:
                if cancel_event.is_set():
                    self._state = "cancelled"
                    self._current_model = ""
                    self._finished_at = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
                    self._message = "已取消模型下载"
                else:
                    self._state = "error"
                    self._current_model = ""
                    self._finished_at = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
                    self._message = "模型下载失败：" + sanitize_text(
                        f"{type(exc).__name__}: {exc}", max_len=240
                    )

    def start(self, target_id: str) -> dict[str, Any]:
        all_specs = _model_specs()
        by_id = {s["id"]: s for s in all_specs}
        if target_id == "all":
            chosen = all_specs
        elif target_id == "all_required":
            chosen = [s for s in all_specs if not s["optional"]]
        elif target_id in by_id:
            chosen = [by_id[target_id]]
        else:
            raise ValueError(f"未知模型目标：{target_id}")

        cache_dir = resolve_hf_cache_dir()
        endpoint = os.getenv("HF_ENDPOINT", "").strip() or None
        cancel_event = threading.Event()
        with self._lock:
            if self._state == "downloading":
                raise RuntimeError("已有模型正在下载中，请等待完成")
            self._state = "downloading"
            self._target_id = target_id
            self._current_model = chosen[0]["repo_id"]
            self._message = f"正在准备下载 {chosen[0]['label']}…"
            self._started_at = datetime.now(SHANGHAI_TZ).isoformat(timespec="seconds")
            self._finished_at = ""
            self._completed = 0
            self._total = len(chosen)
            self._bytes_downloaded = 0
            self._bytes_total = 0
            self._progress_pct = 0.0
            self._cancel_event = cancel_event
            snap = self.status()

        threading.Thread(
            target=self._run,
            args=(chosen, cache_dir, endpoint, cancel_event),
            daemon=True,
        ).start()
        return snap


MODEL_DOWNLOAD_MANAGER = ModelDownloadManager()


def is_model_downloading() -> bool:
    return MODEL_DOWNLOAD_MANAGER.is_downloading()
