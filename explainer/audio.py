"""Backward-compatible facade re-exporting explainer providers and alignment utilities."""

from __future__ import annotations

from explainer.alignment import (
    ALIGNER_REVISION,
    _load_forced_aligner,
    align_and_assemble,
    align_line_captions,
    build_char_alignment,
    check_script,
    format_bilibili_chapters,
    lookup_char_time,
    resolve_cue_time,
)
from explainer.providers import (
    DEFAULT_AUDIO_CACHE_DIR,
    DEFAULT_MLX_SPEAKERS,
    DEFAULT_VOLC_ENDPOINT,
    DEFAULT_VOLC_SPEAKERS,
    MLX_SPEAKER_CATALOG,
    VOLC_SPEAKER_CATALOG,
    generate_voice_auditions,
    is_volc_configured,
    synthesize_custom_voice_lines,
    synthesize_script_lines,
    synthesize_volc_tts_lines,
)
from explainer.providers.base import (
    clear_mlx_cache as _clear_mlx_cache,
)
from explainer.providers.base import (
    collect_script_lines as _collect_script_lines,
)
from explainer.providers.base import (
    compress_internal_pauses,
)
from explainer.providers.base import (
    resolve_hf_model_dir as _resolve_hf_model_dir,
)
from explainer.providers.volc import resolve_volc_resource as _resolve_volc_resource

__all__ = [
    "ALIGNER_REVISION",
    "DEFAULT_AUDIO_CACHE_DIR",
    "DEFAULT_MLX_SPEAKERS",
    "DEFAULT_VOLC_ENDPOINT",
    "DEFAULT_VOLC_SPEAKERS",
    "MLX_SPEAKER_CATALOG",
    "VOLC_SPEAKER_CATALOG",
    "_clear_mlx_cache",
    "_collect_script_lines",
    "_load_forced_aligner",
    "_resolve_hf_model_dir",
    "_resolve_volc_resource",
    "align_and_assemble",
    "align_line_captions",
    "build_char_alignment",
    "check_script",
    "compress_internal_pauses",
    "format_bilibili_chapters",
    "generate_voice_auditions",
    "is_volc_configured",
    "lookup_char_time",
    "resolve_cue_time",
    "synthesize_custom_voice_lines",
    "synthesize_script_lines",
    "synthesize_volc_tts_lines",
]
