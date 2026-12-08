"""Standalone media path, FFmpeg resolution, SRT, and WAV utilities (no external repo required)."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import wave
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent

_FFMPEG_FULL_CANDIDATES = (
    ROOT / ".tools" / "bin",
    Path("/opt/homebrew/opt/ffmpeg-full/bin"),
    Path("/usr/local/opt/ffmpeg-full/bin"),
)
_TOOL_ENV_VARS = {
    "ffmpeg": "OVD_FFMPEG_BIN",
    "ffprobe": "OVD_FFPROBE_BIN",
}


def resolve_cache_dir(project_root: Path | str | None = None) -> Path:
    """Resolve the writable runtime cache directory, honoring STUDIO_CACHE_DIR."""
    base = Path(project_root).resolve() if project_root is not None else ROOT
    raw = os.getenv("STUDIO_CACHE_DIR", "").strip()
    if raw:
        cand = Path(raw).expanduser()
        return (cand if cand.is_absolute() else (base / cand)).resolve()
    return (base / ".cache").resolve()


def _is_runnable(binary: str) -> bool:
    try:
        proc = subprocess.run(
            [binary, "-version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return proc.returncode == 0
    except OSError:
        return False


@lru_cache(maxsize=2)
def _resolve_default_tool(tool_name: str) -> str:
    ovd_bin = (
        Path(os.getenv("OPENVIVIDDUB_DIR", str(ROOT.parent / "OpenVividDub"))).expanduser()
        / ".tools"
        / "bin"
    )
    candidates = (*_FFMPEG_FULL_CANDIDATES, ovd_bin)
    for bin_dir in candidates:
        candidate = bin_dir / tool_name
        if candidate.is_file() and _is_runnable(str(candidate)):
            return str(candidate)
    found = shutil.which(tool_name)
    if found and _is_runnable(found):
        return found
    raise FileNotFoundError(
        f"Runnable `{tool_name}` not found. Install via `brew install ffmpeg-full` "
        f"(or `brew install ffmpeg`), or set `{_TOOL_ENV_VARS[tool_name]}`."
    )


def clear_tool_cache() -> None:
    _resolve_default_tool.cache_clear()


def _resolve_tool(tool_name: str) -> str:
    env_var = _TOOL_ENV_VARS[tool_name]
    override = os.environ.get(env_var, "").strip()
    if override:
        expanded = str(Path(override).expanduser())
        if _is_runnable(expanded):
            return expanded
        raise FileNotFoundError(f"Configured `{env_var}` is not runnable: {expanded}")
    if tool_name == "ffprobe":
        ffmpeg_override = os.environ.get("OVD_FFMPEG_BIN", "").strip()
        if ffmpeg_override:
            sibling = Path(ffmpeg_override).expanduser().with_name("ffprobe")
            if sibling.is_file() and _is_runnable(str(sibling)):
                return str(sibling)
    return _resolve_default_tool(tool_name)


def resolve_ffmpeg() -> str:
    """Return path to `ffmpeg`, honoring `OVD_FFMPEG_BIN` or preferring `.tools/bin` & `ffmpeg-full`."""
    return _resolve_tool("ffmpeg")


def resolve_ffprobe() -> str:
    """Return path to `ffprobe`, honoring `OVD_FFPROBE_BIN` or preferring `.tools/bin` & `ffmpeg-full`."""
    return _resolve_tool("ffprobe")


def detect_browser() -> tuple[bool, str, str]:
    """Detect Google Chrome or Chromium across macOS and Linux environments."""
    if (
        Path("/Applications/Google Chrome.app").is_dir()
        or shutil.which("google-chrome")
        or shutil.which("google-chrome-stable")
    ):
        return True, "chrome", "Google Chrome"
    if shutil.which("chromium") or shutil.which("chromium-browser"):
        return True, "chromium", "Chromium"
    return False, "chrome", ""


@dataclass(slots=True)
class SubtitleCue:
    """Single non-overlapping, line-wrapped subtitle cue ready for SRT serialization."""

    index: int
    start_sec: float
    end_sec: float
    lines: list[str]
    secondary_lines: list[str] | None = None


def _format_srt_ts(sec: float) -> str:
    ms_total = max(0, int(round(sec * 1000.0)))
    hrs, rem = divmod(ms_total, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def write_srt_file(cues: list[SubtitleCue], srt_path: Path) -> Path:
    """Serialize cues to standard UTF-8 SubRip (`.srt`) format."""
    srt_path.parent.mkdir(parents=True, exist_ok=True)
    blocks: list[str] = []
    for cue in cues:
        body = "\n".join(cue.lines)
        if cue.secondary_lines:
            body = f"{body}\n" + "\n".join(cue.secondary_lines)
        ts_line = f"{_format_srt_ts(cue.start_sec)} --> {_format_srt_ts(cue.end_sec)}"
        blocks.append(f"{cue.index}\n{ts_line}\n{body}\n")
    srt_path.write_text("\n".join(blocks), encoding="utf-8")
    return srt_path


def write_pcm16_wav(path: Path, audio: np.ndarray, sample_rate: int) -> float:
    """Write mono 16-bit PCM WAV and return exact duration in seconds."""
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.clip(np.asarray(audio, dtype=np.float32).reshape(-1), -1.0, 1.0)
    pcm16 = (arr * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm16.tobytes())
    return float(pcm16.size / max(1, sample_rate))


def trim_and_normalize_waveform(
    audio: np.ndarray,
    sample_rate: int,
    *,
    pad_head_ms: int = 35,
    pad_tail_ms: int = 90,
    threshold: float = 0.006,
    target_peak: float = 0.92,
) -> np.ndarray:
    """Trim leading/trailing silence and gently normalize peak amplitude."""
    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    if not arr.size or not np.isfinite(arr).all():
        return arr
    active = np.flatnonzero(np.abs(arr) > threshold)
    if active.size:
        head = int(sample_rate * max(0, pad_head_ms) / 1000.0)
        tail = int(sample_rate * max(0, pad_tail_ms) / 1000.0)
        arr = arr[max(0, int(active[0]) - head) : int(active[-1]) + tail + 1].copy()
    peak = float(np.max(np.abs(arr))) if arr.size else 0.0
    if peak > target_peak and peak > 0.0:
        arr = arr * (target_peak / peak)
    return arr


def inspect_wav_file(path: Path) -> dict[str, Any]:
    """Inspect a WAV file header and return metadata/validity status."""
    p = Path(path)
    if not p.is_file():
        return {
            "exists": False,
            "valid": False,
            "sample_rate": 0,
            "channels": 0,
            "sampwidth": 0,
            "duration_sec": 0.0,
            "error": "文件不存在",
        }
    try:
        with wave.open(str(p), "rb") as wf:
            rate = int(wf.getframerate())
            channels = int(wf.getnchannels())
            sampwidth = int(wf.getsampwidth())
            frames = int(wf.getnframes())
        duration = round(frames / max(1, rate), 2)
        return {
            "exists": True,
            "valid": rate > 0 and frames > 0,
            "sample_rate": rate,
            "channels": channels,
            "sampwidth": sampwidth,
            "duration_sec": duration,
            "error": "",
        }
    except Exception as exc:
        return {
            "exists": True,
            "valid": False,
            "sample_rate": 0,
            "channels": 0,
            "sampwidth": 0,
            "duration_sec": 0.0,
            "error": f"{type(exc).__name__}: {exc}",
        }


def decode_audio_to_pcm16_wav(
    audio_bytes: bytes,
    dest_wav: Path,
    *,
    sample_rate: int = 24000,
    suffix: str = ".audio",
) -> Path:
    """Convert arbitrary audio bytes into mono 16-bit PCM WAV via FFmpeg."""
    if not audio_bytes:
        raise ValueError("音频数据为空")
    dest = Path(dest_wav).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = resolve_ffmpeg()
    clean_suffix = suffix if suffix.startswith(".") else f".{suffix}"
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        src = Path(tmp) / f"input{clean_suffix}"
        out = Path(tmp) / "normalized.wav"
        src.write_bytes(audio_bytes)
        proc = subprocess.run(
            [
                ffmpeg,
                "-y",
                "-i",
                str(src),
                "-vn",
                "-ac",
                "1",
                "-ar",
                str(int(sample_rate)),
                "-c:a",
                "pcm_s16le",
                str(out),
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if proc.returncode != 0 or not out.is_file():
            err = (proc.stderr or proc.stdout or "").strip()[-200:]
            raise RuntimeError(f"FFmpeg 音频转码失败：{err}")
        info = inspect_wav_file(out)
        if not info["valid"]:
            raise RuntimeError("转换后的 WAV 音频无效或无有效采样")
        out.replace(dest)
    return dest
