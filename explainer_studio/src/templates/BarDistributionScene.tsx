import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { HighlighterSweep, NoteStamp } from "../components/HandDrawn";
import { MetricBar, NoteCard, StatusPill } from "../components/NotebookPrimitives";
import { NOTEBOOK_THEME } from "../theme";
import type { TimelineScene } from "../types";

export interface DistributionBarItem {
  label: string;
  value?: number;
  pct?: number;
  tag?: string;
  tone?: "blue" | "amber" | "green" | "red" | "neutral";
  highlight?: boolean;
}

interface BarDistributionProps {
  badge?: string;
  prompt?: string;
  callout?: string;
  formula?: string;
  unit?: string;
  bars?: DistributionBarItem[];
}

const DEFAULT_BARS: DistributionBarItem[] = [
  { label: "token_A", value: 64, tag: "TOP-1", tone: "blue", highlight: true },
  { label: "token_B", value: 23, tag: "次优", tone: "green" },
  { label: "token_C", value: 9, tag: "长尾", tone: "amber" },
  { label: "其他", value: 4, tag: "噪声", tone: "neutral" },
];

export const BarDistributionScene: React.FC<{ scene: TimelineScene }> = ({ scene }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = (scene.props || {}) as BarDistributionProps;

  const bars = Array.isArray(p.bars) && p.bars.length > 0 ? p.bars : DEFAULT_BARS;
  const badge = p.badge ?? "DISTRIBUTION · 概率分布";
  const prompt = p.prompt ?? scene.title ?? "候选分布对比";
  const callout = p.callout ?? "最高概率项主宰下一词采样方向";
  const formula = p.formula ?? "P(y | x) = softmax(logits / T)";
  const unit = p.unit ?? "%";

  const cueValues = Object.values(scene.cues || {}).sort((a, b) => a - b);
  const showF = scene.cues.dist_show ?? cueValues[0] ?? 10;
  const peakF = scene.cues.dist_peak ?? cueValues[cueValues.length - 1] ?? Math.max(showF + 28, 48);

  const values = bars.map((b) => Number(b.value ?? b.pct ?? 0));
  const maxValue = Math.max(100, ...values);
  const headSpr = spring({ frame, fps, config: NOTEBOOK_THEME.springs.gentle });

  return (
    <div
      style={{
        height: "100%",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        gap: 22,
        padding: "16px 8px",
        boxSizing: "border-box",
      }}
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 20,
          opacity: headSpr,
          transform: `translateY(${interpolate(headSpr, [0, 1], [10, 0])}px)`,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 14, minWidth: 0 }}>
          <StatusPill tone="blue">{badge}</StatusPill>
          <h2
            style={{
              margin: 0,
              fontFamily: NOTEBOOK_THEME.fonts.serif,
              fontSize: 34,
              fontWeight: 700,
              color: NOTEBOOK_THEME.colors.ink,
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
            }}
          >
            {prompt}
          </h2>
        </div>

        <StatusPill tone="neutral" mono>
          {formula}
        </StatusPill>
      </div>

      <NoteCard
        style={{
          flex: 1,
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          gap: 16,
          padding: "24px 32px",
        }}
      >
        {bars.slice(0, 5).map((bar, idx) => (
          <MetricBar
            key={`${bar.label}-${idx}`}
            label={bar.label}
            value={Number(bar.value ?? bar.pct ?? 0)}
            maxValue={maxValue}
            unit={unit}
            tag={bar.tag}
            tone={bar.tone ?? (bar.highlight ? "blue" : "amber")}
            highlight={Boolean(bar.highlight && frame >= peakF)}
            startFrame={showF + idx * 6}
          />
        ))}
      </NoteCard>

      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: 24,
        }}
      >
        <NoteCard warm style={{ flex: 1, padding: "16px 24px" }}>
          <span style={{ fontSize: 23, fontWeight: 600, color: NOTEBOOK_THEME.colors.ink }}>
            <HighlighterSweep startFrame={peakF} durationFrames={15}>
              {callout}
            </HighlighterSweep>
          </span>
        </NoteCard>
        <NoteStamp text={scene.subtitle || "SOFTMAX VIEW"} startFrame={peakF} rotateDeg={-2.5} />
      </div>
    </div>
  );
};
