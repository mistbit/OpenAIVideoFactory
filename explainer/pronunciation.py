"""Automatic Mandarin pronunciation normalization for TTS while keeping display subtitles crisp."""

from __future__ import annotations

import re
from collections.abc import Mapping

_DIGITS = ("零", "一", "二", "三", "四", "五", "六", "七", "八", "九")
_UNITS = ("", "十", "百", "千")
_BIG_UNITS = ("", "万", "亿")

_DECIMAL_RE = re.compile(r"(?<![\d.])(\d+)\.(\d+)(?![\d.])")
_PERCENT_RE = re.compile(r"(?<![\d.])(\d+)(?:\.(\d+))?%")
_CJK_BOUNDARY_SPACE_RE = re.compile(
    r"(?<=[\u4e00-\u9fff，。！？：；、“”‘’（）【】《》])\s+(?=[\u4e00-\u9fff])"
)
_ASCII_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]+")


def int_to_chinese(num_str: str) -> str:
    """Convert a non-negative integer string into natural Mandarin reading."""
    clean = num_str.strip()
    if not clean or not clean.isdigit():
        return num_str
    value = int(clean)
    if value == 0:
        return "零"
    if value >= 10**12:
        return "".join(_DIGITS[int(ch)] for ch in clean)

    groups: list[int] = []
    n = value
    while n > 0:
        groups.append(n % 10000)
        n //= 10000

    parts: list[str] = []
    need_zero = False
    for g_idx in range(len(groups) - 1, -1, -1):
        group = groups[g_idx]
        if group == 0:
            if parts:
                need_zero = True
            continue
        if need_zero or (parts and group < 1000):
            if not parts[-1].endswith("零"):
                parts.append("零")
        need_zero = False

        seg_parts: list[str] = []
        zero_flag = False
        digits = [int(d) for d in f"{group:04d}"]
        leading_seen = False
        for pos, d in enumerate(digits):
            unit_pos = 3 - pos
            if d == 0:
                if leading_seen:
                    zero_flag = True
                continue
            leading_seen = True
            if zero_flag:
                seg_parts.append("零")
                zero_flag = False
            # Colloquial '十' instead of '一十' only at the top of the whole number (e.g. 12 -> 十二, 112 -> 一百一十二).
            if not (
                d == 1
                and unit_pos == 1
                and g_idx == len(groups) - 1
                and group < 20
            ):
                seg_parts.append(_DIGITS[d])
            seg_parts.append(_UNITS[unit_pos])
        parts.append("".join(seg_parts) + _BIG_UNITS[g_idx])

    return "".join(parts) or "零"


def frac_to_chinese(frac_str: str) -> str:
    """Read fractional digits individually so e.g. '.11' becomes '点一一' rather than '点十一'."""
    if not frac_str.isdigit():
        return frac_str
    return "".join(_DIGITS[int(ch)] for ch in frac_str)


def decimal_to_chinese(int_part: str, frac_part: str) -> str:
    """Format an `a.b` decimal string into Mandarin speech."""
    return f"{int_to_chinese(int_part)}点{frac_to_chinese(frac_part)}"


def _apply_glossary(text: str, glossary: Mapping[str, str]) -> str:
    if not glossary:
        return text
    result = text
    for raw_key in sorted(glossary, key=len, reverse=True):
        key = raw_key.strip()
        val = str(glossary[raw_key]).strip()
        if not key or not val or key == val:
            continue
        if _ASCII_TOKEN_RE.fullmatch(key):
            pattern = rf"(?<![A-Za-z0-9_]){re.escape(key)}(?![A-Za-z0-9_])"
        else:
            pattern = re.escape(key)
        result = re.sub(pattern, lambda _m, v=val: v, result)
    return result


def normalize_spoken_text(
    display_text: str,
    pronunciation_map: Mapping[str, str] | None = None,
) -> str:
    """Convert decimals, percentages, and custom glossary terms into natural TTS text."""
    text = display_text.strip()
    if not text:
        return ""

    if pronunciation_map:
        text = _apply_glossary(text, pronunciation_map)

    changed = False

    def _replace_percent(match: re.Match[str]) -> str:
        nonlocal changed
        changed = True
        whole, frac = match.group(1), match.group(2)
        if frac is not None:
            return f"百分之{decimal_to_chinese(whole, frac)}"
        return f"百分之{int_to_chinese(whole)}"

    def _replace_decimal(match: re.Match[str]) -> str:
        nonlocal changed
        changed = True
        return decimal_to_chinese(match.group(1), match.group(2))

    text = _PERCENT_RE.sub(_replace_percent, text)
    text = _DECIMAL_RE.sub(_replace_decimal, text)
    if changed or pronunciation_map:
        text = _CJK_BOUNDARY_SPACE_RE.sub("", text)
    return text


def resolve_spoken_text(
    display_text: str,
    explicit_spoken: str | None = None,
    pronunciation_map: Mapping[str, str] | None = None,
) -> tuple[str, str]:
    """Return `(spoken_text, source)` where explicit `spoken` always overrides automatic rules.

    `source` is one of `'explicit'`, `'auto'`, or `'same'`.
    """
    if explicit_spoken is not None and explicit_spoken.strip():
        return explicit_spoken.strip(), "explicit"
    auto = normalize_spoken_text(display_text, pronunciation_map=pronunciation_map)
    if auto != display_text.strip():
        return auto, "auto"
    return display_text.strip(), "same"
