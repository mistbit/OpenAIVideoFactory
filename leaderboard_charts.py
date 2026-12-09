"""Animated 16:9 dark-cyber data visualization panels for LLM leaderboard videos."""

from __future__ import annotations

import math
import re
from typing import Any

from PIL import Image, ImageColor, ImageDraw

from artwork import font, has_cjk, metric_font, spaced_text, wrap
from paper import display, label

PANEL_W = 1716
PANEL_H = 512

CYBER_TEXT = "#f8fafc"
CYBER_SUB = "#94a3b8"
CYBER_DIM = "#64748b"
CYBER_CARD = (14, 23, 43)

GOLD = "#fbbf24"
SILVER = "#cbd5e1"
BRONZE = "#fb923c"
MINT = "#34d399"
ROSE = "#fb7185"
SKY = "#38bdf8"
VIOLET = "#a78bfa"

_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]+")


def _clean_text(text: str) -> str:
    return _EMOJI_RE.sub("", text or "").strip()


def _rgba(hex_color: str, alpha: int) -> tuple[int, int, int, int]:
    r, g, b = ImageColor.getrgb(hex_color)
    return (r, g, b, alpha)


def _dark_tint(
    hex_color: str,
    amount: float = 0.22,
    base: tuple[int, int, int] = CYBER_CARD,
) -> tuple[int, int, int]:
    r, g, b = ImageColor.getrgb(hex_color)
    return (
        round(base[0] * (1 - amount) + r * amount),
        round(base[1] * (1 - amount) + g * amount),
        round(base[2] * (1 - amount) + b * amount),
    )


def _truncate_px(pen: ImageDraw.ImageDraw, text: str, face: Any, max_px: int) -> str:
    if max_px <= 16 or pen.textlength(text, font=face) <= max_px:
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


def _ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def _parse_stage_index(reveal: str) -> int:
    m = re.search(r"step:(\d+)", reveal or "")
    return int(m.group(1)) if m else 0


def _badge_colors(badge: str, accent: str) -> tuple[tuple[int, int, int], str, str]:
    txt = badge.strip()
    if txt.startswith("+") or "飙升" in txt or "新" == txt or txt == "NEW":
        col = MINT if txt.startswith("+") else SKY
        return _dark_tint(col, 0.25, (12, 22, 42)), col, col
    if txt.startswith("-"):
        return _dark_tint(ROSE, 0.24, (12, 22, 42)), ROSE, ROSE
    if "开源" in txt or "OPEN" in txt.upper():
        return _dark_tint(MINT, 0.22, (12, 22, 42)), MINT, MINT
    return _dark_tint(accent, 0.20, (12, 22, 42)), accent, CYBER_TEXT


def _draw_pill(
    d: ImageDraw.ImageDraw,
    right_x: int,
    cy: int,
    text: str,
    fill: tuple[int, int, int],
    outline: str,
    text_col: str,
    *,
    size: int = 19,
    height: int = 30,
    pad_x: int = 16,
) -> int:
    clean = _clean_text(text)
    if not clean:
        return right_x
    eff_lang = "zh" if has_cjk(clean) else "en"
    face = font(size, True, eff_lang)
    tw = math.ceil(d.textlength(clean, font=face))
    pw = tw + pad_x * 2
    x0 = right_x - pw
    y0 = cy - height // 2
    d.rounded_rectangle((x0, y0, right_x, y0 + height), height // 2, fill=fill, outline=outline, width=1)
    d.text((x0 + pw // 2, cy), clean, font=face, fill=text_col, anchor="mm")
    return x0


def _num_or_zh_font(size: int, text: str) -> Any:
    """Use CJK bold font whenever numeric/metric text includes Chinese glyphs to avoid DIN tofu boxes."""
    if has_cjk(text):
        return font(size, True, "zh")
    return metric_font(size)


def _draw_rank_badge(
    d: ImageDraw.ImageDraw,
    x0: int,
    y0: int,
    rank: int,
    accent: str,
    *,
    w: int = 44,
    h: int = 32,
) -> None:
    if rank == 1:
        fill, out, fg = GOLD, GOLD, "#0f172a"
    elif rank == 2:
        fill, out, fg = SILVER, SILVER, "#0f172a"
    elif rank == 3:
        fill, out, fg = BRONZE, BRONZE, "#0f172a"
    else:
        fill, out, fg = _dark_tint(accent, 0.14, (18, 28, 52)), "#3b4f75", CYBER_TEXT
    d.rounded_rectangle((x0, y0, x0 + w, y0 + h), 9, fill=fill, outline=out, width=1)
    d.text((x0 + w // 2, y0 + h // 2 + 1), f"{rank:02d}", font=metric_font(20), fill=fg, anchor="mm")


class LeaderboardPanelRenderer:
    """Pre-renders static panel chrome and renders smooth 30fps chart overlays."""

    def __init__(
        self,
        kind: str,
        spec: dict[str, Any] | None,
        accent: str = SKY,
        secs: float = 4.0,
        *,
        reveal: str = "",
    ) -> None:
        self.kind = kind
        self.spec = dict(spec or {})
        self.accent = accent or SKY
        self.secs = max(0.2, float(secs))
        self.stage_index = _parse_stage_index(reveal)
        self._settled_frame: Image.Image | None = None
        self._base = Image.new("RGBA", (PANEL_W, PANEL_H), (0, 0, 0, 0))
        self._prepare_static()

    def is_settled(self, t: float) -> bool:
        if self.kind == "scatter_quad":
            # Scatter plot retains a subtle pulsing halo around spotlight points
            return False
        if self.stage_index > 0 and self.kind in {"rank_bars", "takeaway_grid"}:
            return t >= 0.45
        return t >= 1.55

    def _prepare_static(self) -> None:
        if self.kind == "rank_bars":
            self._prepare_rank_bars()
        elif self.kind == "split_pk":
            self._prepare_split_pk()
        elif self.kind == "scatter_quad":
            self._prepare_scatter_quad()
        elif self.kind == "takeaway_grid":
            self._prepare_takeaway_grid()

    def frame(self, t: float) -> Image.Image:
        if self._settled_frame is not None and self.is_settled(t):
            return self._settled_frame
        if self.kind == "rank_bars":
            img = self._frame_rank_bars(t)
        elif self.kind == "split_pk":
            img = self._frame_split_pk(t)
        elif self.kind == "scatter_quad":
            img = self._frame_scatter_quad(t)
        elif self.kind == "takeaway_grid":
            img = self._frame_takeaway_grid(t)
        else:
            img = self._base.copy()
        if self.is_settled(t) and self._settled_frame is None:
            self._settled_frame = img
        return img

    # ------------------------------------------------------------------
    # 1. Animated Horizontal Bar Chart + Side Cards
    # ------------------------------------------------------------------
    def _prepare_rank_bars(self) -> None:
        d = ImageDraw.Draw(self._base)
        side_cards = self.spec.get("side_cards") or []
        has_side = bool(side_cards)
        left_w = 1120 if has_side else PANEL_W
        self._rb_left_w = left_w

        d.rounded_rectangle(
            (0, 0, left_w - 1, PANEL_H - 1),
            22,
            fill=(11, 19, 36, 232),
            outline=(48, 66, 98, 220),
            width=2,
        )
        sub = _clean_text(str(self.spec.get("subtitle") or "实时排行"))
        unit_lbl = _clean_text(str(self.spec.get("unit_label") or ""))
        label(d, (28, 20), spaced_text(sub), 23, CYBER_TEXT, True, lang="zh")
        if unit_lbl:
            label(d, (left_w - 28, 23), spaced_text(unit_lbl), 19, CYBER_SUB, False, anchor="rt", lang="zh")
        d.line((24, 58, left_w - 24, 58), fill=(40, 56, 84, 210), width=1)

        footer = _clean_text(str(self.spec.get("footer_note") or ""))
        if footer:
            ft_face = font(17, False, "zh")
            ft_txt = _truncate_px(d, spaced_text(footer), ft_face, left_w - 56)
            d.text((28, PANEL_H - 22), ft_txt, font=ft_face, fill=CYBER_DIM, anchor="lm")

        if has_side:
            rx = 1148
            rw = PANEL_W - rx
            cards = side_cards[:3]
            gap = 18
            ch = (PANEL_H - gap * (len(cards) - 1)) // len(cards)
            for idx, card in enumerate(cards):
                cy = idx * (ch + gap)
                c_acc = str(card.get("accent") or self.accent)
                d.rounded_rectangle(
                    (rx, cy, rx + rw - 1, cy + ch - 1),
                    20,
                    fill=(13, 22, 41, 234),
                    outline=_rgba(c_acc, 130),
                    width=2,
                )
                d.rounded_rectangle((rx + 18, cy + 20, rx + 24, cy + ch - 20), 3, fill=c_acc)
                c_title = _clean_text(str(card.get("title") or ""))
                label(d, (rx + 38, cy + 18), spaced_text(c_title), 21, c_acc, True, lang="zh")
                c_kind = card.get("kind") or "stat"
                if c_kind == "stat":
                    val_txt = _clean_text(str(card.get("value") or ""))
                    sub_txt = _clean_text(str(card.get("subtitle") or ""))
                    display(d, (rx + 38, cy + 52), val_txt, 54, CYBER_TEXT)
                    if sub_txt:
                        sub_face = font(20, False, "zh")
                        s_fit = _truncate_px(d, spaced_text(sub_txt), sub_face, rw - 60)
                        d.text((rx + 38, cy + ch - 28), s_fit, font=sub_face, fill=CYBER_SUB, anchor="lm")
                    pct = card.get("progress")
                    if isinstance(pct, (int, float)):
                        bx0, bx1 = rx + 250, rx + rw - 28
                        if bx1 - bx0 >= 120:
                            by = cy + 78
                            d.rounded_rectangle((bx0, by, bx1, by + 14), 7, fill=(24, 36, 62))
                            fill_w = max(12, round((bx1 - bx0) * max(0.0, min(1.0, float(pct)))))
                            d.rounded_rectangle((bx0, by, bx0 + fill_w, by + 14), 7, fill=c_acc)
                elif c_kind == "mini_list":
                    items = card.get("items") or []
                    row_start = cy + 56
                    avail = max(80, ch - 68)
                    step = avail // max(1, min(4, len(items)))
                    for j, it in enumerate(items[:4]):
                        iy = row_start + j * step + step // 2
                        r_num = int(it.get("rank") or (j + 1))
                        m_name = _clean_text(str(it.get("name") or ""))
                        m_score = _clean_text(str(it.get("score") or ""))
                        d.text((rx + 38, iy), f"#{r_num}", font=metric_font(20), fill=GOLD if r_num == 1 else c_acc, anchor="lm")
                        sc_face = _num_or_zh_font(22, m_score)
                        sc_w = math.ceil(d.textlength(m_score, font=sc_face))
                        nm_face = font(19 if len(m_name) > 28 else 20, True, "zh" if has_cjk(m_name) else "en")
                        nm_fit = _truncate_px(d, m_name, nm_face, rw - 108 - sc_w)
                        d.text((rx + 78, iy), nm_fit, font=nm_face, fill=CYBER_TEXT, anchor="lm")
                        d.text((rx + rw - 24, iy), m_score, font=sc_face, fill=CYBER_TEXT, anchor="rm")
                elif c_kind == "spotlight":
                    m_name = _clean_text(str(card.get("model") or ""))
                    m_badge = _clean_text(str(card.get("badge") or ""))
                    m_sub = _clean_text(str(card.get("subtitle") or ""))
                    nm_face = font(27, True, "zh" if has_cjk(m_name) else "en")
                    d.text((rx + 38, cy + 62), _truncate_px(d, m_name, nm_face, rw - 64), font=nm_face, fill=CYBER_TEXT, anchor="lt")
                    if m_badge:
                        display(d, (rx + 38, cy + 102), m_badge, 40, c_acc)
                    if m_sub:
                        sub_face = font(19, False, "zh")
                        d.text((rx + rw - 24, cy + ch - 26), _truncate_px(d, spaced_text(m_sub), sub_face, rw - 64), font=sub_face, fill=CYBER_SUB, anchor="rm")

    def _frame_rank_bars(self, t: float) -> Image.Image:
        canvas = self._base.copy()
        d = ImageDraw.Draw(canvas)
        rows = (self.spec.get("rows") or [])[:7]
        if not rows:
            return canvas
        left_w = getattr(self, "_rb_left_w", PANEL_W)
        max_score = max((float(r.get("score") or 0.0) for r in rows), default=1.0) or 1.0
        min_score = min((float(r.get("score") or 0.0) for r in rows), default=0.0)
        # Keep non-zero bars visually proportional; for narrow high-score ranges (e.g. Elo 1700..1820), floor baseline so differences show clearly
        baseline = 0.0
        if min_score > 0 and max_score / max(min_score, 1e-6) < 1.35:
            baseline = max(0.0, min_score - (max_score - min_score) * 0.65)
        span = max(1e-6, max_score - baseline)

        y0 = 72
        row_step = 56 if len(rows) <= 7 else (396 // len(rows))
        name_x = 80
        name_max_w = 304 if left_w <= 1200 else 430
        bar_x0 = name_x + name_max_w + 16
        right_col_w = 224 if left_w <= 1200 else 270
        bar_max_w = max(160, left_w - bar_x0 - right_col_w - 22)

        # Spotlight row: on stage 0 honor highlight rows or #1; on later stages shift focus smoothly
        focus_idx = 0
        if self.stage_index > 0:
            focus_idx = min(len(rows) - 1, self.stage_index)
        else:
            hl = [i for i, r in enumerate(rows) if r.get("highlight")]
            focus_idx = hl[0] if hl else 0

        for idx, row in enumerate(rows):
            ry = y0 + idx * row_step
            cy = ry + row_step // 2
            rank = int(row.get("rank") or (idx + 1))
            m_name = _clean_text(str(row.get("name") or ""))
            disp_score = _clean_text(str(row.get("display_score") or ""))
            badge = _clean_text(str(row.get("badge") or ""))
            is_focus = idx == focus_idx

            if is_focus:
                d.rounded_rectangle(
                    (14, ry + 3, left_w - 14, ry + row_step - 5),
                    12,
                    fill=_rgba(self.accent, 22),
                    outline=_rgba(self.accent, 110),
                    width=1,
                )

            _draw_rank_badge(d, 26, cy - 16, rank, self.accent)

            nm_face = font(21, True if is_focus else False, "zh" if has_cjk(m_name) else "en")
            nm_fit = _truncate_px(d, m_name, nm_face, name_max_w)
            d.text((name_x, cy), nm_fit, font=nm_face, fill="#ffffff" if is_focus else CYBER_TEXT, anchor="lm")

            # Bar growth animation
            if self.stage_index > 0:
                grow = 1.0
            else:
                grow = _ease_out_cubic((t - idx * 0.08) / 0.62)
            raw_val = float(row.get("score") or 0.0)
            ratio = max(0.06, min(1.0, (raw_val - baseline) / span))
            bar_col = GOLD if rank == 1 else (SILVER if rank == 2 else (BRONZE if rank == 3 else self.accent))

            d.rounded_rectangle((bar_x0, cy - 13, bar_x0 + bar_max_w, cy + 13), 7, fill=(22, 34, 60, 210))
            cur_w = round(bar_max_w * ratio * grow)
            if cur_w >= 6:
                d.rounded_rectangle((bar_x0, cy - 13, bar_x0 + cur_w, cy + 13), 7, fill=bar_col)
                if cur_w >= 16:
                    d.rounded_rectangle((bar_x0 + cur_w - 6, cy - 13, bar_x0 + cur_w, cy + 13), 3, fill="#ffffff")

            # Right score & optional badge pill
            right_edge = left_w - 24
            if badge:
                b_fill, b_out, b_fg = _badge_colors(badge, self.accent)
                pill_x0 = _draw_pill(d, right_edge, cy, badge, b_fill, b_out, b_fg, size=17, height=26, pad_x=11)
                score_right = pill_x0 - 12
            else:
                score_right = right_edge
            sc_face = _num_or_zh_font(24, disp_score)
            d.text((score_right, cy + 1), disp_score, font=sc_face, fill=bar_col if rank <= 3 else CYBER_TEXT, anchor="rm")

        return canvas

    # ------------------------------------------------------------------
    # 2. Dual-Leaderboard Divergence PK Card
    # ------------------------------------------------------------------
    def _prepare_split_pk(self) -> None:
        d = ImageDraw.Draw(self._base)
        left_acc = str(self.spec.get("left_accent") or VIOLET)
        right_acc = str(self.spec.get("right_accent") or SKY)
        self._pk_left_box = (0, 0, 692, 474)
        self._pk_right_box = (1024, 0, PANEL_W - 1, 474)

        for (x0, y0, x1, y1), acc, title_key, sub_key in (
            (self._pk_left_box, left_acc, "left_title", "left_subtitle"),
            (self._pk_right_box, right_acc, "right_title", "right_subtitle"),
        ):
            d.rounded_rectangle(
                (x0, y0, x1, y1),
                22,
                fill=(11, 19, 36, 234),
                outline=_rgba(acc, 145),
                width=2,
            )
            d.ellipse((x0 + 24, 24, x0 + 36, 36), fill=acc)
            t_txt = _clean_text(str(self.spec.get(title_key) or ""))
            s_txt = _clean_text(str(self.spec.get(sub_key) or ""))
            label(d, (x0 + 48, 17), spaced_text(t_txt), 24, CYBER_TEXT, True, lang="zh")
            if s_txt:
                s_face = font(18, False, "zh")
                d.text((x1 - 22, 30), _truncate_px(d, spaced_text(s_txt), s_face, 240), font=s_face, fill=acc, anchor="rm")
            d.line((x0 + 22, 58, x1 - 22, 58), fill=(44, 60, 92, 220), width=1)

        footer = _clean_text(str(self.spec.get("footer_note") or ""))
        if footer:
            ft_face = font(17, False, "zh")
            d.text((PANEL_W // 2, PANEL_H - 16), _truncate_px(d, spaced_text(footer), ft_face, PANEL_W - 80), font=ft_face, fill=CYBER_DIM, anchor="mm")

    def _frame_split_pk(self, t: float) -> Image.Image:
        canvas = self._base.copy()
        d = ImageDraw.Draw(canvas)
        left_acc = str(self.spec.get("left_accent") or VIOLET)
        right_acc = str(self.spec.get("right_accent") or SKY)
        left_rows = (self.spec.get("left_rows") or [])[:5]
        right_rows = (self.spec.get("right_rows") or [])[:5]
        reveal_p = 1.0 if self.stage_index > 0 else _ease_out_cubic(t / 0.85)
        line_p = 1.0 if self.stage_index > 0 else _ease_out_cubic((t - 0.35) / 0.75)

        left_anchors: dict[str, int] = {}
        right_anchors: dict[str, int] = {}

        def draw_side(rows: list[dict[str, Any]], x0: int, x1: int, acc: str, anchors: dict[str, int], is_left: bool) -> None:
            row_h = 74
            start_y = 70
            slide_dx = round((1.0 - reveal_p) * (-24 if is_left else 24))
            for idx, r in enumerate(rows):
                ry = start_y + idx * row_h
                cy = ry + row_h // 2
                skey = str(r.get("shared_key") or "").strip()
                if skey:
                    anchors[skey] = cy
                shared = bool(r.get("is_shared"))
                if shared or idx == 0:
                    d.rounded_rectangle(
                        (x0 + 14, ry + 4, x1 - 14, ry + row_h - 8),
                        12,
                        fill=_rgba(acc, 24 if shared else 16),
                        outline=_rgba(acc, 130 if shared else 70),
                        width=1,
                    )
                rank = int(r.get("rank") or (idx + 1))
                _draw_rank_badge(d, x0 + 24 + slide_dx, cy - 16, rank, acc, w=40, h=32)

                metric = _clean_text(str(r.get("metric") or ""))
                sub_metric = _clean_text(str(r.get("sub_metric") or ""))
                m_face = metric_font(26)
                m_w = math.ceil(d.textlength(metric, font=m_face))
                d.text((x1 - 24 + slide_dx, ry + 26), metric, font=m_face, fill=GOLD if rank == 1 else acc, anchor="rm")

                name = _clean_text(str(r.get("name") or ""))
                nm_face = font(22, True, "zh" if has_cjk(name) else "en")
                nm_fit = _truncate_px(d, name, nm_face, (x1 - x0) - 116 - m_w)
                d.text((x0 + 78 + slide_dx, ry + 25), nm_fit, font=nm_face, fill=CYBER_TEXT, anchor="lm")

                if sub_metric:
                    sm_face = font(18, False, "zh" if has_cjk(sub_metric) else "en")
                    sm_fit = _truncate_px(d, spaced_text(sub_metric), sm_face, (x1 - x0) - 104)
                    d.text((x0 + 78 + slide_dx, ry + 52), sm_fit, font=sm_face, fill=CYBER_SUB, anchor="lm")

        draw_side(left_rows, 0, 692, left_acc, left_anchors, True)
        draw_side(right_rows, 1024, PANEL_W - 1, right_acc, right_anchors, False)

        # Draw glowing connectors between shared models BEFORE drawing center badge so text stays clean
        for skey, ly in left_anchors.items():
            if skey in right_anchors and line_p > 0.02:
                ry = right_anchors[skey]
                sx, ex = 692, 1024
                cur_x = sx + round((ex - sx) * line_p)
                cur_y = ly + round((ry - ly) * line_p)
                d.line((sx, ly, cur_x, cur_y), fill=MINT, width=3)
                d.ellipse((sx - 5, ly - 5, sx + 5, ly + 5), fill=MINT)
                if line_p > 0.95:
                    d.ellipse((ex - 5, ry - 5, ex + 5, ry + 5), fill=MINT)

        # Center Divergence Hero Callout Card
        cx0, cy0, cx1, cy1 = 716, 108, 1000, 376
        d.rounded_rectangle(
            (cx0, cy0, cx1, cy1),
            24,
            fill=(16, 26, 52, 246),
            outline=_rgba(ROSE, 190),
            width=2,
        )
        vs_face = font(20, True, "zh")
        d.text(((cx0 + cx1) // 2, cy0 + 34), "VS  ·  榜单分化", font=vs_face, fill=ROSE, anchor="mm")
        center_badge = _clean_text(str(self.spec.get("center_badge") or "严重分化"))
        cb_face = _num_or_zh_font(54 if not has_cjk(center_badge) else 44, center_badge)
        d.text(((cx0 + cx1) // 2, cy0 + 114), _truncate_px(d, center_badge, cb_face, 252), font=cb_face, fill=CYBER_TEXT, anchor="mm")

        center_sub = _clean_text(str(self.spec.get("center_sub") or ""))
        if center_sub:
            paragraph_lines = wrap(d, spaced_text(center_sub), font(21, True, "zh"), 248)
            for j, ln in enumerate(paragraph_lines[:3]):
                d.text(((cx0 + cx1) // 2, cy0 + 184 + j * 30), ln, font=font(21, True, "zh"), fill=CYBER_SUB, anchor="mm")
        return canvas

    # ------------------------------------------------------------------
    # 3. Value & Speed Four-Quadrant Scatter Plot
    # ------------------------------------------------------------------
    def _prepare_scatter_quad(self) -> None:
        d = ImageDraw.Draw(self._base)
        plot_w = 1156
        d.rounded_rectangle(
            (0, 0, plot_w - 1, PANEL_H - 1),
            22,
            fill=(11, 19, 36, 234),
            outline=(48, 66, 98, 220),
            width=2,
        )
        ax0, ay0, ax1, ay1 = 96, 54, plot_w - 44, 444
        self._sc_axes = (ax0, ay0, ax1, ay1)

        points = self.spec.get("points") or []
        prices = [float(p["price"]) for p in points if float(p.get("price") or 0) > 0]
        scores = [float(p["score"]) for p in points if p.get("score") is not None]
        min_p = min(prices, default=0.05)
        max_p = max(prices, default=20.0)
        log_min = math.floor(math.log10(max(0.02, min_p)) * 2.0) / 2.0
        log_max = math.ceil(math.log10(max(1.0, max_p)) * 2.0) / 2.0
        if log_max - log_min < 1.5:
            log_max = log_min + 2.0
        y_min = max(0.0, math.floor((min(scores, default=20.0) - 4.0) / 5.0) * 5.0)
        y_max = math.ceil((max(scores, default=70.0) + 4.0) / 5.0) * 5.0
        if y_max - y_min < 15.0:
            y_max = y_min + 20.0
        self._sc_bounds = (log_min, log_max, y_min, y_max)

        def map_xy(price: float, score: float) -> tuple[float, float]:
            lp = math.log10(max(0.01, price))
            px = ax0 + (lp - log_min) / max(1e-6, log_max - log_min) * (ax1 - ax0)
            py = ay1 - (score - y_min) / max(1e-6, y_max - y_min) * (ay1 - ay0)
            return px, py

        self._map_xy = map_xy

        # Sweet-spot quadrant shading (top-left: <= $3/1M & >= 80% top score)
        sweet_price = float(self.spec.get("sweet_price") or 3.0)
        sweet_score = float(self.spec.get("sweet_score") or (0.8 * max(scores, default=60.0)))
        qx, qy = map_xy(sweet_price, sweet_score)
        qx_clamped = max(ax0 + 40, min(ax1 - 40, round(qx)))
        qy_clamped = max(ay0 + 40, min(ay1 - 40, round(qy)))
        d.rectangle((ax0, ay0, qx_clamped, qy_clamped), fill=_rgba(MINT, 24))
        d.rectangle((qx_clamped, ay0, ax1, qy_clamped), fill=_rgba(SKY, 16))
        d.line((qx_clamped, ay0, qx_clamped, ay1), fill=_rgba(MINT, 85), width=1)
        d.line((ax0, qy_clamped, ax1, qy_clamped), fill=_rgba(MINT, 85), width=1)

        label(d, (ax0 + 14, ay0 + 10), "高智低价 · 甜点区", 19, MINT, True, lang="zh")
        label(d, (ax1 - 14, ay0 + 10), "高价顶配 · 旗舰区", 19, SKY, True, anchor="rt", lang="zh")

        # Y grid & ticks
        y_step = 10.0 if (y_max - y_min) > 30 else 5.0
        yv = y_min
        while yv <= y_max + 0.1:
            _, gy = map_xy(sweet_price, yv)
            gy_i = round(gy)
            if ay0 <= gy_i <= ay1:
                d.line((ax0, gy_i, ax1, gy_i), fill=(36, 50, 78, 160), width=1)
                d.text((ax0 - 12, gy_i), f"{yv:.0f}", font=metric_font(18), fill=CYBER_DIM, anchor="rm")
            yv += y_step

        # X log ticks
        for tick_p in (0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 40.0):
            lp = math.log10(tick_p)
            if log_min - 0.05 <= lp <= log_max + 0.05:
                tx, _ = map_xy(tick_p, y_min)
                tx_i = round(tx)
                if ax0 <= tx_i <= ax1:
                    d.line((tx_i, ay0, tx_i, ay1), fill=(36, 50, 78, 140), width=1)
                    lbl = f"${tick_p:.2f}" if tick_p < 1 else f"${tick_p:.0f}"
                    d.text((tx_i, ay1 + 12), lbl, font=metric_font(18), fill=CYBER_DIM, anchor="mt")

        d.rectangle((ax0, ay0, ax1, ay1), outline=(64, 86, 128, 220), width=2)
        xl = _clean_text(str(self.spec.get("x_label") or "混合单价 $/百万 Token（对数，越左越便宜）"))
        yl = _clean_text(str(self.spec.get("y_label") or "智力指数"))
        d.text((ax0, 22), spaced_text(yl), font=font(19, True, "zh"), fill=CYBER_TEXT, anchor="lm")
        d.text(((ax0 + ax1) // 2, PANEL_H - 18), spaced_text(xl), font=font(18, False, "zh"), fill=CYBER_SUB, anchor="mm")

        # Right callout cards
        rx = 1184
        rw = PANEL_W - rx
        callouts = (self.spec.get("callouts") or [])[:3]
        gap = 16
        legend_h = 56
        card_area_h = PANEL_H - legend_h - gap
        ch = (card_area_h - gap * (max(1, len(callouts)) - 1)) // max(1, len(callouts))
        for idx, card in enumerate(callouts):
            cy = idx * (ch + gap)
            acc = str(card.get("accent") or self.accent)
            d.rounded_rectangle(
                (rx, cy, rx + rw - 1, cy + ch - 1),
                18,
                fill=(13, 22, 41, 234),
                outline=_rgba(acc, 135),
                width=2,
            )
            d.rounded_rectangle((rx + 16, cy + 16, rx + 22, cy + ch - 16), 3, fill=acc)
            tag = _clean_text(str(card.get("tag") or ""))
            model = _clean_text(str(card.get("model") or ""))
            metric = _clean_text(str(card.get("metric") or ""))
            note = _clean_text(str(card.get("note") or ""))
            label(d, (rx + 34, cy + 14), spaced_text(tag), 19, acc, True, lang="zh")
            m_face = _num_or_zh_font(23, metric)
            mw = math.ceil(d.textlength(metric, font=m_face))
            d.text((rx + rw - 20, cy + 24), metric, font=m_face, fill=acc, anchor="rm")
            nm_face = font(24, True, "zh" if has_cjk(model) else "en")
            d.text((rx + 34, cy + 48), _truncate_px(d, model, nm_face, rw - 64 - mw), font=nm_face, fill=CYBER_TEXT, anchor="lt")
            if note:
                nt_face = font(18, False, "zh")
                d.text((rx + 34, cy + ch - 22), _truncate_px(d, spaced_text(note), nt_face, rw - 54), font=nt_face, fill=CYBER_SUB, anchor="lm")

        # Legend card at bottom right
        ly = PANEL_H - legend_h
        d.rounded_rectangle((rx, ly, rx + rw - 1, PANEL_H - 1), 16, fill=(11, 19, 36, 230), outline=(48, 66, 98, 200), width=1)
        d.ellipse((rx + 20, ly + 20, rx + 36, ly + 36), fill=MINT)
        label(d, (rx + 46, ly + 17), "开源权重", 19, CYBER_SUB, lang="zh")
        d.ellipse((rx + 150, ly + 20, rx + 166, ly + 36), fill=SKY)
        label(d, (rx + 176, ly + 17), "闭源模型", 19, CYBER_SUB, lang="zh")
        label(d, (rx + 286, ly + 17), "气泡大小 = 吐字速度", 18, CYBER_DIM, lang="zh")

    def _frame_scatter_quad(self, t: float) -> Image.Image:
        canvas = self._base.copy()
        d = ImageDraw.Draw(canvas)
        points = self.spec.get("points") or []
        if not points:
            return canvas

        pop_p = 1.0 if self.stage_index > 0 else _ease_out_cubic(t / 0.85)
        pareto_p = 1.0 if self.stage_index > 0 else _ease_out_cubic((t - 0.25) / 0.95)
        ax0, ay0, ax1, ay1 = self._sc_axes

        # Draw Pareto frontier first
        pareto_pts = [
            p for p in points if p.get("is_pareto") and float(p.get("price") or 0) > 0
        ]
        pareto_pts.sort(key=lambda p: float(p["price"]))
        if len(pareto_pts) >= 2 and pareto_p > 0.02:
            coords = [self._map_xy(float(p["price"]), float(p["score"])) for p in pareto_pts]
            segs = len(coords) - 1
            prog = pareto_p * segs
            for i in range(segs):
                seg_f = max(0.0, min(1.0, prog - i))
                if seg_f <= 0:
                    break
                x_a, y_a = coords[i]
                x_b, y_b = coords[i + 1]
                d.line(
                    (x_a, y_a, x_a + (x_b - x_a) * seg_f, y_a + (y_b - y_a) * seg_f),
                    fill=GOLD,
                    width=3,
                )

        # Reserve quadrant corner headers and ALL bubble footprints before placing text labels
        placed_boxes: list[tuple[int, int, int, int]] = [
            (ax0 + 8, ay0 + 6, ax0 + 210, ay0 + 38),
            (ax1 - 210, ay0 + 6, ax1 - 8, ay0 + 38),
        ]
        bubble_meta: list[tuple[dict[str, Any], float, float, float, str]] = []
        for p in points:
            price = float(p.get("price") or 0)
            score = float(p.get("score") or 0)
            if price <= 0:
                continue
            px, py = self._map_xy(price, score)
            speed = float(p.get("speed") or 80.0)
            rad = max(7.0, min(20.0, math.sqrt(max(10.0, speed)) * 1.1)) * pop_p
            role = str(p.get("role") or "")
            bubble_meta.append((p, px, py, rad, role))
            placed_boxes.append(
                (round(px - rad - 3), round(py - rad - 3), round(px + rad + 3), round(py + rad + 3))
            )

        role_priority = {"value_pick": 0, "flagship": 1, "fast_pick": 2, "": 3}
        ordered = sorted(
            bubble_meta,
            key=lambda item: (role_priority.get(item[4], 3), -float(item[0].get("score") or 0)),
        )
        for p, px, py, rad, role in ordered:
            is_open = p.get("is_open")
            col = MINT if is_open else SKY
            if role == "flagship":
                col = VIOLET
            elif role == "value_pick":
                col = MINT
            elif role == "fast_pick":
                col = GOLD

            if role:
                pulse = 1.0 + 0.16 * math.sin(t * 4.2 + (0.0 if role == "value_pick" else 1.5))
                halo_r = rad + 9.0 * pulse
                d.ellipse(
                    (px - halo_r, py - halo_r, px + halo_r, py + halo_r),
                    outline=col,
                    width=2,
                )
            d.ellipse(
                (px - rad, py - rad, px + rad, py + rad),
                fill=_rgba(col, 215),
                outline="#ffffff" if role else col,
                width=2 if role else 1,
            )

            should_label = bool(role) or bool(p.get("is_pareto"))
            if should_label and pop_p > 0.4:
                lbl = _clean_text(str(p.get("short_name") or p.get("name") or ""))
                l_face = font(18 if role else 16, bool(role), "zh" if has_cjk(lbl) else "en")
                lw = math.ceil(d.textlength(lbl, font=l_face))
                lh = 22
                candidates = [
                    (round(px - rad - 10 - lw), round(py - lh // 2)),
                    (round(px + rad + 10), round(py - lh // 2)),
                    (round(px - lw // 2), round(py - rad - lh - 10)),
                    (round(px - lw // 2), round(py + rad + 10)),
                    (round(px - rad - 10 - lw), round(py - rad - lh - 6)),
                    (round(px + rad + 10), round(py + rad + 6)),
                    (round(px - rad - 10 - lw), round(py + rad + 6)),
                    (round(px + rad + 10), round(py - rad - lh - 6)),
                ]
                for lx, ly in candidates:
                    if lx < ax0 + 6 or lx + lw > ax1 - 6 or ly < ay0 + 8 or ly + lh > ay1 - 6:
                        continue
                    box = (lx - 5, ly - 2, lx + lw + 5, ly + lh + 2)
                    if not any(
                        not (box[2] < ob[0] or box[0] > ob[2] or box[3] < ob[1] or box[1] > ob[3])
                        for ob in placed_boxes
                    ):
                        placed_boxes.append(box)
                        if role:
                            d.rounded_rectangle(box, 6, fill=(10, 18, 34, 224), outline=_rgba(col, 150), width=1)
                        d.text((lx, ly + lh // 2), lbl, font=l_face, fill="#ffffff" if role else CYBER_TEXT, anchor="lm")
                        break

        return canvas

    # ------------------------------------------------------------------
    # 4. 2x2 Scenario Recommendation Grid
    # ------------------------------------------------------------------
    def _prepare_takeaway_grid(self) -> None:
        d = ImageDraw.Draw(self._base)
        footer = _clean_text(str(self.spec.get("footer_note") or ""))
        if footer:
            ft_face = font(17, False, "zh")
            d.text((PANEL_W // 2, PANEL_H - 12), _truncate_px(d, spaced_text(footer), ft_face, 1400), font=ft_face, fill=CYBER_DIM, anchor="mm")

    def _frame_takeaway_grid(self, t: float) -> Image.Image:
        canvas = self._base.copy()
        d = ImageDraw.Draw(canvas)
        cards = (self.spec.get("cards") or [])[:4]
        if not cards:
            return canvas

        cw, ch = 842, 218
        gx, gy = 32, 22
        if self.stage_index > 0:
            active_idx = min(len(cards) - 1, self.stage_index)
        else:
            active_idx = min(len(cards) - 1, int((t / max(0.5, self.secs)) * len(cards)))

        for idx, card in enumerate(cards):
            col_i = idx % 2
            row_i = idx // 2
            x0 = col_i * (cw + gx)
            y0 = row_i * (ch + gy)
            pop = 1.0 if self.stage_index > 0 else _ease_out_cubic((t - idx * 0.1) / 0.5)
            dy = round(18 * (1.0 - pop))
            acc = str(card.get("accent") or self.accent)
            is_active = idx == active_idx

            d.rounded_rectangle(
                (x0, y0 + dy, x0 + cw, y0 + ch + dy),
                22,
                fill=_dark_tint(acc, 0.16, (14, 24, 46)) if is_active else (11, 19, 36, 232),
                outline=acc if is_active else (48, 66, 98, 220),
                width=3 if is_active else 2,
            )
            d.rounded_rectangle((x0 + 22, y0 + 24 + dy, x0 + 29, y0 + ch - 24 + dy), 3, fill=acc)

            tag = _clean_text(str(card.get("tag") or ""))
            metric = _clean_text(str(card.get("metric") or ""))
            models = _clean_text(str(card.get("models") or ""))
            reason = _clean_text(str(card.get("reason") or ""))

            label(d, (x0 + 48, y0 + 24 + dy), spaced_text(tag), 23, acc, True, lang="zh")
            if metric:
                _draw_pill(
                    d,
                    x0 + cw - 24,
                    y0 + 36 + dy,
                    metric,
                    _dark_tint(acc, 0.24, (14, 24, 46)),
                    acc,
                    "#ffffff",
                    size=19,
                    height=32,
                    pad_x=14,
                )

            models_spaced = spaced_text(models)
            eff_m_lang = "zh" if has_cjk(models) else "en"
            m_face = font(34, True, eff_m_lang)
            if d.textlength(models_spaced, font=m_face) > cw - 78:
                m_face = font(29, True, eff_m_lang)
            d.text(
                (x0 + 48, y0 + 70 + dy),
                _truncate_px(d, models_spaced, m_face, cw - 78),
                font=m_face,
                fill=CYBER_TEXT,
                anchor="lt",
            )
            if reason:
                r_face = font(22, False, "zh")
                r_lines = wrap(d, spaced_text(reason), r_face, cw - 78)
                for li, ln in enumerate(r_lines[:2]):
                    d.text((x0 + 48, y0 + 126 + li * 34 + dy), ln, font=r_face, fill=CYBER_SUB, anchor="lt")

        return canvas
