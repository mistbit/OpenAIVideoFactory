"""Motion layouts for a headline-led, sectioned AI news bulletin."""

from functools import lru_cache
from pathlib import Path
import math
import re
import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageOps
from artwork import W, H, paragraph, font, has_cjk, spaced_text
from paper import label, display, subtitle

INK = "#181a21"
SECOND = "#525b6b"
HAIR = "#dce1ea"
COLORS = ("#4056cd", "#007b71", "#583bc2", "#a24225", "#3756be")
PW, PH = 1080, 1920
CROSSFADE_SECS = 0.28

_SECTION_EN = {
    "产品与功能更新": "Product Updates",
    "前沿研究": "AI Research",
    "行业展望与社会影响": "Industry & Policy",
    "开源TOP项目": "Open Source",
    "开源项目": "Open Source",
    "模型进展": "Models",
    "模型发布": "Models",
    "社区与观点": "Community",
    "投融资与商业": "Business",
    "硬件与算力": "Hardware",
    "工具与应用": "Tools & Apps",
    "要闻": "Top Stories",
}

_CREDIT_EN = {
    "引用页正文": "Source Article",
    "日报转述": "Daily Digest",
    "X 原帖": "X Post",
    "论文摘要": "Paper Abstract",
    "GitHub 仓库": "GitHub Repo",
    "原文截图": "Source Excerpt",
}


def localize_section(name: str, lang: str = "zh") -> str:
    clean = (name or "").strip()
    if lang != "en":
        return clean or "要闻"
    if not clean:
        return "AI News"
    if clean in _SECTION_EN:
        return _SECTION_EN[clean]
    return clean if not has_cjk(clean) else "AI News"


def localize_credit(credit: str, host: str, lang: str = "zh") -> str:
    clean = (credit or "").strip()
    if lang != "en":
        return clean or host
    if clean in _CREDIT_EN:
        return _CREDIT_EN[clean]
    if clean and not has_cjk(clean):
        return clean
    return host or "Source"


def extract_metric_callout(text: str, lang: str = "zh") -> str:
    """Extract one punchy quantitative callout from narration for visual anchoring."""
    if not text:
        return ""
    if lang == "en":
        m = re.search(
            r"from\s+(?:about\s+|around\s+|over\s+)?(\$?\d+(?:[.,]\d+)?(?:\s*(?:%|million|billion|trillion|[KMB]|seconds?|ms))?)\s+(?:down\s+|up\s+)?to\s+(?:about\s+|around\s+|under\s+)?(\$?\d+(?:[.,]\d+)?(?:\s*(?:%|million|billion|trillion|[KMB]|seconds?|ms))?)",
            text,
            flags=re.I,
        )
        if m:
            left = re.sub(r"\s+", " ", m.group(1)).strip()
            right = re.sub(r"\s+", " ", m.group(2)).strip()
            cand = f"{left} → {right}"
            if len(cand) <= 22:
                return cand
        en_patterns = (
            (r"\$(\d+(?:\.\d+)?)\s*(trillion|billion|million|T|B|M)\b", lambda m: f"${m.group(1)}{m.group(2)[0].upper()}"),
            (r"(\d+(?:\.\d+)?)\s*(billion|million|trillion)\s+dollars?\b", lambda m: f"${m.group(1)}{m.group(2)[0].upper()}"),
            (r"(\d+(?:\.\d+)?)\s*tokens?\s*(?:per\s+second|/s|/sec)", lambda m: f"{m.group(1)} tok/s"),
            (r"(\d+(?:\.\d+)?)\s*(trillion|billion|million)\s+(parameters?|tokens?|users?|plugins?)", lambda m: f"{m.group(1)}{m.group(2)[0].upper()} {m.group(3)}"),
            (r"(\d+(?:\.\d+)?)\s*(?:seconds?|secs?)\b", lambda m: f"{m.group(1)}s latency" if "latenc" in text.lower() or "delay" in text.lower() else f"{m.group(1)} sec"),
            (r"(\d+(?:\.\d+)?)\s*x\b", lambda m: f"{m.group(1)}×"),
            (r"(\d+(?:\.\d+)?%)", lambda m: m.group(1)),
            (r"(\d{1,3}(?:,\d{3})+)\+?\s*(plugins?|apps?|users?|tools?|languages?)", lambda m: f"{m.group(1)}+ {m.group(2)}"),
        )
        for pat, fmt in en_patterns:
            m = re.search(pat, text, flags=re.I)
            if m:
                cand = fmt(m).strip()
                if 2 <= len(cand) <= 20:
                    return cand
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


def _draw_left_pill(d, left_x: int, top_y: int, text: str, color: str, size: int = 24, lang: str = "zh") -> int:
    if not text:
        return left_x
    eff = "zh" if (lang == "en" and has_cjk(text)) else lang
    face = font(size, True, eff)
    tw = math.ceil(d.textlength(text, font=face))
    pad_x = 18
    h = size + 18
    x1 = left_x + tw + pad_x * 2
    d.rounded_rectangle(
        (left_x, top_y, x1, top_y + h),
        radius=h // 2,
        fill=color,
    )
    d.text((left_x + pad_x, top_y + h // 2), text, font=face, fill="white", anchor="lm")
    return x1


def _soft_tint(hex_color: str, amount: float = 0.09) -> tuple[int, int, int]:
    r, g, b = ImageColor.getrgb(hex_color)
    return (
        round(255 * (1 - amount) + r * amount),
        round(255 * (1 - amount) + g * amount),
        round(255 * (1 - amount) + b * amount),
    )


def _draw_metric_pill(d, right_x: int, top_y: int, metric: str, color: str, size: int = 27, lang: str = "zh"):
    if not metric:
        return
    eff = "zh" if (lang == "en" and has_cjk(metric)) else lang
    face = font(size, True, eff)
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


def title(d, x, y, txt, width, sz=94, lang="zh", max_height=None):
    prepared = txt.strip() if lang == "en" else spaced_text(txt)
    lines = prepared.splitlines() or [prepared]
    if len(lines) == 1 and max_height is not None:
        paragraph(d, x, y, lines[0], width, max_height, sz, INK, True, balance=True, lang=lang)
        return
    for j, line in enumerate(lines):
        paragraph(d, x, y + j * (sz + 24), line, width, sz + 31, sz, INK, True, lang=lang)


def evidence_plate(path, publisher, host, color, marked=False, readable_crop=False, lang="zh"):
    plate = Image.new("RGBA", (1470, 450), (0, 0, 0, 0))
    g = ImageDraw.Draw(plate)
    g.rounded_rectangle((2, 2, 1467, 447), 22, fill="white", outline=HAIR, width=3)
    disp_pub = localize_credit(publisher, host, lang)
    left_header = f"{disp_pub}  /  {host}" if disp_pub != host else host
    label(g, (42, 28), left_header, 31, color, True, lang=lang)
    if lang == "en":
        right_badge = "Source Excerpt · Highlighted" if marked else "Source Excerpt"
    else:
        right_badge = "原文局部 · 编辑标注" if marked else "原文局部"
    label(g, (1423, 30), right_badge, 27, SECOND, anchor="rt", lang=lang)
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
                if publisher in ("论文摘要", "Paper Abstract"):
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


def _is_cjk_heavy_evidence(source) -> bool:
    """Detect when a captured source screenshot is primarily Chinese (e.g. digest fallback or CN article)."""
    if (source.image_credit or "").strip() == "日报转述":
        return True
    excerpt = (source.evidence_text or "").strip()
    if not excerpt:
        return False
    cjk = sum(1 for ch in excerpt if "\u3400" <= ch <= "\u9fff")
    return cjk >= 12 and (cjk / max(1, len(excerpt))) > 0.15


def english_brief_plate(
    headline: str,
    summary_text: str,
    publisher: str,
    host: str,
    color: str,
    *,
    portrait: bool = False,
    plate_h: int = 620,
) -> Image.Image:
    """Clean English source summary card used in EN mode when raw screenshot is Chinese."""
    pw, ph = (956, plate_h) if portrait else (1470, 450)
    radius = 26 if portrait else 22
    plate = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    g = ImageDraw.Draw(plate)
    g.rounded_rectangle((2, 2, pw - 3, ph - 3), radius, fill="white", outline=HAIR, width=3)
    disp_pub = localize_credit(publisher, host, "en")
    header_l = f"{disp_pub}  /  {host}" if (not portrait and disp_pub != host) else disp_pub
    label(g, (36 if portrait else 42, 28), header_l, 28 if portrait else 31, color, True, lang="en")
    right_txt = host[:28] if portrait else "English Brief · Cited Source"
    label(g, (pw - (36 if portrait else 47), 30), right_txt, 24 if portrait else 26, SECOND, anchor="rt", lang="en")
    g.line((30 if portrait else 36, 80, pw - (30 if portrait else 36), 80), fill=HAIR, width=2)

    pad_x = 46 if portrait else 54
    body_w = pw - pad_x * 2
    g.rounded_rectangle((pad_x, 118, pad_x + 6, ph - 52), 3, fill=color)
    text_x = pad_x + 28
    text_w = body_w - 28
    clean_body = (summary_text or headline or "").strip()
    if portrait:
        paragraph(g, text_x, 122, clean_body, text_w, ph - 210, 42, INK, False, lang="en")
        label(g, (text_x, ph - 64), f"Source: {host}", 24, SECOND, lang="en")
    else:
        paragraph(g, text_x, 120, clean_body, text_w, 240, 40, INK, False, lang="en")
        label(g, (text_x, 386), f"Cited source: {host}", 24, SECOND, lang="en")
    return plate


def takeaways_plate(items: list[str], header: str, host: str, color: str, lang: str = "zh") -> Image.Image:
    """Clean 16:9 Apple-style numbered takeaways card for short-clip impact/CTA beats."""
    plate = Image.new("RGBA", (1470, 450), (0, 0, 0, 0))
    g = ImageDraw.Draw(plate)
    g.rounded_rectangle((2, 2, 1467, 447), 22, fill="white", outline=HAIR, width=3)
    label(g, (42, 28), header, 31, color, True, lang=lang)
    label(g, (1423, 30), host, 26, SECOND, anchor="rt", lang=lang)
    g.line((36, 79, 1434, 79), fill=HAIR, width=2)
    rows = [item.strip() for item in (items or []) if item and item.strip()][:3]
    if not rows:
        return plate
    band = 330 // len(rows)
    for j, item in enumerate(rows):
        y = 104 + j * band
        cy = y + band // 2 - 6
        g.rounded_rectangle((46, cy - 24, 108, cy + 24), 14, fill=_soft_tint(color, 0.12))
        display(g, (77, cy - 17), f"{j + 1:02d}", 30, color, anchor="mt")
        text_val = item if lang == "en" else spaced_text(item)
        paragraph(g, 134, cy - 22, text_val, 1280, max(64, band - 16), 36, INK, True, lang=lang)
        if j + 1 < len(rows):
            g.line((46, y + band - 8, 1424, y + band - 8), fill=HAIR, width=2)
    return plate


class BookendShot:
    def __init__(self, brief, kind, lang="zh"):
        self.base = haze(COLORS[0]).copy()
        d = ImageDraw.Draw(self.base)
        is_en = lang == "en"
        label(d, (110, 74), "AI Daily" if is_en else "AI 快讯", 41, INK, True, lang=lang)
        display(
            d, (1810, 77), str(brief.date).replace("-", "."), 36, SECOND, anchor="rt"
        )
        d.line((110, 145, 1810, 145), fill=HAIR, width=2)
        label(d, (111, 355), "DAILY BRIEFING" if is_en else "每日播报", 36 if is_en else 40, COLORS[0], True, lang=lang)
        if is_en:
            headline = "AI News Briefing" if kind == "opening" else "End of Briefing"
            count_word = "Story" if len(brief.stories) == 1 else "Stories"
            sub = f"{brief.date.strftime('%b %d, %Y')}   /   {len(brief.stories)} {count_word}"
        else:
            headline = "AI 新闻速报" if kind == "opening" else "本期播报完毕"
            sub = f"{brief.date.month} 月 {brief.date.day} 日   /   {len(brief.stories)} 条资讯"
        label(d, (104, 445), headline, 102 if is_en else 112, INK, True, lang=lang)
        label(d, (111, 645), sub, 40 if is_en else 43, SECOND, lang=lang)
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

    def __init__(self, brief, section_name: str, section_num: int, total_sections: int, story_count: int, lang: str = "zh"):
        self.color = COLORS[(section_num - 1) % len(COLORS)]
        self.base = haze(self.color).copy()
        d = ImageDraw.Draw(self.base)
        is_en = lang == "en"
        label(d, (110, 74), "AI Daily" if is_en else "AI 快讯", 41, INK, True, lang=lang)
        display(
            d, (1810, 77), str(brief.date).replace("-", "."), 36, SECOND, anchor="rt"
        )
        d.line((110, 145, 1810, 145), fill=HAIR, width=2)
        pill_text = (
            f"SECTION  {section_num:02d}  /  {total_sections:02d}"
            if is_en
            else f"板块  {section_num:02d}  /  {total_sections:02d}"
        )
        face = font(28 if is_en else 30, True, lang)
        tw = math.ceil(d.textlength(pill_text, font=face))
        d.rounded_rectangle(
            (110, 345, 110 + tw + 44, 345 + 54),
            radius=27,
            fill=_soft_tint(self.color, 0.11),
            outline=_soft_tint(self.color, 0.28),
            width=2,
        )
        d.text((132, 372), pill_text, font=face, fill=self.color, anchor="lm")
        disp_sec = localize_section(section_name, lang)
        paragraph(d, 108, 435, disp_sec if is_en else spaced_text(disp_sec), 1600, 150, 100 if is_en else 106, INK, True, lang=lang)
        sub = (
            f"{story_count} {'Story' if story_count == 1 else 'Stories'} in This Section"
            if is_en
            else f"本栏目共 {story_count} 条资讯"
        )
        label(d, (112, 622), sub, 38 if is_en else 40, SECOND, lang=lang)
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
        *,
        lang: str = "zh",
        clip_mode: bool = False,
        sections_override: list[str] | None = None,
    ):
        self.brief, self.source, self.beat = brief, source, beat
        self.index, self.current, self.count = index, current, count
        self.lang = lang
        self.clip_mode = clip_mode
        self.secs = max(0.1, len(samples) / rate)
        self.color = COLORS[(current if clip_mode else index) % len(COLORS)]
        self.voice_energy = _voice_energy_curve(samples, rate, fps=25)
        self.kind = beat.graphic
        if self.kind not in {"globe", "agenda", "evidence", "recap", "layers", "selector", "sound", "gauge"}:
            self.kind = "evidence" if source.evidence_image else "agenda"
        if self.kind == "recap" and clip_mode:
            self.kind = "evidence"
            use_takeaways = True
        else:
            use_takeaways = bool(clip_mode and not source.evidence_image)
        self.base = haze(self.color).copy()
        d = ImageDraw.Draw(self.base)
        is_en = lang == "en"
        # Keep the top-left icon background clean for live voice-reactive equalizer bars.
        self._icon_box = (102, 58, 144, 110)
        self._icon_bg = np.array(self.base.crop(self._icon_box), dtype=np.uint8)
        brand = (
            ("AI Short" if is_en else "AI 爆点")
            if clip_mode
            else ("AI Daily" if is_en else "AI 快讯")
        )
        label(d, (158, 63), brand, 40, INK, True, lang=lang)
        display(d, (383, 73), str(brief.date).replace("-", "."), 31, SECOND)
        story_section = (
            (getattr(story, "section", "") or localize_section(source.section, lang))
            if is_en
            else (source.section or "要闻")
        )
        story_source = (
            (
                getattr(story, "source_label", "")
                or (source.source if not has_cjk(source.source) else (source.evidence_page or source.url).host)
            )
            if is_en
            else source.source
        )
        if clip_mode:
            display(d, (595, 73), f"{current + 1:02}  /  {count:02}", 30, SECOND)
            label(d, (1810, 74), story_section if is_en else spaced_text(story_section), 28, self.color, True, anchor="rt", lang=lang)
        else:
            sections = (
                list(dict.fromkeys(sections_override))
                if sections_override
                else list(dict.fromkeys(localize_section(s.section, lang) for s in brief.stories))
            )
            if brief.digest_url:
                display(d, (595, 73), f"{index + 1:02}  /  {len(brief.stories):02}", 30, SECOND)
            # Fit all unique sections cleanly in the top-right masthead (shorten only if needed).
            max_nav_w = 1010 if brief.digest_url else 1180
            nav_sz = 25 if is_en and len(sections) >= 4 else (27 if len(sections) >= 4 else 30)
            nav_gap = 28 if is_en and len(sections) >= 4 else (34 if len(sections) >= 4 else 52)
            short_map = {
                "产品与功能更新": "产品更新",
                "行业展望与社会影响": "行业展望",
                "开源TOP项目": "开源项目",
                "Product Updates": "Products",
                "Industry & Policy": "Industry",
                "AI Research": "Research",
            }
            labels = list(sections)
            total_w = sum(math.ceil(d.textlength(n, font=font(nav_sz, True, lang))) for n in labels) + nav_gap * max(0, len(labels) - 1)
            if total_w > max_nav_w:
                labels = [short_map.get(n, n[:10] if is_en else n[:6]) for n in sections]
            x = 1810
            for raw_name, disp_name in reversed(list(zip(sections, labels, strict=True))):
                active = raw_name == story_section and self.kind != "agenda"
                shown = disp_name if is_en else spaced_text(disp_name)
                label(
                    d,
                    (x, 74),
                    shown,
                    nav_sz,
                    self.color if active else SECOND,
                    active,
                    anchor="rt",
                    lang=lang,
                )
                width = math.ceil(d.textlength(shown, font=font(nav_sz, active, lang)))
                if active:
                    d.rounded_rectangle((x - width, 117, x, 122), 3, fill=self.color)
                x -= width + nav_gap
        d.line((105, 143, 1815, 143), fill=HAIR, width=2)
        d.line((105, 885, 1815, 885), fill=HAIR, width=2)
        if self.kind not in ("agenda", "evidence"):
            label(d, (110, 228), story_source if is_en else spaced_text(story_source), 38, self.color, True, lang=lang)
            title(d, 100, 325, beat.supertitle or story.headline, 900, 82 if is_en else 92, lang=lang)
            if self.kind not in ("globe", "sound", "gauge"):
                label(d, (110, 707), beat.note if is_en else spaced_text(beat.note), 36, SECOND, lang=lang)
        if self.kind == "evidence":
            host = (source.evidence_page or source.url).host
            if use_takeaways:
                card_items = beat.examples or story.highlights
                card_head = (
                    beat.reveal or ("KEY TAKEAWAYS" if is_en else "核心要点")
                )
                self.plate = takeaways_plate(card_items, card_head, host, self.color, lang=lang)
            elif is_en and _is_cjk_heavy_evidence(source):
                brief_body = (
                    story.narration[min(current, len(story.narration) - 1)]
                    if clip_mode and story.narration
                    else (story.narration[0] if story.narration else story.headline)
                )
                self.plate = english_brief_plate(
                    beat.supertitle or story.headline,
                    brief_body,
                    story_source,
                    host,
                    self.color,
                    portrait=False,
                )
            else:
                if not source.evidence_image:
                    raise ValueError("证据镜头缺少来源截图")
                self.plate = evidence_plate(
                    root / source.evidence_image,
                    source.image_credit or story_source,
                    host,
                    self.color,
                    bool(source.evidence_terms),
                    readable_crop=bool(brief.digest_url),
                    lang=lang,
                )
            self.supporting = None
            self.settled = {}
            self._fast_key = None
            self._fast_buf = None
            self._color_rgb = np.array(
                tuple(int(self.color[i : i + 2], 16) for i in (1, 3, 5)),
                dtype=np.uint8,
            )
            if (
                not use_takeaways
                and not clip_mode
                and not is_en
                and source.supporting_image
                and source.related_urls
            ):
                self.supporting = evidence_plate(
                    root / source.supporting_image,
                    "日报转述" if brief.digest_url else story_source,
                    source.related_urls[0].host,
                    self.color,
                    lang=lang,
                )
            meta_x = 110
            if clip_mode and beat.reveal:
                meta_x = _draw_left_pill(d, 110, 193, beat.reveal, self.color, size=24, lang=lang) + 18
            kicker = f"{story_section}   /   {story_source}"
            label(
                d,
                (meta_x, 201),
                kicker if is_en else spaced_text(kicker),
                30 if is_en else 32,
                self.color,
                True,
                lang=lang,
            )
            narr_src = beat.spoken or (story.narration[0] if story.narration else "")
            metric = (beat.display_value or "").strip() or extract_metric_callout(narr_src, lang=lang)
            if metric:
                _draw_metric_pill(d, 1810, 194, metric, self.color, size=25 if is_en else 26, lang=lang)
            title(
                d,
                104,
                272,
                beat.supertitle or story.headline,
                1690,
                64 if is_en else 73,
                lang=lang,
                max_height=94,
            )
        if self.kind == "agenda":
            title(d, 106, 188, "Today's Headlines" if is_en else "今日速览", 1200, 81, lang=lang)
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


def portrait_subtitle(text, lang="zh"):
    """Render crisp bottom subtitles for 1080x1920 vertical video."""
    from artwork import wrap

    layer = Image.new("RGBA", (PW, 260), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    clean = text.strip() if lang == "en" else spaced_text(text)
    eff = "zh" if (lang == "en" and has_cjk(clean)) else lang
    face = font(44 if eff == "en" else 46, True, eff)
    rows = wrap(d, clean, face, 930)
    if len(rows) > 3:
        face = font(37 if eff == "en" else 39, True, eff)
        rows = wrap(d, clean, face, 940)
    pitch = round(face.size * 1.38)
    start_y = max(14, (260 - len(rows) * pitch) // 2)
    for j, row in enumerate(rows[:4]):
        d.text((PW / 2, start_y + j * pitch), row, font=face, fill=INK, anchor="mt")
    return layer


def portrait_evidence_plate(path, publisher, host, color, lang="zh", plate_h: int = 650):
    plate = Image.new("RGBA", (956, plate_h), (0, 0, 0, 0))
    g = ImageDraw.Draw(plate)
    g.rounded_rectangle((2, 2, 953, plate_h - 3), 26, fill="white", outline=HAIR, width=3)
    disp_pub = localize_credit(publisher, host, lang)
    label(g, (36, 28), disp_pub, 28 if lang == "en" else 30, color, True, lang=lang)
    label(g, (920, 30), host[:28], 25, SECOND, anchor="rt", lang=lang)
    g.line((30, 80, 926, 80), fill=HAIR, width=2)
    cropped_top = False
    cropped_bottom = False
    img_h = plate_h - 135
    with Image.open(path) as f:
        excerpt = f.convert("RGB")
        if excerpt.height > excerpt.width * 1.35:
            height = round(excerpt.width * 1.15)
            ink = (np.asarray(excerpt.convert("L")) < 145).sum(axis=1)
            nonempty = np.flatnonzero(ink > 2)
            if len(nonempty):
                first, last = int(nonempty[0]), int(nonempty[-1]) + 1
                if publisher in ("论文摘要", "Paper Abstract"):
                    edge = max(first, last - height)
                    cropped_top = edge > first + 6
                    excerpt = excerpt.crop((0, max(0, edge), excerpt.width, min(last + 3, excerpt.height)))
                else:
                    edge = min(last, first + height)
                    cropped_bottom = edge < last - 6
                    excerpt = excerpt.crop((0, max(0, first - 3), excerpt.width, edge))
        detail = ImageOps.contain(excerpt, (886, img_h), Image.Resampling.LANCZOS)
        detail = _apply_edge_fade(detail, top=cropped_top, bottom=cropped_bottom, fade_px=36)
    plate.paste(detail, ((956 - detail.width) // 2, 102 + (img_h - detail.height) // 2))
    return plate


def portrait_takeaways_plate(items: list[str], header: str, host: str, color: str, lang: str = "zh", plate_h: int = 620) -> Image.Image:
    """Clean 9:16 Apple-style numbered takeaways card for short-video clips."""
    plate = Image.new("RGBA", (956, plate_h), (0, 0, 0, 0))
    g = ImageDraw.Draw(plate)
    g.rounded_rectangle((2, 2, 953, plate_h - 3), 26, fill="white", outline=HAIR, width=3)
    label(g, (36, 28), header, 28 if lang == "en" else 30, color, True, lang=lang)
    label(g, (920, 30), host[:28], 24, SECOND, anchor="rt", lang=lang)
    g.line((30, 80, 926, 80), fill=HAIR, width=2)
    rows = [item.strip() for item in (items or []) if item and item.strip()][:3]
    if not rows:
        return plate
    band = (plate_h - 104) // len(rows)
    for j, item in enumerate(rows):
        y = 96 + j * band
        cy = y + band // 2 - 4
        g.rounded_rectangle((36, cy - 26, 98, cy + 26), 16, fill=_soft_tint(color, 0.12))
        display(g, (67, cy - 18), f"{j + 1:02d}", 30, color, anchor="mt")
        text_val = item if lang == "en" else spaced_text(item)
        paragraph(g, 122, cy - 24, text_val, 790, max(84, band - 20), 37 if lang == "en" else 38, INK, True, lang=lang)
        if j + 1 < len(rows):
            g.line((36, y + band - 4, 920, y + band - 4), fill=HAIR, width=2)
    return plate


class PortraitBookendShot:
    def __init__(self, brief, kind, lang="zh"):
        self.base = haze(COLORS[0], (PW, PH)).copy()
        d = ImageDraw.Draw(self.base)
        is_en = lang == "en"
        label(d, (72, 110), "AI Daily" if is_en else "AI 快讯", 44, INK, True, lang=lang)
        display(
            d, (PW - 72, 116), str(brief.date).replace("-", "."), 34, SECOND, anchor="rt"
        )
        d.line((72, 186, PW - 72, 186), fill=HAIR, width=2)
        label(d, (PW / 2, 290), "DAILY BRIEFING" if is_en else "每日播报", 36 if is_en else 40, COLORS[0], True, anchor="mt", lang=lang)
        if is_en:
            headline = "AI News Briefing" if kind == "opening" else "End of Briefing"
            count_word = "Story" if len(brief.stories) == 1 else "Stories"
            sub = f"{brief.date.strftime('%b %d, %Y')}   /   {len(brief.stories)} {count_word}"
        else:
            headline = "AI 新闻速报" if kind == "opening" else "本期播报完毕"
            sub = f"{brief.date.month} 月 {brief.date.day} 日   /   {len(brief.stories)} 条资讯"
        label(d, (PW / 2, 370), headline, 86 if is_en else 96, INK, True, anchor="mt", lang=lang)
        label(d, (PW / 2, 515), sub, 36 if is_en else 38, SECOND, anchor="mt", lang=lang)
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

    def __init__(self, brief, section_name: str, section_num: int, total_sections: int, story_count: int, lang: str = "zh"):
        self.color = COLORS[(section_num - 1) % len(COLORS)]
        self.base = haze(self.color, (PW, PH)).copy()
        d = ImageDraw.Draw(self.base)
        is_en = lang == "en"
        label(d, (72, 110), "AI Daily" if is_en else "AI 快讯", 44, INK, True, lang=lang)
        display(
            d, (PW - 72, 116), str(brief.date).replace("-", "."), 34, SECOND, anchor="rt"
        )
        d.line((72, 186, PW - 72, 186), fill=HAIR, width=2)
        pill_text = (
            f"SECTION  {section_num:02d}  /  {total_sections:02d}"
            if is_en
            else f"板块  {section_num:02d}  /  {total_sections:02d}"
        )
        face = font(30 if is_en else 32, True, lang)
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
        disp_sec = localize_section(section_name, lang)
        paragraph(d, 80, 825, disp_sec if is_en else spaced_text(disp_sec), PW - 160, 220, 84 if is_en else 92, INK, True, center=True, lang=lang)
        sub = (
            f"{story_count} {'Story' if story_count == 1 else 'Stories'} in This Section"
            if is_en
            else f"本栏目共 {story_count} 条资讯"
        )
        label(d, (PW / 2, 1070), sub, 36 if is_en else 38, SECOND, anchor="mt", lang=lang)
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
        *,
        lang: str = "zh",
        clip_mode: bool = False,
        sections_override: list[str] | None = None,
    ):
        self.brief, self.source, self.beat = brief, source, beat
        self.index, self.current, self.count = index, current, count
        self.lang = lang
        self.clip_mode = clip_mode
        self.secs = max(0.1, len(samples) / rate)
        self.color = COLORS[(current if clip_mode else index) % len(COLORS)]
        self.voice_energy = _voice_energy_curve(samples, rate, fps=25)
        self.base = haze(self.color, (PW, PH)).copy()
        d = ImageDraw.Draw(self.base)
        is_en = lang == "en"
        # Short-clip mode lifts divider & captions above Douyin / YouTube Shorts bottom UI overlay.
        self._divider_y = 1336 if clip_mode else 1520
        self._caption_y = 1364 if clip_mode else 1548
        self._plate_y = 636 if clip_mode else 692
        self._plate_h = 620 if clip_mode else 650

        self._icon_box = (68, 102, 112, 154)
        self._icon_bg = np.array(self.base.crop(self._icon_box), dtype=np.uint8)
        brand = (
            ("AI Short" if is_en else "AI 爆点")
            if clip_mode
            else ("AI Daily" if is_en else "AI 快讯")
        )
        label(d, (124, 108), brand, 40, INK, True, lang=lang)
        counter_str = (
            f"{current + 1:02}  /  {count:02}"
            if clip_mode
            else f"{index + 1:02}  /  {len(brief.stories):02}"
        )
        display(d, (PW - 72, 114), counter_str, 34, SECOND, anchor="rt")
        d.line((72, 184, PW - 72, 184), fill=HAIR, width=2)

        story_section = (
            (getattr(story, "section", "") or localize_section(source.section, lang))
            if is_en
            else (source.section or "要闻")
        )
        story_source = (
            (
                getattr(story, "source_label", "")
                or (source.source if not has_cjk(source.source) else (source.evidence_page or source.url).host)
            )
            if is_en
            else source.source
        )
        meta_x = 72
        if clip_mode and beat.reveal:
            meta_x = _draw_left_pill(d, 72, 224, beat.reveal, self.color, size=24, lang=lang) + 16
            kicker = story_section
        else:
            kicker = f"{story_section}   /   {story_source}"
        label(
            d,
            (meta_x, 232),
            kicker if is_en else spaced_text(kicker),
            28 if is_en else 30,
            self.color,
            True,
            lang=lang,
        )
        narr_src = beat.spoken or (story.narration[0] if story.narration else "")
        metric = (beat.display_value or "").strip() or extract_metric_callout(narr_src, lang=lang)
        if metric:
            _draw_metric_pill(d, PW - 72, 224, metric, self.color, size=24, lang=lang)
        headline_text = beat.supertitle or story.headline
        paragraph(
            d,
            72,
            304,
            headline_text if is_en else spaced_text(headline_text),
            PW - 144,
            276 if clip_mode else 320,
            64 if is_en else (68 if clip_mode else 72),
            INK,
            True,
            balance=True,
            lang=lang,
        )
        d.line((72, self._divider_y, PW - 72, self._divider_y), fill=HAIR, width=2)
        self.plate = None
        self.supporting = None
        host = (source.evidence_page or source.url).host
        use_takeaways = bool(clip_mode and (beat.graphic == "recap" or not source.evidence_image))
        if use_takeaways:
            card_items = beat.examples or story.highlights
            card_head = beat.reveal or ("KEY TAKEAWAYS" if is_en else "核心要点")
            self.plate = portrait_takeaways_plate(
                card_items, card_head, host, self.color, lang=lang, plate_h=self._plate_h
            )
        elif is_en and _is_cjk_heavy_evidence(source):
            brief_body = (
                story.narration[min(current, len(story.narration) - 1)]
                if clip_mode and story.narration
                else (story.narration[0] if story.narration else story.headline)
            )
            self.plate = english_brief_plate(
                beat.supertitle or story.headline,
                brief_body,
                story_source,
                host,
                self.color,
                portrait=True,
                plate_h=self._plate_h,
            )
        elif source.evidence_image:
            self.plate = portrait_evidence_plate(
                root / source.evidence_image,
                source.image_credit or story_source,
                host,
                self.color,
                lang=lang,
                plate_h=self._plate_h,
            )
        if (
            not use_takeaways
            and not clip_mode
            and not is_en
            and source.supporting_image
            and source.related_urls
        ):
            self.supporting = portrait_evidence_plate(
                root / source.supporting_image,
                "日报转述" if brief.digest_url else story_source,
                source.related_urls[0].host,
                self.color,
                lang=lang,
                plate_h=self._plate_h,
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
            sh = shadow(1006, self._plate_h + 44)
            page.paste(sh, (37, self._plate_y - 7), sh)
            plate = self.supporting if secondary else self.plate
            page.paste(plate, (62, self._plate_y), plate)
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
                    sh = shadow(1006, self._plate_h + 44)
                    page.paste(sh, (37, self._plate_y - 7 + dy), sh)
                    plate = self.supporting if secondary else self.plate
                    page.paste(plate, (62, self._plate_y + dy), plate)
        _draw_live_bars_pil(d, 72, 128, self._energy_at(t), t, self.color)
        if caption:
            page.paste(caption, (0, self._caption_y), caption)
        progress = (self.current + min(1, t / max(0.1, self.secs))) / self.count
        d.rounded_rectangle(
            (72, self._divider_y - 2, 72 + round((PW - 144) * progress), self._divider_y + 4),
            3,
            fill=self.color,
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
                    composed.paste(caption, (0, self._caption_y), caption)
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
            self._fast_buf[self._divider_y - 2 : self._divider_y + 5, 72:bar_end] = self._color_rgb
            return memoryview(self._fast_buf).cast("B")
        return self.frame(t, caption).tobytes()
