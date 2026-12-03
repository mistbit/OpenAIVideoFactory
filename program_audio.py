"""Daily programme sound and presentation settings, shared by the CLI and editor."""

import hashlib
import math
from pathlib import Path

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator
from scipy.signal import resample_poly

from narration import read_pcm

TURN_FILE = Path(__file__).resolve().parent / "assets/page-turn.wav"


class ProgramSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    opening: str = Field(default="每天5分钟，了解最新的AI资讯。", max_length=92)
    closing: str = Field(default="谢谢大家收听，我们明天见。", max_length=92)
    page_turn: bool = True
    volume: int = Field(default=50, ge=0, le=100)

    @field_validator("opening", "closing")
    @classmethod
    def single_paragraph(cls, value):
        return " ".join(value.split())

    def narration(self, lines):
        return (
            ([self.opening] if self.opening else [])
            + list(lines)
            + ([self.closing] if self.closing else [])
        )

    def render_key(self, script):
        content = (
            b"daily-bookends-v1\0"
            + script.model_dump_json().encode()
            + self.model_dump_json().encode()
        )
        if self.page_turn and self.volume:
            content += hashlib.sha256(TURN_FILE.read_bytes()).digest()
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


def load_program(root):
    path = root / ".program-settings.json"
    return (
        ProgramSettings.model_validate_json(path.read_bytes())
        if path.is_file()
        else ProgramSettings()
    )
