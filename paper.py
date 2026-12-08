"""White editorial layouts for a multi-story daily edition."""

import math
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from artwork import H, W, font, has_cjk, paragraph, spaced_text, wrap

INK, SECOND, LINE = "#191a1e", "#555c67", "#dce0e5"
ACCENTS = ("#3859c9", "#25705d", "#a34c35")
PALES = ("#eef2fe", "#edf5f1", "#fcf2ec")
WHITE = "white"


_HELVETICA_TTC = Path("/System/Library/Fonts/HelveticaNeue.ttc")


@lru_cache(maxsize=64)
def latin(size):
    if _HELVETICA_TTC.is_file():
        try:
            return ImageFont.truetype(str(_HELVETICA_TTC), size)
        except OSError:
            pass
    return font(size, bold=False, lang="en")


def label(d, xy, value, size=32, fill=INK, bold=False, anchor="lt", lang="zh"):
    eff = "zh" if (lang == "en" and has_cjk(value)) else lang
    d.text(xy, value, font=font(size, bold, eff), fill=fill, anchor=anchor)


def display(d, xy, value, size, fill=INK, anchor="lt"):
    from artwork import metric_font
    d.text(xy, value, font=metric_font(size), fill=fill, anchor=anchor, stroke_width=0)


def subtitle(value, lang="zh"):
    layer = Image.new("RGBA", (W, 155))
    d = ImageDraw.Draw(layer)
    clean = value.strip() if lang == "en" else spaced_text(value)
    eff = "zh" if (lang == "en" and has_cjk(clean)) else lang
    face = font(45 if eff == "en" else 46, True, eff)
    rows = wrap(d, clean, face, 1640)
    if len(rows) > 2:
        face = font(39 if eff == "en" else 40, True, eff)
        rows = wrap(d, clean, face, 1660)
    pitch = round(face.size * 1.32)
    y = max(8, (155 - pitch * len(rows)) / 2)
    for i, row in enumerate(rows[:3]):
        d.text((W / 2, y + pitch * i), row, font=face, fill=INK, anchor="mt")
    return layer


@lru_cache(maxsize=1)
def folded_ring():
    """A folded satin band, lit by two broad studio softboxes."""
    u, v = np.meshgrid(
        np.linspace(0, 2 * np.pi, 301), np.linspace(-1, 1, 67), indexing="ij"
    )
    rad = 1.0 + 0.14 * np.sin(3 * u + 0.45) + 0.28 * v * np.cos(1.5 * u + 0.7)
    x, y = rad * np.cos(u), rad * np.sin(u)
    z = 0.27 * np.sin(2 * u - 0.8) + 0.41 * v * np.sin(1.5 * u + 0.7)
    # The twist is half-integral; the sides join in reverse order.
    a, b = -0.82, -0.38
    yy, zz = y * np.cos(a) - z * np.sin(a), y * np.sin(a) + z * np.cos(a)
    xx, yy = x * np.cos(b) - yy * np.sin(b), x * np.sin(b) + yy * np.cos(b)
    xyz = np.stack((xx, yy, zz), axis=-1)
    n = np.cross(np.gradient(xyz, axis=0), np.gradient(xyz, axis=1))
    n /= np.maximum(1e-6, np.linalg.norm(n, axis=-1, keepdims=True))
    n *= np.where(n[:, :, 2:] < 0, -1, 1)
    nx, ny, nz = n.transpose(2, 0, 1)
    bands = np.clip(0.50 + 0.27 * nx - 0.19 * ny + 0.21 * np.cos(2 * u + 0.6 * v), 0, 1)
    palette = np.array(
        [
            [34, 43, 92],
            [57, 86, 171],
            [99, 141, 229],
            [174, 207, 242],
            [212, 202, 239],
            [250, 233, 225],
        ]
    )
    c = np.stack(
        [np.interp(bands, np.linspace(0, 1, len(palette)), p) for p in palette.T],
        axis=-1,
    )
    light = 0.79 + 0.20 * nz + 0.14 * np.exp(-(((nx + 0.30) / 0.18) ** 2))
    shine = (
        0.53 * np.exp(-(((nx * 0.90 + ny * 0.28 + 0.3) / 0.16) ** 2))
        + 0.24 * (1 - nz) ** 2
    )
    c = c * light[:, :, None]
    c += (253 - c) * np.clip(shine, 0, 0.82)[:, :, None]
    speck = 1.7 * np.cos(v * 66 * np.pi)
    color = np.uint8(np.clip(c + speck[:, :, None], 0, 255))
    px = 427 + xx * 300
    py = 321 - yy * 300
    points = np.stack((px, py), axis=-1).round().astype(int)
    quads = np.stack(
        (points[:-1, :-1], points[1:, :-1], points[1:, 1:], points[:-1, 1:]), axis=2
    ).reshape(-1, 4, 2)
    depth = (zz[:-1, :-1] + zz[1:, :-1] + zz[1:, 1:] + zz[:-1, 1:]).ravel()
    colors = color[:-1, :-1].reshape(-1, 3).tolist()
    out = Image.new("RGBA", (855, 654))
    d = ImageDraw.Draw(out)
    for k in np.argsort(depth):
        d.polygon([tuple(p) for p in quads[k].tolist()], fill=tuple(colors[k]))
    return out


def soft_shadow(size, box, blur=18, alpha=24):
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).ellipse(box, fill=alpha)
    out = Image.new("RGBA", size, (40, 49, 80, 0))
    out.putalpha(mask.filter(ImageFilter.GaussianBlur(blur)))
    return out


class PaperShot:
    caption_bitmap = staticmethod(subtitle)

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
        self.source, self.beat, self.brief = source, beat, brief
        self.index, self.secs = index, len(samples) / rate
        self.accent = ACCENTS[index % len(ACCENTS)]
        self.pale = PALES[index % len(PALES)]
        self.kind = beat.graphic or (
            "photo"
            if beat.shot == "source" and source.image
            else "chart"
            if beat.shot == "chart" and source.chart
            else "details"
        )
        self.title, self.note = (
            beat.supertitle or story.headline,
            beat.note or story.deck,
        )
        self.value = beat.display_value
        self.examples = beat.examples or story.highlights
        self.base = Image.new("RGB", (W, H), WHITE)
        d = ImageDraw.Draw(self.base)
        date = brief.date
        self.date_label = f"{date.year}.{date.month:02d}.{date.day:02d}"
        label(d, (110, 77), "AI 日报", 41, bold=True)
        if self.kind == "cover":
            label(d, (1810, 85), "每日科技简报", 29, SECOND, anchor="rt")
        else:
            label(d, (1810, 84), self.date_label, 30, SECOND, anchor="rt")
        d.line((110, 151, 1810, 151), fill=LINE, width=2)
        if self.kind in ("cover", "recap"):
            day = "一二三四五六日"[date.weekday()]
            label(
                d,
                (111, 277),
                f"{date.month} 月 {date.day} 日   /   星期{day}",
                42,
                SECOND,
            )
            label(
                d,
                (98, 382),
                "AI 日报" if self.kind == "cover" else self.title,
                160,
                INK,
                True,
            )
            if self.kind == "cover":
                paragraph(d, 111, 637, self.note, 840, 135, 38, SECOND)
                shadow = soft_shadow((854, 150), (170, 52, 708, 90), 18, 38)
                self.base.paste(shadow, (937, 746), shadow)
            else:
                self.topics = [s.topic for s in brief.stories]
        elif self.kind in ("headline", "evidence"):
            path = source.image if self.kind == "headline" else source.evidence_image
            if not path:
                raise ValueError(f"{source.source} 缺少分镜指定的原文截图")
            with Image.open(root / path) as original:
                self.proof = original.convert("RGB")
            stamp = source.published_at
            stamp = (
                stamp.astimezone(ZoneInfo("Asia/Shanghai")).strftime("%m.%d  %H:%M")
                if stamp
                else self.date_label
            )
            label(d, (112, 229), source.source, 38, self.accent, True)
            label(d, (112, 297), f"北京时间  {stamp}", 29, SECOND)
            paragraph(d, 108, 403, self.title, 579, 271, 73, INK, True, balance=True)
            paragraph(d, 113, 716, self.note, 565, 104, 30, SECOND)
            rect = (746, 190, 1810, 837)
            d.rounded_rectangle(rect, radius=18, fill="#fafbfc", outline=LINE, width=2)
            label(d, (780, 218), source.url.host, 29, SECOND)
            detail_label = (
                "原文局部 · 编辑标注" if source.evidence_terms else "原文局部"
            )
            label(
                d,
                (1778, 220),
                "原文截图" if self.kind == "headline" else detail_label,
                27,
                self.accent,
                anchor="rt",
            )
            d.line((748, 272, 1808, 272), fill=LINE, width=2)
            self.proof = ImageOps.contain(
                self.proof, (1028, 533), Image.Resampling.LANCZOS
            )
        else:
            label(
                d,
                (112, 252),
                f"{source.source}   /   {index + 1:02d}",
                37,
                self.accent,
                True,
            )
            paragraph(d, 104, 355, self.title, 832, 342, 102, INK, True, balance=True)
            paragraph(d, 111, 714, self.note, 815, 126, 33, SECOND)
        if self.kind == "photo":
            with Image.open(root / source.image) as img:
                self.photo = ImageOps.contain(img.convert("RGB"), (790, 505))
        if self.kind == "sound":
            blocks = samples[: len(samples) // 120 * 120].reshape(120, -1)
            envelope = np.sqrt(np.mean(blocks**2, axis=1))
            self.amps = np.clip(envelope / (np.percentile(envelope, 90) + 1e-8), 0, 1)
        if self.kind == "matrix":
            self.percent = float(self.value.rstrip("%"))
            if not 0 <= self.percent <= 100:
                raise ValueError("点阵百分比必须介于 0 和 100 之间")
        d.line((110, 873, 1810, 873), fill=LINE, width=2)
        self.chapter_count = len(brief.stories)

    def frame(self, t, caption):
        page = self.base.copy()
        d = ImageDraw.Draw(page)
        ease = 1 - (1 - min(1, t / 0.85)) ** 3
        lift = round(25 * (1 - ease))
        if self.kind == "cover":
            ring = folded_ring()
            offset = round(6 * math.sin(0.8 * t))
            page.paste(ring, (932, 176 + offset + lift), ring)
        elif self.kind in ("headline", "evidence"):
            x = 1278 - self.proof.width // 2
            y = 550 - self.proof.height // 2 + round(lift * 0.35)
            page.paste(self.proof, (x, y))
        elif self.kind == "sound":
            mid = 521
            for j in range(32):
                step = (j / 32 + t / max(0.1, self.secs)) % 1
                h = (
                    26
                    + 153
                    * self.amps[int(step * 119)]
                    * math.sin(np.pi * (j + 1) / 33) ** 0.65
                )
                x = 1010 + 24 * j
                d.rounded_rectangle(
                    (x, mid - h * ease, x + 13, mid + h * ease),
                    7,
                    fill=self.accent if j % 3 else "#a2b7f6",
                )
            label(d, (1395, 755), "语音节奏示意", 28, SECOND, anchor="mt")
        elif self.kind == "metric":
            sz = min(230, round(790 / max(1, latin(200).getlength(self.value)) * 200))
            display(d, (1390, 446 + lift), self.value, sz, self.accent, anchor="mt")
        elif self.kind == "browser":
            x, y = 1030, 290 + lift
            d.rounded_rectangle(
                (x + 11, y + 18, 1795, y + 440), radius=30, fill="#eff3f1"
            )
            d.rounded_rectangle(
                (x, y, 1782, y + 420),
                radius=30,
                fill="white",
                outline="#bbc9c2",
                width=3,
            )
            d.line((x, y + 69, 1782, y + 69), fill="#d5ded8", width=2)
            for j in range(3):
                d.ellipse(
                    (x + 31 + j * 20, y + 29, x + 41 + j * 20, y + 39), fill="#adb9b3"
                )
            label(d, (x + 375, y + 22), "网页任务示意", 27, SECOND, anchor="mt")
            for j, ex in enumerate(self.examples):
                base = y + 110 + 95 * j
                visible = min(1, max(0, (t - j * 0.14) / 0.5))
                shade = round(245 - 212 * visible)
                d.ellipse((x + 45, base + 12, x + 61, base + 28), fill=self.accent)
                label(d, (x + 88, base), ex, 39, (shade, shade, shade), True)
                if j < 2:
                    d.line((x + 87, base + 65, 1716, base + 65), fill=LINE, width=2)
        elif self.kind == "matrix":
            display(d, (1015, 300 + lift), self.value, 147, self.accent)
            limit = round(self.percent * ease)
            for j in range(100):
                x = 1024 + j % 20 * 38
                y = 526 + j // 20 * 37
                d.ellipse(
                    (x, y, x + 22, y + 22), fill=self.accent if j < limit else "#e0e9e5"
                )
            label(d, (1025, 748), "每个点代表 1 个百分点", 29, SECOND)
        elif self.kind == "chart" and self.source.chart:
            chart = self.source.chart
            row = min(145, 500 // len(chart.values))
            for j, (name, val) in enumerate(zip(chart.labels, chart.values, strict=True)):
                y = 326 + row * j
                label(d, (1018, y), name, 36, INK, True)
                display(
                    d,
                    (1788, y),
                    f"{val:g}{chart.unit}",
                    54,
                    self.accent if j == 0 else SECOND,
                    anchor="rt",
                )
                width = round(760 * val / (max(chart.values) or 1) * ease)
                d.rounded_rectangle((1018, y + 75, 1778, y + 100), 12, fill="#f0f1f3")
                if width > 2:
                    d.rounded_rectangle(
                        (1018, y + 75, 1018 + width, y + 100),
                        12,
                        fill=self.accent if j == 0 else "#c1c5cc",
                    )
            paragraph(d, 1018, 718, chart.note, 770, 96, 29, SECOND)
        elif self.kind == "photo":
            page.paste(
                self.photo,
                (1400 - self.photo.width // 2, 530 - self.photo.height // 2 + lift),
            )
        else:
            values = self.topics if self.kind == "recap" else self.examples
            row = min(138, 520 / max(1, len(values)))
            for j, txt in enumerate(values):
                y = round(283 + j * row) + lift
                display(d, (975, y + 7), f"{j + 1:02d}", 30, SECOND)
                paragraph(
                    d,
                    1052,
                    y,
                    txt,
                    735,
                    int(row) - 20,
                    47 if len(values) <= 4 else 34,
                    INK,
                    True,
                )
                d.line(
                    (978, int(y + row - 18), 1790, int(y + row - 18)),
                    fill=LINE,
                    width=2,
                )
        if caption:
            page.paste(caption, (0, 898), caption)
        return page
