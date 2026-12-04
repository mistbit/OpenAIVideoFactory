"""1920×1080 editorial cards. Artwork is drawn locally, with optional source images."""

import math
import re
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont, ImageOps

W, H = 1920, 1080
PAPER, INK, TEXT = "#f5f3e9", "#142724", "#40554d"
PALETTES = [("#143f39", "#d7fa72"), ("#30283e", "#d9c2fa"), ("#442e26", "#ffc59d")]


def has_cjk(text: str) -> bool:
    return bool(text and re.search(r"[\u3400-\u9fff\u3000-\u303f\uff00-\uffef]", text))


def spaced_text(text: str) -> str:
    """Insert clean optical spacing between CJK characters and ASCII alphanumerics."""
    if not text:
        return ""
    s = re.sub(r"([\u3400-\u9fff])([A-Za-z0-9])", r"\1 \2", text)
    s = re.sub(r"([A-Za-z0-9])([\u3400-\u9fff])", r"\1 \2", s)
    return s


@lru_cache(maxsize=160)
def font(size, bold=False, lang="zh"):
    if lang == "en":
        return ImageFont.truetype("/System/Library/Fonts/HelveticaNeue.ttc", size, index=1 if bold else 0)
    return ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", size, index=2 if bold else 0)


def wrap(pen, text, face, width):
    rows, line = [], ""
    for token in re.findall(r"[A-Za-z0-9$]+(?:[.\-',:/%][A-Za-z0-9]+)*[%.,!?;:)'\"”’]*|.", text):
        if line and pen.textlength(line + token, font=face) > width:
            rows.append(line.rstrip())
            line = ""
        line = (line + token) if line else token.lstrip()
    return rows + ([line] if line else [])


def balanced_title(pen, text, face, width, rows):
    if len(rows) != 2:
        return rows
    candidates = []
    for pos in range(1, len(text)):
        left, right = text[:pos].rstrip(), text[pos:].lstrip()
        if not left or not right or right[0] in "，。、！？：）,.;:!?)]":
            continue
        if text[pos-1].isascii() and text[pos-1].isalnum() and text[pos].isascii() and text[pos].isalnum():
            continue
        a, b = pen.textlength(left, font=face), pen.textlength(right, font=face)
        if max(a, b) <= width:
            natural = right[0] in "与和在让可用" or text[pos-1].isspace() or text[pos].isspace()
            candidates.append((abs(a-b) - (face.size*1.5 if natural else 0), [left, right]))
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
