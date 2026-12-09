"""Shared audio helpers, speaker catalogs, and HuggingFace model cache resolver."""

from __future__ import annotations

import gc
from pathlib import Path
from typing import Any

import numpy as np
from huggingface_hub import snapshot_download, try_to_load_from_cache

from explainer.schema import ExplainerScript, LineSpec
from hexmedia import resolve_hf_cache_dir

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_AUDIO_CACHE_DIR = ROOT / "output" / "explainer" / ".audio_cache"

VOLC_SPEAKER_CATALOG: list[dict[str, Any]] = [
    {
        "id": "zh_female_tianmeixiaoyuan_uranus_bigtts",
        "name": "甜美小源 2.0",
        "resource": "seed-tts-2.0",
        "tag": "推荐 · 大陆普通话",
        "recommended": True,
        "note": "年轻清亮、口语自然，搭配语速 +12 与硬核科普指令可呈现代入感解说腔。",
    },
    {
        "id": "zh_female_vv_uranus_bigtts",
        "name": "Vivi 2.0",
        "resource": "seed-tts-2.0",
        "tag": "活力日常 · 中英混读稳",
        "recommended": False,
        "note": "灵动松弛，适合轻科普与产品介绍，中英词汇衔接流畅。",
    },
    {
        "id": "zh_female_liuchangnv_uranus_bigtts",
        "name": "流畅女声 2.0",
        "resource": "seed-tts-2.0",
        "tag": "偏播报 · 咬字工整",
        "recommended": False,
        "note": "逻辑条理感强、略偏资讯口播，适合高密度干货。",
    },
    {
        "id": "zh_female_mizai_uranus_bigtts",
        "name": "米仔 2.0",
        "resource": "seed-tts-2.0",
        "tag": "亲切轻快",
        "recommended": False,
        "note": "清晰温和，节奏轻松。",
    },
    {
        "id": "zh_female_xiaohe_uranus_bigtts",
        "name": "小何 2.0",
        "resource": "seed-tts-2.0",
        "tag": "台湾腔调",
        "recommended": False,
        "note": "语感轻松，带明显台湾腔调。",
    },
    {
        "id": "zh_female_zhixingnvsheng_mars_bigtts",
        "name": "知性女声 1.0",
        "resource": "seed-tts-1.0",
        "tag": "1.0 知性",
        "recommended": False,
        "note": "经典 1.0 音色（不支持 context_texts 指令微调）。",
    },
]

MLX_SPEAKER_CATALOG: list[dict[str, Any]] = [
    {
        "id": "Uncle_Fu",
        "name": "Uncle_Fu (本机 MLX)",
        "resource": "mlx-local",
        "tag": "离线 · 沉稳男声",
        "recommended": False,
        "note": "Apple Silicon 本地离线运行，零接口费用。",
    },
    {
        "id": "Vivian",
        "name": "Vivian (本机 MLX)",
        "resource": "mlx-local",
        "tag": "离线 · 女声",
        "recommended": True,
        "note": "Apple Silicon 本地离线运行女声。",
    },
    {
        "id": "Serena",
        "name": "Serena (本机 MLX)",
        "resource": "mlx-local",
        "tag": "离线 · 柔和女声",
        "recommended": False,
        "note": "Apple Silicon 本地离线运行女声。",
    },
]

DEFAULT_VOLC_SPEAKERS = [
    "zh_female_liuchangnv_uranus_bigtts",
    "zh_female_vv_uranus_bigtts",
    "zh_female_mizai_uranus_bigtts",
    "zh_female_tianmeixiaoyuan_uranus_bigtts",
]
DEFAULT_MLX_SPEAKERS = ["Uncle_Fu", "Vivian", "Serena"]


def clear_mlx_cache() -> None:
    """Release MLX Metal cache and run Python GC."""
    try:
        import mlx.core as mx

        clear_fn = getattr(mx, "clear_cache", None) or getattr(
            getattr(mx, "metal", None), "clear_cache", None
        )
        if callable(clear_fn):
            clear_fn()
    except Exception:
        pass
    gc.collect()


def compress_internal_pauses(
    samples: np.ndarray,
    rate: int,
    *,
    max_pause_sec: float = 0.22,
    target_pause_sec: float = 0.14,
    silence_rms: float = 0.010,
) -> np.ndarray:
    """Shorten overly long interior breaths/pauses cleanly using short cosine crossfades."""
    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    step = max(1, round(rate * 0.01))
    n_frames = len(arr) // step
    if n_frames < 10:
        return arr

    blocks = arr[: n_frames * step].reshape(n_frames, step)
    quiet = np.sqrt(np.mean(blocks * blocks, axis=1)) < silence_rms
    edges = np.flatnonzero(np.diff(np.r_[False, quiet, False])).reshape(-1, 2)

    min_frames = max(4, round(max_pause_sec / 0.01))
    long_runs = [
        (int(a), int(b))
        for a, b in edges
        if a > 2 and b < n_frames - 2 and (b - a) > min_frames
    ]
    if not long_runs:
        return arr

    target_samples = max(round(rate * 0.04), round(rate * target_pause_sec))
    xfade = max(8, min(target_samples // 3, round(rate * 0.015)))

    pieces: list[np.ndarray] = []
    cursor = 0
    for f_start, f_end in long_runs:
        s_idx = f_start * step
        e_idx = f_end * step
        if s_idx < cursor:
            continue
        keep_head = max(xfade + 4, target_samples // 2)
        keep_tail = max(xfade + 4, target_samples - keep_head)
        left_end = min(e_idx, s_idx + keep_head + xfade // 2)
        right_start = max(left_end, e_idx - keep_tail - xfade // 2)

        left_seg = arr[cursor:left_end].copy()
        right_head_end = min(len(arr), right_start + xfade)
        if len(left_seg) >= xfade and (right_head_end - right_start) >= xfade:
            fade_out = np.cos(np.linspace(0.0, np.pi * 0.5, xfade, dtype=np.float32)) ** 2
            fade_in = np.sin(np.linspace(0.0, np.pi * 0.5, xfade, dtype=np.float32)) ** 2
            overlap = (
                left_seg[-xfade:] * fade_out
                + arr[right_start : right_start + xfade] * fade_in
            )
            pieces.append(left_seg[:-xfade])
            pieces.append(overlap)
            cursor = right_start + xfade
        else:
            pieces.append(left_seg)
            cursor = right_start

    pieces.append(arr[cursor:])
    return np.concatenate(pieces).astype(np.float32, copy=False)


def resolve_hf_model_dir(
    repo_id: str,
    revision: str | None = None,
    required_files: tuple[str, ...] = ("model.safetensors",),
) -> str:
    """Resolve local HuggingFace model directory, checking ~/.cache first before downloading."""
    local = Path(repo_id).expanduser()
    if local.is_dir() and all((local / f).is_file() for f in required_files):
        return str(local.resolve())

    cache_candidates: list[str | None] = []
    home_hub = Path.home() / ".cache" / "huggingface" / "hub"
    if home_hub.is_dir():
        cache_candidates.append(str(home_hub))
    studio_hub = resolve_hf_cache_dir()
    if studio_hub.is_dir() and str(studio_hub) not in cache_candidates:
        cache_candidates.append(str(studio_hub))
    cache_candidates.append(None)

    for cache_dir in cache_candidates:
        resolved_paths: list[Path] = []
        ok = True
        for fname in required_files:
            kwargs: dict[str, Any] = {"revision": revision}
            if cache_dir is not None:
                kwargs["cache_dir"] = cache_dir
            hit = try_to_load_from_cache(repo_id, fname, **kwargs)
            if isinstance(hit, str) and Path(hit).is_file():
                resolved_paths.append(Path(hit))
            else:
                ok = False
                break
        if ok and resolved_paths:
            model_dir = resolved_paths[0].parent
            if (model_dir / "config.json").is_file():
                return str(model_dir)

    return snapshot_download(repo_id, revision=revision)


def collect_script_lines(script: ExplainerScript) -> list[tuple[int, LineSpec]]:
    """Flatten scene lines in narrative order alongside their zero-based scene index."""
    flat: list[tuple[int, LineSpec]] = []
    for scene_idx, scene in enumerate(script.scenes):
        for line in scene.lines:
            flat.append((scene_idx, line))
    return flat
