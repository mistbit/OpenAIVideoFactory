"""1920×1080 editorial cards. Artwork is drawn locally, with optional source images."""

import math
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

W, H = 1920, 1080
PAPER, INK, TEXT = "#f5f3e9", "#142724", "#40554d"
PALETTES = [("#143f39", "#d7fa72"), ("#30283e", "#d9c2fa"), ("#442e26", "#ffc59d")]

_AVENIR_TTC = Path("/System/Library/Fonts/Avenir Next.ttc")
_HELVETICA_TTC = Path("/System/Library/Fonts/HelveticaNeue.ttc")
_HIRAGINO_TTC = Path("/System/Library/Fonts/Hiragino Sans GB.ttc")
_HEITI_TTC = Path("/System/Library/Fonts/STHeiti Medium.ttc")
_MENLO_TTC = Path("/System/Library/Fonts/Menlo.ttc")
_DIN_ALT_TTF = Path("/System/Library/Fonts/Supplemental/DIN Alternate Bold.ttf")

_LINUX_ZH_FONTS: tuple[tuple[Path, int], ...] = (
    (Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"), 0),
    (Path("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc"), 0),
    (Path("/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf"), 0),
    (Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"), 0),
    (Path("/usr/share/fonts/truetype/wqy/wqy-microhei.ttc"), 0),
)
_LINUX_ZH_BOLD_FONTS: tuple[tuple[Path, int], ...] = (
    (Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"), 0),
    (Path("/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc"), 0),
    (Path("/usr/share/fonts/opentype/noto/NotoSansCJKsc-Bold.otf"), 0),
    *_LINUX_ZH_FONTS,
)
_LINUX_EN_FONTS: tuple[tuple[Path, int], ...] = (
    (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), 0),
    (Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"), 0),
    (Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"), 0),
    *_LINUX_ZH_FONTS,
)
_LINUX_EN_BOLD_FONTS: tuple[tuple[Path, int], ...] = (
    (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"), 0),
    (Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"), 0),
    (Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"), 0),
    *_LINUX_ZH_BOLD_FONTS,
)
_LINUX_MONO_FONTS: tuple[tuple[Path, int], ...] = (
    (Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"), 0),
    (Path("/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf"), 0),
    *_LINUX_EN_FONTS,
)


def _load_first_font(candidates: tuple[tuple[Path, int], ...], size: int):
    for path, index in candidates:
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size, index=index)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()

# Indivisible Chinese tech proper nouns and numeral-unit compounds so titles
# never tear brand names like "SK 海力士" -> "SK 海力 / 士" across lines.
_CJK_PROPER_TERMS = (
    "大语言模型|视觉语言模型|世界模型|草稿模型|推理模型|基础模型|开源模型|"
    "庞加莱猜想|投机采样|强化学习|思维链|多模态|智能体|上下文|注意力|"
    "海力士|台积电|英伟达|英特尔|特斯拉|擎天柱|马斯克|比亚迪|寒武纪|"
    "光刻机|半导体|机器人|灵巧手|无人机|折叠屏|固态电池|自动驾驶|"
    "字节跳动|阿里云|腾讯云|豆包|飞书|千问|混元|通义|智谱|百川|月之暗面"
)
_CJK_NUM_UNIT = (
    r"[近约超逾达破第]?"
    r"[零一二三四五六七八九十百千万亿两半点]+"
    r"(?:余|多)?"
    r"(?:个百分点|万台|万辆|万颗|万行|亿元|万元|美元|纳米|公里|毫安时|千瓦时|瓦时|词元|"
    r"[倍成轮篇款项条台颗家国年天秒代步%GMBT])"
)
_WRAP_TOKEN_RE = re.compile(
    rf"(?:[A-Za-z0-9$]+\s+)?(?:{_CJK_PROPER_TERMS})"
    rf"|{_CJK_NUM_UNIT}"
    r"|[A-Za-z0-9$]+(?:[.\-',:/%×+][A-Za-z0-9%×+]+)*[%.,!?;:)'\"”’×+]*"
    r"|.[\-㍿，。、！？：；）》」』”’%]*"
)


def has_cjk(text: str) -> bool:
    return bool(text and re.search(r"[\u3400-\u9fff\u3000-\u303f\uff00-\uffef]", text))


def spaced_text(text: str) -> str:
    """Insert clean optical spacing between CJK characters and ASCII alphanumerics."""
    if not text:
        return ""
    s = re.sub(r"([\u3400-\u9fff])([A-Za-z0-9])", r"\1 \2", text)
    s = re.sub(r"([A-Za-z0-9])([\u3400-\u9fff])", r"\1 \2", s)
    return s


@lru_cache(maxsize=240)
def font(size, bold=False, lang="zh"):
    if lang == "en":
        if _AVENIR_TTC.is_file():
            # Avenir Next: 0=Bold, 2=Demi Bold, 5=Medium
            try:
                return ImageFont.truetype(str(_AVENIR_TTC), size, index=0 if bold else 5)
            except OSError:
                pass
        if _HELVETICA_TTC.is_file():
            try:
                return ImageFont.truetype(str(_HELVETICA_TTC), size, index=1 if bold else 0)
            except OSError:
                pass
        return _load_first_font(_LINUX_EN_BOLD_FONTS if bold else _LINUX_EN_FONTS, size)
    if not bold and _HEITI_TTC.is_file() and size <= 24:
        try:
            return ImageFont.truetype(str(_HEITI_TTC), size, index=1)
        except OSError:
            pass
    if _HIRAGINO_TTC.is_file():
        try:
            return ImageFont.truetype(str(_HIRAGINO_TTC), size, index=2 if bold else 0)
        except OSError:
            pass
    return _load_first_font(_LINUX_ZH_BOLD_FONTS if bold else _LINUX_ZH_FONTS, size)


@lru_cache(maxsize=128)
def mono_font(size, bold=True):
    if _MENLO_TTC.is_file():
        try:
            return ImageFont.truetype(str(_MENLO_TTC), size, index=1 if bold else 0)
        except OSError:
            pass
    en_face = font(size, bold=bold, lang="en")
    if getattr(en_face, "path", None):
        return en_face
    return _load_first_font(_LINUX_MONO_FONTS, size)


@lru_cache(maxsize=128)
def metric_font(size):
    if _DIN_ALT_TTF.is_file():
        try:
            return ImageFont.truetype(str(_DIN_ALT_TTF), size)
        except OSError:
            pass
    return font(size, bold=True, lang="en")


def tokenize_for_wrap(text: str) -> list[str]:
    if not text:
        return []
    return _WRAP_TOKEN_RE.findall(text)


def wrap(pen, text, face, width):
    rows, line = [], ""
    for token in tokenize_for_wrap(text):
        if line and pen.textlength(line + token, font=face) > width:
            if not line.strip() and len(token) > 1:
                # Fallback character split only if a single gigantic token exceeds line width.
                for ch in token:
                    if line and pen.textlength(line + ch, font=face) > width:
                        rows.append(line.rstrip())
                        line = ""
                    line = (line + ch) if line else ch.lstrip()
                continue
            rows.append(line.rstrip())
            line = ""
        line = (line + token) if line else token.lstrip()
    return rows + ([line] if line else [])


def balanced_title(pen, text, face, width, rows):
    if len(rows) != 2:
        return rows
    tokens = tokenize_for_wrap(text)
    if len(tokens) < 2:
        return rows
    candidates = []
    pos = 0
    for idx in range(1, len(tokens)):
        pos += len(tokens[idx - 1])
        left, right = text[:pos].rstrip(), text[pos:].lstrip()
        if not left or not right or right[0] in "，。、！？：）,.;:!?)]":
            continue
        if text[pos - 1].isascii() and text[pos - 1].isalnum() and text[pos].isascii() and text[pos].isalnum():
            continue
        a, b = pen.textlength(left, font=face), pen.textlength(right, font=face)
        if max(a, b) <= width:
            natural = right[0] in "与和在让可用向把为对将" or text[pos - 1].isspace() or text[pos].isspace()
            candidates.append((abs(a - b) - (face.size * 1.5 if natural else 0), [left, right]))
    return min(candidates, key=lambda candidate: candidate[0])[1] if candidates else rows


def paragraph(pen, x, y, text, width, height, size, color, bold=False, center=False, balance=False, lang="zh"):
    effective_lang = "zh" if (lang == "en" and has_cjk(text)) else lang
    for px in range(size, 15, -2):
        face = font(px, bold, effective_lang)
        rows = wrap(pen, text, face, width)
        pitch = round(px * 1.28)
        if len(rows) * pitch <= height and all(pen.textlength(r, font=face) <= width for r in rows):
            break
    if balance:
        rows = balanced_title(pen, text, face, width, rows)
    for i, row in enumerate(rows):
        left = x + (width - pen.textlength(row, font=face)) / 2 if center else x
        pen.text((left, y + i * pitch), row, font=face, fill=color, anchor="lt")


def waveform(d, bounds, color, phase=0):
    x, y, width, height = bounds
    count = 41
    for i in range(count):
        p = i / (count - 1)
        env = .10 + .90 * math.sin(math.pi * p) ** 1.3
        v = (.12 + .88 * abs(math.sin(i * .37 + phase) * math.cos(i * .13 + .7))) * env
        dx, amp = x + p * width, 3 + v * height / 2
        d.rounded_rectangle((dx - 3, y - amp, dx + 3, y + amp), radius=3, fill=color)


def picture(source, copy, dark, accent, assets):
    size = (756, 540)
    panel = Image.new("RGB", size, dark)
    d = ImageDraw.Draw(panel)
    if source.image:
        with Image.open(assets / source.image) as original:
            img = ImageOps.contain(ImageOps.exif_transpose(original).convert("RGB"), (716, 500))
            panel.paste(img, ((756 - img.width) // 2, (540 - img.height) // 2))
        return panel
    d.text((38, 32), "要点" if source.visual == "facts" else "功能示意", font=font(23), fill="#ffffff", anchor="lt")
    mid = 378
    if source.visual == "speech":
        for y, label, phase in [(163, "语音输入", .3), (374, "翻译输出", 1.8)]:
            d.text((48, y-13), label, font=font(26), fill=accent, anchor="lt")
            waveform(d, (208, y, 480, 165), accent, phase)
        d.line((45, 270, 711, 270), fill="#63877a", width=2)
    elif source.visual == "watch":
        d.rounded_rectangle((294, -60, 462, 606), radius=50, fill=accent)
        d.rounded_rectangle((218, 108, 538, 429), radius=72, fill="#e7e1dc")
        d.rounded_rectangle((229, 119, 527, 418), radius=65, fill="#19161f")
        d.rounded_rectangle((538, 191, 550, 247), radius=6, fill="#d4d0cc")
        waveform(d, (270, 242, 216, 147), accent, .7)
        d.text((mid, 324), "语音对话", font=font(28, True), anchor="mt", fill="white")
    elif source.visual == "timeline":
        for i in range(13):
            x = 58 + i * 53
            d.line((x, 130, x, 142 if i % 3 else 154), fill=accent, width=2)
        for y, start, end, label in [(187, 58, 478, "说话人 A"), (296, 308, 691, "说话人 B")]:
            d.rounded_rectangle((start, y, end, y+82), radius=12, fill=accent)
            d.text((start+18, y+27), label, font=font(25, True), fill=dark, anchor="lt")
            waveform(d, (start+157, y+41, end-start-182, 54), dark, 1)
        d.line((186, 414, 646, 414), fill=accent, width=3)
        d.text((186, 439), "字幕随时间戳对齐", font=font(26), fill=accent, anchor="lt")
    else:
        for j, fact in enumerate(copy.highlights):
            y = 105 + 128*j
            d.ellipse((43,y+13,56,y+26),fill=accent)
            paragraph(d, 79, y, fact, 625, 100, 37, "white", True)
    return panel


def card(brief, n, copy, root):
    source = brief.stories[n]
    dark, accent = PALETTES[n % len(PALETTES)]
    img = Image.new("RGB", (W,H), PAPER)
    d = ImageDraw.Draw(img)
    d.rectangle((0,0,W,15), fill=dark)
    for i, h in enumerate([23,42,31]):
        d.rounded_rectangle((80+i*15,82-h//2,88+i*15,82+h//2), radius=4, fill=dark)
    d.text((146,58), "AI 日报", font=font(49,True), fill=INK, anchor="lt")
    d.text((1840,64), brief.date.strftime("%Y  /  %m  /  %d"), font=font(34), fill=TEXT, anchor="rt")
    d.line((80,146,1840,146), fill="#b5c0b2", width=2)
    d.text((82,207), f"{n+1:02d}   /   {len(brief.stories):02d}", font=font(32,True), fill=dark, anchor="lt")
    paragraph(d, 78, 287, copy.headline, 925, 247, 90, INK, True, balance=True)
    paragraph(d, 82, 568, copy.deck, 893, 147, 42, TEXT)
    d.rounded_rectangle((82,751,155,791), radius=4, fill=dark)
    d.text((119,772), "来源", font=font(23,True), anchor="mm", fill=PAPER)
    paragraph(d, 174, 753, f"{source.source}  ·  {source.url.host}", 833, 59, 29, TEXT)
    img.paste(picture(source, copy, dark, accent, root), (1084,226))
    d.rectangle((0,850,W,H), fill=INK)
    return img


def caption_frame(base, line, progress, accent):
    img = base.copy()
    d = ImageDraw.Draw(img)
    d.rectangle((0,850,round(W*progress),855), fill=accent)
    paragraph(d, 105, 901, line, W-210, 145, 52, "#ffffff", center=True)
    return img
