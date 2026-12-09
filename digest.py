"""Motion layouts for a headline-led, sectioned AI & Hard-Tech news bulletin.

Supports two visual themes:
- 'cyber' (default): Dark obsidian aurora canvas, adaptive full-directory opening
  matrix wall with exact chapter timestamps & zoom-through transition, dark-glass
  evidence cards with live Ken Burns & neon phrase highlights, keyword-colored
  glass pill subtitles, and dedicated high-CTR thumbnails.
- 'paper': Clean light minimalist editorial theme.
"""

from __future__ import annotations

import math
import re
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageOps

from artwork import (
    H,
    W,
    font,
    has_cjk,
    mono_font,
    paragraph,
    spaced_text,
    tokenize_for_wrap,
    wrap,
)
from channels import channel_for_brief, get_channel
from paper import display, label, subtitle

INK = "#181a21"
SECOND = "#525b6b"
HAIR = "#dce1ea"
COLORS = ("#4056cd", "#007b71", "#583bc2", "#a24225", "#3756be")

# High-contrast neon accents for the Dark Cyber / Aurora Tech theme
CYBER_BG_TOP = (5, 9, 18)
CYBER_BG_BOT = (9, 16, 32)
CYBER_TEXT = "#f8fafc"
CYBER_SUB = "#94a3b8"
CYBER_DIM = "#64748b"
CYBER_CARD = (14, 23, 43)
CYBER_CARD_HOT = (20, 34, 64)
CYBER_PALETTE = ("#38bdf8", "#a78bfa", "#34d399", "#fbbf24", "#f472b6")

PW, PH = 1080, 1920
# Keep primary content clear of the right action rail and bottom overlays on phones.
PORTRAIT_LEFT, PORTRAIT_RIGHT = 68, 924
PORTRAIT_CAPTION_Y = 1310
PORTRAIT_CAPTION_H = 260
CROSSFADE_SECS = 0.28
LEADERBOARD_GRAPHICS = frozenset({"rank_bars", "scatter_quad", "split_pk", "takeaway_grid"})

_SECTION_EN = {
    "产品与功能更新": "Product Updates",
    "前沿研究": "AI Research",
    "行业展望与社会影响": "Industry & Policy",
    "开源TOP项目": "Open Source",
    "开源 TOP 项目": "Open Source",
    "开源项目": "Open Source",
    "社媒分享": "Community",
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
    "资讯摘要": "Curated Summary",
    "X 原帖": "X Post",
    "X 引用的原帖": "Quoted X Post",
    "论文摘要": "Paper Abstract",
    "GitHub 仓库": "GitHub Repo",
    "原文截图": "Source Excerpt",
}

_CN_DIGIT_MAP = {
    "零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
    "五": 5, "六": 6, "七": 7, "八": 8, "九": 9,
}


def _cn_num_to_str(raw: str) -> str:
    """Convert short spoken Chinese numbers like '四点二', '十一', '二十九' to '4.2', '11', '29'."""
    s = (raw or "").strip()
    if not s:
        return ""
    if "点" in s:
        left, right = s.split("点", 1)
        l_val = _cn_num_to_str(left) or "0"
        r_digits = "".join(str(_CN_DIGIT_MAP.get(ch, ch)) for ch in right)
        return f"{l_val}.{r_digits}"
    if s in ("百", "一百"):
        return "100"
    if s in ("千", "一千"):
        return "1000"
    if "十" in s:
        parts = s.split("十", 1)
        tens = 1 if not parts[0] else _CN_DIGIT_MAP.get(parts[0], 1)
        ones = 0 if not parts[1] else _CN_DIGIT_MAP.get(parts[1], 0)
        return str(tens * 10 + ones)
    if all(ch in _CN_DIGIT_MAP for ch in s):
        return "".join(str(_CN_DIGIT_MAP[ch]) for ch in s)
    return s


def _strip_emoji(text: str) -> str:
    """Strip inline emoji pictographs that PIL CJK/Latin fonts render as tofu boxes."""
    if not text:
        return ""
    return re.sub(
        r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]+",
        "",
        text,
    )


def localize_section(name: str, lang: str = "zh", channel: str = "ai") -> str:
    ch = get_channel(channel)
    clean = (name or "").strip()
    if lang != "en":
        return clean or "要闻"
    if not clean:
        return ch.label_en
    if clean in ch.section_en:
        return ch.section_en[clean]
    if clean in _SECTION_EN:
        return _SECTION_EN[clean]
    return clean if not has_cjk(clean) else ch.label_en


def canonical_masthead_section(name: str, lang: str = "zh", channel: str = "ai") -> str:
    """Map free-form LLM English sections into canonical channel pillars so top nav stays clean."""
    loc = localize_section(name, lang, channel=channel)
    if lang != "en":
        return loc
    ch = get_channel(channel)
    allowed = list(dict.fromkeys(ch.section_en.get(s, s) for s in ch.sections))
    if not allowed or loc in allowed:
        return loc
    low = loc.lower()
    if channel == "hardtech":
        if any(k in low for k in ("chip", "silicon", "gpu", "semi", "memory")):
            return "Chips & Silicon"
        if any(k in low for k in ("ev", "auto", "battery", "car", "drive")):
            return "EVs & Autonomy"
        if any(k in low for k in ("robot", "space", "orbit", "launch", "drone")):
            return "Robotics & Space"
        return "Consumer Hardware"
    if channel == "dev":
        if any(k in low for k in ("open", "github", "repo", "trending")):
            return "Open Source"
        if any(k in low for k in ("lang", "framework", "rust", "python", "node", "compiler", "web")):
            return "Languages & Frameworks"
        if any(k in low for k in ("cloud", "infra", "linux", "kernel", "k8s", "docker", "database")):
            return "Cloud & Infra"
        return "DevTools & Engineering"
    if channel == "auto":
        if any(k in low for k in ("ev", "battery", "powertrain", "hybrid", "charg")):
            return "EVs & Powertrains"
        if any(k in low for k in ("autonom", "cockpit", "adas", "fsd", "robotaxi", "lidar")):
            return "Autonomy & Cockpit"
        if any(k in low for k in ("industry", "market", "sale", "delivery", "recall", "factory")):
            return "Industry & Market"
        return "New Cars & Reviews"
    if channel != "ai" and allowed:
        return allowed[0]
    if any(k in low for k in ("research", "paper", "math", "eval", "bench", "vision", "science")):
        return "AI Research"
    if any(k in low for k in ("open", "github", "repo", "code", "sdk")):
        return "Open Source"
    if any(k in low for k in ("industry", "policy", "market", "fund", "rumor", "business", "chip", "hardware")):
        return "Industry & Policy"
    return "Product Updates"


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
    """Extract one punchy quantitative callout from narration (supports Arabic & spoken Chinese numerals)."""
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
            (r"(\d+(?:\.\d+)?)\s*(trillion|billion|million)\s+(parameters?|tokens?|users?|plugins?|robots?)", lambda m: f"{m.group(1)}{m.group(2)[0].upper()} {m.group(3)}"),
            (r"\ba\s+(million|billion)\s+(robots?|users?|devices?|chips?)\b", lambda m: f"1{m.group(1)[0].upper()} {m.group(2)}"),
            (r"(\d+(?:\.\d+)?)\s*(?:times\s+(?:faster|speedup)|x\s+speedup)\b", lambda m: f"{m.group(1)}× speedup"),
            (r"\ball\s+(\d+)\s+(?:comparisons?|tests?|benchmarks?|rounds?)\b", lambda m: f"{m.group(1)}/{m.group(1)} wins"),
            (r"(\d+(?:\.\d+)?)\s*(?:seconds?|secs?)\b", lambda m: f"{m.group(1)}s latency" if "latenc" in text.lower() or "delay" in text.lower() else f"{m.group(1)} sec"),
            (r"(\d+(?:\.\d+)?)\s*(?:nm|nanometers?)\b", lambda m: f"{m.group(1)}nm"),
            (r"(\d+(?:\.\d+)?)\s*(?:km|kilometers?|miles)\b", lambda m: m.group(0).strip()),
            (r"(\d+(?:\.\d+)?)\s*(?:kWh|GWh|MWh|kW|TOPS|GHz|TFLOPS|GB/s|TB/s|GB|TB|W|mph|km/h)\b", lambda m: m.group(0).strip()),
            (r"(\d{1,3}(?:,\d{3})+|\d+)\s*(?:hp|horsepower)\b", lambda m: f"{m.group(1)} hp"),
            (r"(\d{1,3}(?:,\d{3})+|\d{3,})\+?\s*(?:GitHub\s+)?stars?\b", lambda m: f"{m.group(1)} stars"),
            (r"(\d+(?:\.\d+)?)\s*x\b", lambda m: f"{m.group(1)}×"),
            (r"(\d+(?:\.\d+)?)\s*percent\b", lambda m: f"{m.group(1)}%"),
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

    # Before -> After ranges (e.g. 从36.9%升到63.2%, 从约1740万行缩到约48万行)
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
        (r"(\d+(?:\.\d+)?)\s*(?:万|亿)(?:颗|行|参数|用户|次|家|台|辆)", lambda m: spaced_text(m.group(0))),
        (r"(?:高|提升|差|降|涨|达)\s*(\d+(?:\.\d+)?)\s*个百分点", lambda m: spaced_text(m.group(0))),
        (r"前\s*(\d+(?:\.\d+)?%)", lambda m: f"前 {m.group(1)}"),
        (r"(?:降|升|涨|达|约|占|率)?\s*(\d+(?:\.\d+)?%)", lambda m: spaced_text(m.group(0).strip())),
        (r"(\d+(?:\.\d+)?)\s*倍", lambda m: f"{m.group(1)} 倍"),
        (r"(\d+(?:\.\d+)?)\s*(?:纳米|nm(?![A-Za-z]))", lambda m: f"{m.group(1)} 纳米"),
        (r"(\d+(?:\.\d+)?)\s*(?:公里|km(?![A-Za-z]))", lambda m: f"{m.group(1)} 公里"),
        (r"(\d+(?:\.\d+)?)\s*(?:万辆|万台|万颗)", lambda m: spaced_text(m.group(0))),
        (r"(\d+(?:\.\d+)?)\s*(?:亿元|万元)", lambda m: spaced_text(m.group(0))),
        (r"(\d+(?:\.\d+)?)\s*(?:匹马力|马力|千瓦|牛米|毫秒|颗星|万星)", lambda m: spaced_text(m.group(0))),
        (r"(\d+(?:\.\d+)?)\s*(?:(?:TOPS|GHz|kWh|GWh|kW|GB|TB)(?![A-Za-z])|度电|瓦)", lambda m: spaced_text(m.group(0))),
        (r"(\d+)\s*个国家和地区", lambda m: f"{m.group(1)} 国家/地区"),
        # Spoken Chinese numeral metrics written for TTS friendliness
        (r"([一二两三四五六七八九十]+(?:点[零一二三四五六七八九]+)?)\s*倍", lambda m: f"{_cn_num_to_str(m.group(1))} 倍"),
        (r"百分之([零一二三四五六七八九十]+(?:点[零一二三四五六七八九]+)?)", lambda m: f"{_cn_num_to_str(m.group(1))}%"),
        (r"(近|约|超|逾)?([一二两三四五六七八九])成", lambda m: f"{m.group(1) or ''}{_CN_DIGIT_MAP[m.group(2)] * 10}%"),
        (r"年产百万(台|辆|颗)", lambda m: f"100 万{m.group(1)}/年"),
        (r"([一二两三四五六七八九十]+)(?:轮|次)(?:对比|测试)?(?:里)?(?:全部赢下|全胜)", lambda m: f"{_cn_num_to_str(m.group(1))} 轮全胜"),
        (r"成本(?:大约|约)?减半", lambda m: "成本 -50%"),
        (r"(202[6-9])\s*年(?:第([一二三四])季度|Q([1-4]))", lambda m: f"{m.group(1)} Q{_CN_DIGIT_MAP.get(m.group(2), m.group(3))}"),
    )
    for pat, fmt in patterns:
        m = re.search(pat, text, flags=re.I)
        if m:
            cand = fmt(m).strip()
            if 2 <= len(cand) <= 16:
                return cand
    return ""


def _hex_rgb(hex_color: str) -> tuple[int, int, int]:
    return ImageColor.getrgb(hex_color)


def _rgba(hex_color: str, alpha: int) -> tuple[int, int, int, int]:
    r, g, b = ImageColor.getrgb(hex_color)
    return (r, g, b, alpha)


def _soft_tint(hex_color: str, amount: float = 0.09) -> tuple[int, int, int]:
    r, g, b = ImageColor.getrgb(hex_color)
    return (
        round(255 * (1 - amount) + r * amount),
        round(255 * (1 - amount) + g * amount),
        round(255 * (1 - amount) + b * amount),
    )


def _dark_tint(hex_color: str, amount: float = 0.22, base: tuple[int, int, int] = CYBER_CARD) -> tuple[int, int, int]:
    r, g, b = ImageColor.getrgb(hex_color)
    return (
        round(base[0] * (1 - amount) + r * amount),
        round(base[1] * (1 - amount) + g * amount),
        round(base[2] * (1 - amount) + b * amount),
    )


def _cyber_accent(index: int, channel: str = "ai") -> str:
    ch = get_channel(channel)
    if ch.cyber_palette:
        return ch.cyber_palette[index % len(ch.cyber_palette)]
    return CYBER_PALETTE[index % len(CYBER_PALETTE)]


def _section_cyber_color(section: str, channel: str = "ai") -> str:
    ch = get_channel(channel)
    clean_sec = (section or "").strip()
    if clean_sec in ch.section_colors:
        return ch.section_colors[clean_sec]
    mapped_en = ch.section_en.get(clean_sec, "")
    if mapped_en in ch.section_colors:
        return ch.section_colors[mapped_en]
    s = clean_sec.lower()
    if channel == "hardtech":
        if any(k in s for k in ("芯片", "chip", "silicon", "硬件")):
            return "#2dd4bf"
        if any(k in s for k in ("消费", "consumer", "hardware")):
            return "#38bdf8"
        if any(k in s for k in ("新能源", "ev", "autonomy", "智驾")):
            return "#34d399"
        return "#fb923c"
    if channel == "dev":
        if any(k in s for k in ("开源", "open", "repo", "仓库")):
            return "#34d399"
        if any(k in s for k in ("语言", "框架", "language", "framework")):
            return "#a78bfa"
        if any(k in s for k in ("云", "基建", "cloud", "infra")):
            return "#38bdf8"
        return "#fbbf24"
    if channel == "auto":
        if any(k in s for k in ("新能源", "三电", "ev", "powertrain", "电池")):
            return "#34d399"
        if any(k in s for k in ("智驾", "座舱", "autonom", "cockpit")):
            return "#38bdf8"
        if any(k in s for k in ("车企", "市场", "销量", "industry", "market")):
            return "#fbbf24"
        return "#fb923c"
    if any(k in s for k in ("研究", "research", "论文")):
        return "#a78bfa"
    if any(k in s for k in ("开源", "open")):
        return "#34d399"
    if any(k in s for k in ("行业", "industry", "policy", "社媒", "community", "商业")):
        return "#fbbf24"
    return "#38bdf8"


def _draw_metric_pill(
    d,
    right_x: int,
    top_y: int,
    metric: str,
    color: str,
    size: int = 27,
    lang: str = "zh",
    *,
    dark: bool = False,
):
    if not metric:
        return
    eff = "zh" if (lang == "en" and has_cjk(metric)) else lang
    face = font(size, True, eff)
    tw = math.ceil(d.textlength(metric, font=face))
    pad_x = 20
    h = size + 20
    x0 = right_x - tw - pad_x * 2
    y0 = top_y
    if dark:
        d.rounded_rectangle(
            (x0, y0, right_x, y0 + h),
            radius=h // 2,
            fill=_dark_tint(color, 0.24, (12, 20, 38)),
            outline=color,
            width=2,
        )
        d.text((x0 + pad_x, y0 + h // 2), metric, font=face, fill="#ffffff", anchor="lm")
    else:
        d.rounded_rectangle(
            (x0, y0, right_x, y0 + h),
            radius=h // 2,
            fill=_soft_tint(color, 0.10),
            outline=_soft_tint(color, 0.28),
            width=2,
        )
        d.text((x0 + pad_x, y0 + h // 2), metric, font=face, fill=color, anchor="lm")


def _apply_edge_fade(
    img: Image.Image,
    *,
    top: bool = False,
    bottom: bool = False,
    fade_px: int = 34,
    bg_val: float = 255.0,
) -> Image.Image:
    """Softly fade cropped top/bottom edges of an RGB excerpt into bg_val so text never looks sliced."""
    if not (top or bottom):
        return img
    arr = np.array(img, dtype=np.float32)
    h = arr.shape[0]
    band = min(fade_px, h // 4)
    if band <= 1:
        return img
    if top:
        alpha = np.linspace(0.0, 1.0, band, dtype=np.float32)[:, None, None]
        arr[:band] = arr[:band] * alpha + bg_val * (1.0 - alpha)
    if bottom:
        alpha = np.linspace(1.0, 0.0, band, dtype=np.float32)[:, None, None]
        arr[-band:] = arr[-band:] * alpha + bg_val * (1.0 - alpha)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def _voice_energy_curve(samples: np.ndarray, rate: int, fps: int = 30) -> np.ndarray:
    """Compute smoothed per-frame normalized speech energy [0..1] for masthead equalizer bars."""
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
    base_h = (15, 26, 20, 30)
    for j, bh in enumerate(base_h):
        wave = 0.5 + 0.5 * math.sin(t * (7.5 + j * 1.9) + j * 1.3)
        h = round(bh * (0.42 + 0.88 * energy * (0.55 + 0.45 * wave)))
        h = max(8, min(42, h))
        x = x0 + j * 9
        d.rounded_rectangle((x, y_mid - h // 2, x + 5, y_mid + h // 2), 3, fill=color)


def _paint_live_bars_buf(
    buf: np.ndarray,
    icon_bg: np.ndarray,
    box: tuple[int, int, int, int],
    x0: int,
    y_mid: int,
    energy: float,
    t: float,
    color_rgb: np.ndarray,
):
    bx0, by0, bx1, by1 = box
    buf[by0:by1, bx0:bx1] = icon_bg
    base_h = (15, 26, 20, 30)
    for j, bh in enumerate(base_h):
        wave = 0.5 + 0.5 * math.sin(t * (7.5 + j * 1.9) + j * 1.3)
        h = round(bh * (0.42 + 0.88 * energy * (0.55 + 0.45 * wave)))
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


@lru_cache(maxsize=24)
def cyber_backdrop(color: str, size: tuple[int, int] = (W, H)) -> Image.Image:
    """Deep obsidian aurora backdrop with dual radial glow and precision coordinate grid."""
    tw, th = size
    gh, gw = max(90, th // 8), max(90, tw // 8)
    yy, xx = np.mgrid[0:gh, 0:gw].astype(np.float32)
    ny, nx = yy / max(1, gh - 1), xx / max(1, gw - 1)

    top = np.array(CYBER_BG_TOP, dtype=np.float32)
    bot = np.array(CYBER_BG_BOT, dtype=np.float32)
    base = top * (1.0 - ny[..., None]) + bot * ny[..., None]

    acc = np.array(ImageColor.getrgb(color), dtype=np.float32)
    sec = np.array([99.0, 102.0, 241.0], dtype=np.float32)  # Indigo secondary aurora

    g1 = np.exp(-(((nx - 0.78) / 0.30) ** 2) - (((ny - 0.20) / 0.32) ** 2))
    g2 = np.exp(-(((nx - 0.18) / 0.34) ** 2) - (((ny - 0.78) / 0.30) ** 2))
    rgb_small = np.clip(base + acc * (g1[..., None] * 0.23) + sec * (g2[..., None] * 0.15), 0, 255).astype(np.uint8)
    arr = cv2.resize(rgb_small, (tw, th), interpolation=cv2.INTER_CUBIC)

    # Fine tech coordinate grid + subtle vignette
    step = 64 if tw >= 1400 else 54
    grid_col = np.array([34, 48, 76], dtype=np.uint8)
    for gx in range(step // 2, tw, step):
        arr[:, gx : gx + 1] = np.maximum(arr[:, gx : gx + 1], grid_col)
    for gy in range(step // 2, th, step):
        arr[gy : gy + 1, :] = np.maximum(arr[gy : gy + 1, :], grid_col)
    return Image.fromarray(arr)


@lru_cache(maxsize=2)
def globe_geometry(res: int = 640):
    """High-resolution anti-aliased SDF globe geometry (zero rim staircasing)."""
    land = np.asarray(Image.open(Path(__file__).parent / "assets/earth-land.png"))
    y, x = np.mgrid[-1:1:complex(0, res), -1:1:complex(0, res)].astype(np.float32)
    r2 = x * x + y * y
    r = np.sqrt(r2)
    z = np.sqrt(np.maximum(0.0, 1.0 - r2))
    lat = np.arcsin(np.clip(-y * 0.91 + z * 0.415, -1.0, 1.0))
    lon = np.arctan2(x, z * 0.91 + y * 0.415)
    lit = np.clip(0.47 - 0.29 * x - 0.30 * y + 0.30 * z, 0.0, 1.0)
    lat_idx = np.clip(np.int32((0.5 - lat / np.pi) * land.shape[0]), 0, land.shape[0] - 1)
    lat_grid = np.clip((np.cos(12.0 * lat) - 0.994) / 0.005, 0.0, 1.0)
    # Smooth 1.5-pixel SDF rim anti-aliasing
    px_feather = 2.6 / res
    alpha = np.uint8(np.clip((1.0 - r) / px_feather, 0.0, 1.0) * 255.0)
    rim_glow = np.clip(1.0 - np.abs(r - 0.965) / 0.045, 0.0, 1.0) * (r <= 1.0)
    return land, lat_idx, lat_grid.astype(np.float32), lon.astype(np.float32), lit.astype(np.float32), rim_glow.astype(np.float32), alpha


def globe(t, size=600, *, dark: bool = False, accent: str = "#38bdf8"):
    land, lat_idx, lat_grid, lon, lit, rim_glow, alpha = globe_geometry(640)
    lon_t = lon + np.float32(1.65 + t * 0.11)
    w = land.shape[1]
    i = np.int32((lon_t % (2 * np.pi) / (2 * np.pi) * w + w // 2) % w)
    continent = land[lat_idx, i] * np.float32(1.0 / 255.0)
    lon_grid = np.clip((np.cos(12.0 * lon_t) - 0.994) / 0.005, 0.0, 1.0)
    grid = np.maximum(lon_grid, lat_grid)

    if dark:
        acc = np.array(ImageColor.getrgb(accent), dtype=np.float32)
        ocean = np.array([10.0, 18.0, 36.0], dtype=np.float32) + lit[..., None] * np.array([12.0, 24.0, 48.0], dtype=np.float32)
        rgb = ocean + continent[..., None] * (acc * 0.72) + grid[..., None] * (acc * 0.22) + rim_glow[..., None] * (acc * 0.85)
        rgb = np.uint8(np.clip(rgb, 0, 255))
    else:
        base_mix = (0.10 + 0.34 * (1.0 - lit)).astype(np.float32)
        ocean = np.array([248.0, 250.0, 255.0], dtype=np.float32)
        delta = np.array([61.0 - 248.0, 88.0 - 250.0, 214.0 - 255.0], dtype=np.float32)
        mix = np.clip(base_mix + 0.62 * continent + 0.09 * grid, 0.0, 1.0)
        rgb = np.uint8(ocean + delta * mix[..., None])

    rgba = np.dstack((rgb, alpha))
    if size != rgba.shape[0]:
        rgba = cv2.resize(rgba, (size, size), interpolation=cv2.INTER_AREA if size < rgba.shape[0] else cv2.INTER_LINEAR)
    return Image.fromarray(rgba)


@lru_cache(maxsize=8)
def shadow(w, h, dark: bool = False):
    im = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(im)
    fill = (0, 0, 0, 135) if dark else (28, 39, 86, 40)
    d.rounded_rectangle((30, 28, w - 30, h - 21), 30, fill=fill)
    return im.filter(ImageFilter.GaussianBlur(18 if dark else 16))


def title(d, x, y, txt, width, sz=94, lang="zh", max_height=None, fill=INK):
    prepared = _strip_emoji(txt.strip() if lang == "en" else spaced_text(txt))
    lines = prepared.splitlines() or [prepared]
    if len(lines) == 1 and max_height is not None:
        paragraph(d, x, y, lines[0], width, max_height, sz, fill, True, balance=True, lang=lang)
        return
    for j, line in enumerate(lines):
        paragraph(d, x, y + j * (sz + 24), line, width, sz + 31, sz, fill, True, lang=lang)


_SUB_METRIC_RE = re.compile(
    r"^\$?\d+(?:[.,:/-]\d+)*(?:%|×|x|X|倍|万|亿|GB|TB|MB|G|T|M|B|nm|km|ms|s|Q[1-4])?[+×%]?$"
    r"|^(?:[近约超]?[一二两三四五六七八九十百千万亿点]+(?:倍|成|个百分点|万台|万辆|亿元|万美元|纳米|公里))$"
)
_SUB_BRAND_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._+-]{1,22}$")
_EN_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "over", "under",
    "about", "around", "after", "before", "while", "where", "when", "what", "which",
    "their", "there", "these", "those", "have", "has", "had", "will", "would", "could",
    "should", "says", "said", "plan", "plans", "new", "more", "most", "than", "also",
    "just", "now", "its", "are", "was", "were", "been", "being", "can", "may", "all",
    "each", "every", "some", "such", "only", "still", "even", "across", "using", "uses",
    "used", "built", "build", "make", "made", "lets", "let", "gets", "get", "need", "needs",
}


def _hud_font(size: int, text: str, bold: bool = True):
    """Use crisp Menlo monospace for ASCII telemetry and CJK bold sans when Chinese is present."""
    if has_cjk(text):
        return font(size, bold, "zh")
    return mono_font(size, bold)


def _token_highlight_color(tok: str, lang: str, accent: str) -> str | None:
    clean = tok.strip(" ，。、！？：；,.!?;:'\"“”‘’()[]")
    if not clean:
        return None
    if _SUB_METRIC_RE.match(clean) or any(ch.isdigit() for ch in clean):
        return "#38bdf8" if accent != "#38bdf8" else "#34d399"
    if lang == "zh" and _SUB_BRAND_RE.match(clean) and len(clean) >= 2:
        return accent
    if lang == "en" and clean[0].isupper() and len(clean) >= 3 and clean.lower() not in _EN_STOPWORDS:
        return accent
    return None


def _draw_tokens_baseline(
    d,
    cx: float,
    baseline_y: float,
    tokens: list[str],
    face,
    bold_face,
    eff: str,
    accent: str,
    default_fill: str,
):
    """Draw tokenized text strictly on the typographic baseline ('ls') so lowercase/CJK strokes never jump."""
    for tok in tokens:
        m = re.match(r"^(.*?)([，。、！？：；,.!?;:'\"”’)\]\s]+)$", tok)
        if m and m.group(1):
            core, punct = m.group(1), m.group(2)
        else:
            core, punct = tok, ""
        hi_col = _token_highlight_color(core, eff, accent) if core else None
        f_core = bold_face if hi_col else face
        if core:
            d.text((cx, baseline_y), core, font=f_core, fill=hi_col or default_fill, anchor="ls")
            cx += d.textlength(core, font=f_core)
        if punct:
            d.text((cx, baseline_y), punct, font=face, fill=default_fill, anchor="ls")
            cx += d.textlength(punct, font=face)


def cyber_subtitle(value: str, lang: str = "zh", accent: str = "#38bdf8") -> Image.Image:
    """Dark frosted-glass pill subtitle with automatic metric & tech-entity color highlighting."""
    layer = Image.new("RGBA", (W, 155), (0, 0, 0, 0))
    clean = _strip_emoji(value.strip() if lang == "en" else spaced_text(value))
    if not clean:
        return layer
    d = ImageDraw.Draw(layer)
    eff = "zh" if (lang == "en" and has_cjk(clean)) else lang
    face = font(43 if eff == "en" else 44, True, eff)
    rows = wrap(d, clean, face, 1560)
    if len(rows) > 2:
        face = font(37 if eff == "en" else 38, True, eff)
        rows = wrap(d, clean, face, 1600)
    rows = rows[:2]
    ascent, _ = face.getmetrics()
    pitch = round(face.size * 1.34)
    row_widths = [math.ceil(d.textlength(r, font=face)) for r in rows]
    box_w = min(1740, max(row_widths) + 76)
    box_h = len(rows) * pitch + 28
    bx0 = (W - box_w) // 2
    by0 = max(6, (142 - box_h) // 2)
    d.rounded_rectangle(
        (bx0, by0, bx0 + box_w, by0 + box_h),
        radius=min(34, box_h // 2),
        fill=(7, 12, 25, 224),
        outline=_rgba(accent, 96),
        width=2,
    )
    ty0 = by0 + 14
    for i, row in enumerate(rows):
        tokens = tokenize_for_wrap(row)
        rw = sum(d.textlength(t, font=face) for t in tokens)
        cx = (W - rw) / 2
        cy = ty0 + i * pitch
        _draw_tokens_baseline(d, cx, cy + ascent, tokens, face, face, eff, accent, CYBER_TEXT)
    return layer


def cyber_portrait_subtitle(text: str, lang: str = "zh", accent: str = "#38bdf8") -> Image.Image:
    """High-contrast dark-glass pill subtitles for 1080x1920 vertical video."""
    layer = Image.new("RGBA", (PW, PORTRAIT_CAPTION_H), (0, 0, 0, 0))
    clean = _strip_emoji(text.strip() if lang == "en" else spaced_text(text))
    if not clean:
        return layer
    d = ImageDraw.Draw(layer)
    eff = "zh" if (lang == "en" and has_cjk(clean)) else lang
    face = font(42 if eff == "en" else 44, True, eff)
    max_w = PORTRAIT_RIGHT - PORTRAIT_LEFT - 56
    rows = wrap(d, clean, face, max_w)
    if len(rows) > 3:
        face = font(36 if eff == "en" else 38, True, eff)
        rows = wrap(d, clean, face, max_w)
    rows = rows[:4]
    ascent, _ = face.getmetrics()
    pitch = round(face.size * 1.36)
    row_widths = [math.ceil(d.textlength(r, font=face)) for r in rows]
    box_w = min(PORTRAIT_RIGHT - PORTRAIT_LEFT, max(row_widths) + 52)
    box_h = len(rows) * pitch + 32
    center_x = (PORTRAIT_LEFT + PORTRAIT_RIGHT) // 2
    bx0 = center_x - box_w // 2
    by0 = max(8, (PORTRAIT_CAPTION_H - box_h) // 2)
    d.rounded_rectangle(
        (bx0, by0, bx0 + box_w, by0 + box_h),
        radius=28,
        fill=(7, 12, 25, 228),
        outline=_rgba(accent, 110),
        width=2,
    )
    ty0 = by0 + 16
    for j, row in enumerate(rows):
        tokens = tokenize_for_wrap(row)
        rw = sum(d.textlength(t, font=face) for t in tokens)
        cx = center_x - rw / 2
        cy = ty0 + j * pitch
        _draw_tokens_baseline(d, cx, cy + ascent, tokens, face, face, eff, accent, CYBER_TEXT)
    return layer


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
            ink = (np.asarray(excerpt.convert("L")) < 145).sum(axis=1)
            nonempty = np.flatnonzero(ink > 2)
            if len(nonempty):
                first, last = int(nonempty[0]), int(nonempty[-1]) + 1
                if publisher in ("论文摘要", "Paper Abstract"):
                    edge = max(first, last - height)
                    edge += int(ink[edge : min(last, edge + 18)].argmin())
                    cropped_top = edge > first + 6
                    excerpt = excerpt.crop((0, max(0, edge), excerpt.width, min(last + 3, excerpt.height)))
                else:
                    edge = min(last, first + height)
                    edge += int(ink[edge : min(excerpt.height, edge + 18)].argmin()) if edge < excerpt.height else 0
                    cropped_bottom = edge < last - 6
                    excerpt = excerpt.crop((0, max(0, first - 3), excerpt.width, edge))
        detail = ImageOps.contain(excerpt, (1370, 319), Image.Resampling.LANCZOS)
        detail = _apply_edge_fade(detail, top=cropped_top, bottom=cropped_bottom, fade_px=34)
    plate.paste(detail, ((1470 - detail.width) // 2, 97 + (319 - detail.height) // 2))
    return plate


def _clean_excerpt_for_terminal(raw: str, headline: str = "") -> str:
    txt = _strip_emoji(" ".join((raw or "").split())).strip()
    if not txt:
        return ""
    # Strip leading media dateline boilerplate such as "IT之家 12 月 6 日消息，"
    txt = re.sub(r"^(?:IT之家|量子位|机器之心|36氪|快科技)\s*\d{1,2}\s*月\s*\d{1,2}\s*日消息[，,：:\s]*", "", txt)
    # Strip duplicated bold topic prefix in digest fallback
    if headline and txt.startswith(headline):
        rest = txt[len(headline) :].lstrip("。，：: ")
        if len(rest) >= 18:
            txt = rest
    return txt


def cyber_evidence_plate(
    path: Path | None,
    excerpt_text: str,
    headline: str,
    publisher: str,
    host: str,
    color: str,
    *,
    lang: str = "zh",
    portrait: bool = False,
    plate_h: int = 456,
    readable_crop: bool = True,
) -> tuple[Image.Image, list[tuple[int, int, int]]]:
    """Render a sleek dark-glass verified source terminal card + highlightable line boxes."""
    pw = (PORTRAIT_RIGHT - PORTRAIT_LEFT) if portrait else 1560
    ph = plate_h
    radius = 26 if portrait else 24
    plate = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    g = ImageDraw.Draw(plate)

    # Stacked offset back-sheet for floating glass depth
    g.rounded_rectangle(
        (14, 12, pw - 4, ph - 2),
        radius,
        fill=_rgba(color, 26),
        outline=_rgba(color, 72),
        width=2,
    )
    # Primary dark obsidian glass card
    g.rounded_rectangle(
        (2, 2, pw - 14, ph - 12),
        radius,
        fill=(13, 22, 41, 246),
        outline=_rgba(color, 138),
        width=2,
    )

    # Terminal window chrome dots + header
    dot_cols = (color, "#a78bfa", "#334155")
    for idx, dc in enumerate(dot_cols):
        cx = 34 + idx * 20
        g.ellipse((cx - 5, 31, cx + 5, 41), fill=dc)

    disp_pub = localize_credit(publisher, host, lang)
    header_txt = f"{disp_pub}  //  {host}" if (not portrait and disp_pub != host) else disp_pub[:20]
    label(g, (104, 21), header_txt, 25 if portrait else 27, color, True, lang=lang)
    right_tag = host[:24] if portrait else ("VERIFIED SOURCE" if lang == "en" else "来源核验 · 原文取证")
    g.text((pw - 38, 36), right_tag, font=_hud_font(19 if portrait else 21, right_tag, True), fill=CYBER_SUB, anchor="rm")
    g.line((28, 68, pw - 36, 68), fill=(45, 62, 94, 180), width=2)

    # Decide whether to typeset native crisp dark-mode quote OR frame a rich graphic/multi-line screenshot
    use_native_quote = path is None or publisher in ("日报转述", "资讯摘要", "Daily Digest", "Curated Summary")
    raw_img = None
    if path is not None and not use_native_quote:
        with Image.open(path) as f:
            raw_img = f.convert("RGB")
        # Tiny 1-2 line text slivers (<135px tall) upscale blurry on 1080p; render crisp vector quote if excerpt exists
        if raw_img.height < 135 and len((excerpt_text or "").strip()) >= 24:
            use_native_quote = True

    hi_boxes: list[tuple[int, int, int]] = []  # (x0, y0, width) for neon highlighter sweep
    inner_w = pw - (76 if portrait else 104)
    inner_x = 34 if portrait else 48

    if use_native_quote:
        quote = _clean_excerpt_for_terminal(excerpt_text, headline) or _strip_emoji(headline)
        eff = "zh" if (lang == "en" and has_cjk(quote)) else lang
        if eff != "en":
            quote = spaced_text(quote)
        sz = 33 if portrait else (34 if eff == "en" else 36)
        max_rows = 7 if portrait else 4
        for cand_sz in range(sz, 23, -2):
            face = font(cand_sz, False, eff)
            rows = wrap(g, quote, face, inner_w - 44)
            if len(rows) <= max_rows:
                break
        rows = rows[:max_rows]
        pitch = round(face.size * 1.48)
        total_th = len(rows) * pitch
        avail_h = ph - 150
        ty0 = 88 + max(10, (avail_h - total_th) // 2)

        # Left vertical neon quote bar
        g.rounded_rectangle((inner_x, ty0 - 4, inner_x + 6, ty0 + total_th - 8), 3, fill=color)
        tx = inner_x + 28
        bold_face = font(face.size, True, eff)
        ascent, _ = face.getmetrics()
        for r_idx, row in enumerate(rows):
            ry = ty0 + r_idx * pitch
            rw = math.ceil(g.textlength(row, font=face))
            # Pick lines containing digits/metrics or key statements for animated neon highlight
            if any(ch.isdigit() for ch in row) or r_idx == 0:
                hi_boxes.append((tx - 6, ry - 3, min(inner_w - 30, rw + 12), face.size + 12))
            tokens = tokenize_for_wrap(row)
            _draw_tokens_baseline(g, float(tx), ry + ascent, tokens, face, bold_face, eff, color, "#e2e8f0")

        foot = f"SOURCE // {host}"
        g.text((tx, ph - 42), foot, font=mono_font(18, False), fill=CYBER_DIM, anchor="lm")
    else:
        assert raw_img is not None
        excerpt = raw_img
        cropped_top = False
        cropped_bottom = False
        if portrait:
            if excerpt.height > excerpt.width * 1.35:
                height = round(excerpt.width * 1.12)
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
        elif readable_crop and excerpt.height > excerpt.width / 2.6:
            height = round(excerpt.width / 3.2)
            ink = (np.asarray(excerpt.convert("L")) < 145).sum(axis=1)
            nonempty = np.flatnonzero(ink > 2)
            if len(nonempty):
                first, last = int(nonempty[0]), int(nonempty[-1]) + 1
                if publisher in ("论文摘要", "Paper Abstract"):
                    edge = max(first, last - height)
                    edge += int(ink[edge : min(last, edge + 18)].argmin())
                    cropped_top = edge > first + 6
                    excerpt = excerpt.crop((0, max(0, edge), excerpt.width, min(last + 3, excerpt.height)))
                else:
                    edge = min(last, first + height)
                    edge += int(ink[edge : min(excerpt.height, edge + 18)].argmin()) if edge < excerpt.height else 0
                    cropped_bottom = edge < last - 6
                    excerpt = excerpt.crop((0, max(0, first - 3), excerpt.width, edge))

        vp_w = pw - (64 if portrait else 88)
        vp_h = ph - 118
        # Limit max upscale to 1.65x so smaller captures stay razor-sharp inside a clean paper mat
        max_w = min(vp_w - 32, round(excerpt.width * 1.65))
        max_h = min(vp_h - 24, round(excerpt.height * 1.65))
        detail = ImageOps.contain(excerpt, (max(240, max_w), max(120, max_h)), Image.Resampling.LANCZOS)
        detail = _apply_edge_fade(detail, top=cropped_top, bottom=cropped_bottom, fade_px=30)

        # Crisp rounded inner document mat
        mat_w = min(vp_w, detail.width + 44)
        mat_h = min(vp_h, detail.height + 32)
        mx0 = (pw - 12 - mat_w) // 2
        my0 = 84 + (vp_h - mat_h) // 2
        g.rounded_rectangle(
            (mx0, my0, mx0 + mat_w, my0 + mat_h),
            16,
            fill=(248, 250, 252, 255),
            outline=_rgba(color, 110),
            width=2,
        )
        plate.paste(detail, (mx0 + (mat_w - detail.width) // 2, my0 + (mat_h - detail.height) // 2))

    return plate, hi_boxes


def _is_cjk_heavy_evidence(source) -> bool:
    """Detect when a captured source screenshot is primarily Chinese (e.g. digest fallback or CN article)."""
    if (source.image_credit or "").strip() in ("日报转述", "资讯摘要"):
        return True
    excerpt = (source.evidence_text or "").strip()
    if not excerpt:
        return False
    cjk = sum(1 for ch in excerpt if "\u3400" <= ch <= "\u9fff")
    return cjk >= 12 and (cjk / max(1, len(excerpt))) > 0.15


def _english_summary_points(summary_text: str, headline: str) -> str:
    """Distill English narration into concise key points rather than verbatim paragraph duplication."""
    raw = (summary_text or "").strip()
    if not raw:
        return headline
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", raw) if s.strip()]
    if len(sents) >= 2:
        # Show the second/detail sentence(s) containing specs & impact while headline anchors the top!
        return " ".join(sents[1:])
    return raw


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
    """Clean English source summary card used in light EN mode when raw screenshot is Chinese."""
    pw, ph = (PORTRAIT_RIGHT - PORTRAIT_LEFT, plate_h) if portrait else (1470, 450)
    radius = 26 if portrait else 22
    plate = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    g = ImageDraw.Draw(plate)
    g.rounded_rectangle((2, 2, pw - 3, ph - 3), radius, fill="white", outline=HAIR, width=3)
    disp_pub = localize_credit(publisher, host, "en")
    header_l = f"{disp_pub}  /  {host}" if (not portrait and disp_pub != host) else disp_pub
    label(g, (36 if portrait else 42, 28), header_l, 28 if portrait else 31, color, True, lang="en")
    right_txt = host[:28] if portrait else "Key Facts · Cited Source"
    label(g, (pw - (36 if portrait else 47), 30), right_txt, 24 if portrait else 26, SECOND, anchor="rt", lang="en")
    g.line((30 if portrait else 36, 80, pw - (30 if portrait else 36), 80), fill=HAIR, width=2)

    pad_x = 46 if portrait else 54
    body_w = pw - pad_x * 2
    g.rounded_rectangle((pad_x, 118, pad_x + 6, ph - 52), 3, fill=color)
    text_x = pad_x + 28
    text_w = body_w - 28
    clean_body = _english_summary_points(summary_text, headline)
    if portrait:
        paragraph(g, text_x, 122, clean_body, text_w, ph - 210, 42, INK, False, lang="en")
        label(g, (text_x, ph - 64), f"Source: {host}", 24, SECOND, lang="en")
    else:
        paragraph(g, text_x, 120, clean_body, text_w, 240, 40, INK, False, lang="en")
        label(g, (text_x, 386), f"Cited source: {host}", 24, SECOND, lang="en")
    return plate


def _format_mmss(sec: float) -> str:
    s = max(0, int(round(sec)))
    mm, ss = divmod(s, 60)
    return f"{mm:02d}:{ss:02d}"


def _truncate_line_to_px(pen, text: str, face, max_px: int) -> str:
    if pen.textlength(text, font=face) <= max_px:
        return text
    ell = "…"
    lo, hi = 1, len(text)
    best = text[:1] + ell
    while lo <= hi:
        mid = (lo + hi) // 2
        cand = text[:mid].rstrip() + ell
        if pen.textlength(cand, font=face) <= max_px:
            best = cand
            lo = mid + 1
        else:
            hi = mid - 1
    return best


class AgendaOpeningShot:
    """Option A: Adaptive Single-Screen Full-Directory Bento Matrix Wall with exact MM:SS
    timestamps, staggered wave charge-in, neon spotlight scan, and OpenCV Zoom-Through into #01."""

    def __init__(
        self,
        brief,
        story_entries: list[dict],
        *,
        lang: str = "zh",
        secs: float = 6.0,
        samples: np.ndarray | None = None,
        rate: int = 24000,
    ):
        ch = channel_for_brief(brief)
        self.brief = brief
        self.lang = lang
        self.is_en = lang == "en"
        self.secs = max(1.2, float(secs))
        self.entries = story_entries
        self.accent = _cyber_accent(0, ch.id)
        self.voice_energy = (
            _voice_energy_curve(samples, rate, fps=30)
            if samples is not None and len(samples)
            else np.full(max(1, round(self.secs * 30)), 0.55, dtype=np.float32)
        )
        self.base = cyber_backdrop(self.accent, (W, H)).copy()
        d = ImageDraw.Draw(self.base)

        # Top HUD Header
        brand = (
            f"{ch.label_en} · Full Directory"
            if self.is_en
            else f"{ch.label_zh} · 全期目录速览"
        )
        label(d, (132, 34), brand, 34 if self.is_en else 36, CYBER_TEXT, True, lang=lang)

        total_n = len(story_entries)
        date_str = str(brief.date).replace("-", ".")
        badge_txt = f"{date_str} · {total_n} STORIES" if self.is_en else f"{date_str} · 共 {total_n} 条"
        b_font = _hud_font(20, badge_txt, True)
        bw = math.ceil(d.textlength(badge_txt, font=b_font)) + 36
        bx0 = 148 + math.ceil(d.textlength(brand, font=font(34 if self.is_en else 36, True, lang)))
        d.rounded_rectangle(
            (bx0, 34, bx0 + bw, 74),
            radius=20,
            fill=_dark_tint(self.accent, 0.22, (12, 20, 38)),
            outline=self.accent,
            width=2,
        )
        d.text((bx0 + 18, 54), badge_txt, font=b_font, fill="#e0f2fe", anchor="lm")

        # Right-aligned sector color legend
        legend_secs = list(dict.fromkeys(e["section"] for e in story_entries if e.get("section")))[:4]
        rx = 1848
        leg_font = font(21 if self.is_en else 22, True, lang)
        for sec_name in reversed(legend_secs):
            scol = _section_cyber_color(sec_name, ch.id)
            short_s = ch.section_short.get(sec_name, sec_name)
            tw = math.ceil(d.textlength(short_s, font=leg_font))
            if rx - tw - 34 < bx0 + bw + 30:
                break
            rx -= tw
            d.text((rx, 54), short_s, font=leg_font, fill="#cbd5e1", anchor="lm")
            rx -= 16
            d.ellipse((rx - 6, 48, rx + 6, 60), fill=scol)
            rx -= 24

        d.line((68, 94, W - 68, 94), fill=(48, 66, 98), width=2)

        # Adaptive Single-Screen Grid Geometry
        n = len(story_entries)
        if n <= 6:
            cols = 2
        else:
            cols = 3
        rows = math.ceil(n / cols)
        self.cols, self.rows = cols, rows
        self.large_mode = n <= 16

        grid_x0, grid_x1 = 68, W - 68
        grid_y0, grid_y1 = 112, 914
        gap_x = 22 if self.large_mode else 18
        gap_y = 16 if self.large_mode else max(8, min(14, (grid_y1 - grid_y0 - rows * 64) // max(1, rows - 1)))
        cw = (grid_x1 - grid_x0 - gap_x * (cols - 1)) // cols
        ch_card = min(176 if n <= 8 else 142, (grid_y1 - grid_y0 - gap_y * max(0, rows - 1)) // max(1, rows))

        self.cards: list[dict] = []
        for idx, item in enumerate(story_entries):
            if self.large_mode:
                col = idx % cols
                row = idx // cols
            else:
                # Column-major reading order for dense 17..30 item directory wall
                col = idx // rows
                row = idx % rows
            x = grid_x0 + col * (cw + gap_x)
            y = grid_y0 + row * (ch_card + gap_y)
            scol = _section_cyber_color(item.get("section", ""), ch.id)
            norm_im = self._render_card(idx, item, cw, ch_card, scol, hot=False)
            hot_cw, hot_ch = round(cw * 1.026), round(ch_card * 1.05)
            hot_im = self._render_card(idx, item, hot_cw, hot_ch, scol, hot=True)
            delay = col * 0.11 + row * (0.045 if self.large_mode else 0.028)
            self.cards.append(
                {
                    "x": x,
                    "y": y,
                    "w": cw,
                    "h": ch_card,
                    "hot_w": hot_cw,
                    "hot_h": hot_ch,
                    "norm": norm_im,
                    "hot": hot_im,
                    "delay": delay,
                    "has_metric": bool(item.get("metric")),
                }
            )

        # Pick 3-4 spotlight indices (stories with punchy metrics first, always starting & ending on #01)
        featured = [0] + [i for i in range(1, n) if self.cards[i]["has_metric"]][:3]
        if len(featured) < min(3, n):
            for i in range(1, min(4, n)):
                if i not in featured:
                    featured.append(i)
        self.spotlight_seq = featured + [0]
        self._settled_cache: dict[int, Image.Image] = {}

    def _render_card(self, idx: int, item: dict, cw: int, ch_card: int, accent: str, *, hot: bool) -> Image.Image:
        im = Image.new("RGBA", (cw, ch_card), (0, 0, 0, 0))
        g = ImageDraw.Draw(im)
        rad = 18 if self.large_mode else 13
        fill = (21, 36, 68, 246) if hot else (14, 23, 43, 214)
        outline = _rgba(accent, 255 if hot else (120 if item.get("metric") else 56))
        g.rounded_rectangle((1, 1, cw - 2, ch_card - 2), rad, fill=fill, outline=outline, width=3 if hot else 1)

        mmss = _format_mmss(item.get("start_sec", 0.0))
        headline = _strip_emoji(item["headline"].strip() if self.is_en else spaced_text(item["headline"]))

        if self.large_mode:
            # Top metadata row: #01 · Section   [Metric] [00:12]
            sec_txt = f"#{idx + 1:02d} · {item.get('section_short') or item.get('section', '')}"
            label(g, (20, 16), sec_txt[:22], 21 if self.is_en else 22, accent, True, lang=self.lang)

            tf = mono_font(19, True)
            tw = math.ceil(g.textlength(mmss, font=tf)) + 20
            tx0 = cw - tw - 18
            g.rounded_rectangle(
                (tx0, 14, cw - 18, 46),
                8,
                fill=_rgba(accent, 72) if hot else (28, 41, 68, 220),
            )
            g.text((tx0 + tw // 2, 30), mmss, font=tf, fill="#ffffff" if hot else "#7dd3fc", anchor="mm")

            metric = item.get("metric") or ""
            if metric and cw >= 520:
                mf = font(18, True, "zh" if has_cjk(metric) else "en")
                mw = math.ceil(g.textlength(metric, font=mf)) + 20
                mx0 = tx0 - mw - 10
                if mx0 > 220:
                    g.rounded_rectangle((mx0, 14, tx0 - 10, 46), 16, fill=_rgba(accent, 44))
                    g.text((mx0 + mw // 2, 30), metric, font=mf, fill=accent, anchor="mm")

            # Headline body
            tsz = 27 if self.is_en else 30
            if ch_card >= 152:
                paragraph(g, 20, 58, headline, cw - 40, ch_card - 68, tsz, "#ffffff", True, lang=self.lang)
            else:
                h_face = font(tsz, True, self.lang)
                shown = _truncate_line_to_px(g, headline, h_face, cw - 40)
                g.text((20, 56 + (ch_card - 66) // 2), shown, font=h_face, fill="#ffffff", anchor="lm")
        else:
            # Compact capsule row for 17..30 item Full Matrix Wall (Option A)
            bar_pad = max(10, ch_card // 5)
            g.rounded_rectangle((11, bar_pad, 17, ch_card - bar_pad), 3, fill=accent)

            nf = mono_font(20, True)
            g.text((28, ch_card // 2), f"{idx + 1:02d}", font=nf, fill=accent if hot else CYBER_SUB, anchor="lm")

            tf = mono_font(18, True)
            tw = math.ceil(g.textlength(mmss, font=tf)) + 18
            tx0 = cw - tw - 12
            g.rounded_rectangle(
                (tx0, (ch_card - 32) // 2, cw - 12, (ch_card + 32) // 2),
                7,
                fill=_rgba(accent, 84) if hot else (28, 41, 68, 220),
            )
            g.text((tx0 + tw // 2, ch_card // 2), mmss, font=tf, fill="#ffffff" if hot else "#7dd3fc", anchor="mm")

            h_sz = 23 if self.is_en else (25 if ch_card >= 66 else 24)
            h_face = font(h_sz, True, "zh" if has_cjk(headline) else self.lang)
            avail_w = tx0 - 78
            shown = _truncate_line_to_px(g, headline, h_face, avail_w)
            g.text((68, ch_card // 2), shown, font=h_face, fill="#ffffff" if (hot or item.get("metric")) else "#e2e8f0", anchor="lm")
        return im

    def _settled_wall(self, hot_idx: int) -> Image.Image:
        if hot_idx not in self._settled_cache:
            page = self.base.copy()
            for i, c in enumerate(self.cards):
                if i == hot_idx:
                    continue
                page.paste(c["norm"], (c["x"], c["y"]), c["norm"])
            if 0 <= hot_idx < len(self.cards):
                hc = self.cards[hot_idx]
                hx = hc["x"] - (hc["hot_w"] - hc["w"]) // 2
                hy = hc["y"] - (hc["hot_h"] - hc["h"]) // 2
                page.paste(hc["hot"], (hx, hy), hc["hot"])
            self._settled_cache[hot_idx] = page
        return self._settled_cache[hot_idx]

    def frame(self, t: float, caption) -> Image.Image:
        charge_end = min(1.05, self.secs * 0.28)
        zoom_dur = min(0.72, self.secs * 0.22)
        zoom_start = max(charge_end + 0.2, self.secs - zoom_dur)

        if t < charge_end:
            page = self.base.copy()
            for c in self.cards:
                local = (t - c["delay"]) / 0.36
                if local <= 0.0:
                    continue
                e = 1.0 - (1.0 - min(1.0, local)) ** 3
                dy = round(20 * (1.0 - e))
                card_im = c["norm"]
                if e < 0.995:
                    arr = np.array(card_im, dtype=np.uint8)
                    arr[..., 3] = np.uint8(arr[..., 3].astype(np.float32) * e)
                    card_im = Image.fromarray(arr)
                page.paste(card_im, (c["x"], c["y"] + dy), card_im)
        else:
            span = max(0.2, zoom_start - charge_end)
            pos = min(0.999, max(0.0, (t - charge_end) / span))
            hot_idx = self.spotlight_seq[int(pos * len(self.spotlight_seq))]
            if t >= zoom_start:
                hot_idx = 0
            page = self._settled_wall(hot_idx).copy()

        # OpenCV Smooth Camera Zoom-Through into Card #01 during final 0.72s
        if t >= zoom_start and self.cards:
            zp = min(1.0, (t - zoom_start) / max(0.05, zoom_dur))
            ease = 4 * zp * zp * zp if zp < 0.5 else 1 - ((-2 * zp + 2) ** 3) / 2
            c0 = self.cards[0]
            cx = c0["x"] + c0["w"] * 0.5
            cy = c0["y"] + c0["h"] * 0.5
            scale = 1.0 + ease * 1.95
            arr = np.asarray(page)
            M = np.array(
                [
                    [scale, 0.0, W * 0.5 * ease + cx * (1.0 - ease) - cx * scale],
                    [0.0, scale, H * 0.44 * ease + cy * (1.0 - ease) - cy * scale],
                ],
                dtype=np.float32,
            )
            # Keep focal point anchored smoothly around Card #01 drifting toward center
            tx = (1.0 - scale) * cx + (W * 0.42 - cx) * (ease * 0.45)
            ty = (1.0 - scale) * cy + (H * 0.42 - cy) * (ease * 0.45)
            M[0, 2] = tx
            M[1, 2] = ty
            warped = cv2.warpAffine(arr, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            if ease > 0.35:
                bg_arr = np.asarray(self.base)
                blend = min(0.72, (ease - 0.35) / 0.65 * 0.72)
                warped = np.uint8(warped * (1.0 - blend) + bg_arr * blend)
            page = Image.fromarray(warped)

        d = ImageDraw.Draw(page)
        e_idx = min(len(self.voice_energy) - 1, max(0, int(t * 30)))
        _draw_live_bars_pil(d, 74, 54, float(self.voice_energy[e_idx]), t, self.accent)
        if caption is not None:
            page.paste(caption, (0, 916), caption)
        return page


class BookendShot:
    def __init__(
        self,
        brief,
        kind,
        lang="zh",
        *,
        theme: str = "cyber",
        story_entries: list[dict] | None = None,
        secs: float = 6.0,
        samples: np.ndarray | None = None,
        rate: int = 24000,
    ):
        self.theme = theme
        self._delegate = None
        if theme == "cyber" and kind == "opening" and story_entries and len(story_entries) >= 2:
            self._delegate = AgendaOpeningShot(
                brief,
                story_entries,
                lang=lang,
                secs=secs,
                samples=samples,
                rate=rate,
            )
            return

        ch = channel_for_brief(brief)
        self.dark = theme == "cyber"
        self.accent = _cyber_accent(0, ch.id) if self.dark else ch.palette[0]
        self.base = (
            cyber_backdrop(self.accent, (W, H)).copy()
            if self.dark
            else haze(ch.palette[0]).copy()
        )
        d = ImageDraw.Draw(self.base)
        is_en = lang == "en"
        ink_col = CYBER_TEXT if self.dark else INK
        sub_col = CYBER_SUB if self.dark else SECOND
        line_col = (48, 66, 98) if self.dark else HAIR

        label(d, (110, 74), ch.label_en if is_en else ch.label_zh, 41, ink_col, True, lang=lang)
        display(d, (1810, 77), str(brief.date).replace("-", "."), 36, sub_col, anchor="rt")
        d.line((110, 145, 1810, 145), fill=line_col, width=2)
        label(
            d,
            (111, 355),
            "DAILY BRIEFING" if is_en else "每日播报",
            36 if is_en else 40,
            self.accent,
            True,
            lang=lang,
        )
        if is_en:
            headline = ch.bookend_title_en if kind == "opening" else "End of Briefing"
            count_word = "Story" if len(brief.stories) == 1 else "Stories"
            sub = f"{brief.date.strftime('%b %d, %Y')}   /   {len(brief.stories)} {count_word}"
        else:
            headline = ch.bookend_title_zh if kind == "opening" else "本期播报完毕"
            sub = f"{brief.date.month} 月 {brief.date.day} 日   /   {len(brief.stories)} 条资讯"
        label(d, (104, 445), headline, 102 if is_en else 112, ink_col, True, lang=lang)
        label(d, (111, 645), sub, 40 if is_en else 43, sub_col, lang=lang)
        d.line((110, 885, 1810, 885), fill=line_col, width=2)

    def frame(self, t, caption):
        if self._delegate is not None:
            return self._delegate.frame(t, caption)
        page = self.base.copy()
        planet = globe(t, dark=self.dark, accent=self.accent)
        page.paste(planet, (1180, 215), planet)
        if caption is not None:
            page.paste(caption, (0, 898), caption)
        return page


class SectionCardShot:
    """Clean 1.15s section interlude card (16:9)."""

    def __init__(
        self,
        brief,
        section_name: str,
        section_num: int,
        total_sections: int,
        story_count: int,
        lang: str = "zh",
        *,
        theme: str = "cyber",
    ):
        ch = channel_for_brief(brief)
        self.dark = theme == "cyber"
        self.color = (
            _section_cyber_color(section_name, ch.id)
            if self.dark
            else ch.palette[(section_num - 1) % len(ch.palette)]
        )
        self.base = (
            cyber_backdrop(self.color, (W, H)).copy()
            if self.dark
            else haze(self.color).copy()
        )
        d = ImageDraw.Draw(self.base)
        is_en = lang == "en"
        ink_col = CYBER_TEXT if self.dark else INK
        sub_col = CYBER_SUB if self.dark else SECOND
        line_col = (48, 66, 98) if self.dark else HAIR

        label(d, (110, 74), ch.label_en if is_en else ch.label_zh, 41, ink_col, True, lang=lang)
        display(d, (1810, 77), str(brief.date).replace("-", "."), 36, sub_col, anchor="rt")
        d.line((110, 145, 1810, 145), fill=line_col, width=2)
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
            fill=_dark_tint(self.color, 0.22, (12, 20, 38)) if self.dark else _soft_tint(self.color, 0.11),
            outline=self.color if self.dark else _soft_tint(self.color, 0.28),
            width=2,
        )
        d.text((132, 372), pill_text, font=face, fill="#ffffff" if self.dark else self.color, anchor="lm")
        disp_sec = localize_section(section_name, lang, channel=ch.id)
        paragraph(
            d,
            108,
            435,
            disp_sec if is_en else spaced_text(disp_sec),
            1600,
            150,
            100 if is_en else 106,
            ink_col,
            True,
            lang=lang,
        )
        sub = (
            f"{story_count} {'Story' if story_count == 1 else 'Stories'} in This Section"
            if is_en
            else f"本栏目共 {story_count} 条资讯"
        )
        label(d, (112, 622), sub, 38 if is_en else 40, sub_col, lang=lang)
        d.line((110, 885, 1810, 885), fill=line_col, width=2)

    def frame(self, t, caption):
        page = self.base.copy()
        d = ImageDraw.Draw(page)
        ease = 1 - (1 - min(1.0, t / 0.55)) ** 3
        rule_w = max(8, round(380 * ease))
        d.rounded_rectangle((112, 588, 112 + rule_w, 596), 4, fill=self.color)
        return page


class DigestShot:
    @staticmethod
    def caption_bitmap(value: str, lang: str = "zh", *, theme: str = "cyber", accent: str = "#38bdf8"):
        if theme == "cyber":
            return cyber_subtitle(value, lang=lang, accent=accent)
        return subtitle(value, lang=lang)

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
        sections_override: list[str] | None = None,
        theme: str = "cyber",
        fps: int = 30,
    ):
        ch = channel_for_brief(brief)
        self.brief, self.source, self.beat = brief, source, beat
        self.index, self.current, self.count = index, current, count
        self.lang = lang
        self.theme = theme
        self.dark = theme == "cyber"
        self.fps = fps
        self.secs = max(0.1, len(samples) / rate)
        self.color = (
            _section_cyber_color(source.section or getattr(story, "section", ""), ch.id)
            if self.dark
            else ch.palette[index % len(ch.palette)]
        )
        self.voice_energy = _voice_energy_curve(samples, rate, fps=fps)
        self.kind = beat.graphic
        if self.kind not in {
            "globe",
            "agenda",
            "evidence",
            "recap",
            "layers",
            "selector",
            "sound",
            "gauge",
            *LEADERBOARD_GRAPHICS,
        }:
            self.kind = "evidence" if source.evidence_image else "agenda"

        self.base = (
            cyber_backdrop(self.color, (W, H)).copy()
            if self.dark
            else haze(self.color).copy()
        )
        d = ImageDraw.Draw(self.base)
        is_en = lang == "en"
        ink_col = CYBER_TEXT if self.dark else INK
        sub_col = CYBER_SUB if self.dark else SECOND
        line_col = (48, 66, 98) if self.dark else HAIR

        self._icon_box = (98, 52, 146, 112)
        self._icon_bg = np.array(self.base.crop(self._icon_box), dtype=np.uint8)
        brand = ch.label_en if is_en else ch.label_zh
        brand_face = font(40, True, lang)
        label(d, (156, 61), brand, 40, ink_col, True, lang=lang)
        date_x = max(392, 156 + math.ceil(d.textlength(brand, font=brand_face)) + 26)
        display(d, (date_x, 68), str(brief.date).replace("-", "."), 31, sub_col)

        raw_sec = (
            (getattr(story, "section", "") or localize_section(source.section, lang, channel=ch.id))
            if is_en
            else (source.section or "要闻")
        )
        nav_active_sec = canonical_masthead_section(raw_sec, lang, channel=ch.id)
        story_section = nav_active_sec if is_en else raw_sec
        story_source = (
            (
                getattr(story, "source_label", "")
                or (source.source if not has_cjk(source.source) else (source.evidence_page or source.url).host)
            )
            if is_en
            else source.source
        )

        raw_sections = (
            list(dict.fromkeys(sections_override))
            if sections_override
            else list(dict.fromkeys(localize_section(s.section, lang, channel=ch.id) for s in brief.stories))
        )
        sections = list(
            dict.fromkeys(canonical_masthead_section(s, lang, channel=ch.id) for s in raw_sections if s)
        )[:5]

        is_daily = getattr(brief, "is_daily", bool(brief.digest_url))
        counter_x = max(578, date_x + 184)
        left_guard = max(720 if is_daily else 580, counter_x + (142 if is_daily else 20))
        if is_daily:
            display(d, (counter_x, 68), f"{index + 1:02}  /  {len(brief.stories):02}", 30, sub_col)

        # Strictly bounded top-right masthead navigation (never collides with brand/date/counter)
        nav_sz = 24 if is_en and len(sections) >= 4 else (26 if len(sections) >= 4 else 28)
        nav_gap = 18 if self.dark else (28 if len(sections) >= 4 else 44)
        short_map = {**ch.section_short}
        x = 1815
        for raw_name in reversed(sections):
            active = raw_name == nav_active_sec and self.kind != "agenda"
            disp_name = short_map.get(raw_name, raw_name)
            shown = disp_name if is_en else spaced_text(disp_name)
            face_nav = font(nav_sz, active or self.dark, lang)
            tw = math.ceil(d.textlength(shown, font=face_nav))
            pill_w = tw + (28 if self.dark else 0)
            if x - pill_w < left_guard:
                break
            if self.dark:
                d.rounded_rectangle(
                    (x - pill_w, 60, x, 104),
                    22,
                    fill=_dark_tint(self.color, 0.24, (14, 23, 42)) if active else (17, 26, 46),
                    outline=self.color if active else (45, 62, 94),
                    width=2 if active else 1,
                )
                d.text((x - pill_w // 2, 82), shown, font=face_nav, fill="#ffffff" if active else CYBER_SUB, anchor="mm")
            else:
                label(d, (x, 74), shown, nav_sz, self.color if active else sub_col, active, anchor="rt", lang=lang)
                if active:
                    d.rounded_rectangle((x - tw, 117, x, 122), 3, fill=self.color)
            x -= pill_w + nav_gap

        d.line((102, 134, 1818, 134), fill=line_col, width=2)
        d.line((102, 886, 1818, 886), fill=line_col, width=2)

        if self.kind not in ("agenda", "evidence", *LEADERBOARD_GRAPHICS):
            label(d, (110, 228), story_source if is_en else spaced_text(story_source), 38, self.color, True, lang=lang)
            title(d, 100, 325, beat.supertitle or story.headline, 900, 82 if is_en else 92, lang=lang, fill=ink_col)
            if self.kind not in ("globe", "sound", "gauge"):
                label(d, (110, 707), beat.note if is_en else spaced_text(beat.note), 36, sub_col, lang=lang)

        self._hi_boxes: list[tuple[int, int, int, int]] = []
        self._lb_renderer = None
        if self.kind in LEADERBOARD_GRAPHICS:
            import json

            from leaderboard_charts import LeaderboardPanelRenderer

            chart_map: dict = {}
            chart_path = Path(root) / "chart_data.json"
            if chart_path.is_file():
                try:
                    raw_charts = json.loads(chart_path.read_bytes())
                    if isinstance(raw_charts, dict):
                        chart_map = raw_charts
                except (OSError, ValueError):
                    chart_map = {}
            spec = chart_map.get(source.id) or {}
            self._lb_renderer = LeaderboardPanelRenderer(
                self.kind,
                spec,
                self.color,
                self.secs,
                reveal=beat.reveal,
            )
            self._fast_key = None
            self._fast_buf = None
            self._color_rgb = np.array(
                tuple(int(self.color[i : i + 2], 16) for i in (1, 3, 5)),
                dtype=np.uint8,
            )
            self._draw_headline_header(
                d,
                story_section=story_section,
                story_source=story_source,
                beat=beat,
                story=story,
                is_en=is_en,
                lang=lang,
                ink_col=ink_col,
            )
        elif self.kind == "evidence":
            host = (source.evidence_page or source.url).host
            narr_src = beat.spoken or (story.narration[0] if story.narration else "")
            if self.dark:
                if not is_en and not source.evidence_image and not source.evidence_text:
                    raise ValueError("证据镜头缺少来源截图")
                ev_path = (root / source.evidence_image) if (source.evidence_image and not (is_en and _is_cjk_heavy_evidence(source))) else None
                ev_text = (
                    _english_summary_points(narr_src, beat.supertitle or story.headline)
                    if (is_en and _is_cjk_heavy_evidence(source))
                    else (source.evidence_text or "")
                )
                self.plate, self._hi_boxes = cyber_evidence_plate(
                    ev_path,
                    ev_text,
                    beat.supertitle or story.headline,
                    story_source if (is_en and _is_cjk_heavy_evidence(source)) else (source.image_credit or story_source),
                    host,
                    self.color,
                    lang=lang,
                    portrait=False,
                    plate_h=456,
                    readable_crop=is_daily,
                )
            elif is_en and _is_cjk_heavy_evidence(source):
                brief_body = story.narration[0] if story.narration else story.headline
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
                    readable_crop=is_daily,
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
            if not is_en and source.supporting_image and source.related_urls:
                if self.dark:
                    self.supporting, _ = cyber_evidence_plate(
                        root / source.supporting_image,
                        source.supporting_text or source.evidence_text or "",
                        beat.supertitle or story.headline,
                        "日报转述" if brief.digest_url else story_source,
                        source.related_urls[0].host,
                        self.color,
                        lang=lang,
                        portrait=False,
                        plate_h=456,
                    )
                else:
                    self.supporting = evidence_plate(
                        root / source.supporting_image,
                        "日报转述" if brief.digest_url else story_source,
                        source.related_urls[0].host,
                        self.color,
                        lang=lang,
                    )

            self._draw_headline_header(
                d,
                story_section=story_section,
                story_source=story_source,
                beat=beat,
                story=story,
                is_en=is_en,
                lang=lang,
                ink_col=ink_col,
            )

        if self.kind == "agenda":
            title(d, 106, 188, "Today's Headlines" if is_en else "今日速览", 1200, 81, lang=lang, fill=ink_col)
        if self.kind == "sound":
            self.env = np.sqrt(
                np.mean(
                    np.square(samples[: len(samples) // 100 * 100].reshape(100, -1)),
                    axis=1,
                )
            )
            self.env /= max(0.001, np.percentile(self.env, 90))

    def _draw_headline_header(
        self,
        d,
        *,
        story_section: str,
        story_source: str,
        beat,
        story,
        is_en: bool,
        lang: str,
        ink_col,
    ) -> None:
        narr_src = beat.spoken or (story.narration[0] if story.narration else "")
        kicker = (
            f"{story_section}   /   {_strip_emoji(story_source)}"
            if self.dark
            else f"{story_section}   /   {story_source}"
        )
        kx = 106
        if self.dark:
            d.ellipse((106, 186, 120, 200), fill=self.color)
            kx = 132
        label(
            d,
            (kx, 176 if self.dark else 201),
            kicker if is_en else spaced_text(kicker),
            29 if is_en else 31,
            self.color,
            True,
            lang=lang,
        )
        metric = (beat.display_value or "").strip() or extract_metric_callout(narr_src, lang=lang)
        if metric:
            _draw_metric_pill(
                d,
                1814,
                168 if self.dark else 194,
                metric,
                self.color,
                size=26 if is_en else 28,
                lang=lang,
                dark=self.dark,
            )
        title(
            d,
            104,
            242 if self.dark else 272,
            beat.supertitle or story.headline,
            1700,
            64 if is_en else 72,
            lang=lang,
            max_height=96,
            fill=ink_col,
        )

    def _energy_at(self, t: float) -> float:
        idx = min(len(self.voice_energy) - 1, max(0, int(t * self.fps)))
        return float(self.voice_energy[idx])

    def _plate_xy(self) -> tuple[int, int]:
        return (180, 366) if self.dark else (225, 376)

    def _plate_with_highlights(self, secondary: bool, sweep: float) -> Image.Image:
        plate = self.supporting if secondary else self.plate
        if secondary or not self.dark or not self._hi_boxes or sweep <= 0.01:
            return plate
        over = plate.copy()
        g = ImageDraw.Draw(over)
        n = len(self._hi_boxes)
        for idx, (hx, hy, hw, hh) in enumerate(self._hi_boxes):
            local = min(1.0, max(0.0, (sweep * n) - idx))
            if local <= 0.02:
                continue
            ease = 1.0 - (1.0 - local) ** 3
            cur_w = max(8, round(hw * ease))
            g.rounded_rectangle(
                (hx, hy + hh - 6, hx + cur_w, hy + hh - 1),
                2,
                fill=_rgba(self.color, 215),
            )
        return over

    def _settled_page(self, secondary: bool, step_idx: int = 12) -> Image.Image:
        key = (secondary, step_idx)
        if key not in self.settled:
            page = self.base.copy()
            px, py = self._plate_xy()
            pw, ph = self.plate.size
            sh = shadow(pw + 50, ph + 44, dark=self.dark)
            page.paste(sh, (px - 22, py - 8), sh)
            plate = self._plate_with_highlights(secondary, step_idx / 12.0)
            page.paste(plate, (px, py), plate)
            self.settled[key] = page
        return self.settled[key]

    def frame(self, t, caption):
        page = self.base.copy()
        d = ImageDraw.Draw(page)
        b = self.beat
        e = 1 - (1 - min(1, t / 0.58)) ** 3
        dy = round(26 * (1 - e))
        sub_col = CYBER_SUB if self.dark else SECOND

        if self.kind == "globe":
            planet = globe(t, dark=self.dark, accent=self.color)
            page.paste(planet, (1110, 187 + dy), planet)
            display(d, (98, 566 + dy), b.display_value, 207, self.color)
            label(d, (506, 695 + dy), b.note, 38, sub_col)
            box = (1038, 339, 1789, 649)
            phase = int(t * 17) % 360
            d.arc(box, start=16, end=163, fill="#b8bff8", width=3)
            a = math.radians(20 + (phase % 130))
            x = 1413 + 375 * math.cos(a)
            y = 494 + 154 * math.sin(a)
            d.ellipse((x - 8, y - 8, x + 8, y + 8), fill=self.color)
        elif self.kind == "agenda":
            row_height = min(102, max(28, 538 // max(1, len(self.brief.stories))))
            for j, s in enumerate(self.brief.stories[:10]):
                y = 321 + j * row_height
                reveal = min(1, max(0, (t - j * 0.095) / 0.36))
                col = CYBER_TEXT if self.dark else tuple(int(243 + (c - 243) * reveal) for c in (23, 28, 38))
                display(d, (117, y + 11), f"{j + 1:02}", 32, self.color)
                label(d, (240, y + 9), s.section, 32, sub_col)
                paragraph(
                    d,
                    490 + round(24 * (1 - reveal)),
                    y,
                    spaced_text(s.topic),
                    1260,
                    79,
                    min(48, max(20, row_height - 27)),
                    col,
                    True,
                )
        elif self.kind == "layers":
            for j in range(3):
                phase = 2.3 * t + 0.65 * j
                y = 310 + 136 * j + round(8 * math.sin(phase))
                x = 1030 + 46 * j + round(28 * (1 - e))
                pts = [(x, y + 64), (x + 333, y), (x + 622, y + 54), (x + 295, y + 132)]
                d.polygon([(a, b_pt + 14) for a, b_pt in pts], fill=("#a4ceca", "#6ab4ac", "#347c76")[j])
                d.polygon(pts, fill=("#e0f3ee", "#afddd2", "#76c9b6")[j], outline="#75ada2", width=2)
                if j < len(b.examples):
                    label(d, (x + 315, y + 48), b.examples[j], 32, "#205953", True, anchor="mt")
            display(d, (1078, 753), b.display_value, 58, self.color)
        elif self.kind == "selector":
            for j, name in enumerate(b.examples or [self.source.source, b.display_value]):
                x = 1030 + round(29 * math.sin(t * 0.48 + j))
                y = 292 + j * 150 + dy
                fill = "#fff" if j else "#24242b"
                d.rounded_rectangle((x, y, x + 652, y + 115), 24, fill=fill, outline=HAIR, width=2)
                display(d, (x + 46, y + 32), name, 48, INK if j else "white")
                if j:
                    r = 10 + int(3 * math.sin(t * 2 + j))
                    d.ellipse(
                        (x + 569 - r, y + 56 - r, x + 569 + r, y + 56 + r),
                        fill=self.color if j == 1 + int(t / 2) % 2 else "#d9dce4",
                    )
            label(d, (1050, 746), "模型选择示意", 30, sub_col)
        elif self.kind == "sound":
            display(d, (98, 572 + dy), b.display_value, 151, self.color)
            label(d, (111, 758), b.note, 32, sub_col)
            for j in range(61):
                pos = j / 61
                env = self.env[int((pos * 0.65 + t / self.secs * 0.8) % 1 * 99)]
                amp = (60 + 120 * min(1, env)) * (0.29 + 0.71 * math.sin(pos * math.pi) ** 0.7)
                phase = pos * 6 + t * 1.3
                y = 525 + 65 * math.sin(phase) * math.sin(pos * math.pi)
                x = 995 + j * 13
                d.rounded_rectangle((x, y - amp, x + 7, y + amp), 3, fill=self.color if j % 3 else "#a7a3ef")
        elif self.kind == "gauge":
            value = float(b.display_value.strip("%"))
            box = (1150, 233, 1685, 768)
            d.arc(box, 135, 405, fill="#24324d" if self.dark else "#dae1f4", width=40)
            d.arc(box, 135, 135 + 270 * value / 100 * e, fill=self.color, width=40)
            display(d, (1418, 448 + dy), b.display_value, 115, self.color, anchor="mt")
            label(d, (1418, 610), b.note, 31, sub_col, anchor="mt")
        elif self.kind in LEADERBOARD_GRAPHICS and self._lb_renderer is not None:
            panel = self._lb_renderer.frame(t)
            page.paste(panel, (102, 348), panel)
        elif self.kind == "evidence":
            switch_t = self.secs * 0.56
            sweep_step = min(12, max(0, int(min(1.0, max(0.0, (t - 0.35) / max(1.2, self.secs * 0.55))) * 12)))
            px, py = self._plate_xy()
            pw, ph = self.plate.size
            if not dy and self.supporting is not None and switch_t <= t < switch_t + CROSSFADE_SECS:
                alpha = (t - switch_t) / CROSSFADE_SECS
                page = Image.blend(self._settled_page(False, 12), self._settled_page(True, 12), alpha)
                d = ImageDraw.Draw(page)
            else:
                secondary = self.supporting is not None and t >= switch_t
                if not dy:
                    page = self._settled_page(secondary, sweep_step).copy()
                    d = ImageDraw.Draw(page)
                else:
                    sh = shadow(pw + 50, ph + 44, dark=self.dark)
                    page.paste(sh, (px - 22, py - 8 + dy), sh)
                    plate = self._plate_with_highlights(secondary, sweep_step / 12.0)
                    page.paste(plate, (px, py + dy), plate)

        _draw_live_bars_pil(d, 106, 82, self._energy_at(t), t, self.color)
        if caption:
            page.paste(caption, (0, 902 if self.dark else 898), caption)
        progress = (self.current + min(1, t / max(0.1, self.secs))) / self.count
        d.rounded_rectangle(
            (102, 884, 102 + round(1716 * progress), 889), 2, fill=self.color
        )
        return page

    def frame_bytes(self, t, caption):
        """Fast RGB byte path avoiding redundant full-frame allocations during settled segments."""
        if (
            self.kind in LEADERBOARD_GRAPHICS
            and self._lb_renderer is not None
            and self._lb_renderer.is_settled(t)
        ):
            key = ("lb", id(caption) if caption is not None else 0)
            if self._fast_key != key:
                composed = self.base.copy()
                panel = self._lb_renderer.frame(t)
                composed.paste(panel, (102, 348), panel)
                if caption:
                    composed.paste(caption, (0, 902 if self.dark else 898), caption)
                self._fast_buf = np.array(composed, dtype=np.uint8)
                self._fast_key = key
            _paint_live_bars_buf(
                self._fast_buf,
                self._icon_bg,
                self._icon_box,
                106,
                82,
                self._energy_at(t),
                t,
                self._color_rgb,
            )
            progress = (self.current + min(1, t / max(0.1, self.secs))) / self.count
            bar_end = min(1818, 102 + max(1, round(1716 * progress)))
            self._fast_buf[884:890, 102:bar_end] = self._color_rgb
            return memoryview(self._fast_buf).cast("B")
        if self.kind == "evidence":
            e = 1 - (1 - min(1, t / 0.58)) ** 3
            dy = round(26 * (1 - e))
            switch_t = self.secs * 0.56
            in_crossfade = (
                self.supporting is not None and switch_t <= t < switch_t + CROSSFADE_SECS
            )
            if not dy and not in_crossfade:
                secondary = self.supporting is not None and t >= switch_t
                sweep_step = (
                    12
                    if secondary or not self.dark or not self._hi_boxes
                    else min(12, max(0, int(min(1.0, max(0.0, (t - 0.35) / max(1.2, self.secs * 0.55))) * 12)))
                )
                key = (secondary, sweep_step, id(caption) if caption is not None else 0)
                if self._fast_key != key:
                    composed = self._settled_page(secondary, sweep_step).copy()
                    if caption:
                        composed.paste(caption, (0, 902 if self.dark else 898), caption)
                    self._fast_buf = np.array(composed, dtype=np.uint8)
                    self._fast_key = key
                _paint_live_bars_buf(
                    self._fast_buf,
                    self._icon_bg,
                    self._icon_box,
                    106,
                    82,
                    self._energy_at(t),
                    t,
                    self._color_rgb,
                )
                progress = (self.current + min(1, t / max(0.1, self.secs))) / self.count
                bar_end = min(1818, 102 + max(1, round(1716 * progress)))
                self._fast_buf[884:890, 102:bar_end] = self._color_rgb
                return memoryview(self._fast_buf).cast("B")
        return self.frame(t, caption).tobytes()


def portrait_subtitle(text, lang="zh", *, theme: str = "cyber", accent: str = "#38bdf8"):
    """Render crisp bottom subtitles for 1080x1920 vertical video."""
    if theme == "cyber":
        return cyber_portrait_subtitle(text, lang=lang, accent=accent)
    layer = Image.new("RGBA", (PW, PORTRAIT_CAPTION_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    clean = _strip_emoji(text.strip() if lang == "en" else spaced_text(text))
    eff = "zh" if (lang == "en" and has_cjk(clean)) else lang
    face = font(44 if eff == "en" else 46, True, eff)
    width = PORTRAIT_RIGHT - PORTRAIT_LEFT - 32
    rows = wrap(d, clean, face, width)
    if len(rows) > 3:
        face = font(37 if eff == "en" else 39, True, eff)
        rows = wrap(d, clean, face, width)
    pitch = round(face.size * 1.38)
    start_y = max(14, (PORTRAIT_CAPTION_H - len(rows) * pitch) // 2)
    for j, row in enumerate(rows[:4]):
        d.text(((PORTRAIT_LEFT + PORTRAIT_RIGHT) / 2, start_y + j * pitch), row, font=face, fill=INK, anchor="mt")
    return layer


def portrait_evidence_plate(path, publisher, host, color, lang="zh", plate_h: int = 650):
    width = PORTRAIT_RIGHT - PORTRAIT_LEFT
    plate = Image.new("RGBA", (width, plate_h), (0, 0, 0, 0))
    g = ImageDraw.Draw(plate)
    g.rounded_rectangle((2, 2, width - 3, plate_h - 3), 26, fill="white", outline=HAIR, width=3)
    disp_pub = localize_credit(publisher, host, lang)
    label(g, (36, 28), disp_pub[:16], 28 if lang == "en" else 30, color, True, lang=lang)
    label(g, (width - 36, 30), host[:28], 25, SECOND, anchor="rt", lang=lang)
    g.line((30, 80, width - 30, 80), fill=HAIR, width=2)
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
        detail = ImageOps.contain(excerpt, (width - 70, img_h), Image.Resampling.LANCZOS)
        detail = _apply_edge_fade(detail, top=cropped_top, bottom=cropped_bottom, fade_px=36)
    plate.paste(detail, ((width - detail.width) // 2, 102 + (img_h - detail.height) // 2))
    return plate


class PortraitBookendShot:
    def __init__(self, brief, kind, lang="zh", *, theme: str = "cyber"):
        ch = channel_for_brief(brief)
        self.dark = theme == "cyber"
        self.accent = _cyber_accent(0, ch.id) if self.dark else ch.palette[0]
        self.base = (
            cyber_backdrop(self.accent, (PW, PH)).copy()
            if self.dark
            else haze(ch.palette[0], (PW, PH)).copy()
        )
        d = ImageDraw.Draw(self.base)
        is_en = lang == "en"
        ink_col = CYBER_TEXT if self.dark else INK
        sub_col = CYBER_SUB if self.dark else SECOND
        line_col = (48, 66, 98) if self.dark else HAIR

        label(d, (72, 110), ch.label_en if is_en else ch.label_zh, 44, ink_col, True, lang=lang)
        display(d, (PW - 72, 116), str(brief.date).replace("-", "."), 34, sub_col, anchor="rt")
        d.line((72, 186, PW - 72, 186), fill=line_col, width=2)
        label(
            d,
            (PW / 2, 290),
            "DAILY BRIEFING" if is_en else "每日播报",
            36 if is_en else 40,
            self.accent,
            True,
            anchor="mt",
            lang=lang,
        )
        if is_en:
            headline = ch.bookend_title_en if kind == "opening" else "End of Briefing"
            count_word = "Story" if len(brief.stories) == 1 else "Stories"
            sub = f"{brief.date.strftime('%b %d, %Y')}   /   {len(brief.stories)} {count_word}"
        else:
            headline = ch.bookend_title_zh if kind == "opening" else "本期播报完毕"
            sub = f"{brief.date.month} 月 {brief.date.day} 日   /   {len(brief.stories)} 条资讯"
        label(d, (PW / 2, 370), headline, 86 if is_en else 96, ink_col, True, anchor="mt", lang=lang)
        label(d, (PW / 2, 515), sub, 36 if is_en else 38, sub_col, anchor="mt", lang=lang)
        d.line((72, 1520, PW - 72, 1520), fill=line_col, width=2)

    def frame(self, t, caption):
        page = self.base.copy()
        planet = globe(t, size=560, dark=self.dark, accent=self.accent)
        page.paste(planet, ((PW - 560) // 2, 740), planet)
        if caption is not None:
            page.paste(caption, (0, 1548), caption)
        return page


class PortraitSectionCardShot:
    """Clean 1.15s section interlude card (9:16 portrait)."""

    def __init__(
        self,
        brief,
        section_name: str,
        section_num: int,
        total_sections: int,
        story_count: int,
        lang: str = "zh",
        *,
        theme: str = "cyber",
    ):
        ch = channel_for_brief(brief)
        self.dark = theme == "cyber"
        self.color = (
            _section_cyber_color(section_name, ch.id)
            if self.dark
            else ch.palette[(section_num - 1) % len(ch.palette)]
        )
        self.base = (
            cyber_backdrop(self.color, (PW, PH)).copy()
            if self.dark
            else haze(self.color, (PW, PH)).copy()
        )
        d = ImageDraw.Draw(self.base)
        is_en = lang == "en"
        ink_col = CYBER_TEXT if self.dark else INK
        sub_col = CYBER_SUB if self.dark else SECOND
        line_col = (48, 66, 98) if self.dark else HAIR

        label(d, (72, 110), ch.label_en if is_en else ch.label_zh, 44, ink_col, True, lang=lang)
        display(d, (PW - 72, 116), str(brief.date).replace("-", "."), 34, sub_col, anchor="rt")
        d.line((72, 186, PW - 72, 186), fill=line_col, width=2)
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
            fill=_dark_tint(self.color, 0.22, (12, 20, 38)) if self.dark else _soft_tint(self.color, 0.11),
            outline=self.color if self.dark else _soft_tint(self.color, 0.28),
            width=2,
        )
        d.text((PW / 2, 749), pill_text, font=face, fill="#ffffff" if self.dark else self.color, anchor="mm")
        disp_sec = localize_section(section_name, lang, channel=ch.id)
        paragraph(
            d,
            80,
            825,
            disp_sec if is_en else spaced_text(disp_sec),
            PW - 160,
            220,
            84 if is_en else 92,
            ink_col,
            True,
            center=True,
            lang=lang,
        )
        sub = (
            f"{story_count} {'Story' if story_count == 1 else 'Stories'} in This Section"
            if is_en
            else f"本栏目共 {story_count} 条资讯"
        )
        label(d, (PW / 2, 1070), sub, 36 if is_en else 38, sub_col, anchor="mt", lang=lang)
        d.line((72, 1520, PW - 72, 1520), fill=line_col, width=2)

    def frame(self, t, caption):
        page = self.base.copy()
        d = ImageDraw.Draw(page)
        ease = 1 - (1 - min(1.0, t / 0.55)) ** 3
        half_w = max(8, round(150 * ease))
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
        sections_override: list[str] | None = None,
        theme: str = "cyber",
        clip_kind: str = "story",
        story_entries: list[dict] | None = None,
        fps: int = 30,
    ):
        ch = channel_for_brief(brief)
        self.brief, self.source, self.beat = brief, source, beat
        self.index, self.current, self.count = index, current, count
        self.lang = lang
        self.theme = theme
        self.dark = theme == "cyber"
        self.fps = fps
        self.secs = max(0.1, len(samples) / rate)
        self.color = (
            _section_cyber_color(source.section or getattr(story, "section", ""), ch.id)
            if self.dark
            else ch.palette[index % len(ch.palette)]
        )
        self.voice_energy = _voice_energy_curve(samples, rate, fps=fps)
        self._divider_y = 1278
        self._plate_y = 616
        self._plate_h = 600
        self._toc_cards: list[dict] | None = None
        self._hi_boxes: list[tuple[int, int, int, int]] = []

        self.base = (
            cyber_backdrop(self.color, (PW, PH)).copy()
            if self.dark
            else haze(self.color, (PW, PH)).copy()
        )
        d = ImageDraw.Draw(self.base)
        is_en = lang == "en"
        ink_col = CYBER_TEXT if self.dark else INK
        sub_col = CYBER_SUB if self.dark else SECOND
        line_col = (48, 66, 98) if self.dark else HAIR

        self._icon_box = (66, 100, 114, 156)
        self._icon_bg = np.array(self.base.crop(self._icon_box), dtype=np.uint8)
        label(d, (124, 108), ch.label_en if is_en else ch.label_zh, 40, ink_col, True, lang=lang)

        # Vertical Full-Directory Opening Stack for Douyin (3 glowing cards + Zoom-Through into #01)
        if self.dark and clip_kind == "opening" and story_entries and len(story_entries) >= 2:
            date_tag = str(brief.date).replace("-", ".")
            display(d, (PORTRAIT_RIGHT, 114), date_tag, 32, sub_col, anchor="rt")
            d.line((PORTRAIT_LEFT, 184, PORTRAIT_RIGHT, 184), fill=line_col, width=2)
            kicker_toc = f"TODAY'S {len(story_entries)} TOP STORIES" if is_en else f"今日 {len(story_entries)} 条必看速览"
            label(d, (PORTRAIT_LEFT, 226), kicker_toc, 32, self.color, True, lang=lang)
            title_toc = "Quick Directory" if is_en else "全期看点导视"
            label(d, (PORTRAIT_LEFT, 282), title_toc, 62, CYBER_TEXT, True, lang=lang)
            d.line((PORTRAIT_LEFT, self._divider_y, PORTRAIT_RIGHT, self._divider_y), fill=line_col, width=2)

            cw = PORTRAIT_RIGHT - PORTRAIT_LEFT
            entries = story_entries[:4]
            ch_card = min(232, (840 - 24 * max(0, len(entries) - 1)) // len(entries))
            self._toc_cards = []
            for idx_e, item in enumerate(entries):
                scol = _section_cyber_color(item.get("section", ""), ch.id)
                cy = 396 + idx_e * (ch_card + 24)
                card_norm = self._build_portrait_toc_card(idx_e, item, cw, ch_card, scol, hot=False)
                card_hot = self._build_portrait_toc_card(idx_e, item, cw, ch_card, scol, hot=True)
                self._toc_cards.append({"x": PORTRAIT_LEFT, "y": cy, "w": cw, "h": ch_card, "norm": card_norm, "hot": card_hot})
            self.plate = None
            self.supporting = None
            self.settled = {}
            self._fast_key = None
            self._fast_buf = None
            self._color_rgb = np.array(
                tuple(int(self.color[i : i + 2], 16) for i in (1, 3, 5)),
                dtype=np.uint8,
            )
            return

        counter = f"{index + 1:02}  /  {len(brief.stories):02}"
        display(d, (PORTRAIT_RIGHT, 114), counter, 34, sub_col, anchor="rt")
        d.line((PORTRAIT_LEFT, 184, PORTRAIT_RIGHT, 184), fill=line_col, width=2)

        story_section = (
            (getattr(story, "section", "") or localize_section(source.section, lang, channel=ch.id))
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
        kicker = f"{story_section} / {_strip_emoji(story_source)}" if self.dark else f"{story_section} / {story_source}"
        pkx = PORTRAIT_LEFT
        if self.dark:
            d.ellipse((PORTRAIT_LEFT, 232, PORTRAIT_LEFT + 14, 246), fill=self.color)
            pkx = PORTRAIT_LEFT + 24
        paragraph(
            d,
            pkx,
            224,
            kicker,
            PORTRAIT_RIGHT - pkx - 250,
            64,
            28,
            self.color,
            True,
            lang=lang,
        )
        narr_src = beat.spoken or (story.narration[0] if story.narration else "")
        metric = (beat.display_value or "").strip() or extract_metric_callout(narr_src, lang=lang)
        if metric:
            _draw_metric_pill(d, PORTRAIT_RIGHT, 220, metric, self.color, size=24, lang=lang, dark=self.dark)
        headline_text = _strip_emoji(beat.supertitle or story.headline)
        paragraph(
            d,
            PORTRAIT_LEFT,
            304,
            headline_text if is_en else spaced_text(headline_text),
            PORTRAIT_RIGHT - PORTRAIT_LEFT,
            276,
            64 if is_en else 68,
            ink_col,
            True,
            balance=True,
            lang=lang,
        )
        d.line((PORTRAIT_LEFT, self._divider_y, PORTRAIT_RIGHT, self._divider_y), fill=line_col, width=2)
        self.plate = None
        self.supporting = None
        host = (source.evidence_page or source.url).host
        if self.dark:
            if source.evidence_image or source.evidence_text or (is_en and _is_cjk_heavy_evidence(source)):
                ev_path = (
                    (root / source.evidence_image)
                    if (source.evidence_image and not (is_en and _is_cjk_heavy_evidence(source)))
                    else None
                )
                ev_text = (
                    _english_summary_points(narr_src, headline_text)
                    if (is_en and _is_cjk_heavy_evidence(source))
                    else (source.evidence_text or "")
                )
                self.plate, self._hi_boxes = cyber_evidence_plate(
                    ev_path,
                    ev_text,
                    headline_text,
                    story_source if (is_en and _is_cjk_heavy_evidence(source)) else (source.image_credit or story_source),
                    host,
                    self.color,
                    lang=lang,
                    portrait=True,
                    plate_h=self._plate_h,
                )
        elif is_en and _is_cjk_heavy_evidence(source):
            brief_body = story.narration[0] if story.narration else story.headline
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

        if not is_en and source.supporting_image and source.related_urls:
            if self.dark:
                self.supporting, _ = cyber_evidence_plate(
                    root / source.supporting_image,
                    source.supporting_text or source.evidence_text or "",
                    headline_text,
                    "日报转述" if brief.digest_url else story_source,
                    source.related_urls[0].host,
                    self.color,
                    lang=lang,
                    portrait=True,
                    plate_h=self._plate_h,
                )
            else:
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

    def _build_portrait_toc_card(self, idx_e: int, item: dict, cw: int, ch_card: int, accent: str, *, hot: bool) -> Image.Image:
        im = Image.new("RGBA", (cw, ch_card), (0, 0, 0, 0))
        g = ImageDraw.Draw(im)
        g.rounded_rectangle(
            (2, 2, cw - 3, ch_card - 3),
            24,
            fill=(22, 36, 68, 246) if hot else (14, 23, 43, 224),
            outline=_rgba(accent, 255 if hot else 110),
            width=3 if hot else 2,
        )
        mmss = _format_mmss(item.get("start_sec", 0.0))
        sec_label = f"#{idx_e + 1:02d}  ·  {item.get('section', '要闻')}"
        label(g, (28, 24), sec_label[:22], 26, accent, True, lang=self.lang)
        tf = mono_font(22, True)
        tw = math.ceil(g.textlength(mmss, font=tf)) + 26
        g.rounded_rectangle((cw - tw - 24, 20, cw - 24, 60), 10, fill=_rgba(accent, 76) if hot else (28, 41, 68, 225))
        g.text((cw - tw // 2 - 24, 40), mmss, font=tf, fill="#ffffff" if hot else "#7dd3fc", anchor="mm")

        hl = _strip_emoji(item["headline"] if self.lang == "en" else spaced_text(item["headline"]))
        paragraph(g, 28, 78, hl, cw - 56, ch_card - 94, 42 if self.lang != "en" else 38, "#ffffff", True, balance=True, lang=self.lang)
        return im

    def _draw_headline_header(
        self,
        d,
        *,
        story_section: str,
        story_source: str,
        beat,
        story,
        is_en: bool,
        lang: str,
        ink_col,
    ) -> None:
        narr_src = beat.spoken or (story.narration[0] if story.narration else "")
        kicker = (
            f"{story_section}   /   {_strip_emoji(story_source)}"
            if self.dark
            else f"{story_section}   /   {story_source}"
        )
        kx = 106
        if self.dark:
            d.ellipse((106, 186, 120, 200), fill=self.color)
            kx = 132
        label(
            d,
            (kx, 176 if self.dark else 201),
            kicker if is_en else spaced_text(kicker),
            29 if is_en else 31,
            self.color,
            True,
            lang=lang,
        )
        metric = (beat.display_value or "").strip() or extract_metric_callout(narr_src, lang=lang)
        if metric:
            _draw_metric_pill(
                d,
                1814,
                168 if self.dark else 194,
                metric,
                self.color,
                size=26 if is_en else 28,
                lang=lang,
                dark=self.dark,
            )
        title(
            d,
            104,
            242 if self.dark else 272,
            beat.supertitle or story.headline,
            1700,
            64 if is_en else 72,
            lang=lang,
            max_height=96,
            fill=ink_col,
        )

    def _energy_at(self, t: float) -> float:
        idx = min(len(self.voice_energy) - 1, max(0, int(t * self.fps)))
        return float(self.voice_energy[idx])

    def _plate_with_highlights(self, secondary: bool, sweep: float) -> Image.Image:
        plate = self.supporting if secondary else self.plate
        if secondary or not self.dark or not self._hi_boxes or sweep <= 0.01:
            return plate
        over = plate.copy()
        g = ImageDraw.Draw(over)
        n = len(self._hi_boxes)
        for idx, (hx, hy, hw, hh) in enumerate(self._hi_boxes):
            local = min(1.0, max(0.0, (sweep * n) - idx))
            if local <= 0.02:
                continue
            ease = 1.0 - (1.0 - local) ** 3
            cur_w = max(8, round(hw * ease))
            g.rounded_rectangle((hx, hy + hh - 6, hx + cur_w, hy + hh - 1), 2, fill=_rgba(self.color, 215))
        return over

    def _settled_page(self, secondary: bool, step_idx: int = 12) -> Image.Image:
        key = (secondary, step_idx)
        if key not in self.settled:
            page = self.base.copy()
            sh = shadow(PORTRAIT_RIGHT - PORTRAIT_LEFT + 50, self._plate_h + 44, dark=self.dark)
            page.paste(sh, (PORTRAIT_LEFT - 25, self._plate_y - 7), sh)
            plate = self._plate_with_highlights(secondary, step_idx / 12.0)
            page.paste(plate, (PORTRAIT_LEFT, self._plate_y), plate)
            self.settled[key] = page
        return self.settled[key]

    def frame(self, t, caption):
        if self._toc_cards is not None:
            page = self.base.copy()
            zoom_dur = min(0.62, self.secs * 0.22)
            zoom_start = max(0.7, self.secs - zoom_dur)
            hot_idx = min(len(self._toc_cards) - 1, int(min(0.999, max(0.0, t / max(0.3, zoom_start))) * len(self._toc_cards)))
            if t >= zoom_start:
                hot_idx = 0
            for idx_c, c in enumerate(self._toc_cards):
                local = (t - idx_c * 0.14) / 0.36
                if local <= 0.0:
                    continue
                e = 1.0 - (1.0 - min(1.0, local)) ** 3
                dy = round(26 * (1.0 - e))
                im_c = c["hot"] if (t >= 0.45 and idx_c == hot_idx) else c["norm"]
                page.paste(im_c, (c["x"], c["y"] + dy), im_c)

            if t >= zoom_start:
                zp = min(1.0, (t - zoom_start) / max(0.05, zoom_dur))
                ease = 4 * zp * zp * zp if zp < 0.5 else 1 - ((-2 * zp + 2) ** 3) / 2
                c0 = self._toc_cards[0]
                cx, cy = c0["x"] + c0["w"] * 0.5, c0["y"] + c0["h"] * 0.5
                scale = 1.0 + ease * 1.45
                arr = np.asarray(page)
                M = np.array(
                    [
                        [scale, 0.0, (1.0 - scale) * cx],
                        [0.0, scale, (1.0 - scale) * cy + (PH * 0.38 - cy) * (ease * 0.35)],
                    ],
                    dtype=np.float32,
                )
                warped = cv2.warpAffine(arr, M, (PW, PH), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                page = Image.fromarray(warped)

            d = ImageDraw.Draw(page)
            _draw_live_bars_pil(d, 72, 128, self._energy_at(t), t, self.color)
            if caption:
                page.paste(caption, (0, PORTRAIT_CAPTION_Y), caption)
            progress = (self.current + min(1, t / max(0.1, self.secs))) / self.count
            d.rounded_rectangle(
                (PORTRAIT_LEFT, self._divider_y - 2, PORTRAIT_LEFT + round((PORTRAIT_RIGHT - PORTRAIT_LEFT) * progress), self._divider_y + 4),
                3,
                fill=self.color,
            )
            return page

        page = self.base.copy()
        d = ImageDraw.Draw(page)
        e = 1 - (1 - min(1, t / 0.58)) ** 3
        dy = round(26 * (1 - e))
        if self.plate is not None:
            switch_t = self.secs * 0.56
            sweep_step = min(12, max(0, int(min(1.0, max(0.0, (t - 0.35) / max(1.2, self.secs * 0.55))) * 12)))
            if not dy and self.supporting is not None and switch_t <= t < switch_t + CROSSFADE_SECS:
                alpha = (t - switch_t) / CROSSFADE_SECS
                page = Image.blend(self._settled_page(False, 12), self._settled_page(True, 12), alpha)
                d = ImageDraw.Draw(page)
            else:
                secondary = self.supporting is not None and t >= switch_t
                if not dy:
                    page = self._settled_page(secondary, sweep_step).copy()
                    d = ImageDraw.Draw(page)
                else:
                    sh = shadow(PORTRAIT_RIGHT - PORTRAIT_LEFT + 50, self._plate_h + 44, dark=self.dark)
                    page.paste(sh, (PORTRAIT_LEFT - 25, self._plate_y - 7 + dy), sh)
                    plate = self._plate_with_highlights(secondary, sweep_step / 12.0)
                    page.paste(plate, (PORTRAIT_LEFT, self._plate_y + dy), plate)
        _draw_live_bars_pil(d, 72, 128, self._energy_at(t), t, self.color)
        if caption:
            page.paste(caption, (0, PORTRAIT_CAPTION_Y), caption)
        progress = (self.current + min(1, t / max(0.1, self.secs))) / self.count
        d.rounded_rectangle(
            (PORTRAIT_LEFT, self._divider_y - 2, PORTRAIT_LEFT + round((PORTRAIT_RIGHT - PORTRAIT_LEFT) * progress), self._divider_y + 4),
            3,
            fill=self.color,
        )
        return page

    def frame_bytes(self, t, caption):
        if self._toc_cards is not None:
            return self.frame(t, caption).tobytes()
        e = 1 - (1 - min(1, t / 0.58)) ** 3
        dy = round(26 * (1 - e))
        switch_t = self.secs * 0.56
        in_crossfade = (
            self.supporting is not None and switch_t <= t < switch_t + CROSSFADE_SECS
        )
        if self.plate is not None and not dy and not in_crossfade:
            secondary = self.supporting is not None and t >= switch_t
            sweep_step = (
                12
                if secondary or not self.dark or not self._hi_boxes
                else min(12, max(0, int(min(1.0, max(0.0, (t - 0.35) / max(1.2, self.secs * 0.55))) * 12)))
            )
            key = (secondary, sweep_step, id(caption) if caption is not None else 0)
            if self._fast_key != key:
                composed = self._settled_page(secondary, sweep_step).copy()
                if caption:
                    composed.paste(caption, (0, PORTRAIT_CAPTION_Y), caption)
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
            bar_end = min(PORTRAIT_RIGHT, PORTRAIT_LEFT + max(1, round((PORTRAIT_RIGHT - PORTRAIT_LEFT) * progress)))
            self._fast_buf[self._divider_y - 2 : self._divider_y + 5, PORTRAIT_LEFT:bar_end] = self._color_rgb
            return memoryview(self._fast_buf).cast("B")
        return self.frame(t, caption).tobytes()


def render_cover_image(
    brief,
    script,
    *,
    portrait: bool = False,
    lang: str = "zh",
    theme: str = "cyber",
) -> Image.Image:
    """Compose a high-CTR independent cover (16:9 for Bilibili/YouTube, 9:16 3:4-safe for Douyin)."""
    ch = channel_for_brief(brief)
    is_en = lang == "en"
    accent = _cyber_accent(0, ch.id)
    size = (PW, PH) if portrait else (W, H)
    canvas = cyber_backdrop(accent, size).copy() if theme == "cyber" else haze(ch.palette[0], size).copy()
    dark = theme == "cyber"
    d = ImageDraw.Draw(canvas)
    ink_col = CYBER_TEXT if dark else INK
    sub_col = CYBER_SUB if dark else SECOND

    stories = list(zip(brief.stories, script.stories, strict=False))
    lead_src, lead_copy = stories[0]
    lead_title = _strip_emoji(lead_copy.headline if is_en else spaced_text(lead_copy.headline))
    lead_narr = lead_copy.narration[0] if lead_copy.narration else ""
    lead_metric = (
        (lead_copy.beats[0].display_value or "").strip() if lead_copy.beats else ""
    ) or extract_metric_callout(lead_narr, lang=lang)
    date_str = str(brief.date).replace("-", ".")
    total_n = len(stories)

    if portrait:
        # 9:16 cover keeping core hook inside y=360..1540 (safe for 3:4 Douyin profile grid!)
        brand_txt = f"{ch.label_en if is_en else ch.label_zh}  ·  {date_str}"
        bf = font(34, True, lang)
        bw = math.ceil(d.textlength(brand_txt, font=bf)) + 52
        d.rounded_rectangle(
            (72, 380, 72 + bw, 444),
            32,
            fill=_dark_tint(accent, 0.25, (14, 23, 43)) if dark else _soft_tint(ch.palette[0], 0.12),
            outline=accent if dark else ch.palette[0],
            width=2,
        )
        d.text((98, 412), brand_txt, font=bf, fill="#ffffff" if dark else ch.palette[0], anchor="lm")

        if lead_metric:
            _draw_metric_pill(d, PW - 72, 384, lead_metric, accent if dark else ch.palette[0], size=28, lang=lang, dark=dark)

        paragraph(
            d,
            72,
            492,
            lead_title,
            PW - 144,
            340,
            84 if is_en else 92,
            ink_col,
            True,
            balance=True,
            lang=lang,
        )
        d.rounded_rectangle((72, 868, 232, 878), 5, fill=accent if dark else ch.palette[0])

        # Secondary stories stack (#02, #03)
        for idx_s, (src_item, cp_item) in enumerate(stories[1:3], 2):
            cy = 928 + (idx_s - 2) * 214
            scol = _section_cyber_color(src_item.section, ch.id) if dark else ch.palette[idx_s % len(ch.palette)]
            d.rounded_rectangle(
                (72, cy, PW - 72, cy + 186),
                24,
                fill=(15, 25, 48) if dark else (255, 255, 255),
                outline=scol if dark else HAIR,
                width=2,
            )
            sec_s = (cp_item.section or localize_section(src_item.section, lang, channel=ch.id)) if is_en else (src_item.section or "看点")
            label(d, (104, cy + 24), f"#{idx_s:02d}  ·  {sec_s}", 26, scol, True, lang=lang)
            st_title = _strip_emoji(cp_item.headline if is_en else spaced_text(cp_item.headline))
            paragraph(d, 104, cy + 72, st_title, PW - 208, 96, 38 if is_en else 40, ink_col, True, lang=lang)
        return canvas

    # 16:9 Landscape Cover (Bilibili & YouTube)
    # Top brand & issue strip
    brand_txt = ch.label_en if is_en else ch.label_zh
    label(d, (104, 72), brand_txt, 44, ink_col, True, lang=lang)
    count_badge = f"{date_str}  ·  {total_n} STORIES" if is_en else f"{date_str}  ·  全期 {total_n} 条速览"
    cf = _hud_font(24, count_badge, True)
    cw_b = math.ceil(d.textlength(count_badge, font=cf)) + 44
    d.rounded_rectangle(
        (1816 - cw_b, 68, 1816, 122),
        27,
        fill=_dark_tint(accent, 0.25, (14, 23, 43)) if dark else _soft_tint(ch.palette[0], 0.12),
        outline=accent if dark else ch.palette[0],
        width=2,
    )
    d.text((1816 - cw_b // 2, 95), count_badge, font=cf, fill="#ffffff" if dark else ch.palette[0], anchor="mm")
    d.line((104, 152, 1816, 152), fill=(48, 66, 98) if dark else HAIR, width=2)

    # Left Hero Column: Lead Headline + Metric Pill
    lead_sec = (lead_copy.section or localize_section(lead_src.section, lang, channel=ch.id)) if is_en else (lead_src.section or "今日头条")
    kicker_txt = f"TOP STORY  //  {lead_sec.upper()}" if is_en else f"今日头条  ·  {lead_sec}"
    ckx = 104
    if dark:
        d.ellipse((104, 228, 120, 244), fill=accent)
        ckx = 134
    label(d, (ckx, 218), kicker_txt, 32, accent if dark else ch.palette[0], True, lang=lang)

    hero_w = 1010 if len(stories) >= 2 else 1640
    paragraph(
        d,
        100,
        292,
        lead_title,
        hero_w,
        390,
        92 if is_en else 104,
        ink_col,
        True,
        balance=True,
        lang=lang,
    )

    if lead_metric:
        mf = font(36, True, "zh" if has_cjk(lead_metric) else "en")
        mw = math.ceil(d.textlength(lead_metric, font=mf)) + 56
        d.rounded_rectangle(
            (104, 728, 104 + mw, 804),
            38,
            fill=_dark_tint(accent, 0.30, (14, 23, 43)) if dark else _soft_tint(ch.palette[0], 0.14),
            outline=accent if dark else ch.palette[0],
            width=3,
        )
        d.text((104 + mw // 2, 766), lead_metric, font=mf, fill="#ffffff" if dark else ch.palette[0], anchor="mm")
    else:
        d.rounded_rectangle((104, 742, 320, 754), 6, fill=accent if dark else ch.palette[0])

    src_foot = _strip_emoji(lead_copy.source_label or lead_src.source)
    label(d, (106, 846), f"Source: {src_foot}" if is_en else f"头条信源：{src_foot}", 28, sub_col, lang=lang)

    # Right Directory Preview Stack (#02..#04)
    if len(stories) >= 2:
        planet = globe(1.2, size=500, dark=dark, accent=accent)
        # Subtle background hologram globe behind right stack
        if dark:
            p_arr = np.array(planet, dtype=np.uint8)
            p_arr[..., 3] = np.uint8(p_arr[..., 3].astype(np.float32) * 0.24)
            planet_bg = Image.fromarray(p_arr)
            canvas.paste(planet_bg, (1320, 250), planet_bg)
            d = ImageDraw.Draw(canvas)

        preview_items = stories[1:4]
        rx0, rw = 1168, 648
        card_h = 192
        gap = 24
        start_y = 224 + max(0, (3 - len(preview_items)) * 90)
        for offset, (src_item, cp_item) in enumerate(preview_items, 2):
            cy = start_y + (offset - 2) * (card_h + gap)
            scol = _section_cyber_color(src_item.section, ch.id) if dark else ch.palette[offset % len(ch.palette)]
            d.rounded_rectangle(
                (rx0, cy, rx0 + rw, cy + card_h),
                22,
                fill=(14, 24, 46) if dark else (255, 255, 255),
                outline=scol if dark else HAIR,
                width=2,
            )
            d.rounded_rectangle((rx0 + 18, cy + 26, rx0 + 25, cy + card_h - 26), 3, fill=scol)
            sec_s = (cp_item.section or localize_section(src_item.section, lang, channel=ch.id)) if is_en else (src_item.section or "重点关注")
            label(d, (rx0 + 44, cy + 24), f"#{offset:02d}  ·  {sec_s[:18]}", 24, scol, True, lang=lang)
            m_sub = (
                (cp_item.beats[0].display_value or "").strip() if cp_item.beats else ""
            ) or extract_metric_callout(cp_item.narration[0] if cp_item.narration else "", lang=lang)
            if m_sub:
                _draw_metric_pill(d, rx0 + rw - 22, cy + 18, m_sub, scol, size=20, lang=lang, dark=dark)
            st_title = _strip_emoji(cp_item.headline if is_en else spaced_text(cp_item.headline))
            paragraph(d, rx0 + 44, cy + 72, st_title, rw - 72, 102, 33 if is_en else 36, ink_col, True, lang=lang)

    return canvas
