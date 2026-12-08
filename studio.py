"""Animated newsroom compositions. The oscilloscope views use the recorded PCM."""

import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFont, ImageOps

from artwork import H, W, font, metric_font, paragraph, wrap

WHITE, MUTED, GRID = "#f5f6f3", "#abb6cc", "#344053"
MINT, PEACH, PURPLE = "#a3ffda", "#ffb58d", "#bebbff"
TOP, BOTTOM = 151, 860
TAU = 2 * math.pi


_DIN_CONDENSED_TTF = Path("/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf")


@lru_cache(maxsize=100)
def digits(px):
    if _DIN_CONDENSED_TTF.is_file():
        try:
            return ImageFont.truetype(str(_DIN_CONDENSED_TTF), px)
        except OSError:
            pass
    return metric_font(px)


def rgb(color):
    return np.array(ImageColor.getrgb(color))


def ink(a, b, k):
    return tuple(np.rint(rgb(a) * (1 - k) + rgb(b) * k).astype(int))


@lru_cache(maxsize=8)
def backdrop(tint):
    y, x = np.mgrid[0:270, 0:480]
    gauss = np.exp(-(((x - 400) / 167) ** 2) - ((y - 99) / 115) ** 2)
    second = np.exp(-(((x - 66) / 203) ** 2) - ((y - 258) / 98) ** 2)
    colors = (
        rgb("#0b0f1b")
        + gauss[:, :, None] * (rgb(tint) - rgb("#0b0f1b"))
        + second[:, :, None] * [10, 3, 14]
    )
    im = Image.fromarray(np.uint8(np.clip(colors, 0, 255))).resize(
        (W, H), Image.Resampling.BICUBIC
    )
    return im


def txt(d, xy, s, sz, color=WHITE, bold=False, anchor="lt"):
    d.text(xy, s, font=font(sz, bold), fill=color, anchor=anchor)


def number(d, xy, s, sz, color=WHITE, anchor="lt"):
    d.text(xy, s, font=digits(sz), fill=color, anchor=anchor)


def ribbon(d, t, accent, intensity):
    # A twisted luminous ribbon for the opening and closing titles.
    a = np.linspace(0, TAU, 220)
    phase = 0.55 * t
    for band in range(56):
        u = (band - 27.5) / 27.5
        radius = (
            1 + 0.15 * np.sin(3 * a + phase) + u * 0.16 * np.cos(2 * a - phase * 0.3)
        )
        x = 1400 + 340 * radius * np.cos(a) + 54 * np.sin(2 * a + phase)
        y = (
            495
            + (205 + intensity * 22) * radius * np.sin(a)
            + 88 * np.cos(2 * a + phase + 0.8 * u)
            + 47 * u * np.cos(a)
        )
        col = ink(
            "#31595f", accent, 0.35 + 0.65 * (0.5 + 0.5 * math.sin(band * 0.075 + 0.35))
        )
        d.line(
            list(zip(x.astype(int), y.astype(int), strict=True)),
            fill=col,
            width=2 if band % 5 else 3,
        )


def envelope(samples, bins=430):
    # Bin peaks, preserving real leading, internal and trailing silence.
    chunks = np.array_split(samples, min(bins, len(samples)))
    return np.array([max(abs(c.min()), abs(c.max())) for c in chunks], dtype=float)


def spectrogram(samples, rate, accent, size):
    """A log-frequency STFT of exactly the clip being played, in dBFS."""
    n = 1024
    data = np.pad(samples, (n // 2, n // 2))
    windows = np.lib.stride_tricks.sliding_window_view(data, n)[::160]
    power = np.abs(np.fft.rfft(windows * np.hanning(n), axis=1)) / (n / 4)
    freqs = np.geomspace(min(7500, rate * 0.45), 80, 230)
    bins = np.minimum(power.shape[1] - 1, np.rint(freqs * n / rate).astype(int))
    db = 20 * np.log10(np.maximum(power[:, bins].T, 1e-6))
    strength = np.clip((db + 76) / 70, 0, 1)[:, :, None]
    pixels = rgb("#101725") + (rgb(accent) - rgb("#101725")) * strength**1.8
    return Image.fromarray(pixels.astype("uint8")).resize(
        size, Image.Resampling.BILINEAR
    )


def wave_plot(d, box, env, color, scale, progress=1, trim=1):
    x, y, w, h = box
    d.line((x, y + h / 2, x + w, y + h / 2), fill=GRID, width=2)
    width = max(1, int(w * trim))
    if len(env) < 2:
        return
    levels = np.interp(np.arange(width), np.linspace(0, width - 1, len(env)), env)
    half = np.minimum(1, levels / scale) * h * 0.47

    def area(a, b, col):
        if b <= a:
            return
        xs = np.arange(a, b, 2)
        if len(xs) == 0:
            return
        d.polygon(
            [(x + i, int(y + h / 2 - half[i])) for i in xs]
            + [(x + i, int(y + h / 2 + half[i])) for i in xs[::-1]],
            fill=col,
        )

    played = int(np.clip(progress, 0, 1) * width)
    area(0, width, ink("#162034", color, 0.29))
    area(0, played, color)
    if 0 < progress < 1:
        d.line((x + played, y - 9, x + played, y + h + 9), fill=WHITE, width=2)


def text_bitmap(text):
    # Two short balanced lines if necessary. Render each subtitle only once.
    layer = Image.new("RGBA", (W, 165))
    d = ImageDraw.Draw(layer)
    face = font(54, True)
    rows = wrap(d, text, face, 1690)
    pitch = 67
    for j, row in enumerate(rows):
        d.text(
            (W / 2, (165 - len(rows) * pitch) / 2 + j * pitch + 4),
            row,
            font=face,
            fill=WHITE,
            anchor="mt",
        )
    return layer


class Shot:
    def __init__(
        self,
        brief,
        source,
        story,
        beat,
        index,
        root,
        samples,
        rate,
        takes,
        current,
        count,
    ):
        self.source = source
        self.takes = takes
        self.samples = samples
        self.seconds = len(samples) / rate
        self.env = envelope(samples)
        self.scale = max(0.04, self.env.max() * 1.05)
        self.kind = beat.shot
        if self.kind == "source" and not source.image:
            self.kind = "detail"
        if self.kind == "chart" and not source.chart:
            self.kind = "detail"
        if self.kind == "compare" and not all(k in takes for k in ("A", "B")):
            self.kind = "detail"
        self.accent = (
            PEACH if beat.take == "B" or self.kind in ("source", "chart") else MINT
        )
        if self.kind == "compare":
            self.accent = PURPLE
        im = backdrop("#503044" if self.accent == PEACH else "#243b4d").copy()
        d = ImageDraw.Draw(im)
        # Masthead and chapter navigation.
        d.rounded_rectangle((92, 55, 148, 108), radius=13, fill=self.accent)
        for j, h in enumerate((12, 27, 19, 10)):
            d.rounded_rectangle(
                (105 + j * 8, 81 - h // 2, 109 + j * 8, 81 + h // 2), 2, fill="#12212b"
            )
        txt(d, (169, 63), "AI 日报", 42, WHITE, True)
        txt(d, (365, 72), brief.date.strftime("%Y.%m.%d"), 28, MUTED)
        txt(
            d,
            (W - 94, 67),
            f"{index + 1:02d}  /  {len(brief.stories):02d}    {source.source}",
            27,
            MUTED,
            anchor="rt",
        )
        d.line((92, 132, W - 92, 132), fill=GRID, width=2)
        self.title = beat.supertitle or story.headline
        note = beat.note or story.deck
        if self.kind in ("title", "ending"):
            txt(
                d,
                (95, 237),
                "开场" if self.kind == "title" else "给创作者",
                32,
                self.accent,
                True,
            )
            paragraph(d, 89, 335, self.title, 870, 286, 112, WHITE, True, balance=True)
            paragraph(d, 97, 690, note, 900, 115, 38, MUTED)
        elif self.kind == "listen":
            take = beat.take or "•"
            number(d, (110, 238), take, 342, self.accent)
            txt(d, (103, 639), "盲听录音", 55, WHITE, True)
            txt(d, (106, 726), "本机合成  /  Qwen3-TTS", 29, MUTED)
            txt(d, (704, 248), "实际录音频谱", 35, WHITE, True)
            txt(d, (1775, 258), "80 Hz – 7.5 kHz", 22, MUTED, anchor="rt")
            self.spectrum = spectrogram(samples, rate, self.accent, (1080, 245))
            im.paste(self.spectrum.point(lambda p: int(p * 0.34)), (705, 321))
        elif self.kind == "source":
            txt(d, (95, 227), "官方发布", 31, self.accent, True)
            paragraph(d, 92, 315, self.title, 738, 250, 99, WHITE, True, balance=True)
            paragraph(d, 97, 659, note, 736, 134, 36, MUTED)
            with Image.open(root / source.image) as raw:
                self.photo = ImageOps.contain(
                    ImageOps.exif_transpose(raw).convert("RGB"), (892, 509)
                )
            txt(d, (943, 786), source.image_credit or source.source, 25, MUTED)
        elif self.kind == "chart":
            txt(d, (95, 215), "发布数据", 32, self.accent, True)
            paragraph(d, 90, 295, self.title, 646, 336, 91, WHITE, True, balance=True)
            paragraph(d, 96, 665, note, 634, 128, 33, MUTED)
            d.line((783, 236, 783, 779), fill=GRID, width=2)
            paragraph(d, 848, 763, source.chart.note, 955, 80, 26, MUTED)
        elif self.kind == "compare":
            txt(d, (95, 221), "本机对照实验", 32, self.accent, True)
            paragraph(d, 92, 314, self.title, 555, 306, 87, WHITE, True, balance=True)
            paragraph(d, 96, 696, note, 541, 105, 31, MUTED)
            for k, take in enumerate(("A", "B")):
                record = takes[take]
                col = (MINT, PEACH)[k]
                y = 237 + k * 256
                number(d, (720, y), take, 58, col)
                txt(d, (790, y + 5), record["label"], 32, WHITE, True)
                number(
                    d, (1790, y + 3), f"{record['seconds']:.2f} s", 43, col, anchor="rt"
                )
            txt(d, (720, 785), "波形幅度与横轴时间均按同一比例绘制", 26, MUTED)
        else:
            txt(d, (95, 224), source.source, 32, self.accent, True)
            paragraph(d, 91, 313, self.title, 760, 284, 94, WHITE, True, balance=True)
            paragraph(d, 96, 679, note, 746, 128, 34, MUTED)
            self.examples = beat.examples or story.highlights
            self.examples = self.examples[:3]
            self.specimens = bool(beat.examples) and all(
                len(v) <= 5 and all(ch.isascii() or ch == "×" for ch in v)
                for v in self.examples
            )
        # Bottom caption strip is deliberately quiet. No score during the blind takes.
        d.rectangle((0, 865, W, H), fill="#0c1019")
        d.line((93, 865, W - 93, 865), fill=GRID, width=2)
        self.current = current
        self.count = count
        self.base = im

    def frame(self, t, caption):
        im = self.base.copy()
        d = ImageDraw.Draw(im)
        p = min(1, t / max(0.01, self.seconds))
        ease = 1 - (1 - min(1, t / 0.65)) ** 3
        energy = (
            self.env[min(len(self.env) - 1, int(p * (len(self.env) - 1)))] / self.scale
        )
        if self.kind in ("title", "ending"):
            ribbon(d, t, self.accent, energy)
        elif self.kind == "listen":
            head = round(1080 * p)
            if head:
                im.paste(self.spectrum.crop((0, 0, head, 245)), (705, 321))
            d.line((705 + head, 311, 705 + head, 576), fill=WHITE, width=3)
            wave_plot(d, (705, 594, 1080, 80), self.env, self.accent, self.scale, p)
            number(
                d,
                (710, 695),
                f"{min(t, self.seconds):05.2f}  /  {self.seconds:.2f} s",
                55,
                self.accent,
            )
        elif self.kind == "source":
            w, h = self.photo.size
            z = 1 + 0.042 * min(1, t / self.seconds)
            box = (
                w * (1 - 1 / z) * 0.48,
                h * (1 - 1 / z) * 0.50,
                w - (w * (1 - 1 / z) * 0.52),
                h - (h * (1 - 1 / z) * 0.50),
            )
            view = self.photo.resize((w, h), Image.Resampling.BILINEAR, box=box)
            im.paste(view, (1390 - w // 2, 495 - h // 2))
        elif self.kind == "chart":
            chart = self.source.chart
            maxval = max(chart.values) or 1
            row = min(114, 430 // len(chart.values))
            for j, (name, val) in enumerate(zip(chart.labels, chart.values, strict=True)):
                yy = 277 + j * row
                col = (PEACH, MINT, PURPLE, "#cde9fd")[j]
                txt(d, (854, yy), name, 30, WHITE, True)
                width = int(714 * val / maxval * ease)
                d.rounded_rectangle((856, yy + 43, 1570, yy + 64), 10, fill="#30303d")
                if width > 2:
                    d.rounded_rectangle(
                        (856, yy + 43, 856 + width, yy + 64), 10, fill=col
                    )
                number(
                    d, (1778, yy + 15), f"{val:g} {chart.unit}", 51, col, anchor="rt"
                )
        elif self.kind == "compare":
            longest = max(r["seconds"] for r in self.takes.values())
            scale = max(0.04, max(r["env"].max() for r in self.takes.values()) * 1.05)
            for k, take in enumerate(("A", "B")):
                rec = self.takes[take]
                y = 323 + 256 * k
                wave_plot(
                    d,
                    (722, y, 1064, 124),
                    rec["env"],
                    (MINT, PEACH)[k],
                    scale,
                    min(1, t / 1.0),
                    rec["seconds"] / longest,
                )
                if rec.get("quiet"):
                    begin, end = rec["quiet"]
                    x0 = round(722 + 1064 * begin / longest)
                    x1 = round(722 + 1064 * end / longest)
                    col = (MINT, PEACH)[k]
                    d.line([(x0, y + 88), (x0, y + 104), (x1, y + 104), (x1, y + 88)], fill=col, width=2)
                    txt(d, ((x0 + x1) // 2, y + 110), f"停顿约 {end - begin:.1f} 秒", 25, col, anchor="mt")
        elif self.kind == "detail":
            if self.specimens:
                step = 825 / len(self.examples)
                for j, label in enumerate(self.examples):
                    x = 965 + round(j * step)
                    reveal = max(0, min(1, (t - j * 0.18) / 0.48))
                    y = 440 + round(56 * (1 - reveal) ** 2)
                    col = ink("#162331", (MINT, PURPLE, PEACH)[j], reveal)
                    number(d, (x, y), label, 137 if len(label) < 4 else 112, col)
                    d.line(
                        (x, 641, x + int((step - 25) * reveal), 641), fill=col, width=4
                    )
            else:
                for j, label in enumerate(self.examples):
                    y = 284 + j * 151
                    delay = max(0, min(1, (t - j * 0.12) / 0.48))
                    x = 965 + round(36 * (1 - delay) ** 2)
                    d.line((x, y + 88, x + 820, y + 88), fill=GRID, width=2)
                    number(d, (x, y + 12), f"{j + 1:02d}", 35, self.accent)
                    paragraph(
                        d,
                        x + 75,
                        y,
                        label,
                        742,
                        87,
                        63 if len(label) < 9 else 44,
                        WHITE,
                        True,
                    )
        # Short wipe establishes the cut, then leaves the picture.
        if t < 0.23:
            w = round((1 - t / 0.23) ** 2 * 146)
            if w:
                d.rectangle((0, 135, w, 860), fill=self.accent)
        width = int((W - 186) * (self.current + p) / self.count)
        d.rectangle((93, 864, 93 + width, 868), fill=self.accent)
        if caption:
            im.paste(caption, (0, 885), caption)
        return im
