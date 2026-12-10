export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(message: string, status: number, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function extractErrorMessage(payload: unknown, fallback: string): string {
  if (!payload || typeof payload !== "object") return fallback;
  const obj = payload as Record<string, unknown>;
  if (typeof obj.detail === "string" && obj.detail.trim()) return obj.detail;
  if (
    obj.detail &&
    typeof obj.detail === "object" &&
    !Array.isArray(obj.detail) &&
    typeof (obj.detail as Record<string, unknown>).message === "string"
  ) {
    return (obj.detail as Record<string, unknown>).message as string;
  }
  if (Array.isArray(obj.detail)) {
    const joined = obj.detail
      .map((item) => {
        if (typeof item === "string") return item;
        if (item && typeof item === "object" && "msg" in item) {
          return String((item as { msg: unknown }).msg || "")
            .replace(/^Value error,\s*/i, "")
            .trim();
        }
        return JSON.stringify(item);
      })
      .filter(Boolean)
      .join("；");
    if (joined) return joined;
  }
  return fallback;
}

async function requestJson<T>(
  url: string,
  options: { method?: string; body?: unknown; fallback?: string } = {},
): Promise<T> {
  const { method = "GET", body, fallback = "操作失败，请检查输入后重试" } = options;
  const headers: Record<string, string> = { "X-Editor": "studio" };
  let serialized: string | undefined;
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    serialized = JSON.stringify(body);
  }
  const resp = await fetch(url, {
    method,
    headers,
    body: serialized,
  });
  if (!resp.ok) {
    const payload = await resp.json().catch(() => null);
    const msg = extractErrorMessage(payload, fallback);
    throw new ApiError(msg, resp.status, (payload as Record<string, unknown> | null)?.detail);
  }
  return (await resp.json()) as T;
}

export function withChannelParam(path: string, channel?: string): string {
  const clean = path.replace(/^\/+/, "");
  if (!channel) return "/api/" + clean;
  const sep = clean.includes("?") ? "&" : "?";
  return "/api/" + clean + sep + "channel=" + encodeURIComponent(channel);
}

export function newsApi<T>(
  path: string,
  channel: string,
  options: { method?: string; body?: unknown; fallback?: string } = {},
): Promise<T> {
  return requestJson<T>(withChannelParam(path, channel), options);
}

export function rootApi<T>(
  path: string,
  options: { method?: string; body?: unknown; fallback?: string } = {},
): Promise<T> {
  const clean = path.replace(/^\/+/, "");
  return requestJson<T>("/api/" + clean, options);
}

export function explainerApi<T>(
  path: string,
  options: { method?: string; body?: unknown; fallback?: string } = {},
): Promise<T> {
  const clean = path.replace(/^\/+/, "");
  return requestJson<T>("/api/explainer/" + clean, {
    fallback: "科普工坊请求失败",
    ...options,
  });
}
