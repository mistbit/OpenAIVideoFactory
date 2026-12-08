"""Daily programme sound and presentation settings, shared by the CLI and editor."""

import hashlib
import json
import math
from datetime import date
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator
from scipy.signal import resample_poly

from channels import channel_for_root, get_channel
from narration import read_pcm

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
TURN_FILE = ASSETS_DIR / "page-turn.wav"
CUSTOM_BGM_FILE = ASSETS_DIR / "bgm.wav"
_EN_MONTHS = (
    "January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December",
)


def _tts_render_fingerprint(lang: str, en_voice: str) -> dict[str, str] | None:
    """Include active TTS backend/voice/reference overrides in render_key without breaking defaults."""
    from hexmedia import (
        EN_MODEL,
        EN_REVISION,
        MODEL,
        REF_TEXT,
        REVISION,
        ROOT,
        en_tts_spec,
        zh_ref_audio_path,
        zh_ref_text,
        zh_tts_spec,
    )
    from tts_backends import resolve_external_voice, resolve_tts_config

    cfg = resolve_tts_config()
    if cfg["provider"] != "mlx":
        return {
            "provider": cfg["provider"],
            "model": str(cfg.get("model") or ""),
            "base_url": str(cfg.get("base_url") or ""),
            "voice": resolve_external_voice(
                cfg, lang, en_voice if lang == "en" else None
            ),
        }
    if lang == "en":
        en_repo, en_rev = en_tts_spec()
        if en_repo == EN_MODEL and en_rev == EN_REVISION:
            return None
        return {"provider": "mlx", "en_model": en_repo, "en_rev": en_rev or ""}
    zh_repo, zh_rev = zh_tts_spec()
    ref_path = zh_ref_audio_path()
    ref_txt = zh_ref_text()
    default_ref = (ROOT / "assets/serena-reference.wav").resolve()
    try:
        is_default_ref = ref_path.resolve() == default_ref
    except OSError:
        is_default_ref = False
    if (
        zh_repo == MODEL
        and zh_rev == REVISION
        and ref_txt == REF_TEXT
        and is_default_ref
    ):
        return None
    if ref_path.is_file():
        ref_hash = hashlib.sha256(ref_path.read_bytes()).hexdigest()[:16]
    else:
        ref_hash = str(ref_path)
    return {
        "provider": "mlx",
        "zh_model": zh_repo,
        "zh_rev": zh_rev or "",
        "ref_hash": ref_hash,
        "ref_text": ref_txt,
    }


def _synthesize_studio_bgm(total_samples: int, rate: int) -> np.ndarray:
    """Generate a subtle, modern tech-ambient pad with gentle rhythmic pulse for briefings."""
    loop_sec = 16.0
    loop_len = max(rate, round(loop_sec * rate))
    t = np.arange(loop_len, dtype=np.float32) / rate
    # Four 4-second suspended tech chords (Cmaj9 / Am11 / Fmaj9 / G6) with warm low-passed harmonics
    chords = (
        (130.81, 196.00, 246.94, 293.66, 392.00),
        (110.00, 164.81, 220.00, 261.63, 329.63),
        (87.31, 174.61, 220.00, 261.63, 329.63),
        (98.00, 196.00, 246.94, 293.66, 329.63),
    )
    pad = np.zeros(loop_len, dtype=np.float32)
    seg = loop_len // len(chords)
    fade = min(seg // 4, int(rate * 0.65))
    for idx, freqs in enumerate(chords):
        start = idx * seg
        end = loop_len if idx == len(chords) - 1 else (idx + 1) * seg
        tt = t[start:end]
        chord = np.zeros(len(tt), dtype=np.float32)
        for j, f in enumerate(freqs):
            weight = 0.34 if j == 0 else (0.20 if j < 4 else 0.10)
            detune = 1.0015 if j % 2 else 0.9985
            chord += weight * np.sin(2 * np.pi * f * tt)
            chord += (weight * 0.35) * np.sin(2 * np.pi * (f * detune) * tt)
            chord += (weight * 0.11) * np.sin(2 * np.pi * (f * 2.0) * tt)
        # Subtle 120 BPM soft electronic pulse (4 Hz gentle eighth-note shimmer, unobtrusive under speech)
        pulse_env = 0.86 + 0.14 * (0.5 + 0.5 * np.sin(2 * np.pi * 4.0 * tt - np.pi / 2)) ** 2
        chord *= pulse_env
        env = np.ones(len(tt), dtype=np.float32)
        if fade > 0 and len(tt) > 2 * fade:
            env[:fade] = np.linspace(0.0, 1.0, fade, dtype=np.float32)
            env[-fade:] = np.linspace(1.0, 0.0, fade, dtype=np.float32)
        pad[start:end] = chord * env

    peak = float(np.max(np.abs(pad))) or 1.0
    pad = (pad / peak) * 0.25
    repeats = (total_samples // loop_len) + 1
    return np.tile(pad, repeats)[:total_samples].astype(np.float32, copy=False)


def _load_bgm_loop(total_samples: int, rate: int) -> np.ndarray:
    if CUSTOM_BGM_FILE.is_file():
        source_rate, pcm = read_pcm(CUSTOM_BGM_FILE)
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        if source_rate != rate:
            factor = math.gcd(source_rate, rate)
            samples = resample_poly(samples, rate // factor, source_rate // factor).astype(np.float32)
        if len(samples) > 0:
            peak = float(np.max(np.abs(samples))) or 1.0
            samples = (samples / peak) * 0.30
            repeats = (total_samples // len(samples)) + 1
            return np.tile(samples, repeats)[:total_samples].astype(np.float32, copy=False)
    return _synthesize_studio_bgm(total_samples, rate)


class ProgramSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    opening: str = Field(default="欢迎收看 AI 日报，我们从第一条消息说起。", max_length=92)
    closing: str = Field(default="今天的 AI 日报就到这里。感谢收看，我们下期再见。", max_length=92)
    opening_en: str = Field(default="Welcome to AI Daily. Let's get to the news.", max_length=220)
    closing_en: str = Field(default="That's it for today's briefing. Thanks for watching. See you next time.", max_length=220)
    language: Literal["zh", "en"] = "zh"
    en_voice: Literal["Ryan", "Aiden", "Serena", "Vivian"] = "Ryan"
    page_turn: bool = True
    volume: int = Field(default=50, ge=0, le=100)
    aspect: Literal["16:9", "9:16"] = "16:9"
    bgm: bool = False
    bgm_volume: int = Field(default=12, ge=0, le=50)
    speech_rate: float = Field(default=1.0, ge=0.85, le=1.25)
    dynamic_opening: bool = False
    section_cards: bool = False
    visual_theme: Literal["cyber", "paper"] = "cyber"
    opening_toc: bool = True

    @field_validator("opening", "closing", "opening_en", "closing_en")
    @classmethod
    def single_paragraph(cls, value):
        return " ".join(value.split())

    def opening_text(
        self,
        script=None,
        lang: str | None = None,
        *,
        issue_date: date,
        channel: str = "ai",
    ) -> str:
        """The dateline belongs to the issue, not the machine clock or render time."""
        target = lang or self.language
        copy = self._opening_copy(script, target, channel=channel)
        if not copy:
            return ""
        if target == "en":
            month = _EN_MONTHS[issue_date.month - 1]
            return f"It's {month} {issue_date.day}, {issue_date.year}. {copy}"
        return f"今天是{issue_date.year:04d}年{issue_date.month}月{issue_date.day}日。{copy}"

    def _opening_copy(self, script, lang: str, *, channel: str = "ai") -> str:
        """The configurable line (or optional highlights) after the date."""
        ch = get_channel(channel)
        if lang == "en":
            if not self.opening_en:
                return ""
            if self.dynamic_opening and script is not None and getattr(script, "stories", None):
                titles = [s.headline.strip(".!? ") for s in script.stories[:2] if s.headline.strip()]
                total = len(script.stories)
                topic_en = ch.dynamic_topic_en
                if len(titles) >= 2 and total > 2:
                    candidate = f"Today in {topic_en}: {titles[0]}, {titles[1]}, and {total - 2} more stories."
                    if len(candidate) <= 210:
                        return candidate
                if len(titles) >= 2:
                    candidate = f"Today in {topic_en}: {titles[0]} and {titles[1]}."
                    if len(candidate) <= 210:
                        return candidate
                if titles:
                    more = f", plus {total - 1} more stories" if total > 1 else ""
                    candidate = f"Today in {topic_en}: {titles[0]}{more}."
                    if len(candidate) <= 210:
                        return candidate
            return self.opening_en
        if not self.opening:
            return ""
        if self.dynamic_opening and script is not None and getattr(script, "stories", None):
            titles = [s.headline.strip("。！？ ") for s in script.stories[:2] if s.headline.strip()]
            total = len(script.stories)
            topic_zh = ch.dynamic_topic_zh
            if len(titles) >= 2:
                candidate = f"今天带你关注{titles[0]}、{titles[1]}等{total}条{topic_zh}。"
                if len(candidate) <= 88:
                    return candidate
            if titles:
                candidate = f"今天带你关注{titles[0]}等{total}条{topic_zh}。"
                if len(candidate) <= 88:
                    return candidate
        return self.opening

    def closing_text(self, lang: str | None = None) -> str:
        target = lang or self.language
        return self.closing_en if target == "en" else self.closing

    def narration(
        self,
        lines,
        script=None,
        lang: str | None = None,
        *,
        issue_date: date,
        channel: str = "ai",
    ):
        opening = self.opening_text(
            script, lang=lang, issue_date=issue_date, channel=channel
        )
        closing = self.closing_text(lang=lang)
        return (
            ([opening] if opening else [])
            + list(lines)
            + ([closing] if closing else [])
        )

    def render_key(
        self,
        script,
        extra_key: str = "",
        lang: str | None = None,
        *,
        issue_date: date,
        channel: str = "ai",
    ):
        target = lang or self.language
        # The actual dateline is part of the film as well as the cached voice take.
        base_settings = self.model_dump_json(
            include={"opening", "closing", "page_turn", "volume"}
        )
        content = (
            b"daily-bookends-v1\0"
            + script.model_dump_json().encode()
            + base_settings.encode()
        )
        opening = self.opening_text(
            script, lang=target, issue_date=issue_date, channel=channel
        )
        if opening:
            content += b"\0dated-opening-v1\0" + opening.encode()
        if channel != "ai":
            content += b"\0channel\0" + channel.encode()
        if self.page_turn and self.volume:
            content += hashlib.sha256(TURN_FILE.read_bytes()).digest()
        has_new = (
            target != "zh"
            or self.aspect != "16:9"
            or (self.bgm and self.bgm_volume > 0)
            or abs(self.speech_rate - 1.0) > 1e-4
            or self.dynamic_opening
            or self.section_cards
            or self.visual_theme != "cyber"
            or not self.opening_toc
        )
        if has_new:
            extra = {
                "aspect": self.aspect,
                "bgm": bool(self.bgm and self.bgm_volume > 0),
                "bgm_volume": self.bgm_volume if self.bgm else 0,
                "speech_rate": round(float(self.speech_rate), 3),
                "dynamic_opening": self.dynamic_opening,
                "section_cards": self.section_cards,
            }
            if self.visual_theme != "cyber":
                extra["visual_theme"] = self.visual_theme
            if not self.opening_toc:
                extra["opening_toc"] = False
            if target != "zh":
                extra.update(
                    {
                        "language": target,
                        "en_voice": self.en_voice,
                        "opening_en": self.opening_en,
                        "closing_en": self.closing_en,
                    }
                )
            content += b"\0" + json.dumps(extra, sort_keys=True).encode()
            if self.bgm and self.bgm_volume > 0 and CUSTOM_BGM_FILE.is_file():
                content += hashlib.sha256(CUSTOM_BGM_FILE.read_bytes()).digest()
        tts_fp = _tts_render_fingerprint(target, self.en_voice)
        if tts_fp is not None:
            content += (
                b"\0tts\0"
                + json.dumps(tts_fp, sort_keys=True, ensure_ascii=False).encode()
            )
        if extra_key:
            content += b"\0plan\0" + extra_key.encode()
        return hashlib.sha256(content).hexdigest()[:24]

    def turn_samples(self, rate):
        if not self.page_turn or not self.volume:
            return np.empty(0, dtype=np.float32)
        source_rate, pcm = read_pcm(TURN_FILE)
        samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
        if source_rate != rate:
            factor = math.gcd(source_rate, rate)
            samples = resample_poly(samples, rate // factor, source_rate // factor)
        # The bundled WAV is mastered for the loudest slider setting.
        return samples * (self.volume / 100)

    def bgm_samples(self, total_samples: int, rate: int, voice: np.ndarray | None = None) -> np.ndarray:
        """Return subtle background music with smooth automatic voice ducking."""
        if not self.bgm or not self.bgm_volume or total_samples <= 0:
            return np.empty(0, dtype=np.float32)
        bed = _load_bgm_loop(total_samples, rate).copy()
        if voice is not None and len(voice) == total_samples:
            # Asymmetric envelope ducking: fast 20ms attack, 100ms hold, smooth 400ms release
            hop = max(1, int(rate * 0.02))
            n_blocks = max(1, (total_samples + hop - 1) // hop)
            padded = np.zeros(n_blocks * hop, dtype=np.float32)
            padded[:total_samples] = voice
            rms = np.sqrt(np.mean(padded.reshape(n_blocks, hop) ** 2, axis=1))
            active = np.clip((rms - 0.007) / 0.035, 0.0, 1.0)
            # Hold active speech mask for 5 blocks (100ms) so brief consonant dips don't pump BGM
            held = active.copy()
            for shift in range(1, 6):
                if len(active) > shift:
                    held[shift:] = np.maximum(held[shift:], active[:-shift])
            env_blocks = np.zeros_like(held)
            cur = 0.0
            att_coef = 0.65   # ~25ms fast attack
            rel_coef = 0.085  # ~400ms smooth release
            for i, val in enumerate(held):
                coef = att_coef if val > cur else rel_coef
                cur += coef * (float(val) - cur)
                env_blocks[i] = cur
            duck_blocks = 1.0 - 0.68 * env_blocks  # 0.32x (-10 dB) under speech, 1.0x in pauses
            block_centers = np.linspace(0, total_samples - 1, n_blocks)
            duck = np.interp(np.arange(total_samples), block_centers, duck_blocks).astype(np.float32)
            bed *= duck
        fade_in = min(int(rate * 0.8), total_samples // 4)
        fade_out = min(int(rate * 1.2), total_samples // 4)
        if fade_in > 0:
            bed[:fade_in] *= np.linspace(0.0, 1.0, fade_in, dtype=np.float32)
        if fade_out > 0:
            bed[-fade_out:] *= np.linspace(1.0, 0.0, fade_out, dtype=np.float32)
        return bed * ((self.bgm_volume / 100.0) * 0.45)


def default_program_for_channel(channel_id: str | None = None) -> ProgramSettings:
    """Return channel-specific default sound and bookend settings."""
    ch = get_channel(channel_id)
    return ProgramSettings(
        opening=ch.default_opening,
        closing=ch.default_closing,
        opening_en=ch.default_opening_en,
        closing_en=ch.default_closing_en,
        en_voice=ch.default_en_voice,
    )


def load_program(root, *, channel: str | None = None):
    path = Path(root) / ".program-settings.json"
    if path.is_file():
        return ProgramSettings.model_validate_json(path.read_bytes())
    resolved = channel or channel_for_root(root).id
    return default_program_for_channel(resolved)
