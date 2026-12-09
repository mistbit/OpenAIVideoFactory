import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { NOTEBOOK_THEME, cardShadow, tileShadow } from "../theme";

export type ToneName = "blue" | "amber" | "green" | "red" | "neutral";

export function toneColors(tone: ToneName | string | undefined) {
  switch (tone) {
    case "blue":
      return {
        fg: NOTEBOOK_THEME.colors.blue,
        bg: NOTEBOOK_THEME.colors.blueSoft,
        border: NOTEBOOK_THEME.colors.blueBorder,
      };
    case "amber":
      return {
        fg: NOTEBOOK_THEME.colors.amber,
        bg: NOTEBOOK_THEME.colors.amberSoft,
        border: NOTEBOOK_THEME.colors.amberBorder,
      };
    case "green":
      return {
        fg: NOTEBOOK_THEME.colors.green,
        bg: NOTEBOOK_THEME.colors.greenSoft,
        border: NOTEBOOK_THEME.colors.greenBorder,
      };
    case "red":
      return {
        fg: NOTEBOOK_THEME.colors.red,
        bg: NOTEBOOK_THEME.colors.redSoft,
        border: NOTEBOOK_THEME.colors.redBorder,
      };
    default:
      return {
        fg: NOTEBOOK_THEME.colors.inkSoft,
        bg: NOTEBOOK_THEME.colors.cardWarm,
        border: NOTEBOOK_THEME.colors.border,
      };
  }
}

export const StatusPill: React.FC<{
  children: React.ReactNode;
  tone?: ToneName | string;
  mono?: boolean;
  style?: React.CSSProperties;
}> = ({ children, tone = "neutral", mono = true, style }) => {
  const palette = toneColors(tone);
  return (
    <span
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 6,
        padding: "5px 12px",
        borderRadius: 999,
        background: palette.bg,
        border: `1px solid ${palette.border}`,
        color: palette.fg,
        fontFamily: mono ? NOTEBOOK_THEME.fonts.mono : NOTEBOOK_THEME.fonts.sans,
        fontSize: 15,
        fontWeight: 700,
        letterSpacing: mono ? "0.04em" : "0.01em",
        whiteSpace: "nowrap",
        ...style,
      }}
    >
      {children}
    </span>
  );
};

export const NoteCard: React.FC<{
  children: React.ReactNode;
  tone?: ToneName | string;
  warm?: boolean;
  style?: React.CSSProperties;
}> = ({ children, tone = "neutral", warm = false, style }) => {
  const palette = toneColors(tone);
  return (
    <div
      style={{
        background: warm ? NOTEBOOK_THEME.colors.cardWarm : NOTEBOOK_THEME.colors.card,
        border: `1.5px solid ${tone === "neutral" ? NOTEBOOK_THEME.colors.border : palette.border}`,
        borderRadius: 18,
        boxShadow: cardShadow,
        padding: 24,
        boxSizing: "border-box",
        ...style,
      }}
    >
      {children}
    </div>
  );
};

export const TokenTile: React.FC<{
  text: string;
  tokenId?: number | string;
  tone?: ToneName | string;
  active?: boolean;
  startFrame?: number;
  style?: React.CSSProperties;
}> = ({ text, tokenId, tone = "blue", active = true, startFrame = 0, style }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const spr = spring({
    frame: Math.max(0, frame - startFrame),
    fps,
    config: NOTEBOOK_THEME.springs.snappy,
  });
  const palette = toneColors(active ? tone : "neutral");

  return (
    <div
      style={{
        display: "inline-flex",
        flexDirection: "column",
        alignItems: "center",
        gap: 8,
        padding: "12px 18px",
        borderRadius: 14,
        background: NOTEBOOK_THEME.colors.card,
        border: `2px solid ${palette.border}`,
        boxShadow: tileShadow,
        transform: `translateY(${interpolate(spr, [0, 1], [14, 0])}px) scale(${interpolate(
          spr,
          [0, 1],
          [0.92, 1]
        )})`,
        opacity: interpolate(spr, [0, 0.5, 1], [0, 1, 1]),
        ...style,
      }}
    >
      <span
        style={{
          fontFamily: NOTEBOOK_THEME.fonts.mono,
          fontSize: 30,
          fontWeight: 700,
          color: NOTEBOOK_THEME.colors.ink,
          letterSpacing: "0.02em",
        }}
      >
        {text}
      </span>
      {tokenId !== undefined ? (
        <span
          style={{
            fontFamily: NOTEBOOK_THEME.fonts.mono,
            fontSize: 16,
            fontWeight: 700,
            color: palette.fg,
            background: palette.bg,
            border: `1px solid ${palette.border}`,
            padding: "2px 10px",
            borderRadius: 999,
          }}
        >
          #{tokenId}
        </span>
      ) : null}
    </div>
  );
};

export const CodeBlock: React.FC<{
  title?: string;
  badge?: string;
  lines: string[];
  highlightRegex?: RegExp;
  style?: React.CSSProperties;
}> = ({ title = "snippet.py", badge, lines, highlightRegex = /\b(def|if|return|for|in|from|import)\b/g, style }) => {
  return (
    <div
      style={{
        background: NOTEBOOK_THEME.colors.darkSlate,
        color: "#F3F4F6",
        borderRadius: 16,
        padding: "18px 22px",
        boxShadow: cardShadow,
        border: "1px solid rgba(255, 255, 255, 0.08)",
        ...style,
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          marginBottom: 12,
          paddingBottom: 10,
          borderBottom: "1px solid rgba(255, 255, 255, 0.1)",
        }}
      >
        <span
          style={{
            fontFamily: NOTEBOOK_THEME.fonts.mono,
            fontSize: 15,
            fontWeight: 600,
            color: NOTEBOOK_THEME.colors.darkSlateMuted,
          }}
        >
          {title}
        </span>
        {badge ? (
          <span
            style={{
              fontFamily: NOTEBOOK_THEME.fonts.mono,
              fontSize: 13,
              fontWeight: 700,
              color: "#6EE7B7",
              background: "rgba(16, 185, 129, 0.14)",
              padding: "3px 10px",
              borderRadius: 999,
            }}
          >
            {badge}
          </span>
        ) : null}
      </div>
      <pre
        style={{
          margin: 0,
          fontFamily: NOTEBOOK_THEME.fonts.mono,
          fontSize: 18,
          lineHeight: 1.55,
          whiteSpace: "pre-wrap",
        }}
      >
        {lines.map((line, lIdx) => {
          const parts: React.ReactNode[] = [];
          let cursor = 0;
          const re = new RegExp(highlightRegex.source, highlightRegex.flags.includes("g") ? highlightRegex.flags : `${highlightRegex.flags}g`);
          for (const m of line.matchAll(re)) {
            const idx = m.index ?? 0;
            if (idx > cursor) parts.push(line.slice(cursor, idx));
            parts.push(
              <span key={`${lIdx}-${idx}`} style={{ color: "#93C5FD", fontWeight: 700 }}>
                {m[0]}
              </span>
            );
            cursor = idx + m[0].length;
          }
          if (cursor < line.length) parts.push(line.slice(cursor));
          return (
            <div key={lIdx}>{parts.length ? parts : " "}</div>
          );
        })}
      </pre>
    </div>
  );
};

export const MetricBar: React.FC<{
  label: string;
  value: number;
  maxValue?: number;
  unit?: string;
  tag?: string;
  tone?: ToneName | string;
  highlight?: boolean;
  startFrame?: number;
}> = ({
  label,
  value,
  maxValue = 100,
  unit = "%",
  tag,
  tone = "blue",
  highlight = false,
  startFrame = 0,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const spr = spring({
    frame: Math.max(0, frame - startFrame),
    fps,
    config: NOTEBOOK_THEME.springs.gentle,
  });
  const ratio = Math.max(0, Math.min(1, value / Math.max(1e-6, maxValue)));
  const animRatio = ratio * spr;
  const shownVal = Math.round(value * spr * 10) / 10;
  const palette = toneColors(highlight ? tone : tone);

  return (
    <div
      style={{
        display: "grid",
        gridTemplateColumns: "260px 1fr 110px",
        alignItems: "center",
        gap: 20,
        padding: "14px 20px",
        borderRadius: 14,
        background: highlight ? palette.bg : NOTEBOOK_THEME.colors.cardWarm,
        border: `1.5px solid ${highlight ? palette.border : NOTEBOOK_THEME.colors.border}`,
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
        <span
          style={{
            fontFamily: NOTEBOOK_THEME.fonts.mono,
            fontSize: 24,
            fontWeight: 700,
            color: NOTEBOOK_THEME.colors.ink,
            overflow: "hidden",
            textOverflow: "ellipsis",
            whiteSpace: "nowrap",
          }}
        >
          {label}
        </span>
        {tag ? <StatusPill tone={tone}>{tag}</StatusPill> : null}
      </div>

      <div
        style={{
          height: 22,
          borderRadius: 999,
          background: NOTEBOOK_THEME.colors.paperDeep,
          border: `1px solid ${NOTEBOOK_THEME.colors.border}`,
          overflow: "hidden",
        }}
      >
        <div
          style={{
            width: `${Math.max(2, animRatio * 100)}%`,
            height: "100%",
            borderRadius: 999,
            background: palette.fg,
          }}
        />
      </div>

      <span
        style={{
          fontFamily: NOTEBOOK_THEME.fonts.mono,
          fontSize: 24,
          fontWeight: 700,
          color: palette.fg,
          textAlign: "right",
        }}
      >
        {Number.isInteger(value) ? Math.round(shownVal) : shownVal.toFixed(1)}
        {unit}
      </span>
    </div>
  );
};
