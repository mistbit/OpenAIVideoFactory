import React from "react";
import { AbsoluteFill } from "remotion";
import { NOTEBOOK_THEME, cardShadow, tileShadow } from "../theme";
import type { ExplainerTimelineProps } from "../types";

export const CoverStill: React.FC<ExplainerTimelineProps> = (props) => {
  const headline = props.cover_headline || "为什么 AI 数不清 strawberry？";
  const highlight = props.cover_highlight || "数不清";
  const badge = props.cover_badge || "动画拆解 Tokenizer";

  const idx = highlight ? headline.indexOf(highlight) : -1;
  const before = idx >= 0 ? headline.slice(0, idx) : headline;
  const after = idx >= 0 ? headline.slice(idx + highlight.length) : "";

  const tokens = [
    { tok: "str", id: "496" },
    { tok: "aw", id: "675" },
    { tok: "berry", id: "15717" },
  ];

  return (
    <AbsoluteFill
      style={{
        backgroundColor: NOTEBOOK_THEME.colors.paper,
        color: NOTEBOOK_THEME.colors.ink,
        fontFamily: NOTEBOOK_THEME.fonts.sans,
        padding: "74px 92px",
        boxSizing: "border-box",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
      }}
    >
      {/* Dot grid */}
      <svg
        width="100%"
        height="100%"
        style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
      >
        <defs>
          <pattern id="cover-dot-grid" width="28" height="28" patternUnits="userSpaceOnUse">
            <circle cx="14" cy="14" r="1.4" fill={NOTEBOOK_THEME.colors.dotGrid} />
          </pattern>
        </defs>
        <rect width="100%" height="100%" fill="url(#cover-dot-grid)" />
      </svg>

      {/* Top row: Series + Badge */}
      <div
        style={{
          position: "relative",
          zIndex: 2,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
          <span
            style={{
              padding: "10px 24px",
              borderRadius: 999,
              background: NOTEBOOK_THEME.colors.card,
              border: `2px solid ${NOTEBOOK_THEME.colors.borderStrong}`,
              fontFamily: NOTEBOOK_THEME.fonts.mono,
              fontSize: 28,
              fontWeight: 700,
              color: NOTEBOOK_THEME.colors.amber,
            }}
          >
            {props.series_title} · EP{props.episode_number}
          </span>
          <span
            style={{
              padding: "10px 24px",
              borderRadius: 999,
              background: NOTEBOOK_THEME.colors.blueSoft,
              border: `2px solid ${NOTEBOOK_THEME.colors.blueBorder}`,
              fontSize: 26,
              fontWeight: 700,
              color: NOTEBOOK_THEME.colors.blue,
            }}
          >
            {badge}
          </span>
        </div>

        <span
          style={{
            padding: "10px 22px",
            borderRadius: 12,
            border: `2.5px solid ${NOTEBOOK_THEME.colors.red}`,
            color: NOTEBOOK_THEME.colors.red,
            fontFamily: NOTEBOOK_THEME.fonts.mono,
            fontSize: 26,
            fontWeight: 700,
            transform: "rotate(-3deg)",
            background: NOTEBOOK_THEME.colors.card,
          }}
        >
          AI 的眼睛长这样
        </span>
      </div>

      {/* Main Headline */}
      <div
        style={{
          position: "relative",
          zIndex: 2,
          fontFamily: NOTEBOOK_THEME.fonts.serif,
          fontSize: 102,
          fontWeight: 800,
          lineHeight: 1.18,
          letterSpacing: "-0.01em",
          color: NOTEBOOK_THEME.colors.ink,
        }}
      >
        <span>{before}</span>
        {idx >= 0 && (
          <span
            style={{
              position: "relative",
              display: "inline-block",
              padding: "0 14px",
              margin: "0 4px",
            }}
          >
            <span
              style={{
                position: "absolute",
                left: 0,
                right: 0,
                bottom: 8,
                height: "44%",
                background: "rgba(200, 90, 50, 0.24)",
                borderRadius: 10,
                zIndex: 0,
              }}
            />
            <span style={{ position: "relative", zIndex: 1, color: NOTEBOOK_THEME.colors.amber }}>
              {highlight}
            </span>
          </span>
        )}
        <span>{after}</span>
      </div>

      {/* Bottom Hero Visual Notebook Card */}
      <div
        style={{
          position: "relative",
          zIndex: 2,
          padding: "42px 52px",
          borderRadius: 28,
          background: NOTEBOOK_THEME.colors.card,
          border: `2px solid ${NOTEBOOK_THEME.colors.borderStrong}`,
          boxShadow: cardShadow,
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 32,
        }}
      >
        {/* Left bug callout */}
        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
            <span
              style={{
                fontFamily: NOTEBOOK_THEME.fonts.mono,
                fontSize: 58,
                fontWeight: 700,
                color: NOTEBOOK_THEME.colors.ink,
              }}
            >
              strawberry
            </span>
            <span
              style={{
                padding: "8px 20px",
                borderRadius: 999,
                background: NOTEBOOK_THEME.colors.redSoft,
                border: `2.5px solid ${NOTEBOOK_THEME.colors.red}`,
                color: NOTEBOOK_THEME.colors.red,
                fontSize: 34,
                fontWeight: 800,
              }}
            >
              2 个 r ?
            </span>
          </div>
          <span
            style={{
              fontFamily: NOTEBOOK_THEME.fonts.mono,
              fontSize: 24,
              color: NOTEBOOK_THEME.colors.muted,
            }}
          >
            9.11 &gt; 9.9 ？ 背后是同一套切词逻辑
          </span>
        </div>

        {/* Arrow */}
        <div
          style={{
            fontFamily: NOTEBOOK_THEME.fonts.mono,
            fontSize: 54,
            fontWeight: 700,
            color: NOTEBOOK_THEME.colors.amber,
          }}
        >
          ⇒
        </div>

        {/* Right 3 token tiles */}
        <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
          {tokens.map((item) => (
            <div
              key={item.tok}
              style={{
                minWidth: 162,
                padding: "20px 24px",
                borderRadius: 20,
                background: NOTEBOOK_THEME.colors.paper,
                border: `2px solid ${NOTEBOOK_THEME.colors.blueBorder}`,
                boxShadow: tileShadow,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                gap: 12,
              }}
            >
              <span
                style={{
                  fontFamily: NOTEBOOK_THEME.fonts.mono,
                  fontSize: 44,
                  fontWeight: 700,
                  color: NOTEBOOK_THEME.colors.blue,
                }}
              >
                {item.tok}
              </span>
              <span
                style={{
                  padding: "6px 18px",
                  borderRadius: 10,
                  background: NOTEBOOK_THEME.colors.amberSoft,
                  border: `1.5px solid ${NOTEBOOK_THEME.colors.amberBorder}`,
                  fontFamily: NOTEBOOK_THEME.fonts.mono,
                  fontSize: 28,
                  fontWeight: 700,
                  color: NOTEBOOK_THEME.colors.amber,
                }}
              >
                #{item.id}
              </span>
            </div>
          ))}
        </div>
      </div>
    </AbsoluteFill>
  );
};
