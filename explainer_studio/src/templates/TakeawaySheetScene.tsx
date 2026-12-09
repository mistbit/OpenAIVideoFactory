import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { HighlighterSweep, NoteStamp } from "../components/HandDrawn";
import { NoteCard, StatusPill } from "../components/NotebookPrimitives";
import { NOTEBOOK_THEME } from "../theme";
import type { TimelineScene } from "../types";

export interface TakeawayCardItem {
  cue?: string;
  badge?: string;
  title: string;
  body: string;
  highlight?: boolean;
}

interface TakeawaySheetProps {
  headline?: string;
  stampText?: string;
  nextEpisode?: string;
  cards?: TakeawayCardItem[];
}

const DEFAULT_CARDS: TakeawayCardItem[] = [
  {
    cue: "takeaway_1",
    badge: "01",
    title: "表示先于推理",
    body: "输入文本如何切块，直接决定了模型看到的真实单元。",
    highlight: true,
  },
  {
    cue: "takeaway_2",
    badge: "02",
    title: "语感偏差可解释",
    body: "很多“低级幻觉”本质上是离散索引序列对齐差异。",
  },
  {
    cue: "takeaway_outro",
    badge: "03",
    title: "工程防坑原则",
    body: "遇到字符统计、精确算数场景时，配合代码执行或结构化拆分。",
  },
];

export const TakeawaySheetScene: React.FC<{ scene: TimelineScene }> = ({ scene }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = (scene.props || {}) as TakeawaySheetProps;

  const cards = Array.isArray(p.cards) && p.cards.length > 0 ? p.cards : DEFAULT_CARDS;
  const headline = p.headline ?? scene.title ?? "带走这几条核心工程直觉";
  const stampText = p.stampText ?? "FIELD NOTES · 小结";
  const nextEpisode = p.nextEpisode ?? scene.subtitle ?? "";

  const cueValues = Object.values(scene.cues || {}).sort((a, b) => a - b);
  const cardTriggers = cards.map((c, idx) => {
    if (c.cue && typeof scene.cues[c.cue] === "number") return scene.cues[c.cue];
    if (typeof cueValues[idx] === "number") return cueValues[idx];
    return 10 + idx * 28;
  });
  const stampStart = Math.max(...cardTriggers, 16);

  return (
    <div
      style={{
        height: "100%",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        gap: 24,
        padding: "18px 8px",
        boxSizing: "border-box",
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 20,
        }}
      >
        <h2
          style={{
            margin: 0,
            fontFamily: NOTEBOOK_THEME.fonts.serif,
            fontSize: 42,
            fontWeight: 700,
            color: NOTEBOOK_THEME.colors.ink,
          }}
        >
          <HighlighterSweep startFrame={4} durationFrames={16} color={NOTEBOOK_THEME.colors.blueSoft}>
            {headline}
          </HighlighterSweep>
        </h2>
        <NoteStamp text={stampText} startFrame={stampStart} rotateDeg={-3} />
      </div>

      <div
        style={{
          flex: 1,
          display: "grid",
          gridTemplateColumns: `repeat(${Math.min(cards.length, 3)}, minmax(0, 1fr))`,
          gap: 24,
          alignItems: "stretch",
        }}
      >
        {cards.slice(0, 4).map((card, idx) => {
          const trig = cardTriggers[idx];
          const spr = spring({
            frame: Math.max(0, frame - trig),
            fps,
            config: NOTEBOOK_THEME.springs.snappy,
          });
          const tone = card.highlight ? "amber" : idx % 2 === 0 ? "blue" : "green";
          return (
            <NoteCard
              key={`${card.title}-${idx}`}
              tone={tone}
              style={{
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
                padding: "28px 26px",
                opacity: frame >= trig ? spr : 0.28,
                transform: `translateY(${interpolate(spr, [0, 1], [22, 0])}px)`,
              }}
            >
              <div>
                <StatusPill tone={tone} style={{ marginBottom: 18 }}>
                  {card.badge || `0${idx + 1}`}
                </StatusPill>
                <h3
                  style={{
                    margin: "0 0 14px",
                    fontFamily: NOTEBOOK_THEME.fonts.serif,
                    fontSize: 30,
                    fontWeight: 700,
                    color: NOTEBOOK_THEME.colors.ink,
                    lineHeight: 1.35,
                  }}
                >
                  {card.title}
                </h3>
                <p
                  style={{
                    margin: 0,
                    fontSize: 22,
                    lineHeight: 1.6,
                    color: NOTEBOOK_THEME.colors.inkSoft,
                  }}
                >
                  {card.body}
                </p>
              </div>
              <div
                style={{
                  fontFamily: NOTEBOOK_THEME.fonts.mono,
                  fontSize: 14,
                  color: NOTEBOOK_THEME.colors.pencil,
                  paddingTop: 14,
                  borderTop: `1px dashed ${NOTEBOOK_THEME.colors.border}`,
                }}
              >
                TAKEAWAY · #{idx + 1}
              </div>
            </NoteCard>
          );
        })}
      </div>

      {nextEpisode ? (
        <NoteCard
          warm
          style={{
            padding: "14px 24px",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
          }}
        >
          <span
            style={{
              fontFamily: NOTEBOOK_THEME.fonts.sans,
              fontSize: 22,
              fontWeight: 600,
              color: NOTEBOOK_THEME.colors.ink,
            }}
          >
            {nextEpisode}
          </span>
          <StatusPill tone="green">SUBSCRIBE · AI 黑盒手记</StatusPill>
        </NoteCard>
      ) : null}
    </div>
  );
};
