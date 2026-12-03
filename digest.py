"""Motion layouts for a headline-led, sectioned AI news bulletin."""

from functools import lru_cache
from pathlib import Path
import math
import re
import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageOps
from artwork import W, H, paragraph, font, spaced_text
from paper import label, display, subtitle

INK = "#181a21"
SECOND = "#525b6b"
HAIR = "#dce1ea"
COLORS = ("#4056cd", "#007b71", "#583bc2", "#a24225", "#3756be")
PW, PH = 1080, 1920
CROSSFADE_SECS = 0.28


def extract_metric_callout(text: str) -> str:
    """Extract one punchy quantitative callout from Chinese narration for visual anchoring."""
    if not text:
        return ""
    # Before -> After ranges (e.g. 从36.9%升到63.2%, 从约1740万行缩到约48万行, 从6个国家和地区扩到184个)
    m = re.search(
        r"从(?:约)?(\d+(?:\.\d+)?(?:\s*[万亿%])?)\S{0,4}?(?:升到|涨到|增至|增到|降到|缩到|减到|扩到|扩展到|提升到)(?:约)?(\d+(?:\.\d+)?(?:\s*[万亿%个倍行]+)?)",
        text,
    )
    if m:
        left, right = m.group(1).strip(), m.group(2).strip()
        cand = spaced_text(f"{left} → {right}")
        if len(cand) <= 18:
            return cand
    patterns = (
        (r"(\d+(?:\.\d+)?)\s*(?:亿|万)?美元", lambda m: spaced_text(m.group(0))),
        (r"每秒\s*(\d+(?:\.\d+)?)\s*(?:词元|tokens?|次)", lambda m: f"{m.group(1)} 词元/秒"),
        (r"(\d+(?:\.\d+)?)\s*(?:万|亿)(?:颗|行|参数|用户|次|家)", lambda m: spaced_text(m.group(0))),
        (r"(?:高|提升|差|降|涨|达)\s*(\d+(?:\.\d+)?)\s*个百分点", lambda m: spaced_text(m.group(0))),
        (r"前\s*(\d+(?:\.\d+)?%)", lambda m: f"前 {m.group(1)}"),
        (r"(?:降|升|涨|达|约|占|率)?\s*(\d+(?:\.\d+)?%)", lambda m: spaced_text(m.group(0).strip())),
        (r"(\d+(?:\.\d+)?)\s*倍", lambda m: f"{m.group(1)} 倍"),
        (r"(\d+)\s*个国家和地区", lambda m: f"{m.group(1)} 国家/地区"),
    )
    for pat, fmt in patterns:
        m = re.search(pat, text, flags=re.I)
        if m:
            cand = fmt(m).strip()
            if 2 <= len(cand) <= 16:
                return cand
    return ""


def _soft_tint(hex_color: str, amount: float = 0.09) -> tuple[int, int, int]:
    r, g, b = ImageColor.getrgb(hex_color)
    return (
        round(255 * (1 - amount) + r * amount),
        round(255 * (1 - amount) + g * amount),
        round(255 * (1 - amount) + b * amount),
    )


def _draw_metric_pill(d, right_x: int, top_y: int, metric: str, color: str, size: int = 27):
    if not metric:
        return
    face = font(size, True)
    tw = math.ceil(d.textlength(metric, font=face))
    pad_x = 18
    h = size + 18
    x0 = right_x - tw - pad_x * 2
    y0 = top_y
    d.rounded_rectangle(
        (x0, y0, right_x, y0 + h),
        radius=h // 2,
        fill=_soft_tint(color, 0.10),
        outline=_soft_tint(color, 0.28),
        width=2,
    )
    d.text((x0 + pad_x, y0 + h // 2), metric, font=face, fill=color, anchor="lm")


def _apply_edge_fade(img: Image.Image, *, top: bool = False, bottom: bool = False, fade_px: int = 34) -> Image.Image:
    """Softly fade cropped top/bottom edges of an RGB excerpt into white so text never looks sliced."""
    if not (top or bottom):
        return img
    arr = np.array(img, dtype=np.float32)
    h = arr.shape[0]
    band = min(fade_px, h // 4)
    if band <= 1:
        return img
    if top:
        alpha = np.linspace(0.0, 1.0, band, dtype=np.float32)[:, None, None]
        arr[:band] = arr[:band] * alpha + 255.0 * (1.0 - alpha)
    if bottom:
        alpha = np.linspace(1.0, 0.0, band, dtype=np.float32)[:, None, None]
        arr[-band:] = arr[-band:] * alpha + 255.0 * (1.0 - alpha)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def _voice_energy_curve(samples: np.ndarray, rate: int, fps: int = 25) -> np.ndarray:
    """Compute smoothed per-frame normalized speech energy [0..1] for subtle masthead bars."""
    if len(samples) == 0 or rate <= 0:
        return np.zeros(1, dtype=np.float32)
    hop = max(1, round(rate / fps))
    frames = max(1, math.ceil(len(samples) / hop))
    padded = np.zeros(frames * hop, dtype=np.float32)
    padded[: len(samples)] = samples
    rms = np.sqrt(np.mean(padded.reshape(frames, hop) ** 2, axis=1))
    scale = float(np.percentile(rms, 92)) if len(rms) else 0.05
    norm = np.clip(rms / max(0.015, scale), 0.0, 1.0)
    if len(norm) >= 3:
        norm = np.convolve(norm, np.array([0.25, 0.5, 0.25], dtype=np.float32), mode="same")
    return norm.astype(np.float32)


def _draw_live_bars_pil(d, x0: int, y_mid: int, energy: float, t: float, color: str):
    base_h = (14, 24, 18, 28)
    for j, bh in enumerate(base_h):
        wave = 0.5 + 0.5 * math.sin(t * (7.5 + j * 1.9) + j * 1.3)
        h = round(bh * (0.45 + 0.85 * energy * (0.55 + 0.45 * wave)))
        h = max(8, min(42, h))
        x = x0 + j * 9
        d.rounded_rectangle((x, y_mid - h // 2, x + 5, y_mid + h // 2), 3, fill=color)


def _paint_live_bars_buf(buf: np.ndarray, icon_bg: np.ndarray, box: tuple[int, int, int, int], x0: int, y_mid: int, energy: float, t: float, color_rgb: np.ndarray):
    bx0, by0, bx1, by1 = box
    buf[by0:by1, bx0:bx1] = icon_bg
    base_h = (14, 24, 18, 28)
    for j, bh in enumerate(base_h):
        wave = 0.5 + 0.5 * math.sin(t * (7.5 + j * 1.9) + j * 1.3)
        h = round(bh * (0.45 + 0.85 * energy * (0.55 + 0.45 * wave)))
        h = max(8, min(42, h))
        x = x0 + j * 9
        y0 = max(by0, y_mid - h // 2)
        y1 = min(by1, y_mid + h // 2 + 1)
        buf[y0:y1, x : x + 5] = color_rgb


@lru_cache(maxsize=16)
def haze(color, size=(W, H)):
    tw, th = size
    y, x = np.mgrid[:135, :240]
    k = 0.10 * np.exp(-(((x - 177) / 58) ** 2) - ((y - 70) / 47) ** 2)
    c = 255 + (np.array(ImageColor.getrgb(color)) - 255) * k[..., None]
    return Image.fromarray(np.uint8(c)).resize((tw, th), Image.Resampling.BILINEAR)


@lru_cache(maxsize=1)
def globe_geometry():
    # Natural Earth 1:110m public-domain land polygons, rasterized to lon/lat.
    land = np.asarray(Image.open(Path(__file__).parent / "assets/earth-land.png"))
    y, x = np.mgrid[-1:1:300j, -1:1:300j]
    z = np.sqrt(np.maximum(0, 1 - x * x - y * y))
    lat = np.arcsin(np.clip(-y * 0.91 + z * 0.415, -1, 1))
    lon = np.arctan2(x, z * 0.91 + y * 0.415)
    lit = np.clip(0.47 - 0.29 * x - 0.30 * y + 0.30 * z, 0, 1)
    lat_idx = np.clip(np.int32((0.5 - lat / np.pi) * 360), 0, 359)
    lat_grid = np.cos(12 * lat) > 0.996
    base_mix = (0.10 + 0.34 * (1 - lit)).astype(np.float32)
    ocean = np.array([248.0, 250.0, 255.0], dtype=np.float32)
    delta = np.array([61.0 - 248.0, 88.0 - 250.0, 214.0 - 255.0], dtype=np.float32)
    return land, lat_idx, lat_grid, lon.astype(np.float32), base_mix, ocean, delta, np.uint8((x * x + y * y <= 1) * 255)


def globe(t, size=600):
    land, lat_idx, lat_grid, lon, base_mix, ocean, delta, alpha = globe_geometry()
    lon_t = lon + np.float32(1.65 + t * 0.085)
    i = np.int32((lon_t % (2 * np.pi) / (2 * np.pi) * 720 + 360) % 720)
    continent = land[lat_idx, i] * np.float32(1.0 / 255.0)
    grid = (np.cos(12 * lon_t) > 0.996) | lat_grid
    mix = np.clip(base_mix + 0.62 * continent + 0.09 * grid, 0.0, 1.0)
    rgb = np.uint8(ocean + delta * mix[..., None])
    im = Image.fromarray(np.dstack((rgb, alpha)))
    return im.resize((size, size), Image.Resampling.BILINEAR)


@lru_cache(maxsize=4)
def shadow(w, h):
    im = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((30, 28, w - 30, h - 21), 30, fill=(28, 39, 86, 40))
    return im.filter(ImageFilter.GaussianBlur(16))


def title(d, x, y, txt, width, sz=94):
    lines = spaced_text(txt).splitlines() or [spaced_text(txt)]
    for j, line in enumerate(lines):
        paragraph(d, x, y + j * (sz + 24), line, width, sz + 31, sz, INK, True)


def evidence_plate(path, publisher, host, color, marked=False, readable_crop=False):
    plate = Image.new("RGBA", (1470, 450), (0, 0, 0, 0))
    g = ImageDraw.Draw(plate)
    g.rounded_rectangle((2, 2, 1467, 447), 22, fill="white", outline=HAIR, width=3)
    label(g, (42, 28), publisher + "  /  " + host, 31, color, True)
    label(g, (1423, 30), "原文局部 · 编辑标注" if marked else "原文局部", 27, SECOND, anchor="rt")
    g.line((36, 79, 1434, 79), fill=HAIR, width=2)
    cropped_top = False
    cropped_bottom = False
    with Image.open(path) as f:
        excerpt = f.convert("RGB")
        if readable_crop and excerpt.height > excerpt.width / 2.7:
            height = round(excerpt.width / 3.4)
            # Keep whole lines. Research abstracts usually put their results at the end.
            ink = (np.asarray(excerpt.convert("L")) < 145).sum(axis=1)
            nonempty = np.flatnonzero(ink > 2)
            if len(nonempty):
                first, last = int(nonempty[0]), int(nonempty[-1]) + 1
                if publisher == "论文摘要":
                    edge = max(first, last - height)
                    edge += int(ink[edge:min(last, edge + 18)].argmin())
                    cropped_top = edge > first + 6
                    excerpt = excerpt.crop((0, max(0, edge), excerpt.width, min(last + 3, excerpt.height)))
                else:
                    edge = min(last, first + height)
                    edge += int(ink[edge:min(excerpt.height, edge + 18)].argmin()) if edge < excerpt.height else 0
                    cropped_bottom = edge < last - 6
                    excerpt = excerpt.crop((0, max(0, first - 3), excerpt.width, edge))
        detail = ImageOps.contain(excerpt, (1370, 319), Image.Resampling.LANCZOS)
        detail = _apply_edge_fade(detail, top=cropped_top, bottom=cropped_bottom, fade_px=34)
    plate.paste(detail, ((1470 - detail.width) // 2, 97 + (319 - detail.height) // 2))
    return plate


class BookendShot:
    def __init__(self, brief, kind):
        self.base = haze(COLORS[0]).copy()
        d = ImageDraw.Draw(self.base)
        label(d, (110, 74), "AI 快讯", 41, INK, True)
        display(
            d, (1810, 77), str(brief.date).replace("-", "."), 36, SECOND, anchor="rt"
        )
        d.line((110, 145, 1810, 145), fill=HAIR, width=2)
        label(d, (111, 355), "每日播报", 40, COLORS[0], True)
        label(
            d,
            (104, 445),
            "AI 新闻速报" if kind == "opening" else "本期播报完毕",
            112,
            INK,
            True,
        )
        label(
            d,
            (111, 645),
            f"{brief.date.month} 月 {brief.date.day} 日   /   {len(brief.stories)} 条资讯",
            43,
            SECOND,
        )
        d.line((110, 885, 1810, 885), fill=HAIR, width=2)

    def frame(self, t, caption):
        page = self.base.copy()
        planet = globe(t)
        page.paste(planet, (1180, 215), planet)
        if caption is not None:
            page.paste(caption, (0, 898), caption)
        return page


class SectionCardShot:
    """Clean 1.15s Apple-minimalist section interlude card (16:9)."""

    def __init__(self, brief, section_name: str, section_num: int, total_sections: int, story_count: int):
        self.color = COLORS[(section_num - 1) % len(COLORS)]
        self.base = haze(self.color).copy()
        d = ImageDraw.Draw(self.base)
        label(d, (110, 74), "AI 快讯", 41, INK, True)
        display(
            d, (1810, 77), str(brief.date).replace("-", "."), 36, SECOND, anchor="rt"
        )
        d.line((110, 145, 1810, 145), fill=HAIR, width=2)
        pill_text = f"板块  {section_num:02d}  /  {total_sections:02d}"
        face = font(30, True)
        tw = math.ceil(d.textlength(pill_text, font=face))
        d.rounded_rectangle(
            (110, 345, 110 + tw + 44, 345 + 54),
            radius=27,
            fill=_soft_tint(self.color, 0.11),
            outline=_soft_tint(self.color, 0.28),
            width=2,
        )
        d.text((132, 372), pill_text, font=face, fill=self.color, anchor="lm")
        paragraph(d, 108, 435, spaced_text(section_name), 1600, 150, 106, INK, True)
        label(d, (112, 622), f"本栏目共 {story_count} 条资讯", 40, SECOND)
        d.line((110, 885, 1810, 885), fill=HAIR, width=2)

    def frame(self, t, caption):
        page = self.base.copy()
        d = ImageDraw.Draw(page)
        ease = 1 - (1 - min(1.0, t / 0.55)) ** 3
        rule_w = max(8, round(320 * ease))
        d.rounded_rectangle((112, 588, 112 + rule_w, 595), 4, fill=self.color)
        return page


class DigestShot:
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
        self.brief, self.source, self.beat = brief, source, beat
        self.index, self.current, self.count = index, current, count
        self.secs = max(0.1, len(samples) / rate)
        self.color = COLORS[index % len(COLORS)]
        self.voice_energy = _voice_energy_curve(samples, rate, fps=25)
        self.kind = beat.graphic
        if self.kind not in {"globe", "agenda", "evidence", "layers", "selector", "sound", "gauge"}:
            self.kind = "evidence" if source.evidence_image else "agenda"
        self.base = haze(self.color).copy()
        d = ImageDraw.Draw(self.base)
        # Keep the top-left icon background clean for live voice-reactive equalizer bars.
        self._icon_box = (102, 58, 144, 110)
        self._icon_bg = np.array(self.base.crop(self._icon_box), dtype=np.uint8)
        label(d, (158, 63), "AI 快讯", 40, INK, True)
        display(d, (383, 73), str(brief.date).replace("-", "."), 31, SECOND)
        sections = list(dict.fromkeys(s.section or "要闻" for s in brief.stories))
        if brief.digest_url:
            display(d, (595, 73), f"{index + 1:02}  /  {len(brief.stories):02}", 30, SECOND)
        # Fit all unique sections cleanly in the top-right masthead (shorten only if needed).
        max_nav_w = 1010 if brief.digest_url else 1180
        nav_sz = 27 if len(sections) >= 4 else 30
        nav_gap = 34 if len(sections) >= 4 else 52
        short_map = {
            "产品与功能更新": "产品更新",
            "行业展望与社会影响": "行业展望",
            "开源TOP项目": "开源项目",
        }
        labels = list(sections)
        total_w = sum(math.ceil(d.textlength(n, font=font(nav_sz, True))) for n in labels) + nav_gap * max(0, len(labels) - 1)
        if total_w > max_nav_w:
            labels = [short_map.get(n, n[:6]) for n in sections]
        x = 1810
        for raw_name, disp_name in reversed(list(zip(sections, labels, strict=True))):
            active = raw_name == source.section and self.kind != "agenda"
            label(
                d,
                (x, 74),
                spaced_text(disp_name),
                nav_sz,
                self.color if active else SECOND,
                active,
                anchor="rt",
            )
            width = math.ceil(d.textlength(spaced_text(disp_name), font=font(nav_sz, active)))
            if active:
                d.rounded_rectangle((x - width, 117, x, 122), 3, fill=self.color)
            x -= width + nav_gap
        d.line((105, 143, 1815, 143), fill=HAIR, width=2)
        d.line((105, 885, 1815, 885), fill=HAIR, width=2)
        if self.kind not in ("agenda", "evidence"):
            label(d, (110, 228), spaced_text(source.source), 38, self.color, True)
            title(d, 100, 325, beat.supertitle or story.headline, 900, 92)
            if self.kind not in ("globe", "sound", "gauge"):
                label(d, (110, 707), spaced_text(beat.note), 36, SECOND)
        if self.kind == "evidence":
            if not source.evidence_image:
                raise ValueError("证据镜头缺少来源截图")
            self.plate = evidence_plate(
                root / source.evidence_image,
                source.image_credit or source.source,
                (source.evidence_page or source.url).host,
                self.color,
                bool(source.evidence_terms),
                readable_crop=bool(brief.digest_url),
            )
            self.supporting = None
            self.settled = {}
            self._fast_key = None
            self._fast_buf = None
            self._color_rgb = np.array(
                tuple(int(self.color[i : i + 2], 16) for i in (1, 3, 5)),
                dtype=np.uint8,
            )
            if source.supporting_image and source.related_urls:
                self.supporting = evidence_plate(
                    root / source.supporting_image,
                    "日报转述" if brief.digest_url else source.source,
                    source.related_urls[0].host,
                    self.color,
                )
            label(
                d,
                (110, 201),
                spaced_text(source.section + "   /   " + source.source),
                32,
                self.color,
                True,
            )
            metric = extract_metric_callout(story.narration[0] if story.narration else "")
            if metric:
                _draw_metric_pill(d, 1810, 194, metric, self.color, size=26)
            title(d, 104, 275, beat.supertitle or story.headline, 1690, 73)
        if self.kind == "agenda":
            title(d, 106, 188, "今日速览", 1200, 81)
        if self.kind == "sound":
            self.env = np.sqrt(
                np.mean(
                    np.square(samples[: len(samples) // 100 * 100].reshape(100, -1)),
                    axis=1,
                )
            )
            self.env /= max(0.001, np.percentile(self.env, 90))

    def _energy_at(self, t: float) -> float:
        idx = min(len(self.voice_energy) - 1, max(0, int(t * 25)))
        return float(self.voice_energy[idx])

    def _settled_page(self, secondary: bool) -> Image.Image:
        if secondary not in self.settled:
            page = self.base.copy()
            sh = shadow(1520, 494)
            page.paste(sh, (206, 371), sh)
            plate = self.supporting if secondary else self.plate
            page.paste(plate, (225, 376), plate)
            self.settled[secondary] = page
        return self.settled[secondary]

    def frame(self, t, caption):
        page = self.base.copy()
        d = ImageDraw.Draw(page)
        b = self.beat
        e = 1 - (1 - min(1, t / 0.68)) ** 3
        dy = round(28 * (1 - e))
        if self.kind == "globe":
            planet = globe(t)
            page.paste(planet, (1110, 187 + dy), planet)
            display(d, (98, 566 + dy), b.display_value, 207, self.color)
            label(d, (506, 695 + dy), b.note, 38, SECOND)
            box = (1038, 339, 1789, 649)
            phase = int(t * 17) % 360
            d.arc(box, start=16, end=163, fill="#b8bff8", width=3)
            a = math.radians(20 + (phase % 130))
            x = 1413 + 375 * math.cos(a)
            y = 494 + 154 * math.sin(a)
            d.ellipse((x - 8, y - 8, x + 8, y + 8), fill=self.color)
        elif self.kind == "agenda":
            row_height = min(102, 538 // len(self.brief.stories))
            for j, s in enumerate(self.brief.stories):
                y = 321 + j * row_height
                reveal = min(1, max(0, (t - j * 0.095) / 0.36))
                col = tuple(int(243 + (c - 243) * reveal) for c in (23, 28, 38))
                display(d, (117, y + 11), f"{j + 1:02}", 32, COLORS[j % len(COLORS)])
                label(d, (240, y + 9), s.section, 32, SECOND)
                paragraph(
                    d,
                    490 + round(24 * (1 - reveal)),
                    y,
                    spaced_text(s.topic),
                    1260,
                    79,
                    min(48, row_height - 27),
                    col,
                    True,
                )
                d.line((117, y + row_height - 24, 1780, y + row_height - 24), fill=HAIR, width=2)
        elif self.kind == "layers":
            for j in range(3):
                phase = 2.3 * t + 0.65 * j
                y = 310 + 136 * j + round(8 * math.sin(phase))
                x = 1030 + 46 * j + round(28 * (1 - e))
                pts = [(x, y + 64), (x + 333, y), (x + 622, y + 54), (x + 295, y + 132)]
                d.polygon(
                    [(a, b + 14) for a, b in pts],
                    fill=("#a4ceca", "#6ab4ac", "#347c76")[j],
                )
                d.polygon(
                    pts,
                    fill=("#e0f3ee", "#afddd2", "#76c9b6")[j],
                    outline="#75ada2",
                    width=2,
                )
                if j < len(b.examples):
                    label(d, (x + 315, y + 48), b.examples[j], 32, "#205953", True, anchor="mt")
            display(d, (1078, 753), b.display_value, 58, self.color)
        elif self.kind == "selector":
            for j, name in enumerate(b.examples or [self.source.source, b.display_value]):
                x = 1030 + round(29 * math.sin(t * 0.48 + j))
                y = 292 + j * 150 + dy
                fill = "#fff" if j else "#24242b"
                d.rounded_rectangle(
                    (x, y, x + 652, y + 115), 24, fill=fill, outline=HAIR, width=2
                )
                display(d, (x + 46, y + 32), name, 48, INK if j else "white")
                if j:
                    r = 10 + int(3 * math.sin(t * 2 + j))
                    d.ellipse(
                        (x + 569 - r, y + 56 - r, x + 569 + r, y + 56 + r),
                        fill=self.color if j == 1 + int(t / 2) % 2 else "#d9dce4",
                    )
            label(d, (1050, 746), "模型选择示意", 30, SECOND)
        elif self.kind == "sound":
            display(d, (98, 572 + dy), b.display_value, 151, self.color)
            label(d, (111, 758), b.note, 32, SECOND)
            for j in range(61):
                pos = j / 61
                env = self.env[int((pos * 0.65 + t / self.secs * 0.8) % 1 * 99)]
                amp = (60 + 120 * min(1, env)) * (
                    0.29 + 0.71 * math.sin(pos * math.pi) ** 0.7
                )
                phase = pos * 6 + t * 1.3
                y = 525 + 65 * math.sin(phase) * math.sin(pos * math.pi)
                x = 995 + j * 13
                d.rounded_rectangle(
                    (x, y - amp, x + 7, y + amp),
                    3,
                    fill=self.color if j % 3 else "#a7a3ef",
                )
        elif self.kind == "gauge":
            value = float(b.display_value.strip("%"))
            box = (1150, 233, 1685, 768)
            d.arc(box, 135, 405, fill="#dae1f4", width=40)
            d.arc(box, 135, 135 + 270 * value / 100 * e, fill=self.color, width=40)
            display(d, (1418, 448 + dy), b.display_value, 115, self.color, anchor="mt")
            label(d, (1418, 610), b.note, 31, SECOND, anchor="mt")
        elif self.kind == "evidence":
            switch_t = self.secs * 0.54
            if not dy and self.supporting is not None and switch_t <= t < switch_t + CROSSFADE_SECS:
                alpha = (t - switch_t) / CROSSFADE_SECS
                page = Image.blend(self._settled_page(False), self._settled_page(True), alpha)
                d = ImageDraw.Draw(page)
            else:
                secondary = self.supporting is not None and t >= switch_t
                if not dy:
                    page = self._settled_page(secondary).copy()
                    d = ImageDraw.Draw(page)
                else:
                    sh = shadow(1520, 494)
                    page.paste(sh, (206, 371 + dy), sh)
                    plate = self.supporting if secondary else self.plate
                    page.paste(plate, (225, 376 + dy), plate)
        _draw_live_bars_pil(d, 106, 83, self._energy_at(t), t, self.color)
        if caption:
            page.paste(caption, (0, 898), caption)
        progress = (self.current + min(1, t / max(0.1, self.secs))) / self.count
        d.rounded_rectangle(
            (105, 884, 105 + round(1710 * progress), 888), 2, fill=self.color
        )
        return page

    def frame_bytes(self, t, caption):
        """Fast RGB byte path avoiding full-frame copies during settled evidence segments."""
        if self.kind == "evidence":
            e = 1 - (1 - min(1, t / 0.68)) ** 3
            dy = round(28 * (1 - e))
            switch_t = self.secs * 0.54
            in_crossfade = (
                self.supporting is not None and switch_t <= t < switch_t + CROSSFADE_SECS
            )
            if not dy and not in_crossfade:
                secondary = self.supporting is not None and t >= switch_t
                key = (secondary, id(caption) if caption is not None else 0)
                if self._fast_key != key:
                    composed = self._settled_page(secondary).copy()
                    if caption:
                        composed.paste(caption, (0, 898), caption)
                    self._fast_buf = np.array(composed, dtype=np.uint8)
                    self._fast_key = key
                _paint_live_bars_buf(
                    self._fast_buf,
                    self._icon_bg,
                    self._icon_box,
                    106,
                    83,
                    self._energy_at(t),
                    t,
                    self._color_rgb,
                )
                progress = (self.current + min(1, t / max(0.1, self.secs))) / self.count
                bar_end = min(1815, 105 + max(1, round(1710 * progress)))
                self._fast_buf[884:889, 105:bar_end] = self._color_rgb
                return memoryview(self._fast_buf).cast("B")
        return self.frame(t, caption).tobytes()


def portrait_subtitle(text):
    """Render crisp bottom subtitles for 1080x1920 vertical video."""
    from artwork import wrap

    layer = Image.new("RGBA", (PW, 260), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    clean = spaced_text(text)
    face = font(46, True)
    rows = wrap(d, clean, face, 930)
    if len(rows) > 3:
        face = font(39, True)
        rows = wrap(d, clean, face, 940)
    pitch = round(face.size * 1.38)
    start_y = max(14, (260 - len(rows) * pitch) // 2)
    for j, row in enumerate(rows[:4]):
        d.text((PW / 2, start_y + j * pitch), row, font=face, fill=INK, anchor="mt")
    return layer


def portrait_evidence_plate(path, publisher, host, color, marked=False):
    plate = Image.new("RGBA", (956, 650), (0, 0, 0, 0))
    g = ImageDraw.Draw(plate)
    g.rounded_rectangle((2, 2, 953, 647), 26, fill="white", outline=HAIR, width=3)
    label(g, (36, 28), publisher, 30, color, True)
    label(g, (920, 30), host[:28], 25, SECOND, anchor="rt")
    g.line((30, 80, 926, 80), fill=HAIR, width=2)
    cropped_top = False
    cropped_bottom = False
    with Image.open(path) as f:
        excerpt = f.convert("RGB")
        if excerpt.height > excerpt.width * 1.35:
            height = round(excerpt.width * 1.15)
            ink = (np.asarray(excerpt.convert("L")) < 145).sum(axis=1)
            nonempty = np.flatnonzero(ink > 2)
            if len(nonempty):
                first, last = int(nonempty[0]), int(nonempty[-1]) + 1
                if publisher == "论文摘要":
                    edge = max(first, last - height)
                    cropped_top = edge > first + 6
                    excerpt = excerpt.crop((0, max(0, edge), excerpt.width, min(last + 3, excerpt.height)))
                else:
                    edge = min(last, first + height)
                    cropped_bottom = edge < last - 6
                    excerpt = excerpt.crop((0, max(0, first - 3), excerpt.width, edge))
        detail = ImageOps.contain(excerpt, (886, 515), Image.Resampling.LANCZOS)
        detail = _apply_edge_fade(detail, top=cropped_top, bottom=cropped_bottom, fade_px=36)
    plate.paste(detail, ((956 - detail.width) // 2, 102 + (515 - detail.height) // 2))
    return plate


class PortraitBookendShot:
    def __init__(self, brief, kind):
        self.base = haze(COLORS[0], (PW, PH)).copy()
        d = ImageDraw.Draw(self.base)
        label(d, (72, 110), "AI 快讯", 44, INK, True)
        display(
            d, (PW - 72, 116), str(brief.date).replace("-", "."), 34, SECOND, anchor="rt"
        )
        d.line((72, 186, PW - 72, 186), fill=HAIR, width=2)
        label(d, (PW / 2, 290), "每日播报", 40, COLORS[0], True, anchor="mt")
        label(
            d,
            (PW / 2, 370),
            "AI 新闻速报" if kind == "opening" else "本期播报完毕",
            96,
            INK,
            True,
            anchor="mt",
        )
        label(
            d,
            (PW / 2, 515),
            f"{brief.date.month} 月 {brief.date.day} 日   /   {len(brief.stories)} 条资讯",
            38,
            SECOND,
            anchor="mt",
        )
        d.line((72, 1520, PW - 72, 1520), fill=HAIR, width=2)

    def frame(self, t, caption):
        page = self.base.copy()
        planet = globe(t, size=560)
        page.paste(planet, ((PW - 560) // 2, 740), planet)
        if caption is not None:
            page.paste(caption, (0, 1548), caption)
        return page


class PortraitSectionCardShot:
    """Clean 1.15s section interlude card (9:16 portrait)."""

    def __init__(self, brief, section_name: str, section_num: int, total_sections: int, story_count: int):
        self.color = COLORS[(section_num - 1) % len(COLORS)]
        self.base = haze(self.color, (PW, PH)).copy()
        d = ImageDraw.Draw(self.base)
        label(d, (72, 110), "AI 快讯", 44, INK, True)
        display(
            d, (PW - 72, 116), str(brief.date).replace("-", "."), 34, SECOND, anchor="rt"
        )
        d.line((72, 186, PW - 72, 186), fill=HAIR, width=2)
        pill_text = f"板块  {section_num:02d}  /  {total_sections:02d}"
        face = font(32, True)
        tw = math.ceil(d.textlength(pill_text, font=face))
        x0 = (PW - (tw + 48)) // 2
        d.rounded_rectangle(
            (x0, 720, x0 + tw + 48, 720 + 58),
            radius=29,
            fill=_soft_tint(self.color, 0.11),
            outline=_soft_tint(self.color, 0.28),
            width=2,
        )
        d.text((PW / 2, 749), pill_text, font=face, fill=self.color, anchor="mm")
        paragraph(d, 80, 825, spaced_text(section_name), PW - 160, 220, 92, INK, True, center=True)
        label(d, (PW / 2, 1070), f"本栏目共 {story_count} 条资讯", 38, SECOND, anchor="mt")
        d.line((72, 1520, PW - 72, 1520), fill=HAIR, width=2)

    def frame(self, t, caption):
        page = self.base.copy()
        d = ImageDraw.Draw(page)
        ease = 1 - (1 - min(1.0, t / 0.55)) ** 3
        half_w = max(8, round(140 * ease))
        d.rounded_rectangle((PW // 2 - half_w, 1020, PW // 2 + half_w, 1028), 4, fill=self.color)
        return page


class PortraitDigestShot:
    caption_bitmap = staticmethod(portrait_subtitle)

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
        self.brief, self.source, self.beat = brief, source, beat
        self.index, self.current, self.count = index, current, count
        self.secs = max(0.1, len(samples) / rate)
        self.color = COLORS[index % len(COLORS)]
        self.voice_energy = _voice_energy_curve(samples, rate, fps=25)
        self.base = haze(self.color, (PW, PH)).copy()
        d = ImageDraw.Draw(self.base)
        self._icon_box = (68, 102, 112, 154)
        self._icon_bg = np.array(self.base.crop(self._icon_box), dtype=np.uint8)
        label(d, (124, 108), "AI 快讯", 40, INK, True)
        display(
            d, (PW - 72, 114), f"{index + 1:02}  /  {len(brief.stories):02}", 34, SECOND, anchor="rt"
        )
        d.line((72, 184, PW - 72, 184), fill=HAIR, width=2)
        label(
            d,
            (72, 232),
            spaced_text(f"{source.section}   /   {source.source}"),
            30,
            self.color,
            True,
        )
        metric = extract_metric_callout(story.narration[0] if story.narration else "")
        if metric:
            _draw_metric_pill(d, PW - 72, 224, metric, self.color, size=24)
        paragraph(
            d,
            72,
            306,
            spaced_text(beat.supertitle or story.headline),
            PW - 144,
            320,
            72,
            INK,
            True,
            balance=True,
        )
        d.line((72, 1520, PW - 72, 1520), fill=HAIR, width=2)
        self.plate = None
        self.supporting = None
        if source.evidence_image:
            self.plate = portrait_evidence_plate(
                root / source.evidence_image,
                source.image_credit or source.source,
                (source.evidence_page or source.url).host,
                self.color,
                bool(source.evidence_terms),
            )
        if source.supporting_image and source.related_urls:
            self.supporting = portrait_evidence_plate(
                root / source.supporting_image,
                "日报转述" if brief.digest_url else source.source,
                source.related_urls[0].host,
                self.color,
            )
        self.settled = {}
        self._fast_key = None
        self._fast_buf = None
        self._color_rgb = np.array(
            tuple(int(self.color[i : i + 2], 16) for i in (1, 3, 5)),
            dtype=np.uint8,
        )

    def _energy_at(self, t: float) -> float:
        idx = min(len(self.voice_energy) - 1, max(0, int(t * 25)))
        return float(self.voice_energy[idx])

    def _settled_page(self, secondary: bool) -> Image.Image:
        if secondary not in self.settled:
            page = self.base.copy()
            sh = shadow(1006, 694)
            page.paste(sh, (37, 685), sh)
            plate = self.supporting if secondary else self.plate
            page.paste(plate, (62, 692), plate)
            self.settled[secondary] = page
        return self.settled[secondary]

    def frame(self, t, caption):
        page = self.base.copy()
        d = ImageDraw.Draw(page)
        e = 1 - (1 - min(1, t / 0.68)) ** 3
        dy = round(28 * (1 - e))
        if self.plate is not None:
            switch_t = self.secs * 0.54
            if not dy and self.supporting is not None and switch_t <= t < switch_t + CROSSFADE_SECS:
                alpha = (t - switch_t) / CROSSFADE_SECS
                page = Image.blend(self._settled_page(False), self._settled_page(True), alpha)
                d = ImageDraw.Draw(page)
            else:
                secondary = self.supporting is not None and t >= switch_t
                if not dy:
                    page = self._settled_page(secondary).copy()
                    d = ImageDraw.Draw(page)
                else:
                    sh = shadow(1006, 694)
                    page.paste(sh, (37, 685 + dy), sh)
                    plate = self.supporting if secondary else self.plate
                    page.paste(plate, (62, 692 + dy), plate)
        _draw_live_bars_pil(d, 72, 128, self._energy_at(t), t, self.color)
        if caption:
            page.paste(caption, (0, 1548), caption)
        progress = (self.current + min(1, t / max(0.1, self.secs))) / self.count
        d.rounded_rectangle(
            (72, 1518, 72 + round((PW - 144) * progress), 1524), 3, fill=self.color
        )
        return page

    def frame_bytes(self, t, caption):
        e = 1 - (1 - min(1, t / 0.68)) ** 3
        dy = round(28 * (1 - e))
        switch_t = self.secs * 0.54
        in_crossfade = (
            self.supporting is not None and switch_t <= t < switch_t + CROSSFADE_SECS
        )
        if self.plate is not None and not dy and not in_crossfade:
            secondary = self.supporting is not None and t >= switch_t
            key = (secondary, id(caption) if caption is not None else 0)
            if self._fast_key != key:
                composed = self._settled_page(secondary).copy()
                if caption:
                    composed.paste(caption, (0, 1548), caption)
                self._fast_buf = np.array(composed, dtype=np.uint8)
                self._fast_key = key
            _paint_live_bars_buf(
                self._fast_buf,
                self._icon_bg,
                self._icon_box,
                72,
                128,
                self._energy_at(t),
                t,
                self._color_rgb,
            )
            progress = (self.current + min(1, t / max(0.1, self.secs))) / self.count
            bar_end = min(PW - 72, 72 + max(1, round((PW - 144) * progress)))
            self._fast_buf[1518:1525, 72:bar_end] = self._color_rgb
            return memoryview(self._fast_buf).cast("B")
        return self.frame(t, caption).tobytes()
