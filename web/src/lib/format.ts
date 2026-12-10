export function shanghaiToday(): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}

export function dateLabel(iso: string): string {
  const parts = String(iso || "").split("-");
  if (parts.length !== 3) return iso;
  return `${Number(parts[0])} 年 ${Number(parts[1])} 月 ${Number(parts[2])} 日`;
}

export function formatSeconds(totalSeconds: number): string {
  const sec = Math.max(0, Math.round(Number(totalSeconds) || 0));
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function formatPadTwo(n: number): string {
  return String(n).padStart(2, "0");
}

export function spaced(text: string): string {
  return String(text || "")
    .replace(/([\u3400-\u9fff])([a-zA-Z0-9])/g, "$1 $2")
    .replace(/([a-zA-Z0-9])([\u3400-\u9fff])/g, "$1 $2");
}

export function estimateSpeechSeconds(
  text: string,
  lang: "zh" | "en",
  speechRate: number,
): number {
  const trimmed = text.trim();
  if (!trimmed) return 0;
  const rate = Number(speechRate) || 1;
  if (lang === "en") {
    const words = trimmed.split(/\s+/).filter(Boolean).length;
    return Math.max(1, Math.round((words / 2.6) / rate));
  }
  const units = trimmed.replace(/[\s，。！？、；：“”‘’（）()《》.,!?;:'"-]/g, "").length;
  return Math.max(1, Math.round((units / 4.4) / rate));
}

export function defaultBiliDatetimeValue(): string {
  const target = new Date(Date.now() + 5 * 3600 * 1000);
  const pad = (n: number) => String(n).padStart(2, "0");
  return (
    `${target.getFullYear()}-${pad(target.getMonth() + 1)}-${pad(target.getDate())}` +
    `T${pad(target.getHours())}:${pad(target.getMinutes())}`
  );
}

export function normalizeBiliDatetime(raw: string): string {
  const clean = raw.trim();
  if (!clean) return "";
  if (clean.includes("T") && clean.length === 16) {
    return `${clean}:00+08:00`;
  }
  return clean;
}

export function formatLiveElapsed(iso: string | null): string {
  if (!iso) return "";
  const ms = Date.parse(iso);
  if (!Number.isFinite(ms)) return "";
  const sec = Math.max(0, Math.round((Date.now() - ms) / 1000));
  return "已运行 " + formatSeconds(sec);
}

export async function copyToClipboard(text: string): Promise<boolean> {
  if (!text) return false;
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return true;
  }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.left = "-9999px";
  document.body.append(ta);
  ta.select();
  const ok = document.execCommand("copy");
  ta.remove();
  return ok;
}

export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}
