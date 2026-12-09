import React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";
import type {
  CaptionItem,
  ExplainerSceneInputProps,
  ExplainerTimelineProps,
  TimelineScene,
} from "../types";
import { NOTEBOOK_THEME } from "../theme";

function findCaptionInScene(scene: TimelineScene | undefined, frame: number): CaptionItem | null {
  if (!scene) return null;
  for (const line of scene.lines) {
    for (const cap of line.captions) {
      if (frame >= cap.start_frame && frame < cap.end_frame) {
        return cap;
      }
    }
  }
  return null;
}

function findActiveSceneIndex(timeline: ExplainerTimelineProps, frame: number): number {
  let activeIdx = 0;
  for (let i = 0; i < timeline.scenes.length; i += 1) {
    if (frame >= timeline.scenes[i].start_frame) {
      activeIdx = i;
    }
  }
  return activeIdx;
}

export const PaperCanvas: React.FC<{
  timeline?: ExplainerTimelineProps;
  sceneProps?: ExplainerSceneInputProps;
  children: React.ReactNode;
}> = ({ timeline, sceneProps, children }) => {
  const frame = useCurrentFrame();

  let seriesTitle = "";
  let episodeNumber = "01";
  let headerTitle = "";
  let chapterTitle = "";
  let activeCaption: CaptionItem | null = null;
  let progress = 0;

  if (sceneProps) {
    seriesTitle = sceneProps.series_title;
    episodeNumber = sceneProps.episode_number;
    const sc = sceneProps.scene;
    headerTitle = sc.title || sceneProps.title;
    chapterTitle = sc.chapter;
    activeCaption = findCaptionInScene(sc, frame);
    const localProgress = Math.min(
      1,
      Math.max(0, frame / Math.max(1, sc.duration_frames - 1))
    );
    progress = Math.min(
      1,
      Math.max(0, (sceneProps.scene_index + localProgress) / Math.max(1, sceneProps.total_scenes))
    );
  } else if (timeline) {
    seriesTitle = timeline.series_title;
    episodeNumber = timeline.episode_number;
    const activeIdx = findActiveSceneIndex(timeline, frame);
    const activeScene = timeline.scenes[activeIdx];
    headerTitle = activeScene?.title || timeline.title;
    chapterTitle = activeScene?.chapter || "";
    activeCaption = findCaptionInScene(activeScene, frame);
    const localProgress = activeScene
      ? Math.min(
          1,
          Math.max(
            0,
            (frame - activeScene.start_frame) / Math.max(1, activeScene.duration_frames - 1)
          )
        )
      : 0;
    progress = Math.min(
      1,
      Math.max(0, (activeIdx + localProgress) / Math.max(1, timeline.scenes.length))
    );
  }

  return (
    <AbsoluteFill
      style={{
        backgroundColor: NOTEBOOK_THEME.colors.paper,
        color: NOTEBOOK_THEME.colors.ink,
        fontFamily: NOTEBOOK_THEME.fonts.sans,
        overflow: "hidden",
      }}
    >
      {/* Subtle 24px drafting paper dot grid */}
      <svg
        width="100%"
        height="100%"
        style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
      >
        <defs>
          <pattern id="notebook-dot-grid" width="24" height="24" patternUnits="userSpaceOnUse">
            <circle cx="12" cy="12" r="1.25" fill={NOTEBOOK_THEME.colors.dotGrid} />
          </pattern>
          <radialGradient id="notebook-vignette" cx="50%" cy="48%" r="72%">
            <stop offset="68%" stopColor="rgba(247, 244, 238, 0)" />
            <stop offset="100%" stopColor="rgba(220, 211, 194, 0.42)" />
          </radialGradient>
        </defs>
        <rect width="100%" height="100%" fill="url(#notebook-dot-grid)" />
        <rect width="100%" height="100%" fill="url(#notebook-vignette)" />
      </svg>

      {/* Top Editorial Margin Header */}
      <header
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          right: 0,
          height: 92,
          padding: "26px 76px 14px",
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          boxSizing: "border-box",
          zIndex: 20,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <span
            style={{
              display: "inline-flex",
              alignItems: "center",
              padding: "5px 12px",
              borderRadius: 999,
              background: NOTEBOOK_THEME.colors.card,
              border: `1px solid ${NOTEBOOK_THEME.colors.border}`,
              fontFamily: NOTEBOOK_THEME.fonts.mono,
              fontSize: 15,
              fontWeight: 600,
              color: NOTEBOOK_THEME.colors.amber,
              letterSpacing: "0.05em",
            }}
          >
            EP{episodeNumber}
          </span>
          <span
            style={{
              fontFamily: NOTEBOOK_THEME.fonts.serif,
              fontSize: 22,
              fontWeight: 700,
              color: NOTEBOOK_THEME.colors.ink,
              letterSpacing: "0.03em",
            }}
          >
            {seriesTitle}
          </span>
          <span style={{ color: NOTEBOOK_THEME.colors.borderStrong, fontSize: 20 }}>·</span>
          <span
            style={{
              fontSize: 19,
              fontWeight: 500,
              color: NOTEBOOK_THEME.colors.muted,
            }}
          >
            {headerTitle}
          </span>
        </div>

        {/* Right chapter indicator + progress track */}
        <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
          <span
            style={{
              fontFamily: NOTEBOOK_THEME.fonts.mono,
              fontSize: 17,
              fontWeight: 600,
              color: NOTEBOOK_THEME.colors.blue,
              background: NOTEBOOK_THEME.colors.blueSoft,
              border: `1px solid ${NOTEBOOK_THEME.colors.blueBorder}`,
              padding: "6px 14px",
              borderRadius: 8,
            }}
          >
            {chapterTitle}
          </span>
          <div
            style={{
              width: 140,
              height: 5,
              borderRadius: 999,
              background: NOTEBOOK_THEME.colors.paperDeep,
              overflow: "hidden",
              border: `1px solid ${NOTEBOOK_THEME.colors.border}`,
            }}
          >
            <div
              style={{
                width: `${Math.round(progress * 1000) / 10}%`,
                height: "100%",
                background: NOTEBOOK_THEME.colors.amber,
              }}
            />
          </div>
        </div>

        {/* Subtle editorial top rule */}
        <div
          style={{
            position: "absolute",
            left: 76,
            right: 76,
            bottom: 0,
            height: 1,
            background: NOTEBOOK_THEME.colors.border,
          }}
        />
      </header>

      {/* Strictly Bounded Content Stage: top 108px -> bottom 168px */}
      <main
        style={{
          position: "absolute",
          top: 108,
          left: 76,
          right: 76,
          bottom: 168,
          zIndex: 10,
        }}
      >
        {children}
      </main>

      {/* Bottom Editorial Subtitle Bar */}
      <footer
        style={{
          position: "absolute",
          left: 0,
          right: 0,
          bottom: 34,
          height: 108,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          padding: "0 120px",
          pointerEvents: "none",
          zIndex: 30,
        }}
      >
        {activeCaption ? (
          <div
            style={{
              maxWidth: 1500,
              padding: "14px 32px",
              borderRadius: 14,
              background: "rgba(253, 251, 247, 0.94)",
              border: `1px solid ${NOTEBOOK_THEME.colors.border}`,
              boxShadow: "0 8px 24px rgba(45, 36, 22, 0.08)",
              fontFamily: NOTEBOOK_THEME.fonts.sans,
              fontSize: 36,
              fontWeight: 600,
              lineHeight: 1.32,
              color: NOTEBOOK_THEME.colors.ink,
              textAlign: "center",
              letterSpacing: "0.015em",
            }}
          >
            {activeCaption.text}
          </div>
        ) : null}
      </footer>
    </AbsoluteFill>
  );
};
