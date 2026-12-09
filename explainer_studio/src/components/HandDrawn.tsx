import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { NOTEBOOK_THEME } from "../theme";

export const HighlighterSweep: React.FC<{
  children: React.ReactNode;
  startFrame: number;
  durationFrames?: number;
  color?: string;
  heightRatio?: number;
  style?: React.CSSProperties;
}> = ({
  children,
  startFrame,
  durationFrames = 14,
  color = NOTEBOOK_THEME.colors.amberSoft,
  heightRatio = 0.44,
  style,
}) => {
  const frame = useCurrentFrame();
  const progress = interpolate(
    frame,
    [startFrame, startFrame + Math.max(1, durationFrames)],
    [0, 1],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    }
  );
  const eased = 1 - Math.pow(1 - progress, 3);

  return (
    <span
      style={{
        position: "relative",
        display: "inline-block",
        padding: "0 8px",
        margin: "0 -4px",
        ...style,
      }}
    >
      <span
        aria-hidden
        style={{
          position: "absolute",
          left: 0,
          bottom: "0.06em",
          height: `${Math.round(heightRatio * 100)}%`,
          width: `${eased * 100}%`,
          background: color,
          borderRadius: 6,
          zIndex: 0,
        }}
      />
      <span style={{ position: "relative", zIndex: 1 }}>{children}</span>
    </span>
  );
};

export const HandCircle: React.FC<{
  width: number;
  height: number;
  startFrame: number;
  durationFrames?: number;
  color?: string;
  strokeWidth?: number;
  style?: React.CSSProperties;
}> = ({
  width,
  height,
  startFrame,
  durationFrames = 16,
  color = NOTEBOOK_THEME.colors.red,
  strokeWidth = 4,
  style,
}) => {
  const frame = useCurrentFrame();
  const progress = interpolate(
    frame,
    [startFrame, startFrame + Math.max(1, durationFrames)],
    [0, 1],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );
  const eased = 1 - Math.pow(1 - progress, 2.5);
  const rx = width * 0.45;
  const ry = height * 0.42;
  const cx = width * 0.5;
  const cy = height * 0.5;
  const perim = Math.PI * (3 * (rx + ry) - Math.sqrt((3 * rx + ry) * (rx + 3 * ry)));
  const pathLen = Math.ceil(perim * 1.18);
  const offset = pathLen * (1 - eased);

  // Slightly organic hand-drawn closed loop around the target
  const d = `M ${cx - rx * 0.92} ${cy - ry * 0.25}
    C ${cx - rx * 1.05} ${cy - ry * 1.02}, ${cx + rx * 0.95} ${cy - ry * 1.06}, ${cx + rx * 0.98} ${cy - ry * 0.08}
    C ${cx + rx * 1.04} ${cy + ry * 0.96}, ${cx - rx * 0.88} ${cy + ry * 1.04}, ${cx - rx * 0.94} ${cy + ry * 0.12}
    C ${cx - rx * 0.96} ${cy - ry * 0.12}, ${cx - rx * 0.78} ${cy - ry * 0.36}, ${cx - rx * 0.68} ${cy - ry * 0.42}`;

  return (
    <svg
      width={width}
      height={height}
      viewBox={`0 0 ${width} ${height}`}
      style={{
        position: "absolute",
        pointerEvents: "none",
        overflow: "visible",
        ...style,
      }}
    >
      <path
        d={d}
        fill="none"
        stroke={color}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeDasharray={pathLen}
        strokeDashoffset={offset}
        opacity={frame >= startFrame ? 0.92 : 0}
      />
    </svg>
  );
};

export const CurvedArrow: React.FC<{
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  bend?: number;
  startFrame: number;
  durationFrames?: number;
  color?: string;
  dashed?: boolean;
  strokeWidth?: number;
}> = ({
  x1,
  y1,
  x2,
  y2,
  bend = -28,
  startFrame,
  durationFrames = 14,
  color = NOTEBOOK_THEME.colors.pencil,
  dashed = true,
  strokeWidth = 2.6,
}) => {
  const frame = useCurrentFrame();
  const progress = interpolate(
    frame,
    [startFrame, startFrame + Math.max(1, durationFrames)],
    [0, 1],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
  );
  const eased = 1 - Math.pow(1 - progress, 2.5);
  const mx = (x1 + x2) / 2;
  const my = (y1 + y2) / 2 + bend;
  const dx = x2 - mx;
  const dy = y2 - my;
  const angle = Math.atan2(dy, dx);
  const headLen = 11;
  const ax1 = x2 - headLen * Math.cos(angle - Math.PI / 6);
  const ay1 = y2 - headLen * Math.sin(angle - Math.PI / 6);
  const ax2 = x2 - headLen * Math.cos(angle + Math.PI / 6);
  const ay2 = y2 - headLen * Math.sin(angle + Math.PI / 6);

  const approxLen = Math.hypot(x2 - x1, y2 - y1) * 1.25 + 20;
  const headOpacity = interpolate(progress, [0.72, 1], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  if (frame < startFrame) {
    return null;
  }

  return (
    <g>
      <path
        d={`M ${x1} ${y1} Q ${mx} ${my} ${x2} ${y2}`}
        fill="none"
        stroke={color}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        strokeDasharray={dashed ? "7 6" : `${approxLen}`}
        strokeDashoffset={dashed ? approxLen * (1 - eased) : approxLen * (1 - eased)}
        opacity={Math.min(1, progress * 1.4)}
      />
      <path
        d={`M ${ax1} ${ay1} L ${x2} ${y2} L ${ax2} ${ay2}`}
        fill="none"
        stroke={color}
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        strokeLinejoin="round"
        opacity={headOpacity}
      />
    </g>
  );
};

export const NoteStamp: React.FC<{
  text: string;
  startFrame: number;
  color?: string;
  bg?: string;
  rotateDeg?: number;
  style?: React.CSSProperties;
}> = ({
  text,
  startFrame,
  color = NOTEBOOK_THEME.colors.amber,
  bg = "rgba(253, 251, 247, 0.94)",
  rotateDeg = -4,
  style,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  if (frame < startFrame) {
    return null;
  }
  const spr = spring({
    frame: frame - startFrame,
    fps,
    config: NOTEBOOK_THEME.springs.stamp,
  });
  const scale = interpolate(spr, [0, 1], [1.45, 1]);
  const opacity = interpolate(spr, [0, 0.4, 1], [0, 1, 1]);

  return (
    <div
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 10,
        padding: "10px 20px",
        border: `2.5px solid ${color}`,
        borderRadius: 10,
        background: bg,
        color,
        fontFamily: NOTEBOOK_THEME.fonts.mono,
        fontWeight: 700,
        fontSize: 20,
        letterSpacing: "0.08em",
        boxShadow: `0 6px 18px rgba(45, 36, 22, 0.08), inset 0 0 0 2px ${NOTEBOOK_THEME.colors.paper}`,
        transform: `rotate(${rotateDeg}deg) scale(${scale})`,
        opacity,
        ...style,
      }}
    >
      <span
        style={{
          width: 9,
          height: 9,
          borderRadius: "50%",
          background: color,
        }}
      />
      <span>{text}</span>
    </div>
  );
};
