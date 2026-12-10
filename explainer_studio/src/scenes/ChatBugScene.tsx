import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { HandCircle } from "../components/HandDrawn";
import { NOTEBOOK_THEME, cardShadow, tileShadow } from "../theme";
import type { TimelineScene } from "../types";

interface ChatBugProps {
  codeTitle?: string;
  codeLines?: string[];
  codeBadge?: string;
  codeFooterLeft?: string;
  codeFooterRight?: string;
  chatTitle?: string;
  chatBadge?: string;
  q1Prompt?: string;
  q1AnswerPrefix?: string;
  q1AnswerWrong?: string;
  q1Tag?: string;
  q2Prompt?: string;
  q2Answer?: string;
  q2Tag?: string;
  q2Strike?: boolean;
}

const DEFAULT_CODE = [
  "def quicksort(arr):",
  "    if len(arr) <= 1:",
  "        return arr",
  "    pivot = arr[len(arr) // 2]",
  "    left = [x for x in arr if x < pivot]",
  "    mid = [x for x in arr if x == pivot]",
  "    right = [x for x in arr if x > pivot]",
  "    return quicksort(left) + mid + quicksort(right)",
];

function renderCodeLine(line: string): React.ReactNode {
  const keywords = /\b(def|if|return|for|in|const|let|async|await|import|from)\b/g;
  const parts: React.ReactNode[] = [];
  let lastIndex = 0;
  for (const match of line.matchAll(keywords)) {
    const idx = match.index ?? 0;
    if (idx > lastIndex) {
      parts.push(line.slice(lastIndex, idx));
    }
    parts.push(
      <span key={`${idx}-${match[0]}`} style={{ color: NOTEBOOK_THEME.colors.blue, fontWeight: 700 }}>
        {match[0]}
      </span>
    );
    lastIndex = idx + match[0].length;
  }
  if (lastIndex < line.length) {
    parts.push(line.slice(lastIndex));
  }
  return parts;
}

export const ChatBugScene: React.FC<{ scene: TimelineScene }> = ({ scene }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = (scene.props || {}) as ChatBugProps;

  const codeLines = p.codeLines ?? DEFAULT_CODE;
  const codeTitleVal = p.codeTitle ?? "quicksort.py";
  const isLegacyCode = !p.codeTitle || p.codeTitle === "quicksort.py";
  const footerLeft =
    p.codeFooterLeft ?? (isLegacyCode ? "pytest tests/test_quicksort.py" : `run ${codeTitleVal}`);
  const footerRight = p.codeFooterRight ?? (isLegacyCode ? "12/12 passed" : "✓ ready");

  const q1HighlightText = p.q1AnswerWrong ?? "2 个 r";
  const isLegacyQ1 = !p.q1AnswerWrong || p.q1AnswerWrong === "2 个 r";
  const isLegacyQ2 = !p.q2Answer || p.q2Answer === "9.11 > 9.9";
  const chatBadge = p.chatBadge ?? (isLegacyQ1 ? "翻车实录" : "现场对比");
  const q1Tag = p.q1Tag !== undefined ? p.q1Tag : isLegacyQ1 ? "? 实际 3 个" : "";
  const q2Tag = p.q2Tag !== undefined ? p.q2Tag : isLegacyQ2 ? "✗ 数学翻车" : "";
  const showQ2Strike =
    p.q2Strike !== undefined ? p.q2Strike : isLegacyQ2 || q2Tag.startsWith("✗");
  const cjkLen = (q1HighlightText.match(/[\u4e00-\u9fff]/g) || []).length;
  const otherLen = q1HighlightText.length - cjkLen;
  const circleWidth = isLegacyQ1
    ? 132
    : Math.max(128, Math.min(420, cjkLen * 30 + otherLen * 17 + 44));
  const q1AccentColor =
    isLegacyQ1 || Boolean(q1Tag) ? NOTEBOOK_THEME.colors.red : NOTEBOOK_THEME.colors.amber;

  const codeDoneF = scene.cues.code_done ?? 45;
  const bugRF = scene.cues.bug_r ?? 88;
  const showNumF = scene.cues.show_num ?? 138;
  const bugNumF = scene.cues.bug_num ?? 172;

  const cardEnter = spring({
    frame,
    fps,
    config: NOTEBOOK_THEME.springs.gentle,
  });
  const cardY = interpolate(cardEnter, [0, 1], [24, 0]);
  const codeDoneSpr = spring({
    frame: Math.max(0, frame - codeDoneF),
    fps,
    config: NOTEBOOK_THEME.springs.snappy,
  });
  const q1Spr = spring({
    frame: Math.max(0, frame - Math.max(18, codeDoneF + 6)),
    fps,
    config: NOTEBOOK_THEME.springs.snappy,
  });
  const q2Spr = spring({
    frame: Math.max(0, frame - showNumF),
    fps,
    config: NOTEBOOK_THEME.springs.snappy,
  });
  const bugNumSpr = spring({
    frame: Math.max(0, frame - bugNumF),
    fps,
    config: NOTEBOOK_THEME.springs.stamp,
  });

  const revealLineEnd = Math.max(20, codeDoneF - 4);
  const visibleLines = interpolate(frame, [4, revealLineEnd], [1, codeLines.length], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <div
      style={{
        width: "100%",
        height: "100%",
        display: "flex",
        flexDirection: "column",
        justifyContent: "center",
        gap: 28,
        opacity: cardEnter,
        transform: `translateY(${cardY}px)`,
      }}
    >
      {/* Main dual-card comparison grid */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "1.04fr 0.96fr",
          gap: 36,
          alignItems: "stretch",
        }}
      >
        {/* Left Card: Algorithm Code Card */}
        <div
          style={{
            background: NOTEBOOK_THEME.colors.card,
            border: `1.5px solid ${
              frame >= codeDoneF ? NOTEBOOK_THEME.colors.greenBorder : NOTEBOOK_THEME.colors.border
            }`,
            borderRadius: 22,
            boxShadow: cardShadow,
            overflow: "hidden",
            display: "flex",
            flexDirection: "column",
            minHeight: 540,
          }}
        >
          {/* Card Chrome Header */}
          <div
            style={{
              padding: "18px 26px",
              borderBottom: `1px solid ${NOTEBOOK_THEME.colors.border}`,
              background: NOTEBOOK_THEME.colors.cardWarm,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
            }}
          >
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <div style={{ display: "flex", gap: 7 }}>
                <span style={{ width: 11, height: 11, borderRadius: "50%", background: "#D8CFC0" }} />
                <span style={{ width: 11, height: 11, borderRadius: "50%", background: "#D8CFC0" }} />
                <span style={{ width: 11, height: 11, borderRadius: "50%", background: "#D8CFC0" }} />
              </div>
              <span
                style={{
                  fontFamily: NOTEBOOK_THEME.fonts.mono,
                  fontSize: 19,
                  fontWeight: 600,
                  color: NOTEBOOK_THEME.colors.inkSoft,
                }}
              >
                {codeTitleVal}
              </span>
            </div>

            {frame >= codeDoneF ? (
              <div
                style={{
                  padding: "6px 14px",
                  borderRadius: 999,
                  background: NOTEBOOK_THEME.colors.greenSoft,
                  border: `1px solid ${NOTEBOOK_THEME.colors.greenBorder}`,
                  color: NOTEBOOK_THEME.colors.green,
                  fontFamily: NOTEBOOK_THEME.fonts.mono,
                  fontSize: 16,
                  fontWeight: 700,
                  transform: `scale(${interpolate(codeDoneSpr, [0, 1], [0.85, 1])})`,
                  opacity: codeDoneSpr,
                }}
              >
                ✓ {p.codeBadge ?? "3.1s · 全部通过"}
              </div>
            ) : (
              <div
                style={{
                  padding: "6px 14px",
                  borderRadius: 999,
                  background: NOTEBOOK_THEME.colors.blueSoft,
                  color: NOTEBOOK_THEME.colors.blue,
                  fontFamily: NOTEBOOK_THEME.fonts.mono,
                  fontSize: 16,
                  fontWeight: 600,
                }}
              >
                生成代码中…
              </div>
            )}
          </div>

          {/* Code Body */}
          <div
            style={{
              padding: "28px 30px",
              fontFamily: NOTEBOOK_THEME.fonts.mono,
              fontSize: 21,
              lineHeight: 1.72,
              color: NOTEBOOK_THEME.colors.ink,
              flex: 1,
              display: "flex",
              flexDirection: "column",
              justifyContent: "center",
              gap: 4,
            }}
          >
            {codeLines.map((line, idx) => {
              const show = visibleLines >= idx + 0.3;
              const lineOpacity = interpolate(visibleLines, [idx, idx + 0.85], [0, 1], {
                extrapolateLeft: "clamp",
                extrapolateRight: "clamp",
              });
              return (
                <div
                  key={idx}
                  style={{
                    display: "flex",
                    alignItems: "baseline",
                    gap: 18,
                    opacity: show ? lineOpacity : 0,
                  }}
                >
                  <span
                    style={{
                      width: 26,
                      textAlign: "right",
                      color: NOTEBOOK_THEME.colors.pencil,
                      fontSize: 16,
                      userSelect: "none",
                      fontVariantNumeric: "tabular-nums",
                    }}
                  >
                    {idx + 1}
                  </span>
                  <span style={{ whiteSpace: "pre" }}>{renderCodeLine(line)}</span>
                </div>
              );
            })}
          </div>

          {/* Bottom Check Bar */}
          <div
            style={{
              padding: "16px 26px",
              borderTop: `1px solid ${NOTEBOOK_THEME.colors.border}`,
              background:
                frame >= codeDoneF
                  ? "rgba(42, 123, 98, 0.05)"
                  : NOTEBOOK_THEME.colors.cardWarm,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              fontFamily: NOTEBOOK_THEME.fonts.mono,
              fontSize: 16,
              color:
                frame >= codeDoneF ? NOTEBOOK_THEME.colors.green : NOTEBOOK_THEME.colors.muted,
            }}
          >
            <span>{footerLeft}</span>
            <span>{frame >= codeDoneF ? footerRight : "running..."}</span>
          </div>
        </div>

        {/* Right Card: LLM Chat Bug Card */}
        <div
          style={{
            background: NOTEBOOK_THEME.colors.card,
            border: `1.5px solid ${NOTEBOOK_THEME.colors.border}`,
            borderRadius: 22,
            boxShadow: cardShadow,
            overflow: "hidden",
            display: "flex",
            flexDirection: "column",
            minHeight: 540,
          }}
        >
          <div
            style={{
              padding: "18px 26px",
              borderBottom: `1px solid ${NOTEBOOK_THEME.colors.border}`,
              background: NOTEBOOK_THEME.colors.cardWarm,
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
            }}
          >
            <span
              style={{
                fontFamily: NOTEBOOK_THEME.fonts.sans,
                fontSize: 20,
                fontWeight: 700,
                color: NOTEBOOK_THEME.colors.ink,
              }}
            >
              {p.chatTitle ?? "LLM 对话现场"}
            </span>
            <span
              style={{
                padding: "5px 12px",
                borderRadius: 8,
                background:
                  isLegacyQ1 || Boolean(q1Tag)
                    ? NOTEBOOK_THEME.colors.redSoft
                    : NOTEBOOK_THEME.colors.amberSoft,
                color:
                  isLegacyQ1 || Boolean(q1Tag)
                    ? NOTEBOOK_THEME.colors.red
                    : NOTEBOOK_THEME.colors.amber,
                fontFamily: NOTEBOOK_THEME.fonts.mono,
                fontSize: 15,
                fontWeight: 700,
              }}
            >
              {chatBadge}
            </span>
          </div>

          <div
            style={{
              padding: "30px 30px",
              flex: 1,
              display: "flex",
              flexDirection: "column",
              justifyContent: "space-evenly",
              gap: 24,
            }}
          >
            {/* Question 1 */}
            <div
              style={{
                display: "flex",
                flexDirection: "column",
                gap: 14,
                opacity: frame >= Math.max(18, codeDoneF + 6) ? q1Spr : 0,
                transform: `translateY(${interpolate(q1Spr, [0, 1], [14, 0])}px)`,
              }}
            >
              <div style={{ display: "flex", justifyContent: "flex-end" }}>
                <div
                  style={{
                    padding: "13px 20px",
                    borderRadius: "16px 16px 4px 16px",
                    background: NOTEBOOK_THEME.colors.blueSoft,
                    border: `1px solid ${NOTEBOOK_THEME.colors.blueBorder}`,
                    color: NOTEBOOK_THEME.colors.ink,
                    fontSize: 23,
                    fontWeight: 600,
                  }}
                >
                  {p.q1Prompt ?? "strawberry 里有几个 r？"}
                </div>
              </div>

              <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
                <div
                  style={{
                    position: "relative",
                    padding: "16px 24px",
                    borderRadius: "16px 16px 16px 4px",
                    background: NOTEBOOK_THEME.colors.paper,
                    border: `1.5px solid ${NOTEBOOK_THEME.colors.border}`,
                    boxShadow: tileShadow,
                    fontSize: 26,
                    fontWeight: 700,
                    color: NOTEBOOK_THEME.colors.ink,
                    display: "inline-flex",
                    alignItems: "center",
                    gap: 10,
                  }}
                >
                  <span>{p.q1AnswerPrefix ?? "一共有"}</span>
                  <span style={{ position: "relative", display: "inline-block", padding: "2px 10px" }}>
                    <span
                      style={{
                        color: frame >= bugRF ? q1AccentColor : NOTEBOOK_THEME.colors.ink,
                      }}
                    >
                      {q1HighlightText}
                    </span>
                    <HandCircle
                      width={circleWidth}
                      height={56}
                      startFrame={bugRF}
                      durationFrames={15}
                      color={q1AccentColor}
                      strokeWidth={4}
                      style={
                        isLegacyQ1
                          ? { left: -12, top: -6 }
                          : { left: "50%", transform: "translateX(-50%)", top: -6 }
                      }
                    />
                  </span>
                </div>

                {q1Tag && frame >= bugRF + 6 && (
                  <div
                    style={{
                      padding: "8px 14px",
                      borderRadius: 10,
                      background: NOTEBOOK_THEME.colors.redSoft,
                      border: `1px solid ${NOTEBOOK_THEME.colors.redBorder}`,
                      color: NOTEBOOK_THEME.colors.red,
                      fontFamily: NOTEBOOK_THEME.fonts.mono,
                      fontSize: 18,
                      fontWeight: 700,
                    }}
                  >
                    {q1Tag}
                  </div>
                )}
              </div>
            </div>

            {/* Subtle hand-drawn divider */}
            <div
              style={{
                height: 1,
                borderTop: `1.5px dashed ${NOTEBOOK_THEME.colors.borderStrong}`,
                opacity: frame >= showNumF ? 0.9 : 0.25,
              }}
            />

            {/* Question 2 */}
            <div
              style={{
                display: "flex",
                flexDirection: "column",
                gap: 14,
                opacity: frame >= showNumF ? q2Spr : 0,
                transform: `translateY(${interpolate(q2Spr, [0, 1], [16, 0])}px)`,
              }}
            >
              <div style={{ display: "flex", justifyContent: "flex-end" }}>
                <div
                  style={{
                    padding: "13px 20px",
                    borderRadius: "16px 16px 4px 16px",
                    background: NOTEBOOK_THEME.colors.blueSoft,
                    border: `1px solid ${NOTEBOOK_THEME.colors.blueBorder}`,
                    color: NOTEBOOK_THEME.colors.ink,
                    fontSize: 23,
                    fontWeight: 600,
                  }}
                >
                  {p.q2Prompt ?? "9.11 和 9.9 哪个大？"}
                </div>
              </div>

              <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
                <div
                  style={{
                    position: "relative",
                    padding: "16px 24px",
                    borderRadius: "16px 16px 16px 4px",
                    background: NOTEBOOK_THEME.colors.paper,
                    border: `1.5px solid ${
                      showQ2Strike && frame >= bugNumF
                        ? NOTEBOOK_THEME.colors.redBorder
                        : NOTEBOOK_THEME.colors.border
                    }`,
                    boxShadow: tileShadow,
                    fontFamily: NOTEBOOK_THEME.fonts.mono,
                    fontSize: 28,
                    fontWeight: 700,
                    color:
                      showQ2Strike && frame >= bugNumF
                        ? NOTEBOOK_THEME.colors.red
                        : NOTEBOOK_THEME.colors.ink,
                  }}
                >
                  <span>{p.q2Answer ?? "9.11 > 9.9"}</span>
                  {showQ2Strike && frame >= bugNumF && (
                    <div
                      style={{
                        position: "absolute",
                        left: 16,
                        right: 16,
                        top: "50%",
                        height: 3.5,
                        background: NOTEBOOK_THEME.colors.red,
                        borderRadius: 4,
                        transform: `scaleX(${Math.min(1, bugNumSpr)})`,
                        transformOrigin: "left center",
                      }}
                    />
                  )}
                </div>

                {q2Tag && frame >= bugNumF && (
                  <div
                    style={{
                      padding: "8px 14px",
                      borderRadius: 10,
                      background: NOTEBOOK_THEME.colors.redSoft,
                      border: `1px solid ${NOTEBOOK_THEME.colors.redBorder}`,
                      color: NOTEBOOK_THEME.colors.red,
                      fontFamily: NOTEBOOK_THEME.fonts.mono,
                      fontSize: 18,
                      fontWeight: 700,
                      transform: `scale(${interpolate(bugNumSpr, [0, 1], [1.25, 1])})`,
                      opacity: bugNumSpr,
                    }}
                  >
                    {q2Tag}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
