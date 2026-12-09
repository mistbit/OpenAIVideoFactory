import type { SpringConfig } from "remotion";

export const NOTEBOOK_THEME = {
  colors: {
    paper: "#F7F4EE",
    paperDeep: "#EFEAE0",
    card: "#FDFBF7",
    cardWarm: "#FAF6EE",
    border: "#DDD6C7",
    borderStrong: "#C9BFA9",
    dotGrid: "#E3DCCE",
    ink: "#1F2328",
    inkSoft: "#383D44",
    muted: "#656D76",
    pencil: "#8C857B",
    blue: "#2B59C3",
    blueSoft: "rgba(43, 89, 195, 0.12)",
    blueBorder: "rgba(43, 89, 195, 0.34)",
    amber: "#C85A32",
    amberSoft: "rgba(200, 90, 50, 0.16)",
    amberBorder: "rgba(200, 90, 50, 0.38)",
    green: "#2A7B62",
    greenSoft: "rgba(42, 123, 98, 0.13)",
    greenBorder: "rgba(42, 123, 98, 0.36)",
    red: "#B83B3B",
    redSoft: "rgba(184, 59, 59, 0.12)",
    redBorder: "rgba(184, 59, 59, 0.36)",
    darkSlate: "#262930",
    darkSlateMuted: "#9CA3AF",
  },
  fonts: {
    serif: '"Songti SC", "STSong", "Noto Serif CJK SC", Georgia, serif',
    sans: '"PingFang SC", "Hiragino Sans GB", "Helvetica Neue", -apple-system, sans-serif',
    mono: '"SF Mono", "Menlo", "JetBrains Mono", monospace',
  },
  springs: {
    snappy: {
      damping: 18,
      stiffness: 180,
      mass: 0.75,
    } satisfies Partial<SpringConfig>,
    gentle: {
      damping: 22,
      stiffness: 110,
      mass: 0.9,
    } satisfies Partial<SpringConfig>,
    stamp: {
      damping: 14,
      stiffness: 240,
      mass: 0.65,
    } satisfies Partial<SpringConfig>,
  },
} as const;

export const cardShadow =
  "0 12px 32px rgba(45, 36, 22, 0.06), 0 2px 6px rgba(45, 36, 22, 0.04)";
export const tileShadow =
  "0 8px 20px rgba(45, 36, 22, 0.07), 0 1px 3px rgba(45, 36, 22, 0.05)";
