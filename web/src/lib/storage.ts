import type { ThemeMode, WorkspaceId } from "./types";

const KEYS = {
  theme: "cuestudio.theme.v1",
  legacyTheme: "newsvideostudio.theme.v1",
  channel: "cuestudio.channel.v1",
  legacyChannel: "newsvideostudio.channel.v1",
  workspace: "cuestudio.workspace.v1",
  legacyWorkspace: "newsvideostudio.workspace.v1",
  pending: "cuestudio.pending.v1",
  legacyPending: "newsvideostudio.pending.v1",
};

function readWithFallback(primary: string, legacy: string): string {
  try {
    return localStorage.getItem(primary) || localStorage.getItem(legacy) || "";
  } catch {
    return "";
  }
}

export function readStoredTheme(): ThemeMode {
  const raw = readWithFallback(KEYS.theme, KEYS.legacyTheme);
  if (raw === "dark" || raw === "light") return raw;
  try {
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  } catch {
    return "light";
  }
}

export function writeStoredTheme(theme: ThemeMode): void {
  try {
    localStorage.setItem(KEYS.theme, theme);
  } catch {
    // Ignore storage quota / privacy mode errors
  }
}

export function readStoredChannel(): string {
  return readWithFallback(KEYS.channel, KEYS.legacyChannel);
}

export function writeStoredChannel(channelId: string): void {
  try {
    localStorage.setItem(KEYS.channel, channelId);
  } catch {
    // Ignore storage errors
  }
}

export function readStoredWorkspace(): WorkspaceId | "" {
  const raw = readWithFallback(KEYS.workspace, KEYS.legacyWorkspace);
  return raw === "explainer" || raw === "news" ? raw : "";
}

export function writeStoredWorkspace(ws: WorkspaceId): void {
  try {
    localStorage.setItem(KEYS.workspace, ws);
  } catch {
    // Ignore storage errors
  }
}

export function readPendingDrafts(): Record<string, string> {
  const raw = readWithFallback(KEYS.pending, KEYS.legacyPending);
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" && !Array.isArray(parsed)
      ? (parsed as Record<string, string>)
      : {};
  } catch {
    return {};
  }
}

export function writePendingDrafts(drafts: Record<string, string>): void {
  try {
    localStorage.setItem(KEYS.pending, JSON.stringify(drafts));
  } catch {
    // Ignore storage errors
  }
}
