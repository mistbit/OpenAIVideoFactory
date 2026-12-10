import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { CurvedArrow, HighlighterSweep, NoteStamp } from "../components/HandDrawn";
import { NOTEBOOK_THEME, cardShadow, tileShadow } from "../theme";
import type { TimelineScene } from "../types";

interface DecimalItem {
  text: string;
  parts: string[];
}

interface TokenSplitProps {
  word?: string;
  encoding?: string;
  tokens?: string[];
  tokenIds?: number[];
  leftDecimal?: DecimalItem;
  rightDecimal?: DecimalItem;
  decimalNote?: string;
  lowerTitle?: string;
  stampText?: string;
}

export const TokenSplitScene: React.FC<{ scene: TimelineScene }> = ({ scene }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = (scene.props || {}) as TokenSplitProps;

  const word = p.word ?? "strawberry";
  const encoding = p.encoding ?? "cl100k_base";
  const tokens = p.tokens ?? ["str", "aw", "berry"];
  const tokenIds = p.tokenIds ?? [496, 675, 15717];
  const leftDec = p.leftDecimal ?? { text: "9.11", parts: ["9", ".", "11"] };
  const rightDec = p.rightDecimal ?? { text: "9.9", parts: ["9", ".", "9"] };
  const isLegacyDecimal = leftDec.text === "9.11" && rightDec.text === "9.9";

  const sliceF = scene.cues.slice_word ?? 24;
  const chunksF = scene.cues.show_chunks ?? 54;
  const flipF = scene.cues.flip_ids ?? 112;
  const nnF = scene.cues.enter_nn ?? 144;
  const decF = scene.cues.show_decimal ?? 186;
  const cmpF = scene.cues.compare_eleven ?? 238;
  const stampF = scene.cues.stamp_tokenizer ?? 285;

  const upperLift = interpolate(frame, [decF - 4, decF + 14], [150, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  const sliceSpr = spring({
    frame: Math.max(0, frame - sliceF),
    fps,
    config: NOTEBOOK_THEME.springs.snappy,
  });
  const chunkSpr = spring({
    frame: Math.max(0, frame - chunksF),
    fps,
    config: NOTEBOOK_THEME.springs.snappy,
  });
  const flipSpr = spring({
    frame: Math.max(0, frame - flipF),
    fps,
    config: NOTEBOOK_THEME.springs.snappy,
  });
  const nnSpr = spring({
    frame: Math.max(0, frame - nnF),
    fps,
    config: NOTEBOOK_THEME.springs.gentle,
  });
  const decSpr = spring({
    frame: Math.max(0, frame - decF),
    fps,
    config: NOTEBOOK_THEME.springs.gentle,
  });
  const cmpSpr = spring({
    frame: Math.max(0, frame - cmpF),
    fps,
    config: NOTEBOOK_THEME.springs.snappy,
  });

  return (
    <div style={{ position: "relative", width: "100%", height: "100%" }}>
      {/* UPPER WORKSPACE: strawberry -> Tokenizer Gate -> [str][aw][berry] / IDs -> Neural Network */}
      <div
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          right: 0,
          height: 318,
          transform: `translateY(${upperLift}px)`,
          background: NOTEBOOK_THEME.colors.card,
          border: `1.5px solid ${NOTEBOOK_THEME.colors.border}`,
          borderRadius: 22,
          boxShadow: cardShadow,
          padding: "24px 46px",
          boxSizing: "border-box",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
        }}
      >
        {/* Top label strip */}
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <span
              style={{
                padding: "4px 12px",
                borderRadius: 8,
                background: NOTEBOOK_THEME.colors.blueSoft,
                color: NOTEBOOK_THEME.colors.blue,
                fontFamily: NOTEBOOK_THEME.fonts.mono,
                fontSize: 16,
                fontWeight: 700,
              }}
            >
              {encoding}
            </span>
            <span
              style={{
                fontSize: 20,
                fontWeight: 700,
                color: NOTEBOOK_THEME.colors.ink,
              }}
            >
              实测切词流水线
            </span>
          </div>
          <span
            style={{
              fontFamily: NOTEBOOK_THEME.fonts.mono,
              fontSize: 16,
              color: NOTEBOOK_THEME.colors.muted,
            }}
          >
            len(&quot;{word}&quot;) = {word.length} chars → {tokens.length} tokens
          </span>
        </div>

        {/* Horizontal Diagram Stage (exact 1676px layout: 344 + 72 + 196 + 72 + 560 + 72 + 360) */}
        <div
          style={{
            position: "relative",
            width: 1676,
            height: 214,
            display: "flex",
            alignItems: "center",
            gap: 72,
          }}
        >
          {/* Animated connector SVGs in exact 72px gaps */}
          <svg
            width="1676"
            height="214"
            viewBox="0 0 1676 214"
            style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
          >
            <CurvedArrow
              x1={354}
              y1={107}
              x2={406}
              y2={107}
              bend={0}
              startFrame={sliceF}
              color={NOTEBOOK_THEME.colors.pencil}
            />
            <CurvedArrow
              x1={622}
              y1={107}
              x2={674}
              y2={107}
              bend={0}
              startFrame={chunksF}
              color={NOTEBOOK_THEME.colors.blue}
            />
            <CurvedArrow
              x1={1254}
              y1={107}
              x2={1306}
              y2={107}
              bend={0}
              startFrame={nnF}
              color={NOTEBOOK_THEME.colors.amber}
            />
          </svg>

          {/* 1. Raw input word with scissor cut markers */}
          <div
            style={{
              width: 344,
              boxSizing: "border-box",
              padding: "20px 18px",
              borderRadius: 16,
              background: NOTEBOOK_THEME.colors.paper,
              border: `1.5px solid ${NOTEBOOK_THEME.colors.border}`,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 10,
              zIndex: 2,
            }}
          >
            <span
              style={{
                fontFamily: NOTEBOOK_THEME.fonts.mono,
                fontSize: 14,
                color: NOTEBOOK_THEME.colors.muted,
              }}
            >
              INPUT TEXT
            </span>
            <div
              style={{
                position: "relative",
                fontFamily: NOTEBOOK_THEME.fonts.mono,
                fontSize: word.length > 10 ? 30 : 36,
                fontWeight: 700,
                letterSpacing: "0.02em",
                color: NOTEBOOK_THEME.colors.ink,
                display: "flex",
                alignItems: "center",
                flexWrap: "nowrap",
                whiteSpace: "nowrap",
              }}
            >
              {tokens.map((tok, tIdx) => (
                <React.Fragment key={`${tIdx}-${tok}`}>
                  <span>{tok}</span>
                  {tIdx < tokens.length - 1 && frame >= sliceF && (
                    <span
                      style={{
                        display: "inline-block",
                        width: 3,
                        height: 44,
                        margin: "0 4px",
                        borderLeft: `3px dashed ${NOTEBOOK_THEME.colors.red}`,
                        transform: `scaleY(${sliceSpr})`,
                      }}
                    />
                  )}
                </React.Fragment>
              ))}
            </div>
          </div>

          {/* 2. Tokenizer Gate */}
          <div
            style={{
              width: 196,
              boxSizing: "border-box",
              padding: "20px 14px",
              borderRadius: 16,
              background: NOTEBOOK_THEME.colors.cardWarm,
              border: `2px solid ${
                frame >= sliceF ? NOTEBOOK_THEME.colors.amber : NOTEBOOK_THEME.colors.borderStrong
              }`,
              boxShadow: tileShadow,
              display: "flex",
              flexDirection: "column",
              alignItems: "center",
              gap: 8,
              zIndex: 2,
            }}
          >
            <span
              style={{
                fontFamily: NOTEBOOK_THEME.fonts.mono,
                fontSize: 14,
                fontWeight: 700,
                color: NOTEBOOK_THEME.colors.amber,
              }}
            >
              TOKENIZER
            </span>
            <span style={{ fontSize: 22, fontWeight: 700, color: NOTEBOOK_THEME.colors.ink }}>
              查表切词
            </span>
            <span
              style={{
                fontFamily: NOTEBOOK_THEME.fonts.mono,
                fontSize: 14,
                color: NOTEBOOK_THEME.colors.muted,
              }}
            >
              100K 词表
            </span>
          </div>

          {/* 3. Three Token Tiles + Flipped IDs */}
          <div
            style={{
              width: 560,
              boxSizing: "border-box",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              gap: 16,
              zIndex: 2,
              opacity: frame >= chunksF ? chunkSpr : 0.15,
              transform: `scale(${frame >= chunksF ? interpolate(chunkSpr, [0, 1], [0.92, 1]) : 0.94})`,
            }}
          >
            {tokens.map((tok, i) => (
              <div
                key={tok}
                style={{
                  flex: 1,
                  padding: "16px 14px",
                  borderRadius: 16,
                  background: NOTEBOOK_THEME.colors.paper,
                  border: `2px solid ${
                    frame >= flipF
                      ? NOTEBOOK_THEME.colors.amberBorder
                      : NOTEBOOK_THEME.colors.blueBorder
                  }`,
                  boxShadow: tileShadow,
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "center",
                  gap: 10,
                }}
              >
                <span
                  style={{
                    fontFamily: NOTEBOOK_THEME.fonts.mono,
                    fontSize: 29,
                    fontWeight: 700,
                    color: NOTEBOOK_THEME.colors.blue,
                  }}
                >
                  {tok}
                </span>
                <div
                  style={{
                    width: "100%",
                    textAlign: "center",
                    padding: "6px 0",
                    borderRadius: 9,
                    background:
                      frame >= flipF
                        ? NOTEBOOK_THEME.colors.amberSoft
                        : NOTEBOOK_THEME.colors.paperDeep,
                    border: `1px solid ${
                      frame >= flipF
                        ? NOTEBOOK_THEME.colors.amberBorder
                        : NOTEBOOK_THEME.colors.border
                    }`,
                    fontFamily: NOTEBOOK_THEME.fonts.mono,
                    fontSize: 21,
                    fontWeight: 700,
                    color:
                      frame >= flipF
                        ? NOTEBOOK_THEME.colors.amber
                        : NOTEBOOK_THEME.colors.pencil,
                    transform:
                      frame >= flipF
                        ? `scale(${interpolate(flipSpr, [0, 1], [0.85, 1])})`
                        : "scale(1)",
                  }}
                >
                  {frame >= flipF ? `${tokenIds[i]}` : "Token"}
                </div>
              </div>
            ))}
          </div>

          {/* 4. Neural Network Block */}
          <div
            style={{
              width: 360,
              boxSizing: "border-box",
              padding: "22px 24px",
              borderRadius: 18,
              background: NOTEBOOK_THEME.colors.darkSlate,
              color: "#F9FAFB",
              boxShadow: tileShadow,
              display: "flex",
              flexDirection: "column",
              gap: 10,
              zIndex: 2,
              opacity: frame >= nnF ? nnSpr : 0.28,
              transform: `translateX(${frame >= nnF ? interpolate(nnSpr, [0, 1], [18, 0]) : 18}px)`,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
              <span
                style={{
                  fontFamily: NOTEBOOK_THEME.fonts.mono,
                  fontSize: 14,
                  color: NOTEBOOK_THEME.colors.darkSlateMuted,
                }}
              >
                NEURAL NETWORK
              </span>
              <span
                style={{
                  width: 9,
                  height: 9,
                  borderRadius: "50%",
                  background: frame >= nnF ? "#F59E0B" : "#6B7280",
                }}
              />
            </div>
            <span style={{ fontSize: 24, fontWeight: 700 }}>神经网络黑盒</span>
            <span
              style={{
                fontFamily: NOTEBOOK_THEME.fonts.mono,
                fontSize: 16,
                color: "#D1D5DB",
              }}
            >
              [{tokenIds.join(", ")}] → Embed
            </span>
          </div>
        </div>
      </div>

      {/* LOWER WORKSPACE: 9.11 vs 9.9 Decimal Tokenization + Stamp */}
      {frame >= decF && (
        <div
          style={{
            position: "absolute",
            top: 344,
            left: 0,
            right: 0,
            height: 432,
            background: NOTEBOOK_THEME.colors.card,
            border: `1.5px solid ${NOTEBOOK_THEME.colors.border}`,
            borderRadius: 22,
            boxShadow: cardShadow,
            padding: "26px 38px",
            boxSizing: "border-box",
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            opacity: decSpr,
            transform: `translateY(${interpolate(decSpr, [0, 1], [28, 0])}px)`,
          }}
        >
          {/* Header + Ink Stamp */}
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
              <span
                style={{
                  padding: "5px 12px",
                  borderRadius: 8,
                  background: NOTEBOOK_THEME.colors.amberSoft,
                  color: NOTEBOOK_THEME.colors.amber,
                  fontFamily: NOTEBOOK_THEME.fonts.mono,
                  fontSize: 16,
                  fontWeight: 700,
                }}
              >
                CASE 02
              </span>
              <span style={{ fontSize: 24, fontWeight: 700, color: NOTEBOOK_THEME.colors.ink }}>
                {p.lowerTitle ??
                  (isLegacyDecimal
                    ? "为什么模型觉得 9.11 比 9.9 大？"
                    : scene.subtitle || scene.title || `"${leftDec.text}" vs "${rightDec.text}"`)}
              </span>
            </div>

            <NoteStamp
              text={p.stampText ?? "TOKENIZER · 分词器"}
              startFrame={stampF}
              color={NOTEBOOK_THEME.colors.amber}
              rotateDeg={-3}
            />
          </div>

          {/* Two decimal token rows side-by-side */}
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 36 }}>
            {[
              { item: leftDec, highlightVal: "11", accent: NOTEBOOK_THEME.colors.amber, bg: NOTEBOOK_THEME.colors.amberSoft, border: NOTEBOOK_THEME.colors.amberBorder },
              { item: rightDec, highlightVal: "9", accent: NOTEBOOK_THEME.colors.blue, bg: NOTEBOOK_THEME.colors.blueSoft, border: NOTEBOOK_THEME.colors.blueBorder },
            ].map(({ item, highlightVal, accent, bg, border }, rowIdx) => (
              <div
                key={item.text}
                style={{
                  padding: "24px 28px",
                  borderRadius: 18,
                  background: NOTEBOOK_THEME.colors.paper,
                  border: `1.5px solid ${NOTEBOOK_THEME.colors.border}`,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 18,
                }}
              >
                <span
                  style={{
                    fontFamily: NOTEBOOK_THEME.fonts.mono,
                    fontSize: 40,
                    fontWeight: 700,
                    color: NOTEBOOK_THEME.colors.ink,
                  }}
                >
                  &quot;{item.text}&quot;
                </span>
                <span
                  style={{
                    fontFamily: NOTEBOOK_THEME.fonts.mono,
                    fontSize: 28,
                    color: NOTEBOOK_THEME.colors.pencil,
                  }}
                >
                  →
                </span>
                <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                  {item.parts.map((part, pIdx) => {
                    const isTailCompare = pIdx === item.parts.length - 1 && frame >= cmpF;
                    const isLastCompare = rowIdx === 0 ? part === highlightVal && isTailCompare : isTailCompare;
                    return (
                      <div
                        key={`${item.text}-${pIdx}`}
                        style={{
                          minWidth: 74,
                          height: 76,
                          padding: "0 16px",
                          borderRadius: 14,
                          background: isLastCompare ? bg : NOTEBOOK_THEME.colors.card,
                          border: `2px solid ${
                            isLastCompare ? border : NOTEBOOK_THEME.colors.borderStrong
                          }`,
                          boxShadow: tileShadow,
                          display: "flex",
                          alignItems: "center",
                          justifyContent: "center",
                          fontFamily: NOTEBOOK_THEME.fonts.mono,
                          fontSize: 34,
                          fontWeight: 700,
                          color: isLastCompare ? accent : NOTEBOOK_THEME.colors.ink,
                          transform: isLastCompare
                            ? `scale(${interpolate(cmpSpr, [0, 1], [1, 1.08])})`
                            : "scale(1)",
                        }}
                      >
                        {part}
                      </div>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>

          {/* Insight callout bar */}
          <div
            style={{
              padding: "16px 26px",
              borderRadius: 14,
              background:
                frame >= cmpF ? "rgba(200, 90, 50, 0.08)" : NOTEBOOK_THEME.colors.cardWarm,
              border: `1px solid ${
                frame >= cmpF ? NOTEBOOK_THEME.colors.amberBorder : NOTEBOOK_THEME.colors.border
              }`,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              opacity: frame >= cmpF ? cmpSpr : 0.45,
            }}
          >
            {isLegacyDecimal ? (
              <>
                <div style={{ fontSize: 24, fontWeight: 600, color: NOTEBOOK_THEME.colors.ink }}>
                  在整数语感里，模型看见末尾的{" "}
                  <HighlighterSweep startFrame={cmpF} durationFrames={14}>
                    <span style={{ fontFamily: NOTEBOOK_THEME.fonts.mono, fontWeight: 700 }}>
                      11 vs 9
                    </span>
                  </HighlighterSweep>{" "}
                  → 于是把版本号逻辑套进了小数比较
                </div>
                <span
                  style={{
                    fontFamily: NOTEBOOK_THEME.fonts.mono,
                    fontSize: 19,
                    fontWeight: 700,
                    color: NOTEBOOK_THEME.colors.amber,
                  }}
                >
                  {p.decimalNote ?? "11 > 9 ？ 语感错觉"}
                </span>
              </>
            ) : (
              <>
                <div style={{ fontSize: 24, fontWeight: 600, color: NOTEBOOK_THEME.colors.ink }}>
                  {p.decimalNote || scene.subtitle || "子词切分与编码映射对比"}
                </div>
                <span
                  style={{
                    fontFamily: NOTEBOOK_THEME.fonts.mono,
                    fontSize: 19,
                    fontWeight: 700,
                    color: NOTEBOOK_THEME.colors.amber,
                  }}
                >
                  {scene.chapter || p.stampText || "TOKEN SPLIT"}
                </span>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
