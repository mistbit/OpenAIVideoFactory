import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { HighlighterSweep, NoteStamp } from "../components/HandDrawn";
import { NOTEBOOK_THEME, cardShadow, tileShadow } from "../theme";
import type { TimelineScene } from "../types";

interface TitleRevealProps {
  word?: string;
  targetLetter?: string;
  tokens?: string[];
  tokenIds?: number[];
  marginNote?: string;
  stampText?: string;
  phase2Tag?: string;
  coverEyebrow?: string;
  coverTitle?: string;
  coverHighlight?: string;
  coverSubtitle?: string;
}

export const TitleRevealScene: React.FC<{ scene: TimelineScene }> = ({ scene }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = (scene.props || {}) as TitleRevealProps;

  const word = p.word ?? "strawberry";
  const targetLetter = p.targetLetter ?? "r";
  const tokens = p.tokens ?? ["str", "aw", "berry"];
  const tokenIds = p.tokenIds ?? [496, 675, 15717];
  const isLegacyWord = word.toLowerCase() === "strawberry";

  const cutIndices = new Set<number>();
  let cutAcc = 0;
  for (let i = 0; i < tokens.length - 1; i++) {
    cutAcc += tokens[i].length;
    cutIndices.add(cutAcc - 1);
  }

  const cTitle = p.coverTitle || scene.title || "核心拆解";
  const cHigh = p.coverHighlight ?? (isLegacyWord ? "数不清" : "");
  const cIdx = cHigh ? cTitle.indexOf(cHigh) : -1;
  const cBefore = cIdx >= 0 ? cTitle.slice(0, cIdx) : cTitle;
  const cAfter = cIdx >= 0 ? cTitle.slice(cIdx + cHigh.length) : "";

  const highlightF = scene.cues.highlight_letters ?? 24;
  const neverSeenF = scene.cues.never_seen ?? 68;
  const openCoverF = scene.cues.open_cover ?? 138;

  const letters = word.split("");
  let rCounter = 0;

  const phase1Opacity = interpolate(frame, [openCoverF - 2, openCoverF + 8], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const phase2Opacity = interpolate(frame, [openCoverF, openCoverF + 10], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const phase2Spr = spring({
    frame: Math.max(0, frame - openCoverF),
    fps,
    config: NOTEBOOK_THEME.springs.gentle,
  });

  const neverSpr = spring({
    frame: Math.max(0, frame - neverSeenF),
    fps,
    config: NOTEBOOK_THEME.springs.snappy,
  });
  const idFlipSpr = spring({
    frame: Math.max(0, frame - (neverSeenF + 14)),
    fps,
    config: NOTEBOOK_THEME.springs.snappy,
  });

  return (
    <div style={{ position: "relative", width: "100%", height: "100%" }}>
      {/* PHASE 1: Letter reality vs Token reality */}
      {phase1Opacity > 0.01 && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            gap: 34,
            opacity: phase1Opacity,
          }}
        >
          <div
            style={{
              padding: "8px 20px",
              borderRadius: 999,
              background: NOTEBOOK_THEME.colors.card,
              border: `1px solid ${NOTEBOOK_THEME.colors.border}`,
              fontFamily: NOTEBOOK_THEME.fonts.mono,
              fontSize: 18,
              color: NOTEBOOK_THEME.colors.muted,
              letterSpacing: "0.04em",
            }}
          >
            HUMAN VIEW · 人类眼中的逐字拼写
          </div>

          {/* Row 1: 10 individual letter boxes */}
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 12,
              opacity: interpolate(neverSpr, [0, 1], [1, 0.36]),
              transform: `scale(${interpolate(neverSpr, [0, 1], [1, 0.94])})`,
            }}
          >
            {letters.map((ch, idx) => {
              const isTarget = ch === targetLetter;
              const rIndex = isTarget ? ++rCounter : 0;
              const isLit = isTarget && frame >= highlightF;
              const cutAfter = cutIndices.has(idx);

              return (
                <React.Fragment key={idx}>
                  <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 8 }}>
                    <div
                      style={{
                        width: word.length > 11 ? 72 : 78,
                        height: 92,
                        borderRadius: 14,
                        background: isLit
                          ? NOTEBOOK_THEME.colors.amberSoft
                          : NOTEBOOK_THEME.colors.card,
                        border: `2px solid ${
                          isLit
                            ? NOTEBOOK_THEME.colors.amber
                            : NOTEBOOK_THEME.colors.border
                        }`,
                        boxShadow: tileShadow,
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "center",
                        fontFamily: NOTEBOOK_THEME.fonts.mono,
                        fontSize: 44,
                        fontWeight: 700,
                        color: isLit
                          ? NOTEBOOK_THEME.colors.amber
                          : NOTEBOOK_THEME.colors.ink,
                      }}
                    >
                      {ch}
                    </div>
                    <span
                      style={{
                        fontFamily: NOTEBOOK_THEME.fonts.mono,
                        fontSize: 15,
                        fontWeight: isLit ? 700 : 500,
                        color: isLit
                          ? NOTEBOOK_THEME.colors.amber
                          : NOTEBOOK_THEME.colors.pencil,
                      }}
                    >
                      {isLit ? `${targetLetter}#${rIndex}` : idx + 1}
                    </span>
                  </div>

                  {cutAfter && frame >= neverSeenF && (
                    <div
                      style={{
                        width: 4,
                        height: 112,
                        margin: "0 4px 20px",
                        borderLeft: `3px dashed ${NOTEBOOK_THEME.colors.red}`,
                        opacity: neverSpr,
                      }}
                    />
                  )}
                </React.Fragment>
              );
            })}
          </div>

          {/* Row 2: What AI actually sees (after never_seen) */}
          {frame >= neverSeenF && (
            <div
              style={{
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                gap: 22,
                opacity: neverSpr,
                transform: `translateY(${interpolate(neverSpr, [0, 1], [22, 0])}px)`,
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 22 }}>
                {tokens.map((tok, i) => (
                  <div
                    key={tok}
                    style={{
                      display: "flex",
                      flexDirection: "column",
                      alignItems: "center",
                      gap: 10,
                      padding: "18px 34px",
                      borderRadius: 18,
                      background: NOTEBOOK_THEME.colors.card,
                      border: `2px solid ${NOTEBOOK_THEME.colors.blueBorder}`,
                      boxShadow: cardShadow,
                      minWidth: 168,
                    }}
                  >
                    <span
                      style={{
                        fontFamily: NOTEBOOK_THEME.fonts.mono,
                        fontSize: 36,
                        fontWeight: 700,
                        color: NOTEBOOK_THEME.colors.blue,
                      }}
                    >
                      {tok}
                    </span>
                    <div
                      style={{
                        padding: "5px 14px",
                        borderRadius: 8,
                        background: NOTEBOOK_THEME.colors.amberSoft,
                        border: `1px solid ${NOTEBOOK_THEME.colors.amberBorder}`,
                        fontFamily: NOTEBOOK_THEME.fonts.mono,
                        fontSize: 22,
                        fontWeight: 700,
                        color: NOTEBOOK_THEME.colors.amber,
                        opacity: idFlipSpr,
                        transform: `scale(${interpolate(idFlipSpr, [0, 1], [0.8, 1])})`,
                      }}
                    >
                      #{tokenIds[i]}
                    </div>
                  </div>
                ))}
              </div>

              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 16,
                  marginTop: 6,
                }}
              >
                <NoteStamp
                  text={p.stampText ?? (isLegacyWord ? "字母压根没见过" : "子词切块视角")}
                  startFrame={neverSeenF + 4}
                  color={NOTEBOOK_THEME.colors.red}
                  rotateDeg={-2}
                />
                <span
                  style={{
                    fontSize: 23,
                    fontWeight: 600,
                    color: NOTEBOOK_THEME.colors.inkSoft,
                  }}
                >
                  {p.marginNote ?? "AI 看到的不是字母，而是整数编号"}
                </span>
              </div>
            </div>
          )}
        </div>
      )}

      {/* PHASE 2: Warm-white Editorial Episode Title Card */}
      {frame >= openCoverF && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            opacity: phase2Opacity,
            transform: `translateY(${interpolate(phase2Spr, [0, 1], [24, 0])}px) scale(${interpolate(
              phase2Spr,
              [0, 1],
              [0.97, 1]
            )})`,
          }}
        >
          <div
            style={{
              width: 1340,
              padding: "60px 76px",
              borderRadius: 28,
              background: NOTEBOOK_THEME.colors.card,
              border: `1.5px solid ${NOTEBOOK_THEME.colors.border}`,
              boxShadow: cardShadow,
              display: "flex",
              flexDirection: "column",
              gap: 28,
            }}
          >
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
              <span
                style={{
                  padding: "8px 18px",
                  borderRadius: 999,
                  background: NOTEBOOK_THEME.colors.amberSoft,
                  border: `1px solid ${NOTEBOOK_THEME.colors.amberBorder}`,
                  fontFamily: NOTEBOOK_THEME.fonts.mono,
                  fontSize: 19,
                  fontWeight: 700,
                  color: NOTEBOOK_THEME.colors.amber,
                }}
              >
                {p.coverEyebrow ?? "AI 黑盒手记 · EP01"}
              </span>
              <span
                style={{
                  fontFamily: NOTEBOOK_THEME.fonts.mono,
                  fontSize: 18,
                  color: NOTEBOOK_THEME.colors.muted,
                }}
              >
                {p.phase2Tag ?? (isLegacyWord ? "01 / TOKENIZER" : scene.chapter || "CHAPTER")}
              </span>
            </div>

            <div
              style={{
                fontFamily: NOTEBOOK_THEME.fonts.serif,
                fontSize: 66,
                fontWeight: 700,
                lineHeight: 1.24,
                color: NOTEBOOK_THEME.colors.ink,
              }}
            >
              {isLegacyWord && (!p.coverTitle || p.coverTitle.includes("strawberry")) ? (
                <>
                  为什么 AI{" "}
                  <HighlighterSweep startFrame={openCoverF + 6} durationFrames={16}>
                    {p.coverHighlight ?? "数不清"}
                  </HighlighterSweep>{" "}
                  <span
                    style={{
                      fontFamily: NOTEBOOK_THEME.fonts.mono,
                      color: NOTEBOOK_THEME.colors.blue,
                    }}
                  >
                    strawberry
                  </span>
                  ？
                </>
              ) : (
                <>
                  <span>{cBefore}</span>
                  {cIdx >= 0 && (
                    <HighlighterSweep startFrame={openCoverF + 6} durationFrames={16}>
                      {cHigh}
                    </HighlighterSweep>
                  )}
                  <span>{cAfter}</span>
                </>
              )}
            </div>

            <div
              style={{
                fontSize: 28,
                fontWeight: 500,
                color: NOTEBOOK_THEME.colors.muted,
              }}
            >
              {p.coverSubtitle ?? "拆解大模型的“眼睛”：Tokenizer 分词器"}
            </div>

            <div
              style={{
                marginTop: 8,
                paddingTop: 24,
                borderTop: `1px solid ${NOTEBOOK_THEME.colors.border}`,
                display: "flex",
                alignItems: "center",
                gap: 18,
              }}
            >
              {tokens.map((tok, i) => (
                <div
                  key={tok}
                  style={{
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 10,
                    padding: "10px 18px",
                    borderRadius: 12,
                    background: NOTEBOOK_THEME.colors.paper,
                    border: `1px solid ${NOTEBOOK_THEME.colors.border}`,
                    fontFamily: NOTEBOOK_THEME.fonts.mono,
                    fontSize: 22,
                  }}
                >
                  <span style={{ color: NOTEBOOK_THEME.colors.blue, fontWeight: 700 }}>{tok}</span>
                  <span style={{ color: NOTEBOOK_THEME.colors.pencil }}>→</span>
                  <span style={{ color: NOTEBOOK_THEME.colors.amber, fontWeight: 700 }}>
                    {tokenIds[i]}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
