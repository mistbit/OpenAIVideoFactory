import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { HighlighterSweep } from "../components/HandDrawn";
import { NoteCard, StatusPill, toneColors } from "../components/NotebookPrimitives";
import { NOTEBOOK_THEME } from "../theme";
import type { TimelineScene } from "../types";

export interface AlgoStepItem {
  cue?: string;
  tag?: string;
  title: string;
  detail?: string;
  code?: string;
  tone?: "blue" | "amber" | "green" | "red" | "neutral";
}

interface AlgoStepBoardProps {
  badge?: string;
  inputSample?: string;
  outputSample?: string;
  note?: string;
  steps?: AlgoStepItem[];
}

const DEFAULT_STEPS: AlgoStepItem[] = [
  { cue: "step_1", tag: "STEP 01", title: "输入序列化", detail: "拆分原始文本为字节与子词片段", tone: "blue" },
  { cue: "step_2", tag: "STEP 02", title: "词表索引映射", detail: "查表把符号转化为离散整数 ID", tone: "amber" },
  { cue: "step_3", tag: "STEP 03", title: "向量查表进入网络", detail: "Embedding 层将 ID 转为高维向量", tone: "green" },
];

export const AlgoStepBoardScene: React.FC<{ scene: TimelineScene }> = ({ scene }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const p = (scene.props || {}) as AlgoStepBoardProps;

  const steps = Array.isArray(p.steps) && p.steps.length > 0 ? p.steps : DEFAULT_STEPS;
  const badge = p.badge ?? "PIPELINE · 推导流程";
  const inputSample = p.inputSample ?? "输入样本";
  const outputSample = p.outputSample ?? "最终表征";
  const note = p.note ?? "节点严格按语音节奏点亮，保持单眼焦点。";

  const headSpr = spring({ frame, fps, config: NOTEBOOK_THEME.springs.gentle });
  const cols = steps.length <= 3 ? steps.length : steps.length <= 4 ? 2 : 3;

  const stepTriggers = steps.map((step, idx) => {
    if (step.cue && typeof scene.cues[step.cue] === "number") {
      return scene.cues[step.cue];
    }
    const cueValues = Object.values(scene.cues || {}).sort((a, b) => a - b);
    if (typeof cueValues[idx] === "number") {
      return cueValues[idx];
    }
    return 10 + idx * Math.max(24, Math.floor((scene.duration_frames - 30) / Math.max(1, steps.length)));
  });

  const lastTrigger = Math.max(...stepTriggers, 12);

  return (
    <div
      style={{
        height: "100%",
        display: "flex",
        flexDirection: "column",
        justifyContent: "space-between",
        gap: 24,
        padding: "16px 8px",
        boxSizing: "border-box",
      }}
    >
      {/* Top flow header */}
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          opacity: headSpr,
          transform: `translateY(${interpolate(headSpr, [0, 1], [10, 0])}px)`,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <StatusPill tone="amber">{badge}</StatusPill>
          <span
            style={{
              fontFamily: NOTEBOOK_THEME.fonts.serif,
              fontSize: 34,
              fontWeight: 700,
              color: NOTEBOOK_THEME.colors.ink,
            }}
          >
            {scene.title || "算法执行拆解"}
          </span>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <StatusPill tone="blue">{inputSample}</StatusPill>
          <span style={{ color: NOTEBOOK_THEME.colors.pencil, fontSize: 22 }}>→</span>
          <StatusPill tone="green">{outputSample}</StatusPill>
        </div>
      </div>

      {/* Center Step Cards */}
      <div
        style={{
          flex: 1,
          display: "grid",
          gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`,
          gap: 22,
          alignItems: "center",
        }}
      >
        {steps.map((step, idx) => {
          const trig = stepTriggers[idx];
          const active = frame >= trig;
          const isCurrent =
            active && (idx === steps.length - 1 ? true : frame < stepTriggers[idx + 1]);
          const spr = spring({
            frame: Math.max(0, frame - trig),
            fps,
            config: NOTEBOOK_THEME.springs.snappy,
          });
          const tone = step.tone ?? (idx === 0 ? "blue" : idx === steps.length - 1 ? "green" : "amber");
          const pal = toneColors(tone);

          return (
            <NoteCard
              key={`${step.title}-${idx}`}
              tone={active ? tone : "neutral"}
              warm={!active}
              style={{
                height: steps.length <= 3 ? 340 : 210,
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
                opacity: active ? 1 : 0.42,
                transform: `translateY(${active ? interpolate(spr, [0, 1], [18, 0]) : 8}px) scale(${
                  isCurrent ? 1.015 : 1
                })`,
                borderColor: isCurrent ? pal.fg : undefined,
                borderWidth: isCurrent ? 2.5 : 1.5,
              }}
            >
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <StatusPill tone={active ? tone : "neutral"}>
                  {step.tag || `STEP 0${idx + 1}`}
                </StatusPill>
                <span
                  style={{
                    fontFamily: NOTEBOOK_THEME.fonts.mono,
                    fontSize: 16,
                    fontWeight: 700,
                    color: active ? pal.fg : NOTEBOOK_THEME.colors.pencil,
                  }}
                >
                  {active ? "ACTIVE" : "WAIT"}
                </span>
              </div>

              <div>
                <h3
                  style={{
                    margin: "0 0 10px",
                    fontFamily: NOTEBOOK_THEME.fonts.serif,
                    fontSize: steps.length <= 3 ? 30 : 25,
                    fontWeight: 700,
                    color: NOTEBOOK_THEME.colors.ink,
                    lineHeight: 1.3,
                  }}
                >
                  {step.title}
                </h3>
                {step.detail ? (
                  <p
                    style={{
                      margin: 0,
                      fontSize: 20,
                      lineHeight: 1.5,
                      color: NOTEBOOK_THEME.colors.inkSoft,
                    }}
                  >
                    {step.detail}
                  </p>
                ) : null}
              </div>

              {step.code ? (
                <div
                  style={{
                    fontFamily: NOTEBOOK_THEME.fonts.mono,
                    fontSize: 16,
                    padding: "8px 12px",
                    borderRadius: 10,
                    background: NOTEBOOK_THEME.colors.paperDeep,
                    color: NOTEBOOK_THEME.colors.ink,
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                  }}
                >
                  {step.code}
                </div>
              ) : (
                <div
                  style={{
                    height: 5,
                    borderRadius: 999,
                    background: NOTEBOOK_THEME.colors.paperDeep,
                    overflow: "hidden",
                  }}
                >
                  <div
                    style={{
                      width: `${active ? Math.round(spr * 100) : 0}%`,
                      height: "100%",
                      background: pal.fg,
                    }}
                  />
                </div>
              )}
            </NoteCard>
          );
        })}
      </div>

      {/* Footer note */}
      <NoteCard
        warm
        style={{
          padding: "16px 26px",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
        }}
      >
        <span style={{ fontSize: 23, fontWeight: 600, color: NOTEBOOK_THEME.colors.ink }}>
          <HighlighterSweep startFrame={lastTrigger} durationFrames={16}>
            {note}
          </HighlighterSweep>
        </span>
        <StatusPill tone="blue">{scene.subtitle || "Notebook Pipeline"}</StatusPill>
      </NoteCard>
    </div>
  );
};
