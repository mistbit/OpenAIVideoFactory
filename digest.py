"""Motion layouts for a headline-led, sectioned AI news bulletin."""

from functools import lru_cache
from pathlib import Path
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps
from artwork import W, H, paragraph, font
from paper import label, display, subtitle

INK = "#181a21"
SECOND = "#525b6b"
HAIR = "#dce1ea"
COLORS = ("#4056cd", "#007b71", "#583bc2", "#a24225", "#3756be")
PW, PH = 1080, 1920


@lru_cache(maxsize=16)
def haze(color, size=(W, H)):
    from PIL.ImageColor import getrgb

    tw, th = size
    y, x = np.mgrid[:135, :240]
    k = 0.10 * np.exp(-(((x - 177) / 58) ** 2) - ((y - 70) / 47) ** 2)
    c = 255 + (np.array(getrgb(color)) - 255) * k[..., None]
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
    lines = txt.splitlines() or [txt]
    for j, line in enumerate(lines):
        paragraph(d, x, y + j * (sz + 24), line, width, sz + 31, sz, INK, True)


def evidence_plate(path, publisher, host, color, marked=False, readable_crop=False):
    plate = Image.new("RGBA", (1470, 450), (0, 0, 0, 0))
    g = ImageDraw.Draw(plate)
    g.rounded_rectangle((2, 2, 1467, 447), 22, fill="white", outline=HAIR, width=3)
    label(g, (42, 28), publisher + "  /  " + host, 31, color, True)
    label(g, (1423, 30), "原文局部 · 编辑标注" if marked else "原文局部", 27, SECOND, anchor="rt")
    g.line((36, 79, 1434, 79), fill=HAIR, width=2)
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
                    edge += int(ink[edge:min(last, edge+18)].argmin())
                    excerpt = excerpt.crop((0, max(0,edge), excerpt.width, min(last+3,excerpt.height)))
                else:
                    edge = min(last, first + height)
                    edge += int(ink[edge:min(excerpt.height,edge+18)].argmin()) if edge < excerpt.height else 0
                    excerpt = excerpt.crop((0, max(0,first-3), excerpt.width, edge))
        detail = ImageOps.contain(excerpt, (1370, 319), Image.Resampling.LANCZOS)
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
        self.secs = len(samples) / rate
        self.color = COLORS[index % len(COLORS)]
        self.kind = beat.graphic
        if self.kind not in {"globe", "agenda", "evidence", "layers", "selector", "sound", "gauge"}:
            self.kind = "evidence" if source.evidence_image else "agenda"
        self.base = haze(self.color).copy()
        d = ImageDraw.Draw(self.base)
        # The persistent rail locates each item within the edition.
        for j, height in enumerate([16, 35, 24, 41]):
            x = 106 + j * 9
            d.rounded_rectangle(
                (x, 83 - height // 2, x + 5, 83 + height // 2), 3, fill=self.color
            )
        label(d, (158, 63), "AI 快讯", 40, INK, True)
        display(d, (383, 73), str(brief.date).replace("-", "."), 31, SECOND)
        if brief.digest_url:
            sections = [source.section]
            display(d, (908, 73), f"{index + 1:02}   /   {len(brief.stories):02}", 32, SECOND)
        else:
            sections = list(dict.fromkeys(s.section or "要闻" for s in brief.stories))
        x = 1760
        for name in reversed(sections):
            active = name == source.section and self.kind != "agenda"
            label(
                d,
                (x, 72),
                name,
                31,
                self.color if active else SECOND,
                active,
                anchor="rt",
            )
            width = math.ceil(d.textlength(name, font=font(31, active)))
            if active:
                d.rounded_rectangle((x - width, 117, x, 122), 3, fill=self.color)
            x -= width + 67
        d.line((105, 143, 1815, 143), fill=HAIR, width=2)
        d.line((105, 885, 1815, 885), fill=HAIR, width=2)
        if self.kind not in ("agenda", "evidence"):
            label(d, (110, 228), source.source, 38, self.color, True)
            title(d, 100, 325, beat.supertitle or story.headline, 900, 92)
            if self.kind not in ("globe", "sound", "gauge"):
                label(d, (110, 707), beat.note, 36, SECOND)
        if self.kind == "evidence":
            if not source.evidence_image:
                raise ValueError("证据镜头缺少来源截图")
            self.plate = evidence_plate(root / source.evidence_image, source.image_credit or source.source,
                                        (source.evidence_page or source.url).host, self.color, bool(source.evidence_terms),
                                        readable_crop=bool(brief.digest_url))
            self.supporting = None
            self.settled = {}
            self._fast_key = None
            self._fast_buf = None
            self._color_rgb = np.array(
                tuple(int(self.color[i : i + 2], 16) for i in (1, 3, 5)),
                dtype=np.uint8,
            )
            if source.supporting_image and source.related_urls:
                self.supporting = evidence_plate(root / source.supporting_image, "日报转述" if brief.digest_url else source.source,
                                                 source.related_urls[0].host, self.color)
            label(
                d,
                (110, 201),
                source.section + "   /   " + source.source,
                32,
                self.color,
                True,
            )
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
            # A single orbital path provides motion without implying geographic availability.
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
                    s.topic,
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
                    label(d,(x+315,y+48),b.examples[j],32,"#205953",True,anchor="mt")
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
                        fill=self.color if j == 1 + int(t/2)%2 else "#d9dce4",
                    )
            label(d,(1050,746),"模型选择示意",30,SECOND)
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
            secondary = self.supporting is not None and t >= self.secs * .54
            if not dy and secondary in self.settled:
                page = self.settled[secondary].copy()
                d = ImageDraw.Draw(page)
            else:
                sh = shadow(1520, 494)
                page.paste(sh, (206, 371 + dy), sh)
                plate = self.supporting if secondary else self.plate
                page.paste(plate, (225, 376 + dy), plate)
                if not dy:
                    self.settled[secondary] = page.copy()
        if caption:
            page.paste(caption, (0, 898), caption)
        progress = (self.current + min(1, t / max(0.1, self.secs))) / self.count
        d.rounded_rectangle(
            (105, 884, 105 + round(1710 * progress), 888), 2, fill=self.color
        )
        return page

    def frame_bytes(self, t, caption):
        """Fast RGB byte path avoiding full-frame copies during static evidence segments."""
        if self.kind == "evidence":
            e = 1 - (1 - min(1, t / 0.68)) ** 3
            dy = round(28 * (1 - e))
            if not dy:
                secondary = self.supporting is not None and t >= self.secs * 0.54
                key = (secondary, id(caption) if caption is not None else 0)
                if self._fast_key != key:
                    if secondary not in self.settled:
                        page = self.base.copy()
                        sh = shadow(1520, 494)
                        page.paste(sh, (206, 371), sh)
                        plate = self.supporting if secondary else self.plate
                        page.paste(plate, (225, 376), plate)
                        self.settled[secondary] = page
                    composed = self.settled[secondary].copy()
                    if caption:
                        composed.paste(caption, (0, 898), caption)
                    self._fast_buf = np.array(composed, dtype=np.uint8)
                    self._fast_key = key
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
    face = font(46, True)
    rows = wrap(d, text, face, 930)
    if len(rows) > 3:
        face = font(39, True)
        rows = wrap(d, text, face, 940)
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
                    excerpt = excerpt.crop((0, max(0, edge), excerpt.width, min(last + 3, excerpt.height)))
                else:
                    edge = min(last, first + height)
                    excerpt = excerpt.crop((0, max(0, first - 3), excerpt.width, edge))
        detail = ImageOps.contain(excerpt, (886, 515), Image.Resampling.LANCZOS)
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
        self.secs = len(samples) / rate
        self.color = COLORS[index % len(COLORS)]
        self.base = haze(self.color, (PW, PH)).copy()
        d = ImageDraw.Draw(self.base)
        for j, height in enumerate([16, 35, 24, 41]):
            x = 72 + j * 9
            d.rounded_rectangle(
                (x, 128 - height // 2, x + 5, 128 + height // 2), 3, fill=self.color
            )
        label(d, (124, 108), "AI 快讯", 40, INK, True)
        display(
            d, (PW - 72, 114), f"{index + 1:02}  /  {len(brief.stories):02}", 34, SECOND, anchor="rt"
        )
        d.line((72, 184, PW - 72, 184), fill=HAIR, width=2)
        label(
            d,
            (72, 232),
            f"{source.section}   /   {source.source}",
            32,
            self.color,
            True,
        )
        paragraph(
            d,
            72,
            306,
            beat.supertitle or story.headline,
            PW - 144,
            320,
            74,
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

    def frame(self, t, caption):
        page = self.base.copy()
        d = ImageDraw.Draw(page)
        e = 1 - (1 - min(1, t / 0.68)) ** 3
        dy = round(28 * (1 - e))
        if self.plate is not None:
            secondary = self.supporting is not None and t >= self.secs * 0.54
            if not dy and secondary in self.settled:
                page = self.settled[secondary].copy()
                d = ImageDraw.Draw(page)
            else:
                sh = shadow(1006, 694)
                page.paste(sh, (37, 685 + dy), sh)
                plate = self.supporting if secondary else self.plate
                page.paste(plate, (62, 692 + dy), plate)
                if not dy:
                    self.settled[secondary] = page.copy()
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
        if self.plate is not None and not dy:
            secondary = self.supporting is not None and t >= self.secs * 0.54
            key = (secondary, id(caption) if caption is not None else 0)
            if self._fast_key != key:
                if secondary not in self.settled:
                    page = self.base.copy()
                    sh = shadow(1006, 694)
                    page.paste(sh, (37, 685), sh)
                    plate = self.supporting if secondary else self.plate
                    page.paste(plate, (62, 692), plate)
                    self.settled[secondary] = page
                composed = self.settled[secondary].copy()
                if caption:
                    composed.paste(caption, (0, 1548), caption)
                self._fast_buf = np.array(composed, dtype=np.uint8)
                self._fast_key = key
            progress = (self.current + min(1, t / max(0.1, self.secs))) / self.count
            bar_end = min(PW - 72, 72 + max(1, round((PW - 144) * progress)))
            self._fast_buf[1518:1525, 72:bar_end] = self._color_rgb
            return memoryview(self._fast_buf).cast("B")
        return self.frame(t, caption).tobytes()
