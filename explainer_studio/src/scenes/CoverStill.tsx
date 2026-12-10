import React from "react";
import { AbsoluteFill } from "remotion";
import { NOTEBOOK_THEME, cardShadow, tileShadow } from "../theme";
import type { ExplainerTimelineProps } from "../types";

function cleanChapterLabel(chapter: string): string {
  return String(chapter || "")
    .replace(/^\s*0?\d+\s*[·.\-、:：]\s*/, "")
    .trim();
}

function formatCoverDuration(sec?: number): string {
  const s = Math.max(0, Math.round(Number(sec) || 0));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, "0")}`;
}

export const CoverStill: React.FC<ExplainerTimelineProps> = (props) => {
  const headline = props.cover_headline || props.title || "AI 原理解析";
  const highlight = props.cover_highlight || "";
  const badge = props.cover_badge || props.series_title;

  const idx = highlight ? headline.indexOf(highlight) : -1;
  const before = idx >= 0 ? headline.slice(0, idx) : headline;
  const after = idx >= 0 ? headline.slice(idx + highlight.length) : "";

  const scenes = Array.isArray(props.scenes) ? props.scenes : [];
  const tokenScene = scenes.find(
    (s) =>
      (s.component === "TokenSplitScene" || s.component === "TitleRevealScene") &&
      Array.isArray(s.props?.tokens) &&
      (s.props?.tokens as unknown[]).length > 0 &&
      Array.isArray(s.props?.tokenIds) &&
      (s.props?.tokenIds as unknown[]).length > 0,
  );
  const rawTokens = Array.isArray(tokenScene?.props?.tokens)
    ? (tokenScene?.props?.tokens as unknown[]).map((v) => String(v))
    : [];
  const rawTokenIds = Array.isArray(tokenScene?.props?.tokenIds)
    ? (tokenScene?.props?.tokenIds as unknown[]).map((v) => String(v))
    : [];
  const tokens = rawTokens.map((tok, i) => ({ tok, id: rawTokenIds[i] ?? "" })).slice(0, 4);
  const tokenWordRaw = String(tokenScene?.props?.word || "");
  const hasTokenHero = Boolean(
    tokenScene &&
      tokens.length > 0 &&
      (props.episode_id === "ep01-pilot" || tokenWordRaw.toLowerCase() === "strawberry"),
  );
  const tokenWord = tokenWordRaw || "strawberry";
  const tokenNote = String(
    tokenScene?.props?.decimalNote ||
      tokenScene?.subtitle ||
      "9.11 > 9.9 ？ 背后是同一套切词逻辑",
  );

  // Pick up to 4 evenly spaced roadmap scenes for general explainers (no EP01 leak)
  const roadmapIndices =
    scenes.length <= 4
      ? scenes.map((_, i) => i)
      : [
          0,
          Math.floor((scenes.length - 1) / 3),
          Math.floor(((scenes.length - 1) * 2) / 3),
          scenes.length - 1,
        ];
  const roadmapScenes = roadmapIndices.map((sIdx) => ({
    index: sIdx + 1,
    scene: scenes[sIdx],
  }));
  const cardTones = [
    { bg: NOTEBOOK_THEME.colors.blueSoft, border: NOTEBOOK_THEME.colors.blueBorder, fg: NOTEBOOK_THEME.colors.blue },
    { bg: NOTEBOOK_THEME.colors.amberSoft, border: NOTEBOOK_THEME.colors.amberBorder, fg: NOTEBOOK_THEME.colors.amber },
    { bg: NOTEBOOK_THEME.colors.greenSoft, border: NOTEBOOK_THEME.colors.greenBorder, fg: NOTEBOOK_THEME.colors.green },
    { bg: NOTEBOOK_THEME.colors.cardWarm, border: NOTEBOOK_THEME.colors.borderStrong, fg: NOTEBOOK_THEME.colors.inkSoft },
  ];

  const stampLabel = hasTokenHero
    ? "AI 的眼睛长这样"
    : `${scenes.length} 幕动画 · ${formatCoverDuration(props.duration_sec)}`;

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
            border: `2.5px solid ${hasTokenHero ? NOTEBOOK_THEME.colors.red : NOTEBOOK_THEME.colors.amberBorder}`,
            color: hasTokenHero ? NOTEBOOK_THEME.colors.red : NOTEBOOK_THEME.colors.amber,
            fontFamily: NOTEBOOK_THEME.fonts.mono,
            fontSize: 26,
            fontWeight: 700,
            transform: "rotate(-3deg)",
            background: NOTEBOOK_THEME.colors.card,
          }}
        >
          {stampLabel}
        </span>
      </div>

      {/* Main Headline */}
      <div
        style={{
          position: "relative",
          zIndex: 2,
          fontFamily: NOTEBOOK_THEME.fonts.serif,
          fontSize: headline.length > 14 ? 88 : 102,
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
      {hasTokenHero ? (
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
          {/* Left callout */}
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
                {tokenWord}
              </span>
              {tokenWord === "strawberry" && (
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
              )}
            </div>
            <span
              style={{
                fontFamily: NOTEBOOK_THEME.fonts.mono,
                fontSize: 24,
                color: NOTEBOOK_THEME.colors.muted,
              }}
            >
              {tokenNote}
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

          {/* Right token tiles */}
          <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
            {tokens.map((item) => (
              <div
                key={`${item.tok}-${item.id}`}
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
      ) : (
        <div
          style={{
            position: "relative",
            zIndex: 2,
            padding: "34px 40px",
            borderRadius: 28,
            background: NOTEBOOK_THEME.colors.card,
            border: `2px solid ${NOTEBOOK_THEME.colors.borderStrong}`,
            boxShadow: cardShadow,
            display: "flex",
            alignItems: "stretch",
            gap: 18,
          }}
        >
          {roadmapScenes.map(({ index: stepNo, scene }, idxPos) => {
            const tone = cardTones[idxPos % cardTones.length];
            const chLabel = cleanChapterLabel(scene.chapter) || `第 ${stepNo} 幕`;
            return (
              <React.Fragment key={scene.id || stepNo}>
                <div
                  style={{
                    flex: 1,
                    minWidth: 0,
                    padding: "24px 26px",
                    borderRadius: 20,
                    background: NOTEBOOK_THEME.colors.paper,
                    border: `1.5px solid ${tone.border}`,
                    boxShadow: tileShadow,
                    display: "flex",
                    flexDirection: "column",
                    justifyContent: "space-between",
                    gap: 14,
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10 }}>
                    <span
                      style={{
                        padding: "5px 14px",
                        borderRadius: 999,
                        background: tone.bg,
                        border: `1.5px solid ${tone.border}`,
                        fontFamily: NOTEBOOK_THEME.fonts.mono,
                        fontSize: 20,
                        fontWeight: 700,
                        color: tone.fg,
                        whiteSpace: "nowrap",
                      }}
                    >
                      {String(stepNo).padStart(2, "0")} · {chLabel}
                    </span>
                  </div>
                  <div
                    style={{
                      fontFamily: NOTEBOOK_THEME.fonts.sans,
                      fontSize: 28,
                      fontWeight: 800,
                      lineHeight: 1.32,
                      color: NOTEBOOK_THEME.colors.ink,
                      overflow: "hidden",
                      display: "-webkit-box",
                      WebkitLineClamp: 2,
                      WebkitBoxOrient: "vertical",
                    }}
                  >
                    {scene.title || chLabel}
                  </div>
                </div>
                {idxPos < roadmapScenes.length - 1 && (
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      fontFamily: NOTEBOOK_THEME.fonts.mono,
                      fontSize: 30,
                      fontWeight: 700,
                      color: NOTEBOOK_THEME.colors.amber,
                    }}
                  >
                    →
                  </div>
                )}
              </React.Fragment>
            );
          })}
        </div>
      )}
    </AbsoluteFill>
  );
};
