import {
  leaveExplainerView,
  mountExplainerView,
  refreshExplainerView,
} from "./explainer.js";

const $ = (id) => document.getElementById(id);

const paths = {
  calendar:
    '<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18"/>',
  "chevron-down": '<path d="m6 9 6 6 6-6"/>',
  "chevron-left": '<path d="m14 6-6 6 6 6"/>',
  "chevron-right": '<path d="m10 6 6 6-6 6"/>',
  "arrow-up": '<path d="M12 19V5m-6 6 6-6 6 6"/>',
  "arrow-down": '<path d="M12 5v14m6-6-6 6-6-6"/>',
  clap: '<path d="M3 10h18v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10l-1-5 17-3 1 5zM7 4l3 4m4-5 3 4"/>',
  film: '<rect x="2" y="4" width="20" height="16" rx="2.5"/><path d="M7 4v16M17 4v16M2 12h20M2 8h5M2 16h5M17 8h5M17 16h5"/>',
  "file-text":
    '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M16 13H8M16 17H8M10 9H8"/>',
  activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  cpu: '<rect x="5" y="5" width="14" height="14" rx="2"/><rect x="9" y="9" width="6" height="6"/><path d="M9 1v4M15 1v4M9 19v4M15 19v4M19 9h4M19 14h4M1 9h4M1 14h4"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>',
  moon: '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
  command:
    '<path d="M18 3a3 3 0 0 0-3 3v12a3 3 0 0 0 3 3 3 3 0 0 0 3-3 3 3 0 0 0-3-3H6a3 3 0 0 0-3 3 3 3 0 0 0 3 3 3 3 0 0 0 3-3V6a3 3 0 0 0-3-3 3 3 0 0 0-3 3 3 3 0 0 0 3 3h12a3 3 0 0 0 3-3 3 3 0 0 0-3-3z"/>',
  layers: '<path d="m12 2 10 5-10 5L2 7l10-5z"/><path d="m2 12 10 5 10-5"/><path d="m2 17 10 5 10-5"/>',
  "check-circle": '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
  "alert-circle": '<circle cx="12" cy="12" r="10"/><path d="M12 8v4M12 16h.01"/>',
  trash: '<path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
  list: '<path d="M8 6h12M8 12h12M8 18h12M3 6h.3M3 12h.3M3 18h.3"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4.5 4.5"/>',
  wave: '<path d="M2 10v4m4-8v12m4-15v18m4-15v12m4-10v8m4-6v4"/>',
  play: '<path d="m7 4 13 8-13 8z"/>',
  pause: '<path d="M6.5 5h3.5v14H6.5zm7.5 0h3.5v14H14z"/>',
  align: '<path d="M4 5h16M4 10h13M4 15h16M4 20h10"/>',
  refresh:
    '<path d="M20 10a8 8 0 0 0-14-4L3 9m0-5v5h5m-4 5a8 8 0 0 0 14 4l3-3m0 5v-5h-5"/>',
  frames:
    '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="1.5"/><path d="m5 17 5-4 3 2 3-4 4 5"/>',
  external:
    '<path d="M13 4h7v7m0-7L10 14m-1-9H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>',
  expand: '<path d="M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  check: '<path d="m4 12 5 5L20 6"/>',
  sliders:
    '<path d="M4 21v-7m0-4V3m8 18v-9m0-4V3m8 18v-5m0-4V3M2 14h4m4-6h4m4 8h4"/>',
  download: '<path d="M12 3v12m-5-5 5 5 5-5M4 20h16"/>',
  terminal: '<path d="m4 17 6-6-6-6m8 14h8"/>',
  sparkles:
    '<path d="m12 3 1.8 4.6L18.5 9.4l-4.7 1.8L12 16l-1.8-4.8-4.7-1.8 4.7-1.8zM19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z"/>',
  copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  upload: '<path d="M12 15V3m-5 5 5-5 5 5M4 20h16"/>',
  grip: '<circle cx="9" cy="6" r="1"/><circle cx="15" cy="6" r="1"/><circle cx="9" cy="12" r="1"/><circle cx="15" cy="12" r="1"/><circle cx="9" cy="18" r="1"/><circle cx="15" cy="18" r="1"/>',
  keyboard:
    '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M6 9h.01M10 9h.01M14 9h.01M18 9h.01M6 13h.01M10 13h.01M14 13h.01M18 13h.01M8 16h8"/>',
};

const icon = (name) =>
  '<svg aria-hidden="true" class="ico" viewBox="0 0 24 24">' +
  (paths[name] || "") +
  "</svg>";

document
  .querySelectorAll("[data-icon]")
  .forEach((n) => (n.innerHTML = icon(n.dataset.icon)));

const audio = $("audio"),
  video = $("film");

const urlChannel = new URLSearchParams(location.search).get("channel") || "";

const VIEW_META = {
  film: { group: "制片工作台", page: "出片与发布", tabId: "film-tab" },
  edit: { group: "制片工作台", page: "稿件审阅台", tabId: "edit-tab" },
  explainer: { group: "制片工作台", page: "科普动画工坊", tabId: "explainer-tab" },
  tasks: { group: "制片工作台", page: "任务与流水线", tabId: "tasks-tab" },
  program: { group: "系统与配置", page: "节目与视听", tabId: "program-tab" },
  environment: { group: "系统与配置", page: "环境与维护", tabId: "env-tab" },
};

function parseHashMode(hash = location.hash) {
  const clean = (hash || "").replace(/^#\/?/, "");
  if (clean.startsWith("tasks")) {
    const match = clean.match(/^tasks\/([0-9a-f]{32})$/);
    return { mode: "tasks", taskId: match ? match[1] : null };
  }
  if (clean.startsWith("explainer")) return { mode: "explainer", taskId: null };
  if (clean.startsWith("edit")) return { mode: "edit", taskId: null };
  if (clean.startsWith("program")) return { mode: "program", taskId: null };
  if (clean.startsWith("environment")) return { mode: "environment", taskId: null };
  return { mode: "film", taskId: null };
}

const initialHash = parseHashMode();

let library = [],
  channels = [],
  channelActive = {},
  lastActivitySig = "",
  currentChannel = urlChannel,
  edition = null,
  currentLang = "zh",
  selected = 0,
  proofIndex = 0,
  mode = initialHash.mode,
  tasks = [],
  selectedTask = initialHash.taskId,
  taskFilter = "all",
  timer = null,
  pending = false,
  bootDone = false,
  peaks = [],
  seconds = 0,
  currentSpeechRate = 1,
  targets = [],
  selectedTarget = "bilibili";

let pendingText = {};
const draftsKey = "newsvideostudio.pending.v1";
try {
  pendingText = JSON.parse(localStorage.getItem(draftsKey) || "{}") || {};
} catch {}

const keepDrafts = () => {
  try {
    localStorage.setItem(draftsKey, JSON.stringify(pendingText));
  } catch {}
};

const CHANNEL_FALLBACKS = {
  ai: {
    id: "ai",
    label: "AI 快讯",
    short: "AI",
    source_label: "何夕 2077 日报",
    accent: "#007aff",
    douyin_tags: "#AI快讯 #科技资讯",
  },
  hardtech: {
    id: "hardtech",
    label: "硬核科技",
    short: "硬核",
    source_label: "多源精选科技日报",
    accent: "#0f766e",
    douyin_tags: "#硬核科技 #芯片半导体 #新能源汽车 #机器人",
  },
  dev: {
    id: "dev",
    label: "开发者资讯",
    short: "开发",
    source_label: "多源开源与开发者日报",
    accent: "#5856d6",
    douyin_tags: "#程序员 #开源项目 #GitHub #软件开发",
  },
  auto: {
    id: "auto",
    label: "汽车资讯",
    short: "汽车",
    source_label: "多源精选汽车日报",
    accent: "#d9580c",
    douyin_tags: "#汽车资讯 #新能源汽车 #新车发布 #智能驾驶",
  },
  leaderboards: {
    id: "leaderboards",
    label: "AI 大模型周榜",
    short: "周榜",
    source_label: "多源全球大模型调用与跑分周榜",
    accent: "#38bdf8",
    douyin_tags: "#AI大模型 #大模型跑分 #DeepSeek #Claude #Gemini",
  },
};

const activeChannel = () => {
  const id = currentChannel || "ai";
  return channels.find((c) => c.id === id) || CHANNEL_FALLBACKS[id] || CHANNEL_FALLBACKS.ai;
};
const story = () => edition?.stories[selected];
const keyFor = (s) => (currentChannel || "ai") + "/" + edition.id + "/" + currentLang + "/" + s.id;
const draftFor = (s) => (s ? pendingText[keyFor(s)] : null);
const maxCopyLen = () => (currentLang === "en" ? 360 : 92);
const maxTitleLen = () => (currentLang === "en" ? 95 : 38);
const format = (n) =>
  [Math.floor((n || 0) / 60), Math.floor((n || 0) % 60)]
    .map((v) => String(v).padStart(2, "0"))
    .join(":");
const number = (n) => String(n).padStart(2, "0");
const spaced = (s) =>
  s
    .replace(/([\u3400-\u9fff])([a-zA-Z0-9])/g, "$1 $2")
    .replace(/([a-zA-Z0-9])([\u3400-\u9fff])/g, "$1 $2");

const node = (name, cls, text) => {
  const el = document.createElement(name);
  if (cls) el.className = cls;
  if (text !== undefined) el.textContent = text;
  return el;
};

function notice(text) {
  clearTimeout(timer);
  $("toast-text").textContent = text;
  $("toast").hidden = false;
  timer = setTimeout(() => ($("toast").hidden = true), 3600);
}

function withChannelParam(path, channelOverride = currentChannel) {
  if (!channelOverride) return path;
  const sep = path.includes("?") ? "&" : "?";
  return path + sep + "channel=" + encodeURIComponent(channelOverride);
}

async function api(path, method = "GET", body, channelOverride = currentChannel) {
  const opts = { method, headers: { "X-Editor": "studio" } };
  if (body) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const r = await fetch("/api/" + withChannelParam(path, channelOverride), opts);
  if (!r.ok) {
    const error = await r.json().catch(() => ({}));
    let msg = "操作失败，请检查输入后重试";
    if (typeof error.detail === "string" && error.detail) {
      msg = error.detail;
    } else if (Array.isArray(error.detail)) {
      const joined = error.detail
        .map((d) => String(d?.msg || "").replace(/^Value error,\s*/i, "").trim())
        .filter(Boolean)
        .join("；");
      if (joined) msg = joined;
    }
    const problem = Error(msg);
    problem.status = r.status;
    throw problem;
  }
  return r.json();
}

const attempt =
  (fn) =>
  async (...args) => {
    try {
      await fn(...args);
    } catch (e) {
      notice(e.message);
    }
  };

function dateLabel(day) {
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "long",
    day: "numeric",
    weekday: "short",
    timeZone: "Asia/Shanghai",
  }).format(new Date(day + "T12:00:00+08:00"));
}

/* ===== Theme Management (Light / Dark) ===== */
const THEME_KEY = "newsvideostudio.theme.v1";

function isDarkMode() {
  return document.documentElement.classList.contains("dark");
}

function applyTheme(dark, persist = true) {
  document.documentElement.classList.toggle("dark", dark);
  document.documentElement.style.colorScheme = dark ? "dark" : "light";
  if (persist) {
    try {
      localStorage.setItem(THEME_KEY, dark ? "dark" : "light");
    } catch {}
  }
  const toggleBtn = $("theme-toggle");
  if (toggleBtn) {
    toggleBtn.innerHTML = icon(dark ? "sun" : "moon");
    const label = dark ? "切换浅色模式" : "切换深色模式";
    toggleBtn.title = label;
    toggleBtn.setAttribute("aria-label", label);
  }
  drawWave();
}

applyTheme(isDarkMode(), false);

$("theme-toggle").onclick = () => {
  const next = !isDarkMode();
  applyTheme(next, true);
  notice(next ? "已切换至深色模式" : "已切换至浅色模式");
};

/* ===== Mobile Sidebar & SlideOverDrawer Controller ===== */
function openMobileSidebar() {
  $("app-sidebar").classList.add("is-open");
  $("sidebar-backdrop").hidden = false;
}

function closeMobileSidebar() {
  $("app-sidebar").classList.remove("is-open");
  $("sidebar-backdrop").hidden = true;
}

$("mobile-nav-btn").onclick = openMobileSidebar;
$("mobile-nav-close").onclick = closeMobileSidebar;
$("sidebar-backdrop").onclick = closeMobileSidebar;

const overlayReturnFocus = new Map();

function isOverlayOpen(id) {
  const el = $(id);
  return Boolean(el && !el.hidden);
}

function openOverlay(id) {
  const el = $(id);
  if (!el) return;
  if (document.activeElement instanceof HTMLElement) {
    overlayReturnFocus.set(id, document.activeElement);
  }
  el.hidden = false;
  closeMobileSidebar();
  requestAnimationFrame(() => {
    const target = el.querySelector(
      "input:not([type=hidden]):not(:disabled), textarea:not(:disabled), [data-close], button:not(:disabled)",
    );
    if (target instanceof HTMLElement && id !== "command-palette") {
      target.focus({ preventScroll: true });
    }
  });
}

function closeOverlay(id) {
  const el = $(id);
  if (!el || el.hidden) return;
  el.hidden = true;
  if (id === "bilibili-dialog" && (biliQrTimer || biliQrActivePrefix === "bili")) {
    cancelBiliQrLogin();
  }
  if (id === "logs-dialog") {
    setLogsFollowing(false);
  }
  if (id === "command-palette") {
    $("cmd-input").value = "";
  }
  const prev = overlayReturnFocus.get(id);
  overlayReturnFocus.delete(id);
  if (prev instanceof HTMLElement && prev.isConnected) {
    prev.focus({ preventScroll: true });
  }
}

function topmostOpenOverlayEl() {
  const order = [
    "confirm-modal",
    "shortcuts-modal",
    "command-palette",
    "image-dialog",
    "logs-dialog",
    "coverage-dialog",
    "bilibili-dialog",
    "youtube-dialog",
    "edition-dialog",
    "delivery-dialog",
  ];
  for (const id of order) {
    if (isOverlayOpen(id)) return $(id);
  }
  return null;
}

function closeTopmostOverlay() {
  if (isOverlayOpen("confirm-modal")) {
    finishConfirm(false);
    return true;
  }
  const order = [
    "shortcuts-modal",
    "command-palette",
    "image-dialog",
    "logs-dialog",
    "coverage-dialog",
    "bilibili-dialog",
    "youtube-dialog",
    "edition-dialog",
    "delivery-dialog",
  ];
  for (const id of order) {
    if (isOverlayOpen(id)) {
      closeOverlay(id);
      return true;
    }
  }
  if ($("app-sidebar").classList.contains("is-open")) {
    closeMobileSidebar();
    return true;
  }
  return false;
}

function hasAnyOverlayOpen() {
  return [
    "confirm-modal",
    "shortcuts-modal",
    "command-palette",
    "image-dialog",
    "logs-dialog",
    "coverage-dialog",
    "bilibili-dialog",
    "youtube-dialog",
    "edition-dialog",
    "delivery-dialog",
  ].some(isOverlayOpen);
}

document.querySelectorAll("[data-close]").forEach((btn) => {
  btn.onclick = () => {
    const overlay = btn.closest(".drawer-overlay, .lightbox-overlay, .confirm-overlay");
    if (overlay?.id) closeOverlay(overlay.id);
  };
});

document.querySelectorAll(".drawer-overlay, .lightbox-overlay, .confirm-overlay").forEach((overlay) => {
  overlay.addEventListener("click", (e) => {
    if (e.target === overlay) {
      if (overlay.id === "confirm-modal") finishConfirm(false);
      else closeOverlay(overlay.id);
    }
  });
});

/* ===== Confirm Modal ===== */
let confirmResolver = null;

function finishConfirm(ok) {
  const res = confirmResolver;
  confirmResolver = null;
  closeOverlay("confirm-modal");
  if (res) res(ok);
}

function confirmAction({
  title,
  description,
  confirmLabel = "确认执行",
  destructive = false,
}) {
  if (confirmResolver) finishConfirm(false);
  $("confirm-title").textContent = title;
  $("confirm-desc").textContent = description;
  const okBtn = $("confirm-ok");
  okBtn.textContent = confirmLabel;
  okBtn.className = `btn ${destructive ? "danger" : "primary"} compact pill`;
  openOverlay("confirm-modal");
  requestAnimationFrame(() => $("confirm-cancel").focus());
  return new Promise((resolve) => {
    confirmResolver = resolve;
  });
}

$("confirm-cancel").onclick = () => finishConfirm(false);
$("confirm-ok").onclick = () => finishConfirm(true);

/* ===== Audio Player & Waveform ===== */
function stopAudio() {
  audio.pause();
  audio.removeAttribute("src");
  audio.load();
  peaks = [];
  seconds = 0;
  updateTime();
}

function updateTime() {
  const value = audio.currentTime || 0;
  $("elapsed").textContent = format(value);
  $("duration").textContent = format(seconds);
  $("seek").value = seconds ? Math.min(1000, (value / seconds) * 1000) : 0;
  $("listen").firstElementChild.innerHTML = icon(
    audio.paused ? "play" : "pause",
  );
  $("listen").setAttribute("aria-label", audio.paused ? "播放试听" : "暂停播放");
  drawWave();
}

function drawWave() {
  const c = $("waveform"),
    w = c.clientWidth,
    h = c.clientHeight;
  if (!w || !h) return;
  const dpr = window.devicePixelRatio || 1;
  if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) {
    c.width = Math.round(w * dpr);
    c.height = Math.round(h * dpr);
  }
  const ctx = c.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const count = Math.max(20, Math.floor(w / 5.5)),
    step = w / count,
    ratio = seconds ? audio.currentTime / seconds : 0;
  const dark = isDarkMode();
  const accent = getComputedStyle(document.body).getPropertyValue("--accent").trim() || activeChannel().accent || "#007aff";
  const softAccent = /^#[0-9a-f]{6}$/i.test(accent)
    ? accent + (dark ? "55" : "47")
    : dark
      ? "rgba(10, 132, 255, 0.35)"
      : "rgba(0, 122, 255, 0.28)";
  const emptyColor = dark ? "rgba(255, 255, 255, 0.14)" : "rgba(0, 0, 0, 0.11)";

  for (let i = 0; i < count; i++) {
    const raw = peaks.length
      ? peaks[Math.min(peaks.length - 1, Math.floor((i * peaks.length) / count))]
      : 0;
    const shaped = peaks.length ? Math.pow(Math.max(0.06, raw), 0.72) : 0.08;
    const bh = Math.max(3, shaped * (h - 6)),
      bw = Math.max(2.2, Math.min(3.2, step * 0.54));
    const played = ratio > 0 && i / count <= ratio;
    ctx.fillStyle = played ? accent : peaks.length ? softAccent : emptyColor;
    ctx.beginPath();
    ctx.roundRect(i * step + (step - bw) / 2, (h - bh) / 2, bw, bh, bw / 2);
    ctx.fill();
  }
}

new ResizeObserver(drawWave).observe($("waveform"));
for (const event of ["timeupdate", "play", "pause", "ended"])
  audio.addEventListener(event, updateTime);
audio.addEventListener("loadedmetadata", () => {
  if (!seconds && Number.isFinite(audio.duration)) {
    seconds = audio.duration;
    updateTime();
  }
});

$("seek").oninput = () => {
  if (seconds && !draftFor(story())) {
    audio.currentTime = (seconds * Number($("seek").value)) / 1000;
    updateTime();
  }
};

$("listen").onclick = attempt(async () => {
  if (!audio.paused) {
    audio.pause();
    return;
  }
  await audio.play();
});

/* ===== Summaries, Sidebar Badges & Story List ===== */
function updateSidebarBadges() {
  const ch = activeChannel();
  const shortMap = { ai: "AI", hardtech: "硬核", dev: "开发", auto: "汽车" };
  $("sidebar-channel-avatar").textContent = shortMap[ch.id] || ch.label.slice(0, 2);
  $("sidebar-channel-avatar").style.background = ch.accent || "";
  $("sidebar-channel-avatar").style.color = "#ffffff";
  $("sidebar-channel-name").textContent = ch.label;
  $("sidebar-edition-code").textContent = edition
    ? `${edition.date} · ${edition.id.split("_")[1]?.slice(0, 6) || ""}`
    : "未载入期号";

  const filmBadge = $("nav-film-count");
  const storyBadge = $("nav-story-count");
  if (edition) {
    const readyFilms = targets.filter((p) => Boolean(edition.deliveries?.[p.id]?.film)).length;
    filmBadge.textContent = `${readyFilms}/${targets.length || 3}`;
    filmBadge.hidden = !targets.length;
    storyBadge.textContent = String(edition.stories.length);
    storyBadge.hidden = false;
  } else {
    filmBadge.hidden = true;
    storyBadge.hidden = true;
  }
}

function summary() {
  const ch = activeChannel();
  updateSidebarBadges();

  if (mode === "tasks") {
    const running = tasks.filter((t) => t.state === "running").length;
    const queued = tasks.filter((t) => t.state === "queued").length;
    $("tasks-summary").textContent =
      `${ch.label} · 北京时间 ${dateLabel(shanghaiToday())} · ${running} 个运行中 · ${queued} 个排队`;
    return;
  }
  if (mode === "film") {
    $("film-summary").textContent = edition
      ? `${ch.label} · ${dateLabel(edition.date)} · 同一期日报，一次制作三平台版本`
      : `${ch.label} · 同一期日报，一次制作三平台版本`;
    return;
  }
  if (mode === "edit" && edition) {
    const excludedCount = edition.stories.filter((s) => s.excluded).length;
    const countLabel = excludedCount
      ? `${edition.stories.length - excludedCount} / ${edition.stories.length} 条播报`
      : `${edition.stories.length} 条选题`;
    const parts = [
      currentLang === "en" ? `${ch.label} · English` : `${ch.label} · 中文版`,
      countLabel,
      `${new Set(edition.stories.map((s) => s.section)).size} 个栏目`,
    ];
    if (edition.film) parts.push("成片 " + format(Math.round(edition.film.seconds)));
    $("edit-summary").textContent = parts.join(" · ");
  }
}

let dragStoryId = null;

function list() {
  const target = $("story-list"),
    q = $("search").value.trim().toLocaleLowerCase();
  const prevScroll = target.scrollTop;
  target.replaceChildren();
  const canDrag = !q && !pending && edition?.has_script !== false;
  let section = "";
  let activeCounter = 0;
  let cutoffInserted = false;
  const totalActive = edition.stories.filter((row) => !row.excluded).length;

  edition.stories.forEach((s, i) => {
    if (
      q &&
      ![s.title, s.topic, s.section].join(" ").toLocaleLowerCase().includes(q)
    )
      return;
    if (s.section !== section) {
      section = s.section;
      target.append(node("div", "group-label", section));
    }
    const item = node(
      "button",
      "topic" +
        (i === selected ? " selected" : "") +
        (s.excluded ? " excluded" : ""),
    );
    item.type = "button";
    item.dataset.storyId = s.id;
    item.setAttribute("aria-current", String(i === selected));

    if (canDrag) {
      item.draggable = true;
      const grip = node("span", "topic-grip");
      grip.setAttribute("aria-hidden", "true");
      grip.innerHTML = icon("grip");
      item.append(grip);

      item.addEventListener("dragstart", (e) => {
        dragStoryId = s.id;
        item.classList.add("is-dragging");
        if (e.dataTransfer) {
          e.dataTransfer.effectAllowed = "move";
          e.dataTransfer.setData("text/plain", s.id);
        }
      });
      item.addEventListener("dragend", () => {
        dragStoryId = null;
        item.classList.remove("is-dragging");
        target
          .querySelectorAll(".drop-before, .drop-after")
          .forEach((el) => el.classList.remove("drop-before", "drop-after"));
      });
      item.addEventListener("dragover", (e) => {
        if (!dragStoryId || dragStoryId === s.id) return;
        e.preventDefault();
        const rect = item.getBoundingClientRect();
        const before = e.clientY - rect.top < rect.height / 2;
        target
          .querySelectorAll(".drop-before, .drop-after")
          .forEach((el) => el.classList.remove("drop-before", "drop-after"));
        item.classList.add(before ? "drop-before" : "drop-after");
      });
      item.addEventListener("dragleave", () => {
        item.classList.remove("drop-before", "drop-after");
      });
      item.addEventListener(
        "drop",
        attempt(async (e) => {
          e.preventDefault();
          const fromId = dragStoryId;
          dragStoryId = null;
          item.classList.remove("drop-before", "drop-after");
          if (!fromId || fromId === s.id) return;
          const rect = item.getBoundingClientRect();
          const before = e.clientY - rect.top < rect.height / 2;
          const order = edition.stories.map((row) => row.id).filter((id) => id !== fromId);
          let insertAt = order.indexOf(s.id);
          if (insertAt < 0) return;
          if (!before) insertAt += 1;
          order.splice(insertAt, 0, fromId);
          await savePlanChange({ order });
          notice("已调整播报顺序");
        }),
      );
    }

    const titleEl = node("span", "topic-title", spaced(s.title));
    titleEl.title = spaced(s.title);
    item.append(node("span", "num", number(i + 1)), titleEl);
    if (s.excluded) {
      item.append(node("span", "skip-badge", "已跳过"));
    } else if (draftFor(s)) {
      const dot = node("i", "topic-dot draft");
      dot.title = "有未保存更改";
      item.append(dot);
    } else if (s.audio) {
      const dot = node("i", "topic-dot");
      dot.title = "配音就绪";
      item.append(dot);
    }
    item.onclick = () => choose(i);
    target.append(item);

    if (!s.excluded) {
      activeCounter += 1;
      if (
        currentLang === "zh" &&
        !q &&
        !cutoffInserted &&
        activeCounter === 3 &&
        totalActive > 3
      ) {
        cutoffInserted = true;
        const cutoff = node("div", "douyin-cutoff");
        cutoff.append(node("span", "", "以上 3 条同步至抖音竖屏快讯"));
        target.append(cutoff);
      }
    }
  });
  if (!target.children.length)
    target.append(node("p", "no-results", "没有匹配的选题"));
  target.scrollTop = prevScroll;
}

/* ===== Evidence Viewer ===== */
function evidence() {
  const items = story().evidence,
    tabs = $("evidence-tabs");
  tabs.replaceChildren();
  document.querySelector(".proof").hidden = !items.length;
  if (!items.length) return;
  items.forEach((p, i) => {
    const b = node(
      "button",
      "e-tab" + (i === proofIndex ? " active" : ""),
      p.label,
    );
    b.type = "button";
    b.setAttribute("aria-pressed", String(i === proofIndex));
    b.onclick = () => {
      proofIndex = i;
      evidence();
    };
    tabs.append(b);
  });
  const chosen = items[proofIndex];
  $("source-link").href = chosen.url;
  $("evidence-img").src = chosen.image;
  $("full-image").src = chosen.image;
}

function estimateNarrationSeconds(text, lang, rate = 1) {
  const trimmed = (text || "").trim();
  if (!trimmed) return 0;
  const r = Number(rate) || 1;
  if (lang === "en") {
    const words = trimmed.split(/\s+/).filter(Boolean).length;
    return Math.max(1, Math.round(words / (2.6 * r)));
  }
  const chars = Array.from(trimmed.replace(/\s+/g, "")).length;
  return Math.max(1, Math.round(chars / (4.3 * r)));
}

/* ===== Editor Controls ===== */
function refreshControls() {
  const s = story(),
    dirty = s && Boolean(draftFor(s)),
    canWrite =
      s &&
      $("copy").value.trim().length > 0 &&
      $("headline-input").value.trim().length > 0;
  const conflict = s && dirty && draftFor(s).previous !== s.text;
  $("conflict").hidden = !conflict;
  if (conflict) $("disk-copy").textContent = s.text;

  const hasScript = Boolean(edition?.has_script !== false);
  $("start-today").disabled = pending || !targets.length;
  $("delivery-submit").disabled = pending || !$("delivery-options").querySelector(":checked");
  if (mode === "film") paintDeliveryStatus();
  $("save").disabled = !hasScript || !dirty || pending || !canWrite || conflict;
  $("revert-draft").hidden = !hasScript || !dirty;
  $("revert-draft").disabled = pending;
  $("voice").disabled = !hasScript || !s || pending || !canWrite;
  $("voice-all").disabled = !hasScript || !edition || pending;
  $("move-up").disabled = !hasScript || !s || pending || selected === 0;
  $("move-down").disabled =
    !hasScript || !s || pending || !edition || selected >= edition.stories.length - 1;
  $("toggle-exclude").disabled = !hasScript || !s || pending;
  $("toggle-exclude").textContent = s?.excluded ? "恢复播报" : "跳过此条";
  $("listen").disabled = !s?.audio || dirty;
  $("seek").disabled = $("listen").disabled;

  const isEn = currentLang === "en";
  $("copy").maxLength = maxCopyLen();
  $("headline-input").maxLength = maxTitleLen();
  $("voice-actor-name").textContent = isEn ? edition?.en_voice || "Ryan" : "Serena";
  $("voice-engine-label").textContent = isEn ? "Qwen3-TTS EN" : "Qwen3-TTS";

  const vStatus = $("voice-status");
  vStatus.className = "status-pill";
  if (s?.excluded) {
    vStatus.textContent = "已跳过";
  } else if (dirty) {
    vStatus.textContent = "稿件有修改";
    vStatus.classList.add("dirty");
  } else if (s?.audio) {
    vStatus.textContent = "配音就绪";
    vStatus.classList.add("ready");
  } else {
    vStatus.textContent = "等待配音";
  }

  const copyLen = Array.from($("copy").value).length;
  const copyMax = maxCopyLen();
  const charPill = $("char-count");
  charPill.textContent = copyLen + " / " + copyMax;
  charPill.className =
    "char-pill" + (copyLen >= copyMax ? " over" : copyLen >= Math.floor(copyMax * 0.9) ? " warn" : "");

  const estSec = estimateNarrationSeconds($("copy").value, currentLang, currentSpeechRate);
  $("copy-est").textContent = estSec ? `约 ${estSec}s` : "0s";

  const titleLen = Array.from($("headline-input").value).length;
  const titleMax = maxTitleLen();
  const titlePill = $("headline-count");
  titlePill.textContent = titleLen + " / " + titleMax;
  titlePill.className =
    "char-pill" + (titleLen >= titleMax ? " over" : titleLen >= Math.floor(titleMax * 0.9) ? " warn" : "");

  const savedEl = $("saved");
  savedEl.className = "saved" + (dirty ? " dirty" : "");
  savedEl.replaceChildren();
  if (s) {
    if (!dirty) {
      const x = node("span");
      x.innerHTML = icon("check");
      savedEl.append(x);
    }
    savedEl.append(dirty ? "未保存更改" : "已保存");
  }
}

function choose(i) {
  if (!edition?.stories[i]) return;
  stopAudio();
  selected = i;
  proofIndex = 0;
  const s = story();
  $("copy").value = draftFor(s)?.text ?? s.text;
  $("headline-input").value = draftFor(s)?.title ?? s.title;
  $("section").textContent = s.section;
  const srcEl = $("story-source");
  srcEl.textContent = s.source || "";
  srcEl.hidden = !s.source;
  $("sequence").textContent =
    number(i + 1) + " / " + number(edition.stories.length);
  $("headline").textContent = spaced(s.topic.replace(/[。.]$/, ""));
  $("previous").disabled = i === 0;
  $("next").disabled = i === edition.stories.length - 1;
  document.querySelector(".story-sidebar")?.classList.remove("open");
  list();
  evidence();
  refreshControls();
  if (s.audio) {
    audio.src = s.audio;
    fetch(s.audio + (s.audio.includes("?") ? "&" : "?") + "peaks=true")
      .then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      })
      .then((w) => {
        if (story() === s) {
          peaks = w.peaks;
          seconds = w.seconds;
          updateTime();
        }
      })
      .catch(() => {
        if (story() === s) {
          seconds = Number.isFinite(audio.duration) ? audio.duration : 0;
          updateTime();
        }
      });
  }
}

function syncDraftFromInputs() {
  const s = story(),
    key = keyFor(s),
    textVal = $("copy").value,
    titleVal = $("headline-input").value;
  if (textVal === s.text && titleVal === s.title) delete pendingText[key];
  else
    pendingText[key] = {
      previous: pendingText[key]?.previous ?? s.text,
      text: textVal,
      title: titleVal,
    };
  keepDrafts();
  refreshControls();
}

$("copy").oninput = () => {
  syncDraftFromInputs();
  list();
  audio.pause();
};
$("headline-input").oninput = () => {
  syncDraftFromInputs();
  list();
};

$("revert-draft").onclick = () => {
  const s = story();
  if (!s) return;
  delete pendingText[keyFor(s)];
  keepDrafts();
  choose(selected);
  notice("已还原至已保存稿件");
};

async function savePlanChange(patch) {
  const currentId = story()?.id;
  await withPending(async () => {
    await api("edition/" + edition.id + "/plan", "PUT", {
      ...patch,
      lang: currentLang,
    });
    await reload(edition.id, true);
    if (currentId) {
      const idx = edition.stories.findIndex((row) => row.id === currentId);
      if (idx >= 0) choose(idx);
    }
  });
}

$("toggle-exclude").onclick = attempt(async () => {
  const s = story();
  if (!s) return;
  const excluded = edition.stories.filter((x) => x.excluded).map((x) => x.id);
  const next = s.excluded
    ? excluded.filter((id) => id !== s.id)
    : [...excluded, s.id];
  await savePlanChange({ excluded: next });
  notice(s.excluded ? "已恢复此条播报" : "已跳过此条选题");
});

$("move-up").onclick = attempt(async () => {
  if (!edition || selected <= 0) return;
  const order = edition.stories.map((x) => x.id);
  [order[selected - 1], order[selected]] = [order[selected], order[selected - 1]];
  await savePlanChange({ order });
  notice("已上移播报顺序");
});

$("move-down").onclick = attempt(async () => {
  if (!edition || selected >= edition.stories.length - 1) return;
  const order = edition.stories.map((x) => x.id);
  [order[selected], order[selected + 1]] = [order[selected + 1], order[selected]];
  await savePlanChange({ order });
  notice("已下移播报顺序");
});

$("use-disk").onclick = () => {
  delete pendingText[keyFor(story())];
  keepDrafts();
  choose(selected);
};

$("keep-local").onclick = () => {
  draftFor(story()).previous = story().text;
  keepDrafts();
  refreshControls();
};

$("search").oninput = list;
$("previous").onclick = () => choose(selected - 1);
$("next").onclick = () => choose(selected + 1);
$("mobile-list").onclick = () => {
  const sb = document.querySelector(".story-sidebar");
  sb.classList.toggle("open");
  sb.scrollIntoView({ block: "nearest" });
};
$("zoom").onclick = () => {
  $("image-dialog-title").textContent = "来源证据截图";
  $("full-image").src = $("evidence-img").src;
  openOverlay("image-dialog");
};

$("preview-cover-btn").onclick = () => {
  const coverUrl = delivery()?.film?.cover_url;
  if (!coverUrl) return;
  $("image-dialog-title").textContent = "成片封面预览";
  $("full-image").src = coverUrl;
  openOverlay("image-dialog");
};

async function persist(s) {
  const key = keyFor(s),
    draft = pendingText[key];
  if (!draft) return;
  if (!draft.text.trim()) throw Error("口播稿不能为空");
  if (draft.title !== undefined && !draft.title.trim())
    throw Error("标题不能为空");
  try {
    await api("edition/" + edition.id + "/" + s.id, "PUT", {
      ...draft,
      lang: currentLang,
    });
  } catch (e) {
    if (e.status === 409) {
      await reload(edition.id, true);
      choose(edition.stories.findIndex((row) => row.id === s.id));
    }
    throw e;
  }
  if (pendingText[key] === draft) {
    delete pendingText[key];
    keepDrafts();
  }
}

const profile = (id = selectedTarget) => targets.find((p) => p.id === id);
const delivery = (id = selectedTarget) => edition?.deliveries?.[id];
const formatLabel = (p) =>
  p.lang === "en" ? "英文横屏" : p.aspect === "9:16" ? "中文竖屏快讯" : "中文横屏";
const unsaved = (lang) =>
  edition &&
  Object.keys(pendingText).some((key) =>
    key.startsWith(`${currentChannel || "ai"}/${edition.id}/${lang}/`),
  );

function channelUrl(hash = "") {
  const url = new URL(location.href);
  if (currentChannel && currentChannel !== "ai") url.searchParams.set("channel", currentChannel);
  else url.searchParams.delete("channel");
  url.hash = hash;
  return url.pathname + url.search + url.hash;
}

function syncUrlChannel() {
  const hash =
    mode === "tasks"
      ? "#tasks" + (selectedTask ? "/" + selectedTask : "")
      : mode === "film"
        ? ""
        : "#" + mode;
  history.replaceState(null, "", channelUrl(hash));
}

function clearEmptyEdition() {
  if (video.hasAttribute("src")) {
    video.removeAttribute("src");
    video.removeAttribute("poster");
    video.load();
  }
  $("douyin-copy").dataset.film = "";
  $("douyin-copy").value = "";
  $("douyin-publish").hidden = true;
  $("publish-card").hidden = true;
  $("publish-youtube-btn").hidden = true;
  $("youtube-published-badge").hidden = true;
  $("youtube-published-badge").replaceChildren();
  $("publish-bilibili-btn").hidden = true;
  $("publish-card-bili-btn").hidden = true;
  $("bilibili-published-badge").hidden = true;
  $("bilibili-published-badge").replaceChildren();
  $("chapters").replaceChildren();
  $("release-chapters").hidden = true;
  for (const id of ["download", "download-srt", "download-cover"]) {
    $(id).hidden = true;
    $(id).removeAttribute("href");
  }
  paintCoverage();
}

function paintCoverage() {
  const pill = $("coverage-pill"),
    cov = edition?.coverage;
  const isEditionView = mode === "film" || mode === "edit";
  if (!cov || !isEditionView) {
    pill.hidden = true;
    return;
  }
  pill.hidden = false;
  pill.className = "coverage-pill " + (cov.failed ? "warn" : "ok");
  pill.textContent = cov.failed
    ? `信源 ${cov.ok}/${cov.total}（${cov.failed} 异常）`
    : `信源 ${cov.ok}/${cov.total} 正常`;
}

function paintChannelSwitch() {
  const box = $("channel-switch");
  const group = $("channel-group");
  const cur = activeChannel();
  document.body.dataset.channel = cur.id;
  document.title = `News Video Studio · ${cur.label}控制台`;
  $("load-day-label").textContent = `载入指定日期的${cur.source_label}`;
  document.querySelectorAll("[data-channel-badge]").forEach((badge) => {
    badge.replaceChildren();
    const dot = node("i");
    dot.style.background = cur.accent || "#007aff";
    badge.append(dot, document.createTextNode(cur.label));
    badge.hidden = false;
  });
  if (!channels.length) {
    group.hidden = true;
    return;
  }
  group.hidden = false;
  box.replaceChildren();
  for (const ch of channels) {
    const busyCount = channelActive[ch.id] || 0;
    const pill = node(
      "button",
      "channel-pill" + (ch.id === currentChannel ? " active" : "") + (busyCount ? " busy" : ""),
    );
    pill.type = "button";
    pill.style.setProperty("--ch-accent", ch.accent || "#007aff");
    pill.setAttribute("aria-pressed", String(ch.id === currentChannel));
    const main = node("span", "channel-pill-main");
    main.append(node("i", "channel-dot"), node("span", "", ch.label));
    pill.append(main);
    if (busyCount > 0) pill.append(node("span", "ch-busy", String(busyCount)));
    pill.onclick = attempt(() => switchChannel(ch.id));
    box.append(pill);
  }
  lastActivitySig = JSON.stringify(channelActive);
  updateSidebarBadges();
}

let channelSwitchSeq = 0;

async function switchChannel(nextId) {
  if (pending || nextId === currentChannel) return;
  if (!(await guardUnsavedSettings())) return;
  const seq = ++channelSwitchSeq;
  await flushPublishDescSave();
  if (seq !== channelSwitchSeq) return;
  stopAudio();
  video.pause();
  turnPreview.pause();
  closeMobileSidebar();
  currentChannel = nextId;
  sourcesChannel = nextId;
  try {
    localStorage.setItem("newsvideostudio.channel.v1", currentChannel);
  } catch {}
  edition = null;
  selected = 0;
  selectedTask = null;
  tasks = [];
  lastDraw = "";
  clearEmptyEdition();
  const state = await api("library");
  if (seq !== channelSwitchSeq) return;
  channels = state.channels || channels;
  channelActive = state.channel_active || channelActive;
  library = state.editions;
  paintChannelSwitch();
  syncUrlChannel();
  refreshSpeechRate();
  if (library.length) {
    await reload(library[0].id);
  } else {
    $("count").textContent = "0";
    setMode(mode);
  }
  if (seq !== channelSwitchSeq) return;
  if (mode === "program") await loadProgramView();
  if (seq !== channelSwitchSeq) return;
  if (mode === "environment") await loadEnvironmentView();
  if (seq !== channelSwitchSeq) return;
  await syncTasks();
}

function paintLangSwitch() {
  document.querySelectorAll(".lang-pill").forEach((pill) => {
    const active = pill.dataset.lang === currentLang;
    pill.classList.toggle("active", active);
    pill.setAttribute("aria-pressed", String(active));
  });
}

document.querySelectorAll(".lang-pill").forEach((pill) => {
  pill.onclick = attempt(async () => {
    if (pending || pill.dataset.lang === currentLang) return;
    currentLang = pill.dataset.lang;
    if (edition) await reload(edition.id, true);
  });
});

let editionRequest = 0;
async function reload(eid, retain = false) {
  const request = ++editionRequest;
  const result = await api("edition/" + eid + "?lang=" + currentLang);
  if (request !== editionRequest) return;
  if (!retain || edition?.id !== eid) {
    selected = 0;
    $("search").value = "";
    $("title-style-hint").value = "";
  }
  edition = result;
  paintLangSwitch();
  $("count").textContent = edition.stories.length;
  if (edition.stories.length) choose(Math.min(selected, edition.stories.length - 1));
  setMode(mode);
}

function highlightActiveChapter() {
  const chapters = delivery()?.film?.chapters;
  if (!chapters?.length || mode !== "film") return;
  let activeIdx = 0;
  for (let i = 0; i < chapters.length; i++) {
    if ((video.currentTime || 0) >= chapters[i].start - 0.15) activeIdx = i;
  }
  Array.from($("chapters").children).forEach((row, i) =>
    row.classList.toggle("active", i === activeIdx),
  );
}
video.addEventListener("timeupdate", highlightActiveChapter);

function targetStatus(p) {
  const item = delivery(p.id);
  const matches = (task) => {
    if (["publish_bilibili", "publish_youtube"].includes(task.kind)) return false;
    const id = task.edition || task.result?.edition;
    return (
      (id ? id === edition?.id : task.day === (edition?.date || shanghaiToday())) &&
      (task.target === p.id || task.targets?.includes(p.id))
    );
  };
  const task = tasks.find((t) => live(t) && matches(t)) || tasks.find(matches);
  const step = task?.steps?.[p.id];
  if (task && live(task) && !["done", "failed"].includes(step?.state)) {
    const active = task.state === "running" && (!step || step.state === "running");
    return { text: active ? "制作中" : "排队中", tone: "working", busy: true };
  }
  if (step?.state === "failed" || (!step && task?.state === "failed"))
    return { text: "最近制作失败", tone: "error" };
  if (item?.film) {
    if (item.film.current && !unsaved(p.lang)) {
      if (
        p.id === "bilibili" &&
        item.published &&
        (!item.film.version || item.published.render_version === item.film.version)
      ) {
        return { text: "已投 B 站", tone: "ready" };
      }
      return { text: "可下载", tone: "ready" };
    }
    return { text: "上次成片", tone: "dirty" };
  }
  return { text: "待制作", tone: "neutral" };
}

function buildTargetChoices() {
  const rail = $("delivery-targets"),
    options = $("delivery-options");
  rail.replaceChildren();
  options.replaceChildren();
  for (const p of targets) {
    const tile = node("button", "delivery-target");
    tile.type = "button";
    tile.dataset.target = p.id;
    tile.dataset.aspect = p.aspect;
    tile.setAttribute("aria-controls", "delivery-preview");
    const frame = node("span", "target-frame");
    frame.setAttribute("aria-hidden", "true");
    frame.append(node("span", "film-silhouette"));
    const text = node("span", "target-text");
    text.append(
      node("strong", "", p.label),
      node("small", "", `${formatLabel(p)} / ${p.aspect}`),
    );
    tile.append(frame, text, node("span", "target-state"));
    tile.onclick = attempt(async () => {
      if (p.id === selectedTarget) return;
      await flushPublishDescSave();
      selectedTarget = p.id;
      descMode = "long";
      $("title-style-hint").value = "";
      renderFilm();
    });
    rail.append(tile);

    const option = node("label", "delivery-option");
    const box = node("input");
    box.type = "checkbox";
    box.name = "target";
    box.value = p.id;
    box.checked = true;
    box.onchange = refreshControls;
    option.append(
      box,
      node("strong", "", p.label),
      node("span", "", `${formatLabel(p)} / ${p.aspect}`),
    );
    options.append(option);
  }
}

function paintDeliveryStatus() {
  const p = profile();
  if (!p) return;
  for (const tile of $("delivery-targets").children) {
    const status = targetStatus(profile(tile.dataset.target));
    tile.setAttribute("aria-pressed", String(tile.dataset.target === selectedTarget));
    const label = tile.querySelector(".target-state");
    label.dataset.tone = status.tone;
    label.textContent = status.text;
  }
  const status = targetStatus(p),
    film = delivery()?.film;
  $("film-status").className = "status-pill delivery-status " + status.tone;
  $("film-status").textContent = status.text;
  $("stage-empty-title").textContent = status.busy ? "正在制作此版本" : "成片将在这里预览";
  $("render-target").textContent = film ? "重新制作" : "制作此版";
  $("render-target").disabled = status.busy || pending;
  const uploadingBili = Boolean(
    p.id === "bilibili" &&
      edition &&
      tasks.some((t) => live(t) && t.kind === "publish_bilibili" && t.edition === edition.id),
  );
  $("publish-bilibili-btn").disabled = status.busy || pending || uploadingBili || !film;
  $("publish-bilibili-btn").innerHTML =
    (uploadingBili ? '<span class="spinner"></span>' : icon("upload")) +
    `<span>${uploadingBili ? "投稿进行中…" : "投稿到 B 站"}</span>`;
  $("publish-card-bili-btn").disabled = $("publish-bilibili-btn").disabled;
  $("publish-card-bili-btn").innerHTML = $("publish-bilibili-btn").innerHTML;
  paintYouTubeReleaseCard(p, delivery(), film, status);

  const staleTargets = edition
    ? targets.filter((t) => {
        const d = delivery(t.id);
        return d?.film && (!d.film.current || unsaved(t.lang)) && !targetStatus(t).busy;
      })
    : [];
  const staleBanner = $("stale-banner");
  if (staleTargets.length) {
    $("stale-banner-text").textContent =
      `稿件或设置已变更，${staleTargets.map((t) => t.label).join("、")} 当前为旧版成片`;
    $("rerender-stale-btn").disabled = pending;
    staleBanner.hidden = false;
  } else {
    staleBanner.hidden = true;
  }
}

$("rerender-stale-btn").onclick = attempt(async () => {
  if (!edition) return;
  const staleIds = targets
    .filter((t) => {
      const d = delivery(t.id);
      return d?.film && (!d.film.current || unsaved(t.lang)) && !targetStatus(t).busy;
    })
    .map((t) => t.id);
  if (!staleIds.length) return;
  await launchDelivery(staleIds, edition.date);
});

function renderFilm() {
  const p = profile();
  if (!p) return;
  const item = delivery();
  const film = item?.film;
  const compact = Boolean(p.story_limit);
  $("film-heading").textContent = `${p.label} ${formatLabel(p)}`;
  $("video-stage").dataset.aspect = p.aspect;
  $("film-format").textContent = p.dimensions.join(" × ");
  const coverage = compact
    ? `取中文稿中排在前面的最多 ${p.story_limit} 条未跳过的新闻。开场和收尾在新闻画面上播报，不另加栏目过场。`
    : p.lang === "en"
      ? "完整英文播报，复用本期来源素材。没有英文稿时，制作会先生成英文稿。"
      : "完整中文播报，遵循审稿台保存的标题、口播和播报顺序。";
  $("target-info").textContent =
    coverage + (item?.story_count ? ` 本次稿件包含 ${item.story_count} 条。` : "");
  $("release-heading").textContent = film ? `成片时长 ${format(film.seconds)}` : "出片规则";
  $("stage-empty").hidden = Boolean(film);
  $("release-chapters").hidden = !film?.chapters.length;
  $("chapter-count").textContent = film ? film.chapters.length + " 章" : "";
  $("chapters").replaceChildren();
  video.hidden = !film;
  if (film) {
    if (video.getAttribute("src") !== film.url) {
      if (film.cover_url) video.poster = film.cover_url;
      else video.removeAttribute("poster");
      video.src = film.url;
    }
    for (const c of film.chapters) {
      const b = button("", async () => {
        video.currentTime = c.start;
        highlightActiveChapter();
        await video.play();
      });
      b.className = "chapter";
      b.append(node("span", "", format(c.start)), document.createTextNode(spaced(c.title)));
      $("chapters").append(b);
    }
    highlightActiveChapter();
  } else if (video.hasAttribute("src")) {
    video.removeAttribute("src");
    video.removeAttribute("poster");
    video.load();
  }
  for (const [id, url] of [
    ["download", film?.url],
    ["download-srt", film?.srt_url],
    ["download-cover", film?.cover_url],
  ]) {
    $(id).hidden = !url;
    if (url) $(id).href = url;
    else $(id).removeAttribute("href");
  }
  const coverBtn = $("preview-cover-btn");
  if (film?.cover_url) {
    $("preview-cover-img").src = film.cover_url;
    coverBtn.hidden = false;
  } else {
    coverBtn.hidden = true;
    $("preview-cover-img").removeAttribute("src");
  }
  $("douyin-publish").hidden = !(compact && film);
  if (compact && film && $("douyin-copy").dataset.film !== film.url) {
    const ch = activeChannel();
    $("douyin-copy").dataset.film = film.url;
    $("douyin-copy").value = [
      `${edition.date} ${ch.label}`,
      ...film.chapters.filter((c) => c.kind === "story").map((c, i) => `${i + 1}. ${c.title}`),
      ch.douyin_tags || "#科技资讯",
    ].join("\n");
  }
  $("publish-card").hidden = !(film && !compact);
  paintBilibiliReleaseCard(p, item, film);
  renderPublishPack();
  paintDeliveryStatus();
}

function setMode(next) {
  mode = VIEW_META[next] ? next : "film";
  document.body.dataset.view = mode;
  closeMobileSidebar();

  const meta = VIEW_META[mode];
  $("crumb-group").textContent = meta.group;
  $("crumb-page").textContent = meta.page;

  const isEditionView = mode === "film" || mode === "edit";
  $("editions").hidden = !isEditionView;
  $("date-label").textContent = edition ? dateLabel(edition.date) : "选择期号";
  syncUrlChannel();

  const missing = Boolean(edition && !edition.has_script && mode === "edit");
  const needEmpty = !edition && isEditionView;

  if (bootDone) $("boot-skeleton").hidden = true;
  $("film-panel").hidden = !edition || mode !== "film";
  $("edit-panel").hidden = !edition || mode !== "edit";
  $("lang-switch").hidden = !edition || mode !== "edit";
  $("script-missing-panel").hidden = !missing;
  $("workspace").hidden = !edition || mode !== "edit" || missing;
  $("voice-all").hidden = !edition || mode !== "edit" || missing;
  $("tasks-view").hidden = mode !== "tasks";
  $("program-panel").hidden = mode !== "program";
  $("env-panel").hidden = mode !== "environment";
  $("explainer-panel").hidden = mode !== "explainer";
  $("start-today").hidden = mode === "explainer";
  $("empty").hidden = !needEmpty;

  if (needEmpty) {
    const cur = activeChannel();
    $("empty").querySelector("h2").textContent = `载入一期${cur.label}`;
    $("empty").querySelector("p").textContent =
      `基于${cur.source_label}准备口播稿和来源截图，随后可审阅或制作三平台成片。`;
  }
  paintCoverage();
  if (missing) {
    const langName = currentLang === "en" ? "英文" : "中文";
    $("script-missing-title").textContent = `本期还没有${langName}稿`;
    $("script-missing-detail").textContent =
      "沿用本期来源与截图，只补写这份稿件。生成后可以先审阅，再制作成片。";
    $("generate-script-label").textContent = `生成${langName}稿`;
    $("generate-script").disabled = pending;
  }

  for (const [key, m] of Object.entries(VIEW_META)) {
    const el = $(m.tabId);
    el.classList.toggle("active", mode === key);
    if (mode === key) el.setAttribute("aria-current", "page");
    else el.removeAttribute("aria-current");
  }

  summary();
  paintTasks();
  if (mode !== "film") video.pause();
  if (mode !== "edit") audio.pause();
  if (mode !== "program") turnPreview.pause();
  if (mode !== "environment") {
    if (biliQrActivePrefix === "env-bili") cancelBiliQrLogin();
    stopModelDownloadPoll();
  }
  if (mode !== "explainer") leaveExplainerView();
  if (mode !== "tasks") stopInlineLogs();
  if (mode === "edit") requestAnimationFrame(drawWave);
  if (mode === "film") renderFilm();
  refreshDirtyBar();
}

async function navigateToView(next) {
  if (next === mode) return;
  if (!(await guardUnsavedSettings())) return;
  await flushPublishDescSave();
  setMode(next);
  if (next === "explainer") await mountExplainerView({ notice, copyText });
  if (next === "tasks") await syncTasks();
  if (next === "program") await loadProgramView();
  if (next === "environment") await loadEnvironmentView();
}

$("film-tab").onclick = attempt(() => navigateToView("film"));
$("edit-tab").onclick = attempt(() => navigateToView("edit"));
$("explainer-tab").onclick = attempt(() => navigateToView("explainer"));
$("goto-edit-btn").onclick = attempt(() => navigateToView("edit"));
$("program-tab").onclick = attempt(() => navigateToView("program"));
$("env-tab").onclick = attempt(() => navigateToView("environment"));
$("generate-script").onclick = attempt(() => launch("translate"));
$("copy-douyin").onclick = attempt((e) =>
  copyText($("douyin-copy").value, "已复制抖音发布文案", e.currentTarget),
);

/* ===== Publish Title Generator ===== */
async function copyText(text, label = "已复制到剪贴板", triggerBtn = null) {
  if (!text) return;
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
  } else {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.append(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
  }
  if (triggerBtn instanceof HTMLElement) {
    if (triggerBtn._copyOrigHtml === undefined) {
      triggerBtn._copyOrigHtml = triggerBtn.innerHTML;
    }
    clearTimeout(triggerBtn._copyTimer);
    triggerBtn.classList.add("is-copied");
    triggerBtn.innerHTML = triggerBtn.classList.contains("link-btn")
      ? "已复制 ✓"
      : icon("check") + "<span>已复制</span>";
    triggerBtn._copyTimer = setTimeout(() => {
      triggerBtn.classList.remove("is-copied");
      if (triggerBtn._copyOrigHtml !== undefined) {
        triggerBtn.innerHTML = triggerBtn._copyOrigHtml;
      }
    }, 1500);
  }
  notice(label);
}

function safeFileName(title, fallback) {
  const cleaned = (title || "")
    .replace(/[\\/:*?"<>|]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned || fallback || activeChannel().label || "新闻";
}

let descMode = "long";

function currentDescription(pack) {
  if (!pack) return "";
  return descMode === "short"
    ? pack.description_short || pack.summary || ""
    : pack.description_long || pack.summary || pack.description_short || "";
}

function renderDescriptionBox() {
  const pack = delivery()?.publish;
  const text = currentDescription(pack);
  $("publish-desc").value = text;
  $("desc-count").textContent = Array.from(text).length + " 字";
  document.querySelectorAll(".desc-tab").forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.descTab === descMode);
  });
}

document.querySelectorAll(".desc-tab").forEach((tab) => {
  tab.onclick = attempt(async () => {
    await flushPublishDescSave();
    descMode = tab.dataset.descTab;
    renderDescriptionBox();
  });
});

const publishInflight = new Map();
const publishAutoError = new Map();
const publishKey = (ch, eid, lang) => `${ch || "ai"}/${eid}/${lang}`;

function clearPublishAutoErrorsFor(ch, eid) {
  const prefix = `${ch || "ai"}/${eid}/`;
  for (const key of [...publishAutoError.keys()]) {
    if (key.startsWith(prefix)) publishAutoError.delete(key);
  }
}

function generatePublishPack({ auto = false, refresh = false } = {}) {
  const targetId = selectedTarget;
  const p = profile(targetId);
  const ed = edition;
  const ch = currentChannel;
  const info = ed?.deliveries?.[targetId];
  if (!ed || !p || p.story_limit || !info?.film) return Promise.resolve();
  const key = publishKey(ch, ed.id, p.lang);
  const existing = publishInflight.get(key);
  if (existing) return existing.promise;

  const hadTitles = Boolean(info.publish?.titles?.length);
  const hint = auto ? "" : $("title-style-hint").value.trim();
  const shouldRefresh = !auto && (refresh || hadTitles);
  publishAutoError.delete(key);

  const request = api("edition/" + ed.id + "/titles", "POST", {
    refresh: shouldRefresh,
    style_hint: hint,
    lang: p.lang,
  });

  const promise = request
    .then((pack) => {
      const currentInfo =
        (currentChannel || "ai") === (ch || "ai") && edition?.id === ed.id
          ? edition.deliveries?.[targetId]
          : null;
      if (currentInfo) {
        currentInfo.publish = pack;
        currentInfo.publish_stale = false;
      }
      if (info !== currentInfo) {
        info.publish = pack;
        info.publish_stale = false;
      }
      if (
        mode === "film" &&
        (currentChannel || "ai") === (ch || "ai") &&
        edition?.id === ed.id &&
        selectedTarget === targetId
      ) {
        notice(
          auto
            ? `已自动生成 ${p.label} 发布标题与简介`
            : shouldRefresh
              ? "已重新生成发布标题和简介"
              : "已生成发布标题和简介",
        );
      }
    })
    .catch((err) => {
      const msg = err?.message || "标题与简介生成失败";
      publishAutoError.set(key, msg);
      if (!auto) {
        notice(msg);
      }
    })
    .finally(() => {
      if (publishInflight.get(key)?.promise === promise) {
        publishInflight.delete(key);
      }
      if (
        mode === "film" &&
        (currentChannel || "ai") === (ch || "ai") &&
        edition?.id === ed.id &&
        selectedTarget === targetId
      ) {
        renderPublishPack();
      }
    });

  publishInflight.set(key, { auto, promise });
  renderPublishPack();
  return promise;
}

function renderPublishPack() {
  const p = profile();
  const info = delivery();
  const pack = info?.publish;
  const activeTitle = pack?.selected || pack?.titles?.[0]?.title;
  if (edition && p) {
    const file = `${edition.date}-${p.id}${activeTitle ? "-" + safeFileName(activeTitle) : ""}`;
    $("download").download = file + ".mp4";
    $("download-srt").download = file + ".srt";
    $("download-cover").download = file + "-cover.jpg";
  }
  const key = edition && p ? publishKey(currentChannel, edition.id, p.lang) : "";
  const inflight = key ? publishInflight.get(key) : null;
  const autoErr = key ? publishAutoError.get(key) : "";
  const hasTitles = Boolean(pack?.titles?.length);
  const needsAuto = Boolean(
    mode === "film" &&
      edition &&
      p &&
      !p.story_limit &&
      info?.film &&
      !targetStatus(p).busy &&
      (!hasTitles || (info.film.current && info.publish_stale)),
  );
  if (needsAuto && !inflight && !autoErr) {
    generatePublishPack({ auto: true });
    return;
  }

  $("publish-hint").textContent = p ? `${p.label}发布素材` : "";
  $("title-style-hint").placeholder =
    p?.lang === "en" ? "风格偏好，如：concise tech briefing" : "风格偏好，如：偏技术解读";
  $("titles-empty").hidden = hasTitles;
  $("titles-content").hidden = !hasTitles;
  $("copy-desc-btn").hidden = !hasTitles;

  const btn = $("gen-titles-btn");
  if (inflight) {
    btn.disabled = true;
    btn.innerHTML =
      '<span class="spinner"></span><span>' +
      (hasTitles
        ? inflight.auto
          ? "正在自动更新…"
          : "正在重新构思…"
        : inflight.auto
          ? "自动生成中…"
          : "正在构思标题与简介…") +
      "</span>";
  } else {
    btn.disabled = !info?.film;
    btn.innerHTML =
      icon("sparkles") +
      `<span>${hasTitles ? "重新生成" : autoErr ? "重试生成" : "生成标题与简介"}</span>`;
  }

  if (!hasTitles) {
    const emptyEl = $("titles-empty");
    if (inflight) {
      emptyEl.className = "publish-empty is-loading";
      emptyEl.replaceChildren(
        node("span", "spinner"),
        node(
          "span",
          "",
          inflight.auto
            ? "正在自动生成标题候选、简介与话题标签，完成后可直接选用并复制…"
            : "正在构思标题候选、简介与话题标签…",
        ),
      );
    } else if (autoErr) {
      emptyEl.className = "publish-empty is-error";
      emptyEl.textContent = `自动生成标题与简介失败：${autoErr}。可点击右上角「重试生成」。`;
    } else {
      emptyEl.className = "publish-empty";
      emptyEl.textContent =
        "成片完成后将自动生成标题候选、简介与话题标签。选择标题后，可复制含章节的发布文案。";
    }
    return;
  }

  const listEl = $("title-options");
  listEl.replaceChildren();
  for (const opt of pack.titles) {
    const isSelected = opt.title === activeTitle;
    const row = node("div", "title-option" + (isSelected ? " selected" : ""));
    const pickBtn = node("button", "title-pick");
    pickBtn.type = "button";
    pickBtn.setAttribute("aria-pressed", String(isSelected));
    pickBtn.append(node("span", "title-option-text", opt.title));
    if (opt.reason) pickBtn.append(node("span", "title-option-reason", opt.reason));

    const copyBtn = node("button", "btn secondary compact");
    copyBtn.type = "button";
    copyBtn.innerHTML = icon("copy") + "<span>复制</span>";
    copyBtn.onclick = attempt(async (e) => {
      e.stopPropagation();
      await copyText(opt.title, "已复制标题", e.currentTarget);
    });

    pickBtn.onclick = attempt(async () => {
      const ed = edition,
        ch = currentChannel,
        targetId = selectedTarget,
        curProfile = profile(targetId);
      const updated = await api("edition/" + ed.id + "/titles", "PUT", {
        selected: opt.title,
        lang: curProfile.lang,
      });
      if (
        (currentChannel || "ai") === (ch || "ai") &&
        edition?.id === ed.id &&
        edition.deliveries?.[targetId]
      ) {
        edition.deliveries[targetId].publish = updated;
        if (selectedTarget === targetId) renderPublishPack();
      }
      notice("已选用此标题");
    });
    row.append(node("span", "title-style-chip", opt.style), pickBtn, copyBtn);
    listEl.append(row);
  }

  renderDescriptionBox();
  setDescSyncState("", "");
  const tagsBox = $("publish-tags");
  tagsBox.replaceChildren();
  for (const tag of pack.tags || []) {
    const chipBtn = node("button", "tag-chip", "#" + tag);
    chipBtn.type = "button";
    chipBtn.onclick = attempt((e) => copyText("#" + tag, "已复制 #" + tag, e.currentTarget));
    tagsBox.append(chipBtn);
  }
}

let descSaveTimer = null;
let descPendingPatch = null;

function setDescSyncState(cls, text) {
  const el = $("desc-sync-state");
  if (!el) return;
  el.className = "desc-sync-state" + (cls ? " " + cls : "");
  el.textContent = text;
}

async function flushPublishDescSave(showToast = false) {
  clearTimeout(descSaveTimer);
  descSaveTimer = null;
  const pendingPatch = descPendingPatch;
  if (!pendingPatch) return;
  descPendingPatch = null;
  setDescSyncState("", "保存中…");
  try {
    const patch =
      pendingPatch.mode === "short"
        ? { description_short: pendingPatch.val, lang: pendingPatch.lang }
        : { description_long: pendingPatch.val, lang: pendingPatch.lang };
    const updated = await api(
      `edition/${pendingPatch.eid}/titles`,
      "PUT",
      patch,
      pendingPatch.ch,
    );
    if (
      (currentChannel || "ai") === (pendingPatch.ch || "ai") &&
      edition?.id === pendingPatch.eid &&
      edition.deliveries?.[pendingPatch.targetId]
    ) {
      edition.deliveries[pendingPatch.targetId].publish = updated;
    }
    setDescSyncState("is-saved", "已自动保存 ✓");
    if (showToast) notice("简介修改已保存");
  } catch (err) {
    setDescSyncState("is-dirty", "保存失败");
    notice(err?.message || "简介保存失败");
  }
}

$("publish-desc").oninput = () => {
  const val = $("publish-desc").value;
  $("desc-count").textContent = Array.from(val).length + " 字";
  const curProfile = profile();
  const info = delivery();
  if (!edition || !curProfile || !info?.publish) return;
  descPendingPatch = {
    eid: edition.id,
    ch: currentChannel,
    targetId: selectedTarget,
    lang: curProfile.lang,
    mode: descMode,
    val: val.trim(),
  };
  setDescSyncState("is-dirty", "待保存…");
  clearTimeout(descSaveTimer);
  descSaveTimer = setTimeout(() => {
    void flushPublishDescSave(false);
  }, 650);
};

$("publish-desc").onblur = () => {
  void flushPublishDescSave(false);
};

$("publish-desc").onchange = () => {
  void flushPublishDescSave(false);
};

$("copy-summary-only").onclick = attempt(async (e) => {
  const val = $("publish-desc").value.trim();
  if (!val) return;
  await copyText(
    val,
    descMode === "short" ? "已复制精简版简介" : "已复制详细版简介",
    e.currentTarget,
  );
});

$("gen-titles-btn").onclick = attempt(() =>
  generatePublishPack({
    auto: false,
    refresh: Boolean(delivery()?.publish?.titles?.length),
  }),
);

$("title-style-hint").addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    attempt(() => generatePublishPack({ auto: false, refresh: true }))();
  }
});

$("copy-tags-btn").onclick = attempt(async (e) => {
  const tags = delivery()?.publish?.tags || [];
  if (!tags.length) return;
  await copyText(tags.map((t) => "#" + t).join(" "), "已复制全部话题标签", e.currentTarget);
});

$("copy-desc-btn").onclick = attempt(async (e) => {
  const pack = delivery()?.publish;
  if (!pack) return;
  const lines = [];
  const title = pack.selected || pack.titles?.[0]?.title;
  if (title) lines.push(title, "");
  const desc = $("publish-desc").value.trim() || currentDescription(pack);
  if (desc) lines.push(desc, "");
  const chapters = delivery()?.film?.chapters || [];
  if (descMode === "long" && chapters.length) {
    lines.push(profile().lang === "en" ? "Chapters:" : "【章节时间轴】");
    for (const c of chapters) {
      lines.push(
        `${format(c.start)} ${profile().lang === "en" ? c.title : spaced(c.title)}`,
      );
    }
    lines.push("");
  }
  if (pack.tags?.length) {
    lines.push(pack.tags.map((t) => "#" + t).join(" "));
  }
  await copyText(lines.join("\n").trim(), "已复制发布文案", e.currentTarget);
});

async function withPending(fn) {
  if (pending) return;
  pending = true;
  refreshControls();
  try {
    await fn();
  } finally {
    pending = false;
    refreshControls();
  }
}

async function saveCurrentStory() {
  if (!story() || !draftFor(story())) return;
  await withPending(async () => {
    await persist(story());
    await reload(edition.id, true);
    notice("稿件已保存");
  });
}

$("save").onclick = attempt(saveCurrentStory);

/* ===== Tasks Center ===== */
const kindNames = {
  daily: "制作平台成片",
  prepare: "准备审稿素材",
  translate: "补写口播稿",
  render: "制作成片",
  voice: "单条重新配音",
  voice_all: "批量补齐配音",
  publish_bilibili: "投稿到 B 站",
  publish_youtube: "上传到 YouTube",
};
const stepNames = {
  collect: "采集日报",
  write: "撰写口播稿",
  evidence: "抓取证据截图",
  voice: "生成配音",
  render: "合成画面与字幕",
  verify: "校验成片",
  titles: "生成发布标题与简介",
  check: "校验凭据与素材",
  upload: "上传视频并提交稿件",
  finalize: "处理附加素材与记录",
};
const states = {
  pending: "待执行",
  queued: "排队中",
  running: "进行中",
  done: "已完成",
  failed: "失败",
  cancelled: "已取消",
};

const taskName = (task) => {
  if (task.kind === "publish_youtube") {
    const title = task.publish?.snippet?.title;
    return "上传到 YouTube" + (title ? "：" + title.slice(0, 22) : "");
  }
  if (task.kind === "publish_bilibili") {
    return "投稿到 B 站" + (task.publish?.title ? "：" + task.publish.title.slice(0, 22) : "");
  }
  const ids = task.targets || (task.target ? [task.target] : []);
  return (
    (kindNames[task.kind] || "旧版任务") +
    (ids.length
      ? "：" + ids.map((id) => profile(id)?.label || id).join("、")
      : task.lang === "en"
        ? "（英文）"
        : "")
  );
};
const stepName = (name) => profile(name)?.label || stepNames[name] || name;
const live = (t) => t.state === "queued" || t.state === "running";
const clock = (s) =>
  s
    ? new Date(s).toLocaleTimeString("zh-CN", {
        timeZone: "Asia/Shanghai",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        hour12: false,
      })
    : "";

function timestamp(s) {
  return (
    new Intl.DateTimeFormat("zh-CN", {
      timeZone: "Asia/Shanghai",
      month: "2-digit",
      day: "2-digit",
    }).format(new Date(s)) +
    " " +
    clock(s)
  );
}

function progressOf(task) {
  const steps = Object.values(task.steps),
    done = steps.filter((s) => s.state === "done").length;
  return done + " / " + steps.length + " 步";
}

function stageLabel(task) {
  if (task.state !== "running") return states[task.state];
  const name = Object.entries(task.steps)
    .filter(([, s]) => s.state === "running")
    .map(([k, s]) => stepName(k) + (s.phase ? " / " + stepName(s.phase) : ""))
    .join("、");
  return name || "准备执行";
}

function chip(state) {
  return node("span", "state-chip " + state, states[state]);
}

function button(text, action, variant = "secondary") {
  const el = node("button", `btn ${variant} compact`, text);
  el.type = "button";
  el.onclick = attempt(action);
  return el;
}

let lastDraw = "";
let inlineLogsOpen = false;
let inlineLogsTimer = null;

function stopInlineLogs() {
  if (inlineLogsTimer) {
    clearInterval(inlineLogsTimer);
    inlineLogsTimer = null;
  }
}

function formatLiveElapsed(iso) {
  const sec = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000));
  return "已运行 " + format(sec);
}

setInterval(() => {
  if (mode !== "tasks" || document.hidden) return;
  document.querySelectorAll("[data-live-elapsed]").forEach((el) => {
    const started = el.dataset.liveElapsed;
    if (started) el.textContent = formatLiveElapsed(started);
  });
}, 1000);

function paintTasks(force = false) {
  const active = tasks.filter(live),
    running = active.find((t) => t.state === "running") || active[0];
  $("active-count").textContent = active.length;
  $("active-count").hidden = !active.length;

  const latestFailure = !running && tasks[0]?.state === "failed";
  $("job-line").hidden = (!running && !latestFailure) || mode === "tasks";
  $("job-line").querySelector(".spinner").hidden = Boolean(latestFailure);
  $("job-text").textContent = running
    ? taskName(running) +
      " · " +
      stageLabel(running) +
      " · " +
      progressOf(running)
    : latestFailure
      ? "最近的任务执行失败，请前往任务中心查看原因并重试。"
      : "";

  const livePill = $("live-status-pill");
  livePill.className = "live-status-pill";
  if (running) {
    livePill.classList.add("running");
    $("live-status-text").textContent = `${stageLabel(running)} · ${progressOf(running)}`;
  } else if (latestFailure) {
    livePill.classList.add("error");
    $("live-status-text").textContent = "最近任务异常";
  } else {
    livePill.classList.add("ready");
    $("live-status-text").textContent = "系统就绪";
  }

  if (mode === "film") paintDeliveryStatus();
  if (mode !== "tasks") return;

  const doneCount = tasks.filter((t) => t.state === "done").length;
  const errCount = tasks.filter((t) => ["failed", "cancelled"].includes(t.state)).length;
  $("kpi-all-count").textContent = String(tasks.length);
  $("kpi-active-count").textContent = String(active.length);
  $("kpi-active-sub").textContent = running ? `正在执行：${stageLabel(running)}` : "实时轮询同步";
  $("kpi-done-count").textContent = String(doneCount);
  $("kpi-error-count").textContent = String(errCount);
  document.querySelectorAll("[data-kpi-filter]").forEach((card) => {
    card.classList.toggle("active", card.dataset.kpiFilter === taskFilter);
  });

  $("total-tasks").textContent = tasks.length + " 个任务";
  const signature = JSON.stringify([tasks, taskFilter, selectedTask]);
  if (!force && lastDraw === signature) return;
  lastDraw = signature;
  summary();

  const shown = tasks.filter(
    (t) =>
      taskFilter === "all" ||
      (taskFilter === "active" && live(t)) ||
      (taskFilter === "done" && t.state === "done") ||
      (taskFilter === "error" && ["failed", "cancelled"].includes(t.state)),
  );
  const task = shown.find((t) => t.id === selectedTask) || shown[0];
  const listEl = $("task-list"),
    detail = $("task-detail");
  listEl.replaceChildren();
  detail.replaceChildren();

  const waiting = tasks.filter((t) => t.state === "queued").reverse();
  const positions = new Map(waiting.map((t, index) => [t.id, index + 1]));

  for (const item of shown) {
    const b = node("button", "task-row" + (item === task ? " selected" : ""));
    b.type = "button";
    b.setAttribute("aria-current", String(item === task));
    const head = node("span", "task-row-head");
    head.append(node("strong", "", taskName(item)), chip(item.state));
    const meta = node(
      "span",
      "task-row-meta",
      item.day +
        " · " +
        clock(item.created) +
        (positions.has(item.id) ? " · 队列第 " + positions.get(item.id) + " 位" : "") +
        (item.story ? " · " + item.story : ""),
    );
    b.append(head, meta);
    b.onclick = () => {
      selectedTask = item.id;
      syncUrlChannel();
      paintTasks();
    };
    listEl.append(b);
  }

  if (!task) {
    listEl.append(
      node("p", "no-results", tasks.length ? "此分类暂无任务" : "暂无任务记录"),
    );
    detail.append(
      node("h2", "", tasks.length ? "此分类暂无任务" : "开始今天的制作"),
      node(
        "p",
        "task-sub",
        tasks.length
          ? "切换其他筛选查看已有任务记录。"
          : "点击右上角「制作成片」，选定日期和平台后即可排队。",
      ),
    );
    return;
  }

  const heading = node("div", "task-heading");
  heading.append(node("h2", "", taskName(task)), chip(task.state));
  detail.append(heading);

  const sub = node("div", "task-sub");
  const subParts = [task.day + " 期"];
  if (task.lang === "en") subParts.push("English");
  if (task.story) subParts.push(task.story);
  subParts.push("创建于 " + timestamp(task.created));
  if (task.finished) subParts.push("结束于 " + clock(task.finished));
  else if (task.started) subParts.push("开始于 " + clock(task.started));
  subParts.forEach((part, idx) => {
    if (idx) sub.append(node("span", "", "·"));
    sub.append(node("span", "", part));
  });
  if (task.started && task.finished) {
    const elapsed = Math.max(
      0,
      Math.round((Date.parse(task.finished) - Date.parse(task.started)) / 1000),
    );
    sub.append(node("span", "", "·"));
    sub.append(
      node(
        "span",
        "",
        "用时 " + (elapsed >= 60 ? Math.floor(elapsed / 60) + " 分 " : "") + (elapsed % 60) + " 秒",
      ),
    );
  } else if (task.started && task.state === "running") {
    sub.append(node("span", "", "·"));
    const liveEl = node("span", "", formatLiveElapsed(task.started));
    liveEl.dataset.liveElapsed = task.started;
    sub.append(liveEl);
  }
  detail.append(sub);

  const steps = Object.entries(task.steps);
  const line = node("div", "flow-caption");
  line.append(node("strong", "", "执行进度"), node("span", "", progressOf(task)));
  detail.append(line);

  const track = node("div", "flow-progress");
  for (const [, s] of steps) {
    track.append(node("i", s.state));
  }
  detail.append(track);

  const timeline = node("ol", "timeline");
  for (const [name, s] of steps) {
    const row = node("li", s.state);
    const marker = node(
      "span",
      "step-marker",
      s.state === "done" ? "✓" : s.state === "failed" ? "!" : "",
    );
    const copy = node("div", "step-copy");
    copy.append(node("strong", "", stepName(name)));
    const phase = s.phase || name;
    const unit = ["voice", "render"].includes(phase) ? " 段" : " 条";
    const extra = [
      s.phase && s.state === "running" ? stepName(phase) : "",
      s.note,
      s.reused ? "复用 " + s.reused + unit : "",
      s.total > 0 ? (s.done || 0) + " / " + s.total + unit : "",
      (profile(name) || name === "verify") && s.state === "done"
        ? "音画、画幅与章节校验通过"
        : "",
    ].filter(Boolean);
    if (extra.length) copy.append(node("small", "", extra.join(" · ")));
    if (s.total > 0) {
      const pct = Math.min(100, Math.max(0, Math.round(((s.done || 0) / s.total) * 100)));
      const prog = node("div", "step-progress");
      const fill = node("div", "step-progress-fill");
      fill.style.width = pct + "%";
      prog.append(fill);
      copy.append(prog);
    }
    row.append(marker, copy, node("span", "step-state", states[s.state]));
    timeline.append(row);
  }
  detail.append(timeline);

  if (task.error) detail.append(node("p", "task-error", task.error));
  if (task.error_detail)
    detail.append(node("pre", "task-error-detail", task.error_detail));

  const actions = node("div", "task-actions");
  const result = task.result;
  if (result?.season_warning)
    detail.append(node("p", "task-sub", "合集提示：" + result.season_warning));
  for (const [key, message] of Object.entries(result?.failures || {}))
    detail.append(node("p", "task-error-detail", `${stepName(key)}：${message}`));
  if (task.kind === "publish_bilibili" && result?.url) {
    const link = node("a", "btn primary compact pill", `打开 B 站稿件 (${result.bvid || "查看"})`);
    link.href = result.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    actions.append(link);
  }
  if (task.kind === "publish_youtube" && result?.url) {
    actions.append(youtubeStudioLink(result, "btn primary compact pill"));
    if (result.thumbnail_warning) detail.append(node("p", "task-sub", result.thumbnail_warning));
  }
  if (["publish_bilibili", "publish_youtube"].includes(task.kind) && result?.edition) {
    actions.append(
      button("回到出片台", async () => {
        selectedTarget = result.target || "bilibili";
        descMode = "long";
        mode = "film";
        await reload(result.edition, true);
      }),
    );
  }
  const films = Object.keys(result?.deliveries || {});
  if (result?.film) films.push(result.target || (result.lang === "en" ? "youtube" : "bilibili"));
  for (const key of films) {
    actions.append(
      button(
        `预览 ${stepName(key)} 成片`,
        async () => {
          selectedTarget = key;
          descMode = "long";
          mode = "film";
          await reload(result.edition, true);
        },
        "primary pill",
      ),
    );
  }
  if (task.result?.audio) {
    const a = node("audio");
    a.controls = true;
    a.src = task.result.audio;
    actions.append(a);
  }
  if (task.result?.edition && kindNames[task.kind])
    actions.append(
      button("打开本期审稿台", async () => {
        if (task.result.lang) {
          currentLang = task.result.lang;
          paintLangSwitch();
        }
        mode = "edit";
        await reload(task.result.edition);
        if (task.result.story)
          choose(edition.stories.findIndex((s) => s.id === task.result.story));
      }),
    );
  if (task.state === "queued")
    actions.append(
      button("取消排队", async () => {
        await api("tasks/" + task.id + "/cancel", "POST");
        await syncTasks();
      }),
    );
  if (task.state === "running") {
    actions.append(
      button(
        "中止任务",
        async () => {
          const ok = await confirmAction({
            title: "确认中止任务？",
            description: "将向后台任务 Worker 发送中止信号，已生成的部分配音或渲染缓存仍会保留。",
            confirmLabel: "中止任务",
            destructive: true,
          });
          if (!ok) return;
          await api("tasks/" + task.id + "/cancel", "POST");
          await syncTasks();
          notice("已发送中止指令");
        },
        "danger pill",
      ),
    );
  }
  if (["failed", "cancelled"].includes(task.state) && kindNames[task.kind])
    actions.append(
      button(
        Object.keys(result?.failures || {}).length ? "重试失败版本" : "重试任务",
        async () => {
          const next = await api("tasks/" + task.id + "/retry", "POST");
          await focusTask(next);
        },
        "primary pill",
      ),
    );
  if (actions.children.length) detail.append(actions);

  stopInlineLogs();
  const logsPanel = node("details", "inline-logs-panel");
  logsPanel.open = inlineLogsOpen;
  const logsSummary = node("summary", "");
  logsSummary.append(
    node("span", "", "后台工作日志"),
    node("span", "meta-pill", task.state === "running" ? "展开可实时追踪" : "最近 60 行"),
  );
  const logsInner = node("div", "inline-logs-inner");
  const logsHead = node("div", "inline-logs-head");
  logsHead.append(node("span", "", "Worker 输出（已脱敏）"));
  const inlineLogPre = node("pre", "log-viewer compact-log", "点击展开加载日志…");
  const loadInlineLogs = async () => {
    try {
      const data = await api("tasks/logs?lines=60");
      inlineLogPre.textContent = data.logs || "暂无工作日志";
      inlineLogPre.scrollTop = inlineLogPre.scrollHeight;
    } catch {
      inlineLogPre.textContent = "读取日志失败";
    }
  };
  const inlineRefreshBtn = button("刷新", loadInlineLogs);
  logsHead.append(inlineRefreshBtn);
  logsInner.append(logsHead, inlineLogPre);
  logsPanel.append(logsSummary, logsInner);
  logsPanel.addEventListener("toggle", () => {
    inlineLogsOpen = logsPanel.open;
    stopInlineLogs();
    if (inlineLogsOpen) {
      void loadInlineLogs();
      if (task.state === "running") {
        inlineLogsTimer = setInterval(() => {
          if (mode === "tasks" && inlineLogsOpen && !document.hidden) {
            void loadInlineLogs();
          }
        }, 2500);
      }
    }
  });
  if (inlineLogsOpen) {
    void loadInlineLogs();
    if (task.state === "running") {
      inlineLogsTimer = setInterval(() => {
        if (mode === "tasks" && inlineLogsOpen && !document.hidden) {
          void loadInlineLogs();
        }
      }, 2500);
    }
  }
  detail.append(logsPanel);
}

function filterTasks(filter) {
  taskFilter = filter;
  document
    .querySelectorAll("[data-filter]")
    .forEach((b) => b.classList.toggle("active", b.dataset.filter === filter));
  paintTasks();
}

document
  .querySelectorAll("[data-filter]")
  .forEach((b) => (b.onclick = () => filterTasks(b.dataset.filter)));

document.querySelectorAll("[data-kpi-filter]").forEach((card) => {
  card.onclick = () => filterTasks(card.dataset.kpiFilter);
});

let pollSequence = 0;
async function syncTasks() {
  const seq = ++pollSequence;
  const [next, activity] = await Promise.all([
    api("tasks"),
    fetch("/api/channels/activity")
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null),
  ]);
  if (seq !== pollSequence) return;
  if (activity && typeof activity === "object") {
    channelActive = activity;
    if (JSON.stringify(channelActive) !== lastActivitySig) paintChannelSwitch();
  }
  const finished = next.filter((t) => !live(t) && tasks.some((old) => old.id === t.id && live(old)));
  const exposed = next.some((t) =>
    tasks.some(
      (old) =>
        old.id === t.id &&
        targets.some((p) => t.steps[p.id]?.state === "done" && old.steps[p.id]?.state !== "done"),
    ),
  );
  tasks = next;
  paintTasks();
  if (finished.length || exposed) {
    const state = await api("library");
    library = state.editions;
    const result = finished.find((t) => t.result?.edition)?.result;
    const id = edition?.id || result?.edition || library[0]?.id;
    if (
      id &&
      (exposed || !edition || finished.some((t) => t.result?.edition === id)) &&
      library.some((e) => e.id === id)
    ) {
      clearPublishAutoErrorsFor(currentChannel, id);
      await reload(id, true);
    }
    if (finished.length) {
      const task = finished[0];
      const doneMsg = task.kind === "publish_youtube"
        ? "YouTube 私密视频已上传"
        : task.kind === "publish_bilibili" ? "B 站投稿已完成" : "制作任务已完成";
      notice(task.state === "done" ? doneMsg : task.error || "任务已取消");
    }
  }
}

async function focusTask(task) {
  selectedTask = task.id;
  filterTasks("all");
  tasks = [task, ...tasks.filter((t) => t.id !== task.id)];
  setMode("tasks");
  await syncTasks();
}

async function launch(kind, day) {
  await withPending(async () => {
    let payload = { kind, day, lang: currentLang, channel: currentChannel };
    if (kind === "translate") payload.edition = edition.id;
    if (kind === "voice" || kind === "voice_all") {
      const s = story(),
        id = edition.id;
      for (const row of kind === "voice" ? [s] : edition.stories) await persist(row);
      await reload(id, true);
      payload = {
        kind,
        edition: id,
        story: kind === "voice" ? s.id : "",
        version: edition.version,
        lang: currentLang,
        channel: currentChannel,
      };
    }
    await focusTask(await api("jobs", "POST", payload));
  });
}

const shanghaiToday = () =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" }).format(new Date());

function updateDeliveryHint() {
  const cur = activeChannel();
  $("delivery-input-hint").textContent =
    edition?.date === $("delivery-day").value
      ? `当前频道「${cur.label}」：使用已保存的稿件与截图，缺少目标版本时会自动补写。`
      : `当前频道「${cur.label}」：采集该日期的${cur.source_label}，准备来源截图与口播稿。`;
  $("delivery-error").hidden = true;
}

$("coverage-pill").onclick = () => {
  const cov = edition?.coverage;
  if (!cov) return;
  $("coverage-sub").textContent =
    `共采集 ${cov.total} 个信源，${cov.ok} 个正常` + (cov.failed ? `，${cov.failed} 个异常` : "");
  const box = $("coverage-list");
  box.replaceChildren();
  for (const s of cov.sources || []) {
    const row = node("div", "coverage-row" + (s.state === "ok" ? " ok" : " failed"));
    const left = node("div", "coverage-main");
    left.append(
      node("strong", "", s.source || "-"),
      node(
        "small",
        "",
        [s.section, s.kind && s.kind !== "rss" ? "API" : "RSS"].filter(Boolean).join(" · "),
      ),
    );
    if (s.error) left.append(node("span", "coverage-err", s.error));
    const right = node("div", "coverage-right");
    right.append(
      node("span", "coverage-count", (s.received ?? 0) + " 条"),
      node("span", "coverage-state " + (s.state === "ok" ? "ok" : "failed"), s.state === "ok" ? "正常" : "异常"),
    );
    row.append(left, right);
    box.append(row);
  }
  openOverlay("coverage-dialog");
};

async function launchDelivery(ids, day) {
  if (!ids.length) throw Error("至少选择一个出片平台");
  await withPending(async () => {
    const sameEdition = edition?.date === day;
    if (sameEdition && ids.some((id) => unsaved(profile(id).lang)))
      throw Error("所选版本有未保存的稿件，请到审稿台保存后再制作。");
    const payload = { kind: "daily", day, targets: ids, channel: currentChannel };
    if (sameEdition) payload.edition = edition.id;
    const task = await api("jobs", "POST", payload);
    closeOverlay("delivery-dialog");
    await focusTask(task);
  });
}

$("tasks-tab").onclick = attempt(() => navigateToView("tasks"));
$("jump-tasks").onclick = $("tasks-tab").onclick;
$("live-status-pill").onclick = $("tasks-tab").onclick;

$("start-today").onclick = () => {
  $("delivery-day").value = edition?.date || shanghaiToday();
  $("delivery-options").querySelectorAll("input").forEach((b) => {
    b.checked = true;
  });
  updateDeliveryHint();
  refreshControls();
  openOverlay("delivery-dialog");
};
$("delivery-day").onchange = updateDeliveryHint;
$("delivery-form").onsubmit = async (event) => {
  event.preventDefault();
  try {
    const ids = [...new FormData(event.currentTarget).getAll("target")];
    await launchDelivery(ids, $("delivery-day").value);
  } catch (e) {
    const error = $("delivery-error");
    error.textContent = e.message;
    error.hidden = false;
    if (!isOverlayOpen("delivery-dialog")) notice(e.message);
  }
};
$("render-target").onclick = attempt(() =>
  launchDelivery([selectedTarget], edition?.date || shanghaiToday()),
);
$("voice").onclick = attempt(() => launch("voice"));
$("voice-all").onclick = attempt(() => launch("voice_all"));

$("refresh-btn").onclick = attempt(async () => {
  if (
    (mode === "program" || mode === "environment") &&
    !(await guardUnsavedSettings())
  ) {
    return;
  }
  const btn = $("refresh-btn");
  btn.classList.add("spinning");
  try {
    const state = await api("library");
    library = state.editions;
    channels = state.channels || channels;
    channelActive = state.channel_active || channelActive;
    paintChannelSwitch();
    if (edition && library.some((e) => e.id === edition.id)) {
      await reload(edition.id, true);
    } else if (library.length) {
      await reload(library[0].id);
    }
    if (mode === "explainer") await refreshExplainerView();
    if (mode === "program") await loadProgramView();
    if (mode === "environment") await loadEnvironmentView();
    await syncTasks();
    notice("已刷新当前数据");
  } finally {
    btn.classList.remove("spinning");
  }
});

/* ===== Logs Drawer ===== */
let logsFollow = false;
let logsFollowTimer = null;

function setLogsFollowing(on) {
  logsFollow = Boolean(on);
  const btn = $("logs-follow-toggle");
  if (btn) {
    btn.classList.toggle("is-following", logsFollow);
    btn.setAttribute("aria-pressed", String(logsFollow));
    btn.querySelector("span").textContent = logsFollow ? "自动追踪中 (2s)" : "自动追踪";
  }
  if (logsFollowTimer) {
    clearInterval(logsFollowTimer);
    logsFollowTimer = null;
  }
  if (logsFollow && isOverlayOpen("logs-dialog")) {
    logsFollowTimer = setInterval(() => {
      if (isOverlayOpen("logs-dialog") && !document.hidden) {
        void loadLogs();
      }
    }, 2000);
  }
}

async function loadLogs() {
  const data = await api("tasks/logs?lines=120");
  $("worker-logs").textContent = data.logs || "暂无工作日志";
  $("worker-logs").scrollTop = $("worker-logs").scrollHeight;
}
async function openLogs() {
  await loadLogs();
  openOverlay("logs-dialog");
}
$("open-logs").onclick = attempt(openLogs);
$("tasks-open-logs").onclick = attempt(openLogs);
$("refresh-logs").onclick = attempt(loadLogs);
$("logs-follow-toggle").onclick = attempt(async () => {
  const next = !logsFollow;
  if (next) await loadLogs();
  setLogsFollowing(next);
});
$("copy-logs").onclick = attempt((e) =>
  copyText($("worker-logs").textContent, "已复制工作日志", e.currentTarget),
);

/* ===== YouTube Private Upload ===== */
let youtubeDraft = null;

function youtubeStudioLink(receipt, className) {
  const link = node("a", className, "打开 YouTube Studio");
  link.href = receipt.url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function paintYouTubeReleaseCard(p, item, film, status) {
  const btn = $("publish-youtube-btn");
  const badge = $("youtube-published-badge");
  const isYouTube = p.id === "youtube" && Boolean(film);
  const receipt = isYouTube ? item.published : null;
  const uploading = isYouTube && tasks.some(
    (task) => live(task) && task.kind === "publish_youtube" && task.edition === edition?.id,
  );
  btn.hidden = !isYouTube || Boolean(receipt);
  btn.disabled = Boolean(uploading || pending || status.busy || !film?.current || (isYouTube && unsaved("en")));
  btn.title = isYouTube && (!film.current || unsaved("en")) ? "请先制作最新英文成片" : "";
  btn.innerHTML = (uploading ? '<span class="spinner"></span>' : icon("upload")) +
    `<span>${uploading ? "上传进行中…" : "上传到 YouTube"}</span>`;
  badge.hidden = !receipt && !(isYouTube && item.publish_error);
  badge.replaceChildren();
  if (receipt) {
    const head = node("div", "publish-receipt-head");
    head.append(node("strong", "", "已上传为私密视频"), youtubeStudioLink(receipt, "ext-link"));
    badge.append(head);
    if (receipt.thumbnail_warning) badge.append(node("small", "", receipt.thumbnail_warning));
  } else if (isYouTube && item.publish_error) {
    badge.append(node("small", "", item.publish_error));
  }
}

function showYouTubeError(message) {
  $("youtube-error").textContent = message || "";
  $("youtube-error").hidden = !message;
}

function paintYouTubeDrawer(draft) {
  const { preview, auth, authUrl, busy } = draft;
  $("youtube-preview").hidden = !preview;
  if (preview) {
    $("youtube-title").textContent = preview.snippet.title;
    $("youtube-assets").textContent = `英文成片、简介、标签${preview.has_cover ? "和封面" : ""}`;
    $("youtube-description").textContent = preview.snippet.description;
    $("youtube-description-details").hidden = !preview.snippet.description;
  }
  $("youtube-auth-message").textContent = auth?.connected
    ? "已连接 Google 账号。"
    : authUrl ? "在新标签页完成 Google 授权，再回到这里。"
      : auth?.message || (auth ? "上传前需要连接 Google 账号。" : "正在检查 Google 授权…");
  $("youtube-connect").hidden = !auth?.configured || auth.connected;
  $("youtube-connect").disabled = busy;
  $("youtube-disconnect").hidden = !auth?.connected;
  $("youtube-disconnect").disabled = busy;
  $("youtube-refresh").hidden = !authUrl;
  $("youtube-auth-link").hidden = !authUrl;
  if (authUrl) $("youtube-auth-link").href = authUrl;
  else $("youtube-auth-link").removeAttribute("href");
  $("youtube-submit").disabled = !preview || !auth?.connected || busy;
}

async function refreshYouTubeAuth(draft) {
  const auth = await api("youtube/status", "GET", null, draft.channel);
  if (youtubeDraft !== draft || !isOverlayOpen("youtube-dialog")) return;
  draft.auth = auth;
  if (auth.connected) draft.authUrl = "";
  paintYouTubeDrawer(draft);
}

$("publish-youtube-btn").onclick = attempt(async () => {
  const film = delivery("youtube")?.film;
  if (!edition || !film) return;
  const draft = youtubeDraft = { edition: edition.id, version: film.version, channel: currentChannel };
  showYouTubeError("");
  paintYouTubeDrawer(draft);
  openOverlay("youtube-dialog");
  await Promise.all([
    refreshYouTubeAuth(draft),
    api(`youtube/preview/${draft.edition}?version=${draft.version}`, "GET", null, draft.channel).then((preview) => {
      if (youtubeDraft !== draft || !isOverlayOpen("youtube-dialog")) return;
      draft.preview = preview;
      paintYouTubeDrawer(draft);
    }),
  ]).catch((e) => {
    if (youtubeDraft === draft && isOverlayOpen("youtube-dialog")) showYouTubeError(e.message);
  });
});

$("youtube-connect").onclick = attempt(async () => {
  const draft = youtubeDraft;
  if (!draft || draft.busy) return;
  const tab = window.open("about:blank", "_blank");
  if (tab) tab.opener = null;
  draft.busy = true;
  showYouTubeError("");
  paintYouTubeDrawer(draft);
  try {
    const { url } = await api("youtube/oauth/start", "POST", null, draft.channel);
    draft.authUrl = url;
    if (tab && !tab.closed) tab.location.replace(url);
  } catch (e) {
    if (tab && !tab.closed) tab.close();
    if (youtubeDraft === draft) showYouTubeError(e.message);
  } finally {
    draft.busy = false;
    if (youtubeDraft === draft) paintYouTubeDrawer(draft);
  }
});

$("youtube-refresh").onclick = attempt(() => refreshYouTubeAuth(youtubeDraft));
window.addEventListener("focus", () => {
  if (youtubeDraft?.authUrl && isOverlayOpen("youtube-dialog")) {
    refreshYouTubeAuth(youtubeDraft).catch(() => {});
  }
});

$("youtube-disconnect").onclick = attempt(async () => {
  const draft = youtubeDraft;
  const confirmed = await confirmAction({
    title: "断开 YouTube 连接？",
    description: "已上传的视频不会被删除。下次上传时，需要重新授权 Google 账号。",
    confirmLabel: "断开连接",
  });
  if (!confirmed || youtubeDraft !== draft) return;
  draft.auth = await api("youtube/oauth/disconnect", "POST", null, draft.channel);
  paintYouTubeDrawer(draft);
});

$("youtube-form").onsubmit = async (event) => {
  event.preventDefault();
  const draft = youtubeDraft;
  if (!draft?.preview || !draft.auth?.connected || draft.busy) return;
  draft.busy = true;
  showYouTubeError("");
  paintYouTubeDrawer(draft);
  try {
    const task = await api("jobs", "POST", {
      kind: "publish_youtube", edition: draft.edition, version: draft.version,
      publish: { preview_key: draft.preview.preview_key },
    }, draft.channel);
    if (youtubeDraft === draft) closeOverlay("youtube-dialog");
    if (draft.channel === currentChannel) await focusTask(task);
  } catch (e) {
    if (youtubeDraft === draft) showYouTubeError(e.message);
  } finally {
    draft.busy = false;
    if (youtubeDraft === draft) paintYouTubeDrawer(draft);
  }
};

/* ===== Bilibili Publish Drawer ===== */
let biliStatusCache = null;

function defaultScheduleLocalValue() {
  const target = new Date(Date.now() + 5 * 3600 * 1000);
  const roundedMs = Math.ceil(target.getTime() / (15 * 60 * 1000)) * 15 * 60 * 1000;
  const parts = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).formatToParts(new Date(roundedMs));
  const map = Object.fromEntries(parts.map((p) => [p.type, p.value]));
  return `${map.year}-${map.month}-${map.day}T${map.hour}:${map.minute}`;
}

const BILI_MODE_LABELS = {
  only_self: "仅自己可见",
  scheduled: "定时发布",
  public: "立即公开",
};

function shortCookiesPath(raw) {
  const str = String(raw || "").trim();
  if (!str) return ".cache/bilibili/cookies.json";
  const marker = "/.cache/";
  const idx = str.indexOf(marker);
  if (idx >= 0) return str.slice(idx + 1);
  const parts = str.split("/").filter(Boolean);
  return parts.length > 2 ? "…/" + parts.slice(-2).join("/") : str;
}

function paintBilibiliReleaseCard(p, item, film) {
  const btn = $("publish-bilibili-btn");
  const cardBtn = $("publish-card-bili-btn");
  const badge = $("bilibili-published-badge");
  const isBili = p?.id === "bilibili";
  btn.hidden = !(isBili && Boolean(film));
  cardBtn.hidden = !(isBili && Boolean(film));
  badge.replaceChildren();
  const pub = isBili ? item?.published : null;
  if (!pub) {
    badge.hidden = true;
    return;
  }
  badge.hidden = false;
  const head = node("div", "publish-receipt-head");
  head.append(node("strong", "", "已投稿 B 站"));
  if (pub.url) {
    const link = node("a", "ext-link", pub.bvid || "查看稿件");
    link.href = pub.url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    head.append(link);
  } else if (pub.bvid) {
    head.append(node("span", "meta-pill", pub.bvid));
  }
  head.append(node("span", "meta-pill", BILI_MODE_LABELS[pub.publish_mode] || pub.publish_mode));
  const matchVer =
    film?.version || film?.url?.match(/\/film\/([a-f0-9]{24}|original)\//)?.[1];
  if (matchVer && pub.render_version && matchVer !== pub.render_version) {
    head.append(node("span", "status-pill dirty", "旧成片版本"));
  }
  badge.append(head);
  const subParts = [];
  if (pub.published_at) subParts.push(timestamp(pub.published_at));
  if (pub.dtime) {
    subParts.push(
      "定时 " +
        new Date(pub.dtime * 1000).toLocaleString("zh-CN", {
          timeZone: "Asia/Shanghai",
          month: "2-digit",
          day: "2-digit",
          hour: "2-digit",
          minute: "2-digit",
          hour12: false,
        }),
    );
  }
  if (pub.season_added && pub.section_id) subParts.push(`已入合集 ${pub.section_id}`);
  if (subParts.length) badge.append(node("small", "", subParts.join(" · ")));
}

function updateBiliCounters() {
  $("bili-title-count").textContent = Array.from($("bili-title").value).length + " / 80";
  $("bili-desc-count").textContent = Array.from($("bili-desc").value).length + " / 2000";
}

function selectBiliMode(nextMode) {
  const modeVal = ["only_self", "scheduled", "public"].includes(nextMode) ? nextMode : "only_self";
  $("bili-publish-mode").value = modeVal;
  document.querySelectorAll(".bili-mode-pill").forEach((pill) => {
    const active = pill.dataset.biliMode === modeVal;
    pill.classList.toggle("active", active);
    pill.setAttribute("aria-checked", String(active));
  });
  $("bili-schedule-row").hidden = modeVal !== "scheduled";
  if (modeVal === "scheduled" && !$("bili-schedule").value) {
    $("bili-schedule").value = defaultScheduleLocalValue();
  }
}

function syncBiliCopyright() {
  $("bili-source-row").hidden = $("bili-copyright").value !== "2";
}

function syncBiliTidSelect() {
  const val = String($("bili-tid").value || "").trim();
  const hasOpt = Array.from($("bili-tid-select").options).some((opt) => opt.value === val);
  $("bili-tid-select").value = hasOpt ? val : "custom";
}

let biliQrTimer = null;
let biliQrActivePrefix = null;
let biliSeasonsCache = [];

function stopBiliQrPolling() {
  if (biliQrTimer) {
    clearTimeout(biliQrTimer);
    biliQrTimer = null;
  }
}

function hideBiliQrBoxes() {
  for (const prefix of ["bili", "env-bili"]) {
    $(prefix + "-qr-box").hidden = true;
    $(prefix + "-qr-img").removeAttribute("src");
    $(prefix + "-qr-msg").textContent = "";
  }
  biliQrActivePrefix = null;
}

function showBiliQrBox(prefix, qrDataUrl, message) {
  biliQrActivePrefix = prefix;
  const box = $(prefix + "-qr-box");
  const img = $(prefix + "-qr-img");
  const msg = $(prefix + "-qr-msg");
  box.hidden = false;
  if (qrDataUrl) {
    img.src = qrDataUrl;
    img.hidden = false;
  } else {
    img.removeAttribute("src");
    img.hidden = true;
  }
  msg.textContent = message || "";
}

async function cancelBiliQrLogin() {
  stopBiliQrPolling();
  hideBiliQrBoxes();
  try {
    const res = await api("bilibili/login/cancel", "POST");
    if (res?.status) {
      renderBiliStatus(res.status);
      renderEnvBiliStatus(res.status);
    }
  } catch {}
}

async function startBiliQrLogin(prefix) {
  stopBiliQrPolling();
  hideBiliQrBoxes();
  if (prefix === "bili") $("bili-error").hidden = true;
  const lockBtns =
    prefix === "env-bili"
      ? [$("env-bili-qr"), $("env-bili-renew"), $("env-bili-logout")]
      : [$("bili-start-qr-btn")];
  lockBtns.forEach((b) => {
    if (b) b.disabled = true;
  });
  showBiliQrBox(prefix, "", "正在向 B 站请求登录二维码…");
  try {
    const started = await api("bilibili/login/start", "POST");
    showBiliQrBox(
      prefix,
      started.qr_data_url,
      started.message || "请使用手机 B 站 App 扫码确认",
    );
    const pollQr = async () => {
      if (biliQrActivePrefix !== prefix) return;
      try {
        const res = await api("bilibili/login/status");
        if (biliQrActivePrefix !== prefix) return;
        if (res.state === "waiting") {
          biliQrTimer = setTimeout(pollQr, 1500);
          return;
        }
        stopBiliQrPolling();
        if (res.status) {
          renderBiliStatus(res.status);
          renderEnvBiliStatus(res.status);
        }
        if (res.state === "done") {
          hideBiliQrBoxes();
          await refreshEnvCardsOnly();
          notice("B 站扫码登录成功");
        } else {
          showBiliQrBox(prefix, "", res.message || "扫码未完成，请重试");
        }
      } catch (e) {
        stopBiliQrPolling();
        showBiliQrBox(prefix, "", e.message || "检测扫码状态失败");
      }
    };
    biliQrTimer = setTimeout(pollQr, 1500);
  } catch (e) {
    hideBiliQrBoxes();
    if (prefix === "bili") {
      $("bili-error").textContent = e.message;
      $("bili-error").hidden = false;
    } else {
      notice(e.message);
    }
  } finally {
    lockBtns.forEach((b) => {
      if (b) b.disabled = false;
    });
  }
}

async function installBiliupFromUi(btn) {
  const prevText = btn.textContent;
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span><span>正在下载安装…</span>';
  if ($("bili-error")) $("bili-error").hidden = true;
  try {
    const res = await api("bilibili/install", "POST");
    if (res.status) {
      renderBiliStatus(res.status);
      renderEnvBiliStatus(res.status);
    }
    await refreshEnvCardsOnly();
    notice("biliup 安装完成");
  } catch (e) {
    if (isOverlayOpen("bilibili-dialog")) {
      $("bili-error").textContent = e.message;
      $("bili-error").hidden = false;
    } else {
      notice(e.message);
    }
  } finally {
    btn.disabled = false;
    btn.textContent = prevText;
  }
}

function populateBiliSeasons(items) {
  biliSeasonsCache = Array.isArray(items) ? items : [];
  const sel = $("bili-season-select");
  sel.replaceChildren();
  const noneOpt = document.createElement("option");
  noneOpt.value = "";
  noneOpt.textContent = "不加入合集";
  sel.append(noneOpt);
  for (const item of biliSeasonsCache) {
    const opt = document.createElement("option");
    opt.value = String(item.section_id);
    opt.textContent =
      item.label || `${item.season_name} / ${item.section_name} (${item.section_id})`;
    sel.append(opt);
  }
  const customOpt = document.createElement("option");
  customOpt.value = "custom";
  customOpt.textContent = "自定义小节 ID…";
  sel.append(customOpt);
  syncBiliSeasonSelect();
}

function syncBiliSeasonSelect() {
  const raw = $("bili-section-id").value.trim();
  if (!raw) {
    $("bili-season-select").value = "";
    return;
  }
  const hasOpt = Array.from($("bili-season-select").options).some((opt) => opt.value === raw);
  $("bili-season-select").value = hasOpt ? raw : "custom";
}

async function loadBiliSeasons({ silent = false } = {}) {
  const btn = $("bili-load-seasons");
  const prev = btn.textContent;
  btn.disabled = true;
  btn.textContent = "读取中…";
  try {
    const res = await api("bilibili/seasons");
    populateBiliSeasons(res.items || []);
    if (!silent) {
      notice(
        res.items?.length ? `已加载 ${res.items.length} 个合集小节` : "当前账号下暂无合集小节",
      );
    }
  } catch (e) {
    if (!silent) {
      $("bili-error").textContent = e.message;
      $("bili-error").hidden = false;
    }
  } finally {
    btn.disabled = false;
    btn.textContent = prev;
  }
}

function renderEnvBiliStatus(st) {
  biliStatusCache = st;
  const pill = $("env-bili-pill");
  const detail = $("env-bili-detail");
  const installBtn = $("env-bili-install");
  const qrBtn = $("env-bili-qr");
  const renewBtn = $("env-bili-renew");
  const logoutBtn = $("env-bili-logout");
  const cookiesHint = $("env-bili-cookies-hint");
  if (cookiesHint) {
    cookiesHint.textContent = `凭据隔离保存在 ${shortCookiesPath(st.cookies?.path)}（账号全局共享，默认发布模式按频道保存）`;
  }
  pill.className = "status-pill";
  const runnable = st.binary?.runnable !== false;

  if (!st.binary?.installed) {
    pill.classList.add("dirty");
    pill.textContent = "未安装";
    detail.textContent =
      "尚未安装 biliup 上传工具，点击下方按钮可一键下载安装到项目目录。";
    installBtn.textContent = "一键安装 biliup";
    installBtn.hidden = false;
    qrBtn.hidden = true;
    renewBtn.hidden = true;
    logoutBtn.hidden = true;
    return;
  }
  if (!runnable) {
    pill.classList.add("error");
    pill.textContent = "工具异常";
    detail.textContent =
      "检测到 biliup 二进制文件但无法正常运行，请点击下方按钮重新下载安装。";
    installBtn.textContent = "重新安装 biliup";
    installBtn.hidden = false;
    qrBtn.hidden = true;
    renewBtn.hidden = true;
    logoutBtn.hidden = !st.cookies?.exists;
    return;
  }

  installBtn.hidden = true;
  qrBtn.hidden = false;
  if (st.ready) {
    pill.classList.add("ready");
    pill.textContent = st.cookies?.mid_masked ? `已登录 ${st.cookies.mid_masked}` : "已就绪";
    const exp = st.cookies?.expires_at ? ` · 有效期至 ${st.cookies.expires_at.slice(0, 10)}` : "";
    const modeLabel = BILI_MODE_LABELS[st.config?.publish_mode] || st.config?.publish_mode || "仅自己可见";
    detail.textContent = `${st.binary?.version || "biliup"} 已就绪${exp} · 当前频道默认：${modeLabel}`;
    qrBtn.textContent = "重新扫码登录";
    renewBtn.hidden = false;
    logoutBtn.hidden = false;
  } else if (st.cookies?.expired) {
    pill.classList.add("dirty");
    pill.textContent = "登录已过期";
    const exp = st.cookies?.expires_at ? `（已于 ${st.cookies.expires_at.slice(0, 10)} 过期）` : "";
    detail.textContent = `B 站登录凭据已失效${exp}，请点击「验证 / 续期」尝试刷新，或重新扫码登录。`;
    qrBtn.textContent = "重新扫码登录";
    renewBtn.hidden = false;
    logoutBtn.hidden = false;
  } else if (st.cookies?.exists && !st.cookies?.has_session) {
    pill.classList.add("dirty");
    pill.textContent = "凭据异常";
    detail.textContent = st.cookies?.valid_json
      ? "本地 cookies.json 缺少有效登录会话，请重新扫码登录。"
      : "本地 cookies.json 格式损坏，请退出清除或重新扫码登录。";
    qrBtn.textContent = "扫码登录 B 站";
    renewBtn.hidden = !st.cookies?.valid_json;
    logoutBtn.hidden = false;
  } else {
    pill.classList.add("dirty");
    pill.textContent = "未登录";
    detail.textContent = `已安装 ${st.binary?.version || "biliup"}，请点击下方按钮直接在浏览器内扫码登录 B 站。`;
    qrBtn.textContent = "扫码登录 B 站";
    renewBtn.hidden = true;
    logoutBtn.hidden = true;
  }
}

function renderBiliStatus(st) {
  biliStatusCache = st;
  const pill = $("bili-auth-pill");
  const setup = $("bili-setup-box");
  const installBtn = $("bili-install-btn");
  const qrBtn = $("bili-start-qr-btn");
  const runnable = st.binary?.runnable !== false;
  pill.className = "status-pill";
  installBtn.textContent = "一键安装 biliup";
  if (st.ready) {
    pill.classList.add("ready");
    pill.textContent = st.cookies?.mid_masked ? `已登录 ${st.cookies.mid_masked}` : "已就绪";
    setup.hidden = true;
    hideBiliQrBoxes();
    installBtn.hidden = true;
    qrBtn.hidden = true;
  } else if (!st.binary?.installed) {
    pill.classList.add("dirty");
    pill.textContent = "未安装 biliup";
    setup.hidden = false;
    $("bili-setup-msg").textContent =
      "尚未检测到 biliup 上传工具，可直接点击下方按钮一键安装，或展开终端命令手动操作：";
    installBtn.hidden = false;
    qrBtn.hidden = true;
  } else if (!runnable) {
    pill.classList.add("error");
    pill.textContent = "biliup 异常";
    setup.hidden = false;
    $("bili-setup-msg").textContent = "检测到 biliup 工具但无法运行，请点击重新安装：";
    installBtn.textContent = "重新安装 biliup";
    installBtn.hidden = false;
    qrBtn.hidden = true;
  } else if (st.cookies?.expired) {
    pill.classList.add("dirty");
    pill.textContent = "登录已过期";
    setup.hidden = false;
    $("bili-setup-msg").textContent = "B 站登录凭据已过期，请点击「重新检测」尝试续期，或重新扫码登录：";
    installBtn.hidden = true;
    qrBtn.hidden = false;
  } else if (st.cookies?.exists && !st.cookies?.has_session) {
    pill.classList.add("dirty");
    pill.textContent = "凭据异常";
    setup.hidden = false;
    $("bili-setup-msg").textContent = "本地 B 站登录凭据无效或损坏，请重新扫码登录：";
    installBtn.hidden = true;
    qrBtn.hidden = false;
  } else {
    pill.classList.add("dirty");
    pill.textContent = "未登录 B 站";
    setup.hidden = false;
    $("bili-setup-msg").textContent = `已安装 ${st.binary.version || "biliup"}，点击「浏览器内扫码登录」即可完成 B 站账号授权：`;
    installBtn.hidden = true;
    qrBtn.hidden = false;
  }
  $("bili-submit").disabled = !st.ready || pending;

  const tidSel = $("bili-tid-select");
  const curTid = $("bili-tid").value;
  tidSel.replaceChildren();
  for (const part of st.partitions || []) {
    const opt = document.createElement("option");
    opt.value = String(part.tid);
    opt.textContent = `${part.label} (${part.tid})`;
    tidSel.append(opt);
  }
  const customOpt = document.createElement("option");
  customOpt.value = "custom";
  customOpt.textContent = "自定义分区 ID…";
  tidSel.append(customOpt);
  if (curTid) syncBiliTidSelect();

  const lineLabels = {
    auto: "自动测速（推荐）",
    bda2: "百度 bda2",
    bldsa: "B 站自建 bldsa",
    tx: "腾讯 tx",
    txa: "腾讯 txa",
    alia: "阿里 alia",
    akbd: "akbd",
    estx: "estx",
  };
  const lineSel = $("bili-line");
  const prevLine = lineSel.value;
  lineSel.replaceChildren();
  for (const l of st.lines || ["auto", "bda2", "bldsa", "tx"]) {
    const opt = document.createElement("option");
    opt.value = l;
    opt.textContent = lineLabels[l] || l;
    lineSel.append(opt);
  }
  if (prevLine) lineSel.value = prevLine;
}

document.querySelectorAll(".bili-mode-pill").forEach((pill) => {
  pill.onclick = () => selectBiliMode(pill.dataset.biliMode);
});
$("bili-title").oninput = updateBiliCounters;
$("bili-desc").oninput = updateBiliCounters;
$("bili-copyright").onchange = syncBiliCopyright;
$("bili-tid-select").onchange = () => {
  if ($("bili-tid-select").value !== "custom") {
    $("bili-tid").value = $("bili-tid-select").value;
  }
};
$("bili-tid").oninput = syncBiliTidSelect;
$("bili-season-select").onchange = () => {
  const val = $("bili-season-select").value;
  if (val === "") {
    $("bili-section-id").value = "";
  } else if (val !== "custom") {
    $("bili-section-id").value = val;
  }
};
$("bili-section-id").oninput = syncBiliSeasonSelect;
$("bili-load-seasons").onclick = () => loadBiliSeasons({ silent: false });
$("bili-install-btn").onclick = () => installBiliupFromUi($("bili-install-btn"));
$("bili-start-qr-btn").onclick = () => startBiliQrLogin("bili");
$("bili-cancel-qr-btn").onclick = cancelBiliQrLogin;
$("env-bili-install").onclick = () => installBiliupFromUi($("env-bili-install"));
$("env-bili-qr").onclick = () => startBiliQrLogin("env-bili");
$("env-bili-qr-cancel").onclick = cancelBiliQrLogin;
$("env-bili-renew").onclick = attempt(async () => {
  const btn = $("env-bili-renew");
  const prevText = btn.textContent;
  btn.disabled = true;
  btn.textContent = "验证中…";
  try {
    const res = await api("bilibili/renew", "POST");
    if (res.status) {
      renderEnvBiliStatus(res.status);
      renderBiliStatus(res.status);
    }
    await refreshEnvCardsOnly();
    notice(res.message || (res.ok ? "B 站登录态有效" : "登录态刷新失败"));
  } finally {
    btn.disabled = false;
    btn.textContent = prevText;
  }
});
$("env-bili-logout").onclick = attempt(async () => {
  const cpath = shortCookiesPath(biliStatusCache?.cookies?.path);
  const ok = await confirmAction({
    title: "确认退出 B 站登录？",
    description: `将清除保存在本地 ${cpath} 的投稿凭据，之后需要重新扫码登录。`,
    confirmLabel: "退出登录",
    destructive: true,
  });
  if (!ok) return;
  const btn = $("env-bili-logout");
  btn.disabled = true;
  try {
    const res = await api("bilibili/logout", "POST");
    if (res.status) {
      renderEnvBiliStatus(res.status);
      renderBiliStatus(res.status);
    }
    await refreshEnvCardsOnly();
    notice("已退出本地 B 站登录态");
  } finally {
    btn.disabled = false;
  }
});

$("bili-copy-install").onclick = async (e) => {
  await copyText("./studio bilibili install", "已复制安装命令", e.currentTarget);
};
$("bili-copy-login").onclick = async (e) => {
  await copyText("./studio bilibili login", "已复制登录命令", e.currentTarget);
};

$("bili-refresh-status").onclick = async () => {
  const errEl = $("bili-error");
  errEl.hidden = true;
  try {
    if (biliStatusCache?.cookies?.exists) {
      const res = await api("bilibili/renew", "POST");
      renderBiliStatus(res.status);
      if (res.ok) {
        notice(res.message || "登录态已刷新");
      } else {
        errEl.textContent = res.message || "登录态刷新失败";
        errEl.hidden = false;
      }
    } else {
      const st = await api("bilibili/status");
      renderBiliStatus(st);
      if (!st.ready) {
        $("bili-setup-msg").textContent = st.binary?.installed
          ? `已检测到 ${st.binary.version || "biliup"}，请点击「浏览器内扫码登录」完成授权：`
          : "仍未检测到 biliup，可点击下方按钮一键安装或查看终端命令：";
      }
    }
  } catch (e) {
    errEl.textContent = e.message;
    errEl.hidden = false;
  }
};

async function openBilibiliDialog() {
  if (!edition || !delivery("bilibili")?.film) return;
  await flushPublishDescSave();
  const st = await api("bilibili/status");
  const info = delivery("bilibili");
  const pack = info?.publish;
  const ch = activeChannel();
  $("bili-error").hidden = true;
  $("bili-title").value = (
    pack?.selected ||
    pack?.titles?.[0]?.title ||
    `${edition.date} ${ch.label}`
  ).slice(0, 80);
  $("bili-desc").value = (
    $("publish-desc").value.trim() ||
    currentDescription(pack) ||
    ""
  ).slice(0, 2000);
  $("bili-tags").value = (pack?.tags || []).join(", ");

  const cfg = st.config || {};
  $("bili-tid").value = String(cfg.tid || 231);
  renderBiliStatus(st);
  syncBiliTidSelect();
  $("bili-include-chapters").checked = cfg.include_chapters !== false;
  selectBiliMode(cfg.publish_mode || "only_self");
  $("bili-schedule").value = defaultScheduleLocalValue();
  $("bili-dynamic").value = cfg.dynamic_template || "";
  $("bili-copyright").value = String(cfg.copyright || 1);
  syncBiliCopyright();
  $("bili-source").value = cfg.source || "";
  $("bili-submit-mode").value = cfg.submit || "web";
  $("bili-line").value = cfg.line || "auto";
  $("bili-limit").value = String(cfg.limit || 3);
  $("bili-tid-v2").value = cfg.tid_v2 ? String(cfg.tid_v2) : "";
  $("bili-section-id").value = cfg.section_id ? String(cfg.section_id) : "";
  populateBiliSeasons(biliSeasonsCache);
  $("bili-no-reprint").checked = cfg.no_reprint !== false;
  $("bili-extra-fields").value = cfg.extra_fields || "";
  updateBiliCounters();

  const pub = info?.published;
  const curVer =
    info?.film?.version || info?.film?.url?.match(/\/film\/([a-f0-9]{24}|original)\//)?.[1];
  const isDup = Boolean(
    pub && (!curVer || !pub.render_version || pub.render_version === curVer),
  );
  $("bili-dup-banner").hidden = !isDup;
  $("bili-force").checked = false;
  if (isDup) {
    $("bili-dup-text").textContent = `当前成片版本已投稿至 B 站（${pub.bvid || "已有记录"}）。重复提交前请确认：`;
  }
  openOverlay("bilibili-dialog");
  if (st.ready && !biliSeasonsCache.length) {
    loadBiliSeasons({ silent: true });
  }
}

$("publish-bilibili-btn").onclick = attempt(openBilibiliDialog);
$("publish-card-bili-btn").onclick = attempt(openBilibiliDialog);

function readBiliSharedFields() {
  const tid = Number($("bili-tid").value);
  if (!Number.isFinite(tid) || tid < 1) throw Error("请填写有效的分区 ID");
  const tidV2Raw = $("bili-tid-v2").value.trim();
  const secRaw = $("bili-section-id").value.trim();
  return {
    tid: Math.trunc(tid),
    tid_v2: tidV2Raw ? Math.trunc(Number(tidV2Raw)) : null,
    copyright: Number($("bili-copyright").value) === 2 ? 2 : 1,
    source: $("bili-source").value.trim(),
    submit: $("bili-submit-mode").value || "web",
    line: $("bili-line").value || "auto",
    limit: Math.min(8, Math.max(1, Number($("bili-limit").value) || 3)),
    publish_mode: $("bili-publish-mode").value || "only_self",
    no_reprint: $("bili-no-reprint").checked,
    include_chapters: $("bili-include-chapters").checked,
    desc_mode: descMode === "short" ? "short" : "long",
    section_id: secRaw ? Math.trunc(Number(secRaw)) : null,
    extra_fields: $("bili-extra-fields").value.trim(),
  };
}

$("bili-save-config").onclick = async () => {
  const errEl = $("bili-error");
  errEl.hidden = true;
  try {
    const base = readBiliSharedFields();
    const saved = await api("bilibili/config", "PUT", {
      ...base,
      dynamic_template: $("bili-dynamic").value.trim(),
    });
    if (biliStatusCache) biliStatusCache.config = saved;
    const btn = $("bili-save-config");
    btn.textContent = "已保存默认配置 ✓";
    setTimeout(() => {
      if (btn.textContent === "已保存默认配置 ✓") btn.textContent = "保存为默认配置";
    }, 2200);
  } catch (e) {
    errEl.textContent = e.message;
    errEl.hidden = false;
  }
};

$("bilibili-form").onsubmit = async (event) => {
  event.preventDefault();
  const errEl = $("bili-error");
  errEl.hidden = true;
  try {
    if (!edition) throw Error("请先选择期号");
    const base = readBiliSharedFields();
    let dtime = null;
    if (base.publish_mode === "scheduled") {
      const schedVal = $("bili-schedule").value;
      if (!schedVal) throw Error("请选择定时发布时间");
      const ms = Date.parse(schedVal + ":00+08:00");
      if (Number.isNaN(ms)) throw Error("定时发布时间格式无效");
      dtime = Math.floor(ms / 1000);
      if (dtime < Math.floor(Date.now() / 1000) + 4 * 3600 + 60) {
        throw Error("定时发布时间必须晚于当前时间至少 4 小时");
      }
    }
    const tags = $("bili-tags").value
      .split(/[,，\n]+/)
      .map((t) => t.trim().replace(/^#+/, "").trim())
      .filter(Boolean)
      .slice(0, 10);
    const publish = {
      ...base,
      title: $("bili-title").value.trim(),
      desc: $("bili-desc").value.trim(),
      tags: tags.length ? tags : null,
      dtime,
      dynamic: $("bili-dynamic").value.trim(),
      force: $("bili-force").checked,
    };
    const task = await api("jobs", "POST", {
      kind: "publish_bilibili",
      edition: edition.id,
      target: "bilibili",
      channel: currentChannel,
      publish,
    });
    closeOverlay("bilibili-dialog");
    await focusTask(task);
  } catch (e) {
    errEl.textContent = e.message;
    errEl.hidden = false;
  }
};

/* ===== Full-Page Program Settings & Dirty Bar ===== */
const turnPreview = new Audio();
let programBaseline = null;
let runtimeBaseline = null;
let runtimeBaselineObj = null;

function setRuntimeBaseline(snap = readRuntimePayload()) {
  if (!snap) {
    runtimeBaseline = null;
    runtimeBaselineObj = null;
  } else {
    runtimeBaselineObj = snap;
    runtimeBaseline = JSON.stringify(snap);
  }
}

function readProgramPayload() {
  return {
    opening: $("program-opening").value,
    closing: $("program-closing").value,
    opening_en: $("program-opening-en").value,
    closing_en: $("program-closing-en").value,
    en_voice: $("program-en-voice").value,
    page_turn: $("program-turn").checked,
    volume: Number($("program-volume").value),
    speech_rate: Number($("program-speed").value),
    dynamic_opening: $("program-dynamic-opening").checked,
    opening_toc: $("program-opening-toc").checked,
    visual_theme: $("program-theme").value,
    section_cards: $("program-section-cards").checked,
    bgm: $("program-bgm").checked,
    bgm_volume: Number($("program-bgm-volume").value),
  };
}

let activeEnvTab = "overview";
let runtimeLastLoaded = null;
let modelPollTimer = null;
let sourcesChannel = null;
let sourcesState = null;
let sourcesBaseline = null;
const feedTestResults = new Map();
const clearSecretFlags = { llm: false, tts: false, xBearer: false, twitterApi: false };

function stopModelDownloadPoll() {
  if (modelPollTimer !== null) {
    clearInterval(modelPollTimer);
    modelPollTimer = null;
  }
}

function selectEnvTab(tabId) {
  const valid = ["overview", "llm", "models", "sources", "system"];
  activeEnvTab = valid.includes(tabId) ? tabId : "overview";
  document.querySelectorAll(".env-tab-pill").forEach((pill) => {
    const active = pill.dataset.envTab === activeEnvTab;
    pill.classList.toggle("active", active);
    pill.setAttribute("aria-selected", String(active));
  });
  document.querySelectorAll("[data-env-pane]").forEach((pane) => {
    pane.hidden = pane.dataset.envPane !== activeEnvTab;
  });
  const saveBar = $("rt-save-bar");
  if (saveBar) {
    saveBar.hidden = !["llm", "models", "system"].includes(activeEnvTab);
  }
}

function parseIntOrDefault(val, fallback) {
  const trimmed = String(val ?? "").trim();
  if (!trimmed) return fallback;
  const num = Number(trimmed);
  return Number.isFinite(num) ? Math.trunc(num) : fallback;
}

function readRuntimePayload() {
  return {
    llm_provider: $("rt-provider").value,
    llm_base_url: $("rt-base-url").value.trim().replace(/\/+$/, ""),
    llm_api_key: $("rt-api-key").value.trim(),
    clear_llm_api_key: Boolean(clearSecretFlags.llm),
    llm_model: $("rt-model").value.trim(),
    llm_reasoning_effort: $("rt-effort").value,
    llm_max_tokens: parseIntOrDefault($("rt-max-tokens").value, 4096),

    hf_endpoint: $("rt-hf-endpoint").value.trim().replace(/\/+$/, ""),
    hf_home: $("rt-hf-home").value.trim(),
    zh_tts_model: $("rt-zh-tts-model").value.trim(),
    zh_tts_revision: $("rt-zh-tts-rev").value.trim(),
    en_tts_model: $("rt-en-tts-model").value.trim(),
    en_tts_revision: $("rt-en-tts-rev").value.trim(),
    aligner_model: $("rt-aligner-model").value.trim(),
    zh_ref_audio: $("rt-zh-ref-audio").value.trim(),
    zh_ref_text: $("rt-zh-ref-text").value.trim(),
    tts_provider: $("rt-tts-provider").value,
    tts_base_url: $("rt-tts-base-url").value.trim().replace(/\/+$/, ""),
    tts_api_key: $("rt-tts-api-key").value.trim(),
    clear_tts_api_key: Boolean(clearSecretFlags.tts),
    tts_model: $("rt-tts-model").value.trim(),
    tts_zh_voice: $("rt-tts-zh-voice").value.trim(),
    tts_en_voice: $("rt-tts-en-voice").value.trim(),
    tts_edge_zh_voice: $("rt-tts-edge-zh-voice").value.trim(),
    tts_edge_en_voice: $("rt-tts-edge-en-voice").value.trim(),

    output_dir: $("rt-output-dir").value.trim(),
    cache_dir: $("rt-cache-dir").value.trim(),
    sources_config: $("rt-sources-config").value.trim(),
    channels_config: $("rt-channels-config") ? $("rt-channels-config").value.trim() : "",
    ffmpeg_bin: $("rt-ffmpeg-bin").value.trim(),
    ffprobe_bin: $("rt-ffprobe-bin").value.trim(),
    biliup_bin: $("rt-biliup-bin").value.trim(),
    biliup_cookies: $("rt-biliup-cookies").value.trim(),

    video_encoder: $("rt-encoder").value,
    vt_quality: parseIntOrDefault($("rt-vt-quality").value, 76),
    capture_skip_hosts: $("rt-skip-hosts").value.trim(),
    capture_timeout_ms: parseIntOrDefault($("rt-capture-timeout").value, 12000),
    worker_idle_seconds: parseIntOrDefault($("rt-worker-idle").value, 240),

    http_proxy: $("rt-http-proxy").value.trim().replace(/\/+$/, ""),
    https_proxy: $("rt-https-proxy").value.trim().replace(/\/+$/, ""),
    no_proxy: $("rt-no-proxy").value.trim(),
    x_provider: $("rt-x-provider").value,
    x_bearer_token: $("rt-x-bearer").value.trim(),
    clear_x_bearer_token: Boolean(clearSecretFlags.xBearer),
    twitterapi_io_key: $("rt-twitterapi-key").value.trim(),
    clear_twitterapi_io_key: Boolean(clearSecretFlags.twitterApi),
    x_accounts: $("rt-x-accounts").value.trim(),
  };
}

function buildSourcesUpdatePayload(st) {
  if (!st) return null;
  const disabled_urls = (st.feeds || [])
    .filter((f) => !f.custom && !f.enabled)
    .map((f) => f.url);
  const custom_feeds = (st.feeds || [])
    .filter((f) => f.custom)
    .map((f) => ({
      url: String(f.url || "").trim(),
      name: String(f.name || "").trim(),
      section: String(f.section || "").trim(),
      kind: f.kind || "rss",
      tier: f.tier || "media",
      require_topic: Boolean(f.require_topic),
      exclude_deals: Boolean(f.exclude_deals),
      enabled: Boolean(f.enabled),
      custom: true,
    }));
  const countNum = parseIntOrDefault(st.target_count, 12);
  return {
    source_kind: st.source_kind || "multi_source",
    digest_url_template: String(st.digest_url_template || "").trim(),
    target_count: Math.max(3, Math.min(30, countNum)),
    disabled_urls,
    custom_feeds,
  };
}

function isProgramDirty() {
  return (
    mode === "program" &&
    programBaseline !== null &&
    JSON.stringify(readProgramPayload()) !== programBaseline
  );
}

function isRuntimeDirty() {
  return (
    mode === "environment" &&
    runtimeBaseline !== null &&
    JSON.stringify(readRuntimePayload()) !== runtimeBaseline
  );
}

function isSourcesDirty() {
  if (sourcesState?.channel === "leaderboards") return false;
  return (
    mode === "environment" &&
    sourcesState !== null &&
    sourcesBaseline !== null &&
    JSON.stringify(buildSourcesUpdatePayload(sourcesState)) !== sourcesBaseline
  );
}

function refreshDirtyBar() {
  const dirtyBadge = $("src-dirty-badge");
  const srcDirty = isSourcesDirty();
  if (dirtyBadge) dirtyBadge.hidden = !srcDirty;
  const bar = $("dirty-bar");
  if (!bar) return;
  const rtDirty = isRuntimeDirty();
  if (isProgramDirty()) {
    $("dirty-bar-text").textContent = "「节目与视听」有未保存的更改";
    bar.hidden = false;
  } else if (rtDirty && srcDirty) {
    $("dirty-bar-text").textContent = "「全局配置」与「新闻数据源」均有未保存的更改";
    bar.hidden = false;
  } else if (rtDirty) {
    $("dirty-bar-text").textContent = "「全局配置 (.env)」有未保存的更改";
    bar.hidden = false;
  } else if (srcDirty) {
    $("dirty-bar-text").textContent = "「频道新闻数据源」有未保存的更改";
    bar.hidden = false;
  } else {
    bar.hidden = true;
  }
}

async function guardUnsavedSettings() {
  if (!isProgramDirty() && !isRuntimeDirty() && !isSourcesDirty()) return true;
  return confirmAction({
    title: "放弃未保存的设置？",
    description: "当前页面存在尚未保存的配置修改，切换离开后这些改动将会丢失。",
    confirmLabel: "放弃并离开",
    destructive: true,
  });
}

async function refreshSpeechRate() {
  try {
    const s = await api("program");
    currentSpeechRate = Number(s?.speech_rate) || 1;
    if (mode === "edit") refreshControls();
  } catch {}
}

$("dirty-reset").onclick = attempt(async () => {
  if (mode === "program") {
    await loadProgramView();
    notice("已还原节目设置");
  } else if (mode === "environment") {
    await loadEnvironmentView();
    notice("已还原环境与配置");
  }
});

$("dirty-save").onclick = attempt(async () => {
  if (mode === "program") {
    $("program-form").requestSubmit();
  } else if (mode === "environment") {
    if (activeEnvTab === "sources" && isSourcesDirty()) {
      await saveSourcesPanel();
    } else if (isRuntimeDirty()) {
      $("runtime-form").requestSubmit();
    } else if (isSourcesDirty()) {
      await saveSourcesPanel();
    }
  }
});

function selectSpeed(value) {
  const num = Number(value) || 1;
  const closest = [1, 1.06, 1.12].reduce((best, cur) =>
    Math.abs(cur - num) < Math.abs(best - num) ? cur : best,
  );
  $("program-speed").value = String(closest);
  document.querySelectorAll(".speed-pill").forEach((pill) => {
    const active = Number(pill.dataset.speed) === closest;
    pill.classList.toggle("active", active);
    pill.setAttribute("aria-checked", String(active));
  });
}

document.querySelectorAll(".speed-pill").forEach((pill) => {
  pill.onclick = () => {
    selectSpeed(pill.dataset.speed);
    refreshDirtyBar();
  };
});

function updateTurnControls() {
  const enabled = $("program-turn").checked;
  const volume = Number($("program-volume").value);
  $("program-percent").value = volume + "%";
  $("program-volume").disabled = !enabled;
  $("program-listen").disabled = !enabled || !volume;
  $("turn-slider-row").classList.toggle("dimmed", !enabled);
  turnPreview.volume = volume / 100;
  if (!enabled) turnPreview.pause();

  const bgmOn = $("program-bgm").checked;
  const bgmVol = Number($("program-bgm-volume").value);
  $("program-bgm-percent").value = bgmVol + "%";
  $("program-bgm-volume").disabled = !bgmOn;
  $("bgm-slider-row").classList.toggle("dimmed", !bgmOn);
}

function selectEnVoice(value) {
  const voice = value || "Ryan";
  $("program-en-voice").value = voice;
  document.querySelectorAll(".en-voice-pill").forEach((pill) => {
    const active = pill.dataset.enVoice === voice;
    pill.classList.toggle("active", active);
    pill.setAttribute("aria-checked", String(active));
  });
}

document.querySelectorAll(".en-voice-pill").forEach((pill) => {
  pill.onclick = () => {
    selectEnVoice(pill.dataset.enVoice);
    refreshDirtyBar();
  };
});

function selectVisualTheme(value) {
  const theme = value === "paper" ? "paper" : "cyber";
  $("program-theme").value = theme;
  document.querySelectorAll(".theme-pill").forEach((pill) => {
    const active = pill.dataset.theme === theme;
    pill.classList.toggle("active", active);
    pill.setAttribute("aria-checked", String(active));
  });
}

document.querySelectorAll(".theme-pill").forEach((pill) => {
  pill.onclick = () => {
    selectVisualTheme(pill.dataset.theme);
    refreshDirtyBar();
  };
});

async function loadProgramView() {
  const settings = await api("program");
  $("program-opening").value = settings.opening;
  $("program-closing").value = settings.closing;
  $("program-opening-en").value = settings.opening_en ?? "";
  $("program-closing-en").value = settings.closing_en ?? "";
  selectEnVoice(settings.en_voice || "Ryan");
  $("program-turn").checked = settings.page_turn;
  $("program-volume").value = settings.volume;
  selectSpeed(settings.speech_rate ?? 1);
  currentSpeechRate = Number(settings.speech_rate) || 1;
  $("program-dynamic-opening").checked = Boolean(settings.dynamic_opening);
  $("program-opening-toc").checked = settings.opening_toc !== false;
  selectVisualTheme(settings.visual_theme || "cyber");
  $("program-section-cards").checked = Boolean(settings.section_cards);
  $("program-bgm").checked = Boolean(settings.bgm);
  $("program-bgm-volume").value = settings.bgm_volume ?? 12;
  updateTurnControls();
  programBaseline = JSON.stringify(readProgramPayload());
  refreshDirtyBar();
}

$("program-turn").onchange = () => {
  updateTurnControls();
  refreshDirtyBar();
};
$("program-volume").oninput = () => {
  updateTurnControls();
  refreshDirtyBar();
};
$("program-bgm").onchange = () => {
  updateTurnControls();
  refreshDirtyBar();
};
$("program-bgm-volume").oninput = () => {
  updateTurnControls();
  refreshDirtyBar();
};
$("program-form").addEventListener("input", refreshDirtyBar);
$("program-form").addEventListener("change", refreshDirtyBar);

$("program-listen").onclick = attempt(async () => {
  audio.pause();
  video.pause();
  if (!turnPreview.src) turnPreview.src = "/media/page-turn.wav";
  turnPreview.currentTime = 0;
  await turnPreview.play();
});

$("program-form").onsubmit = attempt(async (event) => {
  event.preventDefault();
  const payload = readProgramPayload();
  await api("program", "PUT", payload);
  currentSpeechRate = Number(payload.speech_rate) || 1;
  programBaseline = JSON.stringify(payload);
  refreshDirtyBar();
  if (edition) await reload(edition.id, true);
  notice("节目设置已保存");
});

/* ===== Full-Page Environment & Maintenance ===== */
let envLoadSeq = 0;

function clearEnvError(container) {
  if (!container) return;
  container.querySelectorAll(":scope > .env-error-box").forEach((el) => el.remove());
}

function showEnvError(container, message) {
  if (!container) return;
  clearEnvError(container);
  container.append(node("div", "env-error-box", message));
}

function updatePresetHighlight() {
  const provider = $("rt-provider").value;
  const baseUrl = $("rt-base-url").value.trim().replace(/\/+$/, "");
  const allPills = Array.from(document.querySelectorAll(".preset-pill"));
  const hasExactNonCustomMatch = allPills.some(
    (p) =>
      p.dataset.presetId !== "custom" &&
      (p.dataset.presetUrl || "").replace(/\/+$/, "") === baseUrl &&
      p.dataset.presetProvider === provider,
  );
  allPills.forEach((pill) => {
    const matchProvider = pill.dataset.presetProvider === provider;
    const presetUrl = (pill.dataset.presetUrl || "").replace(/\/+$/, "");
    const active =
      pill.dataset.presetId === "custom"
        ? provider === "openai" && baseUrl !== "" && !hasExactNonCustomMatch
        : matchProvider && presetUrl === baseUrl;
    pill.classList.toggle("active", active);
    pill.setAttribute("aria-pressed", String(active));
  });
}

function refreshKeyFieldHints(rt = runtimeLastLoaded) {
  const provider = $("rt-provider").value;
  const baseUrl = $("rt-base-url").value.trim();
  const isLocal = /^https?:\/\/(127\.0\.0\.1|localhost|\[::1\])(?::|\/|$)/i.test(baseUrl);
  const configured = Boolean(rt?.llm_key_configured) && !clearSecretFlags.llm;
  const keyInput = $("rt-api-key");
  const clearBtn = $("rt-clear-api-key");
  const keyHint = $("rt-key-hint");

  if (clearSecretFlags.llm) {
    keyInput.placeholder = "保存后将清除已存 API Key";
  } else if (configured) {
    keyInput.placeholder = "已配置，留空保持不变";
  } else if (provider === "openai" && isLocal) {
    keyInput.placeholder = "本地 Ollama 接口可留空（免 Key）";
  } else {
    const labelMap = {
      anthropic: "请输入 Anthropic API Key (sk-ant-...)",
      gemini: "请输入 Google Gemini API Key (AIza...)",
      openai: "请输入 API Key (sk-...)",
    };
    keyInput.placeholder = labelMap[provider] || "请输入 API Key";
  }
  clearBtn.hidden = !(rt?.llm_key_configured && !clearSecretFlags.llm);
  keyHint.textContent =
    provider === "anthropic"
      ? "使用 x-api-key 与 /v1/messages 协议。"
      : provider === "gemini"
        ? "使用 x-goog-api-key 与 :generateContent 协议。"
        : isLocal
          ? "已识别本地端点，无需填写 API Key 即可直接保存并测试。"
          : "使用标准 OpenAI Bearer 兼容协议。";

  $("rt-x-bearer").placeholder = clearSecretFlags.xBearer
    ? "保存后将清除 X Bearer Token"
    : rt?.x_bearer_configured
      ? "已配置，留空保持不变"
      : "未配置（X API v2 只读 Token）";
  $("rt-clear-x-bearer").hidden = !(rt?.x_bearer_configured && !clearSecretFlags.xBearer);

  $("rt-twitterapi-key").placeholder = clearSecretFlags.twitterApi
    ? "保存后将清除 twitterapi.io Key"
    : rt?.twitterapi_io_key_configured
      ? "已配置，留空保持不变"
      : "未配置（第三方 twitterapi.io Key）";
  $("rt-clear-twitterapi-key").hidden = !(
    rt?.twitterapi_io_key_configured && !clearSecretFlags.twitterApi
  );

  $("rt-tts-api-key").placeholder = clearSecretFlags.tts
    ? "保存后将清除 TTS API Key"
    : rt?.tts_key_configured
      ? "已配置，留空保持不变"
      : "留空复用 OpenAI Key 或本地免 Key";
  $("rt-clear-tts-key").hidden = !(rt?.tts_key_configured && !clearSecretFlags.tts);
}

function toggleTtsProviderFields() {
  const provider = $("rt-tts-provider").value;
  $("tts-openai-fields").hidden = provider !== "openai" && provider !== "http";
  $("tts-edge-fields").hidden = provider !== "edge";
}

function refreshRefAudioWarning() {
  const customAudio = $("rt-zh-ref-audio").value.trim();
  const customText = $("rt-zh-ref-text").value.trim();
  $("rt-zh-ref-warning").hidden = !(customAudio && !customText);
}

function renderLlmPresets(presets) {
  const box = $("rt-preset-pills");
  if (!box) return;
  box.replaceChildren();
  for (const p of presets || []) {
    const btn = node("button", "preset-pill", p.label);
    btn.type = "button";
    btn.dataset.presetId = p.id;
    btn.dataset.presetProvider = p.provider || "openai";
    btn.dataset.presetUrl = p.base_url || "";
    btn.dataset.presetModel = p.default_model || "";
    btn.onclick = () => {
      $("rt-provider").value = p.provider || "openai";
      if (p.base_url) $("rt-base-url").value = p.base_url;
      else if (p.id === "custom") $("rt-base-url").focus();
      if (p.default_model) $("rt-model").value = p.default_model;
      clearSecretFlags.llm = false;
      updatePresetHighlight();
      refreshKeyFieldHints();
      refreshDirtyBar();
    };
    box.append(btn);
  }
  updatePresetHighlight();
}

function applyRuntimeForm(rt) {
  runtimeLastLoaded = rt;
  clearSecretFlags.llm = false;
  clearSecretFlags.tts = false;
  clearSecretFlags.xBearer = false;
  clearSecretFlags.twitterApi = false;

  renderLlmPresets(rt.llm_presets || []);
  $("rt-provider").value = rt.llm_provider || "openai";
  $("rt-base-url").value = rt.llm_base_url || rt.magpie_base_url || "https://api.openai.com/v1";
  $("rt-api-key").value = "";
  $("rt-model").value = rt.llm_model || rt.magpie_model || "";
  $("rt-effort").value = rt.llm_reasoning_effort || rt.magpie_reasoning_effort || "off";
  $("rt-max-tokens").value = String(rt.llm_max_tokens ?? 4096);

  $("rt-tts-provider").value = rt.tts_provider || "mlx";
  $("rt-tts-base-url").value = rt.tts_base_url || "";
  $("rt-tts-api-key").value = "";
  $("rt-tts-model").value = rt.tts_model || "tts-1";
  $("rt-tts-zh-voice").value = rt.tts_zh_voice || "nova";
  $("rt-tts-en-voice").value = rt.tts_en_voice || "alloy";
  $("rt-tts-edge-zh-voice").value = rt.tts_edge_zh_voice || "zh-CN-XiaoxiaoNeural";
  $("rt-tts-edge-en-voice").value = rt.tts_edge_en_voice || "en-US-AndrewNeural";
  toggleTtsProviderFields();
  const ttsStatusEl = $("rt-tts-status");
  ttsStatusEl.className = "field-hint";
  ttsStatusEl.textContent = rt.tts_status_hint || "";

  $("rt-hf-endpoint").value = rt.hf_endpoint || "";
  $("rt-hf-home").value = rt.hf_home || "";
  $("rt-hf-cache-effective").textContent = `当前实际 HuggingFace Hub 路径：${rt.hf_cache_dir || "默认"}`;
  $("rt-zh-tts-model").value = rt.zh_tts_model || "";
  $("rt-zh-tts-rev").value = rt.zh_tts_revision || "";
  $("rt-zh-tts-rev").placeholder = rt.zh_tts_revision_effective
    ? `留空使用当前锁定版本 (${rt.zh_tts_revision_effective.slice(0, 12)}…)`
    : "留空自动使用默认分支/锁定版本";
  $("rt-en-tts-model").value = rt.en_tts_model || "";
  $("rt-en-tts-rev").value = rt.en_tts_revision || "";
  $("rt-en-tts-rev").placeholder = rt.en_tts_revision_effective
    ? `留空使用当前锁定版本 (${rt.en_tts_revision_effective.slice(0, 12)}…)`
    : "留空自动使用默认分支/锁定版本";
  $("rt-aligner-model").value = rt.aligner_model || "";
  $("rt-zh-ref-audio").value = rt.zh_ref_audio || "";
  $("rt-zh-ref-audio-hint").textContent = `当前实际音频文件：${rt.zh_ref_audio_effective || "内置参考音频"}`;
  $("rt-zh-ref-text").value = rt.zh_ref_text || "";
  $("rt-zh-ref-text").placeholder = rt.zh_ref_text_effective
    ? `留空使用内置参考文本：${rt.zh_ref_text_effective}`
    : "留空使用内置参考文本";
  refreshRefAudioWarning();

  $("rt-output-dir").value = rt.output_dir || "";
  $("rt-output-effective").textContent = `当前服务输出根目录：${rt.effective_output_dir || "./output"}`;
  $("rt-cache-dir").value = rt.cache_dir || "";
  $("rt-cache-effective").textContent = `当前运行缓存目录：${rt.effective_cache_dir || "./.cache"}`;
  $("rt-sources-config").value = rt.sources_config || "";
  $("rt-sources-effective").textContent = `当前信源配置文件：${rt.effective_sources_config || "./.cache/config/sources.json"}`;
  if ($("rt-channels-config")) {
    $("rt-channels-config").value = rt.channels_config || "";
  }
  if ($("rt-channels-effective")) {
    $("rt-channels-effective").textContent = `当前频道配置文件：${rt.effective_channels_config || "./.cache/config/channels.json"}`;
  }
  $("rt-ffmpeg-bin").value = rt.ffmpeg_bin || "";
  $("rt-ffmpeg-effective").textContent = `当前探测：${rt.ffmpeg_bin_effective || "未检测到可运行 ffmpeg"}`;
  $("rt-ffprobe-bin").value = rt.ffprobe_bin || "";
  $("rt-ffprobe-effective").textContent = `当前探测：${rt.ffprobe_bin_effective || "未检测到可运行 ffprobe"}`;
  $("rt-biliup-bin").value = rt.biliup_bin || "";
  $("rt-biliup-effective").textContent = `当前探测：${rt.biliup_bin_effective || "未安装（可在总览与账户一键安装）"}`;
  $("rt-biliup-cookies").value = rt.biliup_cookies || "";
  $("rt-biliup-cookies-effective").textContent = `当前 cookies 路径：${rt.biliup_cookies_effective || "./.cache/bilibili/cookies.json"}`;

  $("rt-encoder").value = rt.video_encoder || "auto";
  const vtOpt = $("rt-encoder").querySelector('option[value="videotoolbox"]');
  if (vtOpt) {
    vtOpt.textContent = rt.videotoolbox_available
      ? "VideoToolbox 硬件编码"
      : "VideoToolbox 硬件编码（当前不可用，将回退 libx264）";
  }
  $("rt-encoder-hint").textContent = rt.videotoolbox_available
    ? "已检测到 VideoToolbox 硬件编码支持"
    : "当前环境未检测到 VideoToolbox，将自动使用 libx264 软件编码";
  $("rt-vt-quality").value = String(rt.vt_quality ?? 76);
  $("rt-skip-hosts").value = rt.capture_skip_hosts || "";
  $("rt-capture-timeout").value = String(rt.capture_timeout_ms ?? 12000);
  $("rt-worker-idle").value = String(rt.worker_idle_seconds ?? 240);

  $("rt-http-proxy").value = rt.http_proxy || "";
  $("rt-https-proxy").value = rt.https_proxy || "";
  $("rt-no-proxy").value = rt.no_proxy || "";
  $("rt-x-provider").value = rt.x_provider || "auto";
  $("rt-x-bearer").value = "";
  $("rt-twitterapi-key").value = "";
  $("rt-x-accounts").value = rt.x_accounts || "";
  const activeAccounts = rt.effective_x_accounts || [];
  $("rt-x-accounts-effective").textContent = activeAccounts.length
    ? `当前生效名单（${activeAccounts.length} 个）：${activeAccounts.join(", ")}`
    : "";

  $("rt-restart-banner").hidden = !rt.restart_required;
  updatePresetHighlight();
  refreshKeyFieldHints(rt);

  const statusEl = $("rt-magpie-status");
  statusEl.className = "field-hint";
  statusEl.textContent = rt.llm_ready
    ? `当前协议：${rt.llm_provider} · 接口：${rt.llm_base_url}（点击「测试连通」可校验模型并拉取列表）`
    : "尚未完成 API Key 或本地接口配置，可在上方填写并保存";
}

function renderDiskSummary(d) {
  const box = $("disk-metrics");
  box.replaceChildren();
  const items = [
    ["可用空间", d.volume_free_human, "当前磁盘剩余"],
    ["渲染成片", d.renders_human, d.render_versions + " 个版本 · 频道总计 " + d.output_human],
    ["配音缓存", d.audio_human, d.audio_files + " 段语音"],
    ["运行缓存", d.cache_human, `临时 ${d.tmp_human || "0 B"} · 日志 ${d.logs_human}`],
    ["HF 模型权重", d.hf_cache_human || "0 B", d.hf_cache_path || "HuggingFace 本地模型缓存"],
  ];
  for (const [label, value, sub] of items) {
    const stat = node("div", "disk-stat");
    stat.append(
      node("span", "", label),
      node("strong", "", value),
      node("small", "", sub),
    );
    box.append(stat);
  }
  const foot = $("disk-footnote");
  if (foot) {
    const parts = [];
    if (d.all_channels_human) {
      parts.push(`全频道输出合计 ${d.all_channels_human}（output 总计 ${d.all_output_human}）`);
    } else if (d.all_output_human) {
      parts.push(`output 目录总计 ${d.all_output_human}`);
    }
    if (d.npm_cache_bytes > 1024 * 1024) {
      parts.push(`运行缓存含 npm 包缓存 ${d.npm_cache_human}（清理时不删除）`);
    }
    foot.textContent = parts.join(" · ");
    foot.hidden = parts.length === 0;
  }
}

function renderSchedules(data) {
  const box = $("schedule-list");
  if (!box) return;
  box.replaceChildren();
  const isDarwin = data?.platform === "darwin";
  const items = data?.items || [];
  if (!items.length) {
    box.append(node("span", "field-hint", "未找到频道配置"));
    return;
  }
  for (const item of items) {
    const row = node("div", "schedule-row");
    const main = node("div", "schedule-row-main");
    const head = node("div", "schedule-row-head");
    const stateCls = item.loaded ? "ok" : item.installed ? "warn" : "";
    const stateText = item.loaded
      ? "已启用"
      : item.installed
        ? "已安装未加载"
        : "未配置";
    const pill = node("span", "status-pill" + (stateCls ? " " + stateCls : ""), stateText);
    head.append(node("strong", "", item.name || item.channel), pill);
    const metaText = item.installed
      ? `每日 ${item.time || "--:--"} · 模式 ${item.mode || "prepare"} · ${item.label}`
      : isDarwin
        ? "选择每日执行时间与模式，点击启用即可注册 macOS launchd 任务"
        : "当前非 macOS 系统，可复制下方 Cron 定时任务表达式";
    main.append(head, node("div", "schedule-row-meta", metaText));

    const ctrl = node("div", "schedule-controls");
    const timeInput = document.createElement("input");
    timeInput.type = "time";
    timeInput.className = "apple-input";
    timeInput.value = item.time || "09:30";
    const modeSel = document.createElement("select");
    modeSel.className = "apple-input select-input";
    for (const [val, text] of [
      ["prepare", "prepare（仅备稿+截图）"],
      ["daily", "daily（自动出片）"],
    ]) {
      const opt = document.createElement("option");
      opt.value = val;
      opt.textContent = text;
      if ((item.mode || "prepare") === val) opt.selected = true;
      modeSel.append(opt);
    }

    const applyBtn = node(
      "button",
      "btn secondary compact",
      item.installed ? "更新计划" : "启用定时",
    );
    applyBtn.type = "button";
    applyBtn.disabled = !isDarwin;
    applyBtn.onclick = attempt(async () => {
      const [hh, mm] = (timeInput.value || "09:30").split(":").map((n) => Number(n));
      applyBtn.disabled = true;
      try {
        const updated = await api(
          "maintenance/schedule/install",
          "POST",
          {
            channel: item.channel,
            hour: Number.isFinite(hh) ? hh : 9,
            minute: Number.isFinite(mm) ? mm : 30,
            mode: modeSel.value,
          },
          null,
        );
        renderSchedules(updated);
        notice(`已更新「${item.name || item.channel}」定时任务 (${timeInput.value || "09:30"})`);
      } finally {
        applyBtn.disabled = !isDarwin;
      }
    });

    const delBtn = node("button", "btn ghost compact", "卸载");
    delBtn.type = "button";
    delBtn.hidden = !item.installed;
    delBtn.onclick = attempt(async () => {
      const updated = await api(
        "maintenance/schedule/uninstall",
        "POST",
        { channel: item.channel },
        null,
      );
      renderSchedules(updated);
      notice(`已卸载「${item.name || item.channel}」定时任务`);
    });

    const cronBtn = node("button", "btn ghost compact", "复制 Cron");
    cronBtn.type = "button";
    cronBtn.onclick = attempt((e) =>
      copyText(item.cron_line || item.install_cmd, "已复制 Cron 表达式", e.currentTarget),
    );

    ctrl.append(timeInput, modeSel, applyBtn, delBtn, cronBtn);
    main.append(ctrl);

    const cmdText = item.installed ? item.uninstall_cmd : item.install_cmd;
    const cmdBox = node("div", "schedule-cmd");
    const code = node("code", "", cmdText);
    const copyBtn = node("button", "btn ghost compact", "复制命令");
    copyBtn.type = "button";
    copyBtn.onclick = attempt((e) => copyText(cmdText, "已复制 CLI 命令", e.currentTarget));
    cmdBox.append(code, copyBtn);
    main.append(cmdBox);

    row.append(main);
    box.append(row);
  }
}

function paintDownloadBanner(dl) {
  const banner = $("models-download-banner");
  const reqBtn = $("models-download-req");
  const allBtn = $("models-download-all");
  if (!banner) return;
  const active = dl?.state === "downloading";
  if (reqBtn) reqBtn.disabled = active;
  if (allBtn) allBtn.disabled = active;
  document.querySelectorAll(".model-dl-btn").forEach((b) => {
    b.disabled = active;
  });

  if (!dl || dl.state === "idle") {
    banner.hidden = true;
    banner.className = "model-download-banner";
    banner.replaceChildren();
    return;
  }
  banner.hidden = false;
  banner.className =
    "model-download-banner " +
    (dl.state === "downloading"
      ? "is-downloading"
      : dl.state === "done"
        ? "is-done"
        : "is-error");
  let prog = "";
  if (dl.state === "downloading") {
    if (dl.bytes_total > 0) {
      prog = ` (${dl.progress_pct || 0}% · ${dl.bytes_downloaded_human || "0 B"} / ${dl.bytes_total_human})`;
    } else if (dl.total) {
      prog = ` (${dl.completed || 0}/${dl.total})`;
    }
  }
  banner.replaceChildren(node("span", "", `${dl.message || dl.state}${prog}`));
  if (active) {
    const cancelBtn = node("button", "btn ghost compact", "取消下载");
    cancelBtn.type = "button";
    cancelBtn.style.marginLeft = "10px";
    cancelBtn.onclick = attempt(async () => {
      cancelBtn.disabled = true;
      const res = await api("models/download/cancel", "POST");
      paintDownloadBanner(res);
      notice("已请求取消模型下载");
    });
    banner.append(cancelBtn);
  }
}

function renderLocalModels(data) {
  const box = $("models-list");
  if (!box) return;
  box.replaceChildren();
  const dl = data?.download;
  const downloading = dl?.state === "downloading";
  for (const m of data?.models || []) {
    const row = node("div", "model-row");
    const main = node("div", "model-row-main");
    const head = node("div", "model-row-head");
    const pill = node(
      "span",
      "status-pill " + (m.cached ? "ok" : m.optional ? "" : "warn"),
      m.cached ? `已缓存 · ${m.size_human}` : m.optional ? "可选 · 未下载" : "必需 · 未下载",
    );
    head.append(node("strong", "", m.label), pill);
    main.append(
      head,
      node("small", "field-hint", m.description || ""),
      node(
        "div",
        "model-row-meta",
        `${m.repo_id}${m.revision ? " @ " + m.revision.slice(0, 10) : ""}`,
      ),
    );
    const actions = node("div", "model-row-actions");
    const btn = node("button", "btn secondary compact model-dl-btn", m.cached ? "校验 / 更新" : "下载");
    btn.type = "button";
    btn.disabled = downloading;
    btn.onclick = attempt(() => startModelDownload(m.id));
    actions.append(btn);
    row.append(main, actions);
    box.append(row);
  }
  const cacheHint = $("models-cache-hint");
  if (cacheHint) {
    const mirror = data?.hf_endpoint ? ` · 镜像：${data.hf_endpoint}` : " · 官方源 huggingface.co";
    const refNote = data?.zh_ref_audio_exists ? "中文参考音频就绪" : "警告：参考音频文件不存在";
    cacheHint.textContent = `缓存目录：${data?.hf_cache_dir || "默认"}${mirror} · ${refNote}`;
  }
  const refBadge = $("rt-zh-ref-status");
  const refPlayer = $("rt-zh-ref-audio-player");
  const refInfo = data?.zh_ref_audio_info;
  if (refBadge) {
    if (refInfo?.valid) {
      refBadge.className = "src-badge";
      refBadge.textContent = `WAV 有效 · ${refInfo.duration_sec}s · ${refInfo.sample_rate}Hz`;
    } else {
      refBadge.className = "src-badge is-custom";
      refBadge.textContent = refInfo?.error || "音频不可用";
    }
  }
  if (refPlayer) {
    if (refInfo?.valid) {
      refPlayer.src = `/api/models/ref-audio?v=${Date.now()}`;
      refPlayer.hidden = false;
    } else {
      refPlayer.hidden = true;
      refPlayer.removeAttribute("src");
    }
  }
  if ($("rt-zh-ref-warning")) {
    $("rt-zh-ref-warning").hidden = !data?.zh_ref_text_warning;
  }
  paintDownloadBanner(dl);
}

function pollModelDownload() {
  stopModelDownloadPoll();
  modelPollTimer = setInterval(async () => {
    if (mode !== "environment") {
      stopModelDownloadPoll();
      return;
    }
    try {
      const st = await api("models/download/status");
      paintDownloadBanner(st);
      if (st.state !== "downloading") {
        stopModelDownloadPoll();
        const full = await api("models/status").catch(() => null);
        if (full) renderLocalModels(full);
        await refreshEnvCardsOnly();
        notice(st.state === "done" ? "本地模型下载完成" : st.message || "模型下载结束");
      }
    } catch {}
  }, 1500);
}

async function startModelDownload(targetId) {
  const st = await api("models/download", "POST", { target_id: targetId });
  paintDownloadBanner(st);
  if (st.state === "downloading") {
    pollModelDownload();
  }
}

function populateSourceChannels(selectedId) {
  const sel = $("src-channel-select");
  if (!sel) return;
  sel.replaceChildren();
  for (const ch of channels || []) {
    const opt = document.createElement("option");
    opt.value = ch.id;
    opt.textContent = `${ch.label} (${ch.id})`;
    if (ch.id === selectedId) opt.selected = true;
    sel.append(opt);
  }
}

function renderLeaderboardsStatus(data) {
  const sumEl = $("src-lb-summary");
  const listEl = $("src-lb-boards");
  if (!sumEl || !listEl) return;
  listEl.replaceChildren();
  if (!data || !data.has_snapshot) {
    sumEl.textContent = "尚无本地榜单周度快照；点击右侧「抓取最新周榜」或直接制作本期即可自动采集。";
    return;
  }
  const prevNote = data.previous_week ? ` · 对比基线 ${data.previous_week}` : " · 首次基线快照";
  sumEl.textContent = `当前快照：${data.week} (${data.snapshot_date}) · 成功 ${data.ok_count} 榜 / 失败 ${data.failed_count} 榜${prevNote} · 累计归档 ${data.history_count || 1} 周`;
  for (const b of data.boards || []) {
    const row = node("div", "src-feed-row");
    const main = node("div", "src-feed-main");
    const head = node("div", "src-feed-head");
    const ok = b.status === "ok";
    head.append(
      node("strong", "", b.title_zh || b.id),
      node("span", "src-badge" + (ok ? " is-official" : ""), ok ? `正常 · ${b.count} 条` : "失败"),
    );
    if (b.data_as_of) head.append(node("span", "src-badge", `截至 ${b.data_as_of}`));
    const detail = ok
      ? (b.top_model ? `榜首：${b.top_model}（来源：${b.source_name}）` : `来源：${b.source_name}`)
      : `失败原因：${b.error || "未知错误"}`;
    main.append(head, node("div", "src-feed-url", detail));
    row.append(main);
    listEl.append(row);
  }
}

async function loadLeaderboardsStatus() {
  if (!$("src-leaderboards-box")) return;
  try {
    const data = await api("leaderboards/status", "GET", undefined, null);
    if (sourcesState?.channel === "leaderboards") {
      renderLeaderboardsStatus(data);
    }
  } catch (err) {
    if ($("src-lb-summary")) {
      $("src-lb-summary").textContent = "加载榜单状态失败：" + (err?.message || "未知错误");
    }
  }
}

function renderSourcesPanel() {
  const st = sourcesState;
  if (!st) return;
  populateSourceChannels(st.channel);
  const curMeta = channels.find((c) => c.id === st.channel);
  const isCustom = Boolean(curMeta && curMeta.builtin === false);
  const isLb = st.channel === "leaderboards";
  const editChBtn = $("src-edit-channel-btn");
  if (editChBtn) editChBtn.hidden = !isCustom;
  const delChBtn = $("src-delete-channel-btn");
  if (delChBtn) {
    delChBtn.hidden = !isCustom;
  }

  if ($("src-leaderboards-box")) $("src-leaderboards-box").hidden = !isLb;
  if ($("src-controls-grid")) $("src-controls-grid").hidden = isLb;
  if ($("src-feed-list")) $("src-feed-list").hidden = isLb;
  if ($("src-add-box")) $("src-add-box").hidden = isLb;
  if ($("src-reset-btn")) $("src-reset-btn").hidden = isLb;
  if ($("src-save-btn")) $("src-save-btn").hidden = isLb;
  if ($("src-config-path")) $("src-config-path").hidden = isLb;

  if (isLb) {
    refreshDirtyBar();
    loadLeaderboardsStatus();
    return;
  }

  const canSwitch = Boolean(st.can_switch_mode);
  $("src-mode-row").hidden = !canSwitch;
  $("src-mode").value = st.source_kind || "multi_source";
  $("src-template-row").hidden = st.source_kind !== "hex2077";
  $("src-digest-template").value = st.digest_url_template || "";
  $("src-target-count").value = String(st.target_count ?? 12);
  $("src-config-path").textContent = `当前配置文件：${st.config_path || ".cache/config/sources.json"}${st.has_override ? "（已启用自定义覆盖）" : "（当前为默认配置）"}`;

  const secSel = $("src-add-section");
  const prevSec = secSel.value;
  secSel.replaceChildren();
  for (const sec of st.sections || []) {
    const opt = document.createElement("option");
    opt.value = sec;
    opt.textContent = sec;
    secSel.append(opt);
  }
  if (prevSec && (st.sections || []).includes(prevSec)) secSel.value = prevSec;

  const listEl = $("src-feed-list");
  listEl.replaceChildren();
  const feeds = st.feeds || [];
  if (!feeds.length) {
    listEl.append(
      node(
        "span",
        "field-hint",
        st.source_kind === "hex2077"
          ? "当前处于聚合日报网页模式；下方为备用多源列表（切换为「独立多源」或添加自定义源即可启用）。"
          : "暂无订阅源，请在下方添加。",
      ),
    );
  }

  for (const feed of feeds) {
    const row = node("div", "src-feed-row");
    const label = node("label", "src-feed-toggle");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = Boolean(feed.enabled);
    cb.onchange = () => {
      feed.enabled = cb.checked;
      refreshDirtyBar();
    };
    const main = node("div", "src-feed-main");
    const head = node("div", "src-feed-head");
    head.append(
      node("strong", "", feed.name),
      node("span", "src-badge", feed.section || "默认"),
      node("span", "src-badge" + (feed.tier === "official" ? " is-official" : ""), feed.tier === "official" ? "官方" : "媒体"),
      node("span", "src-badge", feed.kind || "rss"),
    );
    if (feed.custom) head.append(node("span", "src-badge is-custom", "自定义"));
    main.append(head, node("div", "src-feed-url", feed.url));

    const cachedRes = feedTestResults.get(feed.url);
    const testMsg = node(
      "small",
      "src-feed-test-msg" + (cachedRes ? (cachedRes.ok ? " is-ok" : " is-error") : ""),
      cachedRes ? cachedRes.text : "",
    );
    if (!cachedRes) testMsg.hidden = true;
    main.append(testMsg);
    label.append(cb, main);

    const actions = node("div", "src-feed-actions");
    const testBtn = node("button", "btn secondary compact", "测试");
    testBtn.type = "button";
    testBtn.onclick = attempt(async () => {
      const prev = testBtn.textContent;
      testBtn.disabled = true;
      testBtn.textContent = "测试中…";
      try {
        const res = await api(
          "sources/test",
          "POST",
          { channel: st.channel, feed },
          null,
        );
        const text = res.ok
          ? `正常 · ${res.received} 条 (${res.elapsed_ms}ms)${res.sample_title ? " · 示例：" + res.sample_title : ""}`
          : `失败：${res.error || "不可达"}`;
        feedTestResults.set(feed.url, { ok: Boolean(res.ok), text });
        testMsg.className = "src-feed-test-msg " + (res.ok ? "is-ok" : "is-error");
        testMsg.textContent = text;
        testMsg.hidden = false;
      } finally {
        testBtn.disabled = false;
        testBtn.textContent = prev;
      }
    });
    actions.append(testBtn);

    if (feed.custom) {
      const delBtn = node("button", "btn ghost compact", "删除");
      delBtn.type = "button";
      delBtn.onclick = () => {
        st.feeds = st.feeds.filter((item) => item !== feed);
        renderSourcesPanel();
        refreshDirtyBar();
      };
      actions.append(delBtn);
    }

    row.append(label, actions);
    listEl.append(row);
  }
  refreshDirtyBar();
}

async function loadSourcesPanel(channelId = sourcesChannel || currentChannel) {
  sourcesChannel = channelId || currentChannel;
  feedTestResults.clear();
  clearEnvError($("sources-manager-card"));
  const data = await api("sources/" + encodeURIComponent(sourcesChannel), "GET", undefined, null);
  sourcesState = data;
  sourcesBaseline = JSON.stringify(buildSourcesUpdatePayload(sourcesState));
  renderSourcesPanel();
}

async function saveSourcesPanel() {
  if (!sourcesState) return;
  const payload = buildSourcesUpdatePayload(sourcesState);
  if (payload.source_kind === "hex2077" && !payload.digest_url_template) {
    selectEnvTab("sources");
    $("src-digest-template").focus();
    throw Error("请填写聚合日报 URL 模板");
  }
  const btn = $("src-save-btn");
  btn.disabled = true;
  try {
    const saved = await api(
      "sources/" + encodeURIComponent(sourcesState.channel),
      "PUT",
      payload,
      null,
    );
    sourcesState = saved;
    sourcesBaseline = JSON.stringify(buildSourcesUpdatePayload(sourcesState));
    const refreshedChannels = await api("channels", "GET", undefined, null).catch(() => null);
    if (Array.isArray(refreshedChannels) && refreshedChannels.length) {
      channels = refreshedChannels;
      paintChannelSwitch();
    }
    renderSourcesPanel();
    notice(`已保存「${saved.label}」新闻信源配置`);
  } finally {
    btn.disabled = false;
  }
}

function updateEnvHealthDot(rows) {
  const dot = $("env-health-dot");
  if (!dot || !Array.isArray(rows)) return;
  const requiredOk = rows
    .filter((r) => !r.optional)
    .every((r) => r.ready && !r.degraded);
  dot.className = "env-health-dot " + (requiredOk ? "ready" : "warn");
}

function paintEnvCards(rows) {
  updateEnvHealthDot(rows);
  const el = $("environment-list");
  el.replaceChildren();
  for (const row of rows) {
    const stateKind = row.degraded
      ? "warn"
      : row.ready
        ? "ready"
        : row.optional
          ? "optional"
          : "missing";
    const stateText = row.degraded
      ? "降级运行"
      : row.ready
        ? "已就绪"
        : row.optional
          ? "可选"
          : "待配置";
    const card = node("section", "env-card");
    const top = node("div", "env-card-top");
    const head = node("div", "env-card-head");
    head.append(
      node("i", "env-dot " + stateKind),
      node("strong", "", row.label),
    );
    top.append(
      head,
      node("span", "env-card-state " + stateKind, stateText),
    );
    card.append(top);
    if (row.hint) card.append(node("p", "env-card-hint", row.hint));
    el.append(card);
  }
}

async function refreshEnvCardsOnly() {
  try {
    const rows = await api("environment");
    if (mode === "environment") {
      clearEnvError($("environment-list").parentElement);
      paintEnvCards(rows);
    } else {
      updateEnvHealthDot(rows);
    }
  } catch {}
}

async function loadEnvironmentView() {
  const seq = ++envLoadSeq;
  stopModelDownloadPoll();
  if (biliQrActivePrefix === "env-bili") {
    await cancelBiliQrLogin();
  } else {
    hideBiliQrBoxes();
  }
  if (seq !== envLoadSeq) return;

  selectEnvTab(activeEnvTab);
  const targetSrcChannel = sourcesChannel || currentChannel;
  const [envRes, rtRes, diskRes, biliRes, modelsRes, schedRes, srcRes] =
    await Promise.allSettled([
      api("environment"),
      api("settings/runtime"),
      api("maintenance/disk"),
      api("bilibili/status"),
      api("models/status"),
      api("maintenance/schedule"),
      api("sources/" + encodeURIComponent(targetSrcChannel), "GET", undefined, null),
    ]);
  if (seq !== envLoadSeq) return;

  const envCard = $("environment-list").parentElement;
  if (envRes.status === "fulfilled") {
    clearEnvError(envCard);
    paintEnvCards(envRes.value);
  } else {
    $("environment-list").replaceChildren();
    showEnvError(envCard, "依赖检测失败：" + envRes.reason.message);
  }

  if (rtRes.status === "fulfilled") {
    clearEnvError($("runtime-form"));
    $("rt-model-select").hidden = true;
    $("rt-model-select").replaceChildren();
    applyRuntimeForm(rtRes.value);
    setRuntimeBaseline(readRuntimePayload());
  } else {
    setRuntimeBaseline(null);
    showEnvError($("runtime-form"), "读取全局配置失败：" + rtRes.reason.message);
  }

  if (diskRes.status === "fulfilled") {
    clearEnvError($("disk-card"));
    renderDiskSummary(diskRes.value);
  } else {
    $("disk-metrics").replaceChildren();
    $("disk-footnote").hidden = true;
    showEnvError($("disk-card"), "磁盘统计失败：" + diskRes.reason.message);
  }

  if (biliRes.status === "fulfilled") {
    clearEnvError($("env-bili-section"));
    renderEnvBiliStatus(biliRes.value);
  } else {
    $("env-bili-pill").className = "status-pill error";
    $("env-bili-pill").textContent = "检测失败";
    $("env-bili-detail").textContent = biliRes.reason.message;
  }

  if (modelsRes.status === "fulfilled") {
    clearEnvError($("models-download-card"));
    renderLocalModels(modelsRes.value);
    if (modelsRes.value.download?.state === "downloading") {
      pollModelDownload();
    }
  } else {
    $("models-list").replaceChildren();
    showEnvError($("models-download-card"), "读取本地模型失败：" + modelsRes.reason.message);
  }

  if (schedRes.status === "fulfilled") {
    renderSchedules(schedRes.value);
  } else {
    $("schedule-list").replaceChildren(
      node("span", "field-hint", "定时任务检测失败：" + schedRes.reason.message),
    );
  }

  if (srcRes.status === "fulfilled") {
    clearEnvError($("sources-manager-card"));
    feedTestResults.clear();
    sourcesChannel = srcRes.value.channel;
    sourcesState = srcRes.value;
    sourcesBaseline = JSON.stringify(buildSourcesUpdatePayload(sourcesState));
    renderSourcesPanel();
  } else {
    sourcesState = null;
    sourcesBaseline = null;
    showEnvError($("sources-manager-card"), "加载频道信源失败：" + srcRes.reason.message);
  }

  refreshDirtyBar();
}

document.querySelectorAll(".env-tab-pill").forEach((pill) => {
  pill.onclick = () => selectEnvTab(pill.dataset.envTab);
});

$("rt-provider").onchange = () => {
  updatePresetHighlight();
  refreshKeyFieldHints();
  refreshDirtyBar();
};
$("rt-base-url").addEventListener("input", () => {
  updatePresetHighlight();
  refreshKeyFieldHints();
});
$("rt-api-key").addEventListener("input", () => {
  if ($("rt-api-key").value.trim()) clearSecretFlags.llm = false;
  refreshKeyFieldHints();
});
$("rt-clear-api-key").onclick = () => {
  clearSecretFlags.llm = true;
  $("rt-api-key").value = "";
  refreshKeyFieldHints();
  refreshDirtyBar();
};
$("rt-x-bearer").addEventListener("input", () => {
  if ($("rt-x-bearer").value.trim()) clearSecretFlags.xBearer = false;
  refreshKeyFieldHints();
});
$("rt-clear-x-bearer").onclick = () => {
  clearSecretFlags.xBearer = true;
  $("rt-x-bearer").value = "";
  refreshKeyFieldHints();
  refreshDirtyBar();
};
$("rt-twitterapi-key").addEventListener("input", () => {
  if ($("rt-twitterapi-key").value.trim()) clearSecretFlags.twitterApi = false;
  refreshKeyFieldHints();
});
$("rt-clear-twitterapi-key").onclick = () => {
  clearSecretFlags.twitterApi = true;
  $("rt-twitterapi-key").value = "";
  refreshKeyFieldHints();
  refreshDirtyBar();
};
$("rt-tts-provider").onchange = () => {
  toggleTtsProviderFields();
  refreshDirtyBar();
};
$("rt-tts-api-key").addEventListener("input", () => {
  if ($("rt-tts-api-key").value.trim()) clearSecretFlags.tts = false;
  refreshKeyFieldHints();
});
$("rt-clear-tts-key").onclick = () => {
  clearSecretFlags.tts = true;
  $("rt-tts-api-key").value = "";
  refreshKeyFieldHints();
  refreshDirtyBar();
};
$("rt-zh-ref-audio").addEventListener("input", refreshRefAudioWarning);
$("rt-zh-ref-text").addEventListener("input", refreshRefAudioWarning);

$("rt-test-tts").onclick = attempt(async () => {
  const btn = $("rt-test-tts");
  const statusEl = $("rt-tts-status");
  const prev = btn.textContent;
  btn.disabled = true;
  btn.textContent = "试合成中…";
  statusEl.className = "field-hint";
  statusEl.textContent = "正在验证 TTS 语音引擎…";
  try {
    const provider = $("rt-tts-provider").value;
    const baseUrl = $("rt-tts-base-url").value.trim().replace(/\/+$/, "");
    const apiKey = $("rt-tts-api-key").value.trim();
    const model = $("rt-tts-model").value.trim();
    const zhVoice = $("rt-tts-zh-voice").value.trim();
    const edgeZhVoice = $("rt-tts-edge-zh-voice").value.trim();
    const res = await api("settings/tts/test", "POST", {
      provider,
      ...(baseUrl ? { base_url: baseUrl } : {}),
      ...(apiKey ? { api_key: apiKey } : {}),
      ...(model ? { model } : {}),
      ...(zhVoice ? { zh_voice: zhVoice } : {}),
      ...(edgeZhVoice ? { edge_zh_voice: edgeZhVoice } : {}),
    });
    if (res.ok) {
      statusEl.className = "field-hint is-ok";
      statusEl.textContent = res.detail || `${res.provider} TTS 校验通过`;
    } else {
      statusEl.className = "field-hint is-error";
      statusEl.textContent = `TTS 校验失败：${res.error || "未知错误"}`;
    }
  } catch (err) {
    statusEl.className = "field-hint is-error";
    statusEl.textContent = `TTS 校验失败：${err?.message || String(err)}`;
    throw err;
  } finally {
    btn.disabled = false;
    btn.textContent = prev;
  }
});

$("rt-zh-ref-upload-btn").onclick = () => $("rt-zh-ref-file").click();
$("rt-zh-ref-file").onchange = attempt(async () => {
  const file = $("rt-zh-ref-file").files?.[0];
  $("rt-zh-ref-file").value = "";
  if (!file) return;
  if (file.size > 10 * 1024 * 1024) {
    throw Error("参考音频不能超过 10 MB");
  }
  const btn = $("rt-zh-ref-upload-btn");
  const prev = btn.textContent;
  btn.disabled = true;
  btn.textContent = "转码上传中…";
  try {
    const dataUrl = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = () => reject(Error("读取本地音频文件失败"));
      reader.readAsDataURL(file);
    });
    const res = await api(
      "models/ref-audio/upload",
      "POST",
      { filename: file.name, data_base64: dataUrl },
      null,
    );
    $("rt-zh-ref-audio").value = res.path;
    $("rt-zh-ref-audio-hint").textContent = `当前实际音频文件：${res.path}`;
    refreshRefAudioWarning();
    setRuntimeBaseline(readRuntimePayload());
    refreshDirtyBar();
    const modelsData = await api("models/status").catch(() => null);
    if (modelsData) renderLocalModels(modelsData);
    await refreshEnvCardsOnly();
    notice(
      res.text_warning
        ? `已上传参考音频 (${res.duration_sec}s)，请继续填写匹配的参考文本`
        : `已上传并生效参考音频 (${res.duration_sec}s / ${res.sample_rate}Hz)`,
    );
  } finally {
    btn.disabled = false;
    btn.textContent = prev;
  }
});

$("hf-mirror-official").onclick = () => {
  $("rt-hf-endpoint").value = "";
  refreshDirtyBar();
};
$("hf-mirror-cn").onclick = () => {
  $("rt-hf-endpoint").value = "https://hf-mirror.com";
  refreshDirtyBar();
};

$("models-download-req").onclick = attempt(() => startModelDownload("all_required"));
$("models-download-all").onclick = attempt(() => startModelDownload("all"));

$("src-channel-select").onchange = attempt(async () => {
  const nextCh = $("src-channel-select").value;
  if (!nextCh || nextCh === sourcesChannel) return;
  if (isSourcesDirty()) {
    const ok = await confirmAction({
      title: "切换频道将放弃未保存信源？",
      description: "当前频道的新闻数据源修改尚未保存，切换频道后将被丢弃。",
      confirmLabel: "放弃并切换",
      destructive: true,
    });
    if (!ok) {
      $("src-channel-select").value = sourcesChannel;
      return;
    }
  }
  await loadSourcesPanel(nextCh);
});

$("src-mode").onchange = () => {
  if (!sourcesState) return;
  sourcesState.source_kind = $("src-mode").value;
  renderSourcesPanel();
};
$("src-digest-template").addEventListener("input", () => {
  if (!sourcesState) return;
  sourcesState.digest_url_template = $("src-digest-template").value.trim();
  refreshDirtyBar();
});
$("src-target-count").addEventListener("input", () => {
  if (!sourcesState) return;
  sourcesState.target_count = parseIntOrDefault($("src-target-count").value, 12);
  refreshDirtyBar();
});
$("src-add-btn").onclick = attempt(async () => {
  if (!sourcesState) return;
  const name = $("src-add-name").value.trim();
  const url = $("src-add-url").value.trim();
  const section = $("src-add-section").value.trim() || (sourcesState.sections?.[0] || "精选");
  const kind = $("src-add-kind").value || "rss";
  const tier = $("src-add-tier").value || "media";
  const requireTopic = Boolean($("src-add-require-topic").checked);
  if (!name) {
    $("src-add-name").focus();
    throw Error("请填写订阅源名称");
  }
  if (!/^https?:\/\/\S+$/i.test(url)) {
    $("src-add-url").focus();
    throw Error("订阅源地址必须以 http:// 或 https:// 开头");
  }
  if ((sourcesState.feeds || []).some((f) => f.url === url)) {
    $("src-add-url").focus();
    throw Error("列表中已存在相同 URL 的订阅源");
  }
  sourcesState.feeds.push({
    url,
    name,
    section,
    kind,
    tier,
    require_topic: requireTopic,
    exclude_deals: false,
    enabled: true,
    custom: true,
  });
  $("src-add-name").value = "";
  $("src-add-url").value = "";
  $("src-add-require-topic").checked = false;
  renderSourcesPanel();
  notice("已添加到列表，请点击「保存信源配置」使其生效");
});
$("src-save-btn").onclick = attempt(() => saveSourcesPanel());
if ($("src-lb-fetch-btn")) {
  $("src-lb-fetch-btn").onclick = attempt(async () => {
    const btn = $("src-lb-fetch-btn");
    const prev = btn.textContent;
    btn.disabled = true;
    btn.textContent = "抓取中…";
    clearEnvError($("sources-manager-card"));
    try {
      const data = await api("leaderboards/fetch", "POST", {}, null);
      renderLeaderboardsStatus(data);
      notice(`已抓取 ${data.week} 大模型周榜（成功 ${data.ok_count} 榜）`);
    } finally {
      btn.disabled = false;
      btn.textContent = prev;
    }
  });
}
$("src-reset-btn").onclick = attempt(async () => {
  if (!sourcesState) return;
  const ok = await confirmAction({
    title: `恢复「${sourcesState.label}」默认信源？`,
    description: "将清除该频道的自定义 RSS/API 订阅及开关覆盖，还原为项目内置默认数据源。",
    confirmLabel: "恢复默认",
    destructive: true,
  });
  if (!ok) return;
  feedTestResults.clear();
  sourcesState = await api(
    "sources/" + encodeURIComponent(sourcesState.channel) + "/reset",
    "POST",
    undefined,
    null,
  );
  sourcesBaseline = JSON.stringify(buildSourcesUpdatePayload(sourcesState));
  renderSourcesPanel();
  notice(`已恢复「${sourcesState.label}」默认新闻信源`);
});

let editingChannelId = "";

function resetChannelFormMode() {
  editingChannelId = "";
  if ($("new-ch-form-title")) $("new-ch-form-title").textContent = "新建自定义频道";
  if ($("new-ch-create-btn")) $("new-ch-create-btn").textContent = "创建频道";
  if ($("new-ch-id")) {
    $("new-ch-id").disabled = false;
    $("new-ch-id").value = "";
  }
  if ($("new-ch-label")) $("new-ch-label").value = "";
  if ($("new-ch-accent")) $("new-ch-accent").value = "#0f766e";
  if ($("new-ch-sections")) $("new-ch-sections").value = "";
  if ($("new-ch-scope")) $("new-ch-scope").value = "";
}

$("src-new-channel-toggle").onclick = () => {
  const box = $("src-new-channel-box");
  if (!box.hidden && editingChannelId) {
    resetChannelFormMode();
    $("new-ch-id").focus();
    return;
  }
  resetChannelFormMode();
  box.hidden = !box.hidden;
  if (!box.hidden) $("new-ch-id").focus();
};
if ($("src-edit-channel-btn")) {
  $("src-edit-channel-btn").onclick = () => {
    if (!sourcesState) return;
    const curMeta = channels.find((c) => c.id === sourcesState.channel);
    if (!curMeta || curMeta.builtin !== false) return;
    editingChannelId = curMeta.id;
    if ($("new-ch-form-title")) $("new-ch-form-title").textContent = `编辑频道 · ${curMeta.id}`;
    if ($("new-ch-create-btn")) $("new-ch-create-btn").textContent = "保存频道";
    $("new-ch-id").value = curMeta.id;
    $("new-ch-id").disabled = true;
    $("new-ch-label").value = curMeta.label || "";
    $("new-ch-accent").value = /^#[0-9a-f]{6}$/i.test(curMeta.accent || "") ? curMeta.accent : "#0f766e";
    $("new-ch-sections").value = (sourcesState.sections || curMeta.sections || []).join(", ");
    $("new-ch-scope").value = curMeta.scope || "";
    $("src-new-channel-box").hidden = false;
    $("new-ch-label").focus();
  };
}
$("new-ch-cancel-btn").onclick = () => {
  resetChannelFormMode();
  $("src-new-channel-box").hidden = true;
};
$("new-ch-create-btn").onclick = attempt(async () => {
  const cid = (editingChannelId || $("new-ch-id").value).trim().toLowerCase();
  const label = $("new-ch-label").value.trim();
  const accent = $("new-ch-accent").value.trim() || "#0f766e";
  const sections = $("new-ch-sections").value
    .split(/[,，/、]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const scope = $("new-ch-scope").value.trim();
  if (!editingChannelId && !/^[a-z][a-z0-9_-]{1,23}$/.test(cid)) {
    $("new-ch-id").focus();
    throw Error("频道 ID 须为 2–24 位小写字母/数字/-/_，且以字母开头");
  }
  if (!label) {
    $("new-ch-label").focus();
    throw Error("请填写频道名称");
  }
  if (!sections.length) {
    $("new-ch-sections").focus();
    throw Error("请至少填写一个栏目名称（逗号分隔）");
  }
  const btn = $("new-ch-create-btn");
  btn.disabled = true;
  try {
    const isEdit = Boolean(editingChannelId);
    const res = isEdit
      ? await api(
          "channels/" + encodeURIComponent(editingChannelId),
          "PUT",
          {
            label_zh: label,
            accent,
            sections,
            scope_zh: scope,
          },
          null,
        )
      : await api(
          "channels",
          "POST",
          {
            id: cid,
            label_zh: label,
            accent,
            sections,
            scope_zh: scope,
          },
          null,
        );
    channels = res.channels || channels;
    paintChannelSwitch();
    resetChannelFormMode();
    $("src-new-channel-box").hidden = true;
    await loadSourcesPanel(res.channel.id);
    notice(
      isEdit
        ? `已更新自定义频道「${label}」`
        : `已创建自定义频道「${label}」，可在下方添加 RSS / API 订阅源`,
    );
  } finally {
    btn.disabled = false;
  }
});

$("src-delete-channel-btn").onclick = attempt(async () => {
  if (!sourcesState) return;
  const targetId = sourcesState.channel;
  const ok = await confirmAction({
    title: `删除自定义频道「${sourcesState.label}」？`,
    description: "将从配置移除该频道及其自定义信源映射（已生成的历史视频目录保留在磁盘上）。",
    confirmLabel: "删除频道",
    destructive: true,
  });
  if (!ok) return;
  const res = await api("channels/" + encodeURIComponent(targetId), "DELETE", undefined, null);
  channels = res.channels || channels;
  if (currentChannel === targetId) {
    sourcesChannel = "ai";
    await switchChannel("ai");
  } else {
    paintChannelSwitch();
    await loadSourcesPanel("ai");
  }
  notice(`已删除自定义频道「${targetId}」`);
});

$("runtime-form").addEventListener("input", refreshDirtyBar);
$("runtime-form").addEventListener("change", refreshDirtyBar);

$("env-refresh-btn").onclick = attempt(async () => {
  if (!(await guardUnsavedSettings())) return;
  const btn = $("env-refresh-btn");
  btn.disabled = true;
  btn.classList.add("spinning");
  try {
    await loadEnvironmentView();
    notice("已刷新环境与配置状态");
  } finally {
    btn.disabled = false;
    btn.classList.remove("spinning");
  }
});

$("rt-test-magpie").onclick = attempt(async () => {
  const btn = $("rt-test-magpie");
  const statusEl = $("rt-magpie-status");
  const provider = $("rt-provider").value;
  const baseUrl = $("rt-base-url").value.trim().replace(/\/+$/, "");
  const apiKey = $("rt-api-key").value.trim();
  const model = $("rt-model").value.trim();
  const prevText = btn.textContent;
  btn.disabled = true;
  btn.textContent = "测试中…";
  statusEl.className = "field-hint";
  statusEl.textContent = "正在测试连通并拉取模型列表…";
  try {
    const body = {
      provider,
      ...(baseUrl ? { base_url: baseUrl } : {}),
      ...(apiKey ? { api_key: apiKey } : {}),
      ...(model ? { model } : {}),
    };
    const res = await api("settings/llm/test", "POST", body);
    if (!res.ok) {
      statusEl.className = "field-hint is-error";
      statusEl.textContent = "连接失败：" + res.error;
      return;
    }
    const listEl = $("rt-model-list");
    const selEl = $("rt-model-select");
    listEl.replaceChildren();
    selEl.replaceChildren();
    const promptOpt = document.createElement("option");
    promptOpt.value = "";
    promptOpt.textContent = `从 ${res.models.length} 个可用模型中选择…`;
    selEl.append(promptOpt);
    let matched = false;
    for (const m of res.models) {
      const opt = document.createElement("option");
      opt.value = m.id;
      opt.label = m.label;
      listEl.append(opt);
      const selOpt = document.createElement("option");
      selOpt.value = m.id;
      selOpt.textContent = m.label && m.label !== m.id ? `${m.label} (${m.id})` : m.id;
      if (m.id === model) {
        selOpt.selected = true;
        matched = true;
      }
      selEl.append(selOpt);
    }
    if (!matched) promptOpt.selected = true;
    selEl.hidden = res.models.length === 0;
    if (res.model_available === false) {
      statusEl.className = "field-hint is-warn";
      statusEl.textContent = `连通正常（${res.provider} · 共 ${res.models.length} 个模型），但当前模型「${res.checked_model}」不在返回列表中，请核对或从下方选择`;
    } else {
      statusEl.className = "field-hint is-ok";
      statusEl.textContent = `连通正常（${res.provider}），模型「${res.checked_model}」可用（共获取到 ${res.models.length} 个模型）`;
    }
  } catch (err) {
    statusEl.className = "field-hint is-error";
    statusEl.textContent = `连接失败：${err?.message || String(err)}`;
    throw err;
  } finally {
    btn.disabled = false;
    btn.textContent = prevText;
  }
});

$("rt-model-select").onchange = () => {
  const val = $("rt-model-select").value;
  if (!val) return;
  $("rt-model").value = val;
  refreshDirtyBar();
};

$("runtime-form").onsubmit = attempt(async (event) => {
  event.preventDefault();
  const payload = readRuntimePayload();
  const reqBody = {};
  if (runtimeBaselineObj) {
    for (const [key, val] of Object.entries(payload)) {
      if (runtimeBaselineObj[key] !== val) {
        reqBody[key] = val;
      }
    }
  } else {
    Object.assign(reqBody, payload);
  }
  if ("llm_provider" in reqBody) {
    reqBody.llm_base_url = payload.llm_base_url;
    reqBody.llm_model = payload.llm_model;
  }
  for (const secKey of ["llm_api_key", "tts_api_key", "x_bearer_token", "twitterapi_io_key"]) {
    if (!reqBody[secKey]) delete reqBody[secKey];
  }
  for (const clrKey of ["clear_llm_api_key", "clear_tts_api_key", "clear_x_bearer_token", "clear_twitterapi_io_key"]) {
    if (!reqBody[clrKey]) delete reqBody[clrKey];
  }

  function failField(tab, el, message) {
    selectEnvTab(tab);
    el?.focus?.();
    throw Error(message);
  }

  if ("llm_base_url" in reqBody && !/^https?:\/\/\S+$/i.test(reqBody.llm_base_url)) {
    failField("llm", $("rt-base-url"), "请填写有效的 HTTP/HTTPS API 网关地址");
  }
  if ("llm_model" in reqBody && !reqBody.llm_model) {
    failField("llm", $("rt-model"), "请填写写稿模型名称");
  }
  if (
    "llm_max_tokens" in reqBody &&
    (!Number.isInteger(reqBody.llm_max_tokens) ||
      reqBody.llm_max_tokens < 1024 ||
      reqBody.llm_max_tokens > 32768)
  ) {
    failField("llm", $("rt-max-tokens"), "最大 Token 数须为 1024 至 32768 之间的整数");
  }
  if ("tts_base_url" in reqBody && reqBody.tts_base_url && !/^https?:\/\/\S+$/i.test(reqBody.tts_base_url)) {
    failField("models", $("rt-tts-base-url"), "TTS 接口地址须以 http:// 或 https:// 开头");
  }
  if ("hf_endpoint" in reqBody && reqBody.hf_endpoint && !/^https?:\/\/\S+$/i.test(reqBody.hf_endpoint)) {
    failField("models", $("rt-hf-endpoint"), "HuggingFace 镜像地址须以 http:// 或 https:// 开头");
  }
  if (
    "vt_quality" in reqBody &&
    (!Number.isInteger(reqBody.vt_quality) ||
      reqBody.vt_quality < 30 ||
      reqBody.vt_quality > 100)
  ) {
    failField("system", $("rt-vt-quality"), "VideoToolbox 画质参数须为 30 至 100 之间的整数");
  }
  if (
    "capture_timeout_ms" in reqBody &&
    (!Number.isInteger(reqBody.capture_timeout_ms) ||
      reqBody.capture_timeout_ms < 3000 ||
      reqBody.capture_timeout_ms > 120000)
  ) {
    failField("system", $("rt-capture-timeout"), "截图超时须为 3000 至 120000 毫秒之间的整数");
  }
  if (
    "worker_idle_seconds" in reqBody &&
    (!Number.isInteger(reqBody.worker_idle_seconds) ||
      reqBody.worker_idle_seconds < 0 ||
      reqBody.worker_idle_seconds > 3600)
  ) {
    failField("system", $("rt-worker-idle"), "后台 Worker 空闲保活须为 0 至 3600 之间的整数秒");
  }

  if (Object.keys(reqBody).length === 0) {
    setRuntimeBaseline(payload);
    refreshDirtyBar();
    notice("当前没有需要保存的更改");
    return;
  }

  const saveBtn = $("rt-save-btn");
  const dirtySaveBtn = $("dirty-save");
  saveBtn.disabled = true;
  if (dirtySaveBtn) dirtySaveBtn.disabled = true;
  try {
    const updated = await api("settings/runtime", "PUT", reqBody);
    applyRuntimeForm(updated);
    setRuntimeBaseline(readRuntimePayload());
    refreshDirtyBar();
    await refreshEnvCardsOnly();
    const modelsData = await api("models/status").catch(() => null);
    if (modelsData) renderLocalModels(modelsData);
    notice(
      updated.restart_required
        ? "配置已写入 .env（更改输出/缓存目录需重启 ./studio-ui.sh restart 生效）"
        : "全局配置已保存并热生效",
    );
  } finally {
    saveBtn.disabled = false;
    if (dirtySaveBtn) dirtySaveBtn.disabled = false;
  }
});

$("cleanup-btn").onclick = attempt(async () => {
  const cur = activeChannel();
  const ok = await confirmAction({
    title: `确认清理「${cur.label}」旧缓存？`,
    description:
      "将为当前频道每期保留各平台最新及最近 2 个成片版本，清理旧成片、过期草稿快照与无引用配音；若全部频道空闲，还会一并清理全局临时目录并轮转大日志。",
    confirmLabel: "开始清理",
    destructive: true,
  });
  if (!ok) return;
  const btn = $("cleanup-btn");
  const labelSpan = btn.querySelector("span:last-child");
  const prevLabel = labelSpan ? labelSpan.textContent : "";
  btn.disabled = true;
  if (labelSpan) labelSpan.textContent = "清理中…";
  try {
    const res = await api("maintenance/cleanup", "POST", {
      keep_renders: 2,
      prune_audio: true,
    });
    renderDiskSummary(res.summary);
    const details = [
      `删除 ${res.removed_renders} 个旧成片`,
      `${res.removed_audio} 个无引用配音`,
    ];
    if (res.removed_snapshots) details.push(`${res.removed_snapshots} 份过期快照`);
    if (res.rotated_logs) details.push(`轮转 ${res.rotated_logs} 个日志`);
    const skipNote = res.skipped_tmp ? "（其他频道忙碌，已跳过全局临时目录）" : "";
    notice(`清理完成：${details.join("、")}，释放 ${res.freed_human}${skipNote}`);
  } finally {
    btn.disabled = false;
    if (labelSpan) labelSpan.textContent = prevLabel;
  }
});

/* ===== Edition Picker Drawer ===== */
function chooseEdition() {
  const listEl = $("edition-list");
  listEl.replaceChildren();
  for (const e of library) {
    const item = node("button", "edition-choice", dateLabel(e.date));
    item.type = "button";
    item.append(
      node(
        "span",
        "",
        edition?.id === e.id ? "当前期号" : e.id.split("_")[1].slice(0, 6),
      ),
    );
    item.onclick = attempt(async () => {
      await reload(e.id);
      closeOverlay("edition-dialog");
    });
    listEl.append(item);
  }
  $("day").value = shanghaiToday();
  $("load-form").querySelector("button").disabled = pending;
  openOverlay("edition-dialog");
}

$("editions").onclick = chooseEdition;
$("empty-start").onclick = chooseEdition;
$("load-form").onsubmit = attempt(async (e) => {
  e.preventDefault();
  const day = $("day").value;
  if (!day) return;
  closeOverlay("edition-dialog");
  await launch("prepare", day);
});

/* ===== Spotlight Command Palette (⌘K) ===== */
let cmdIndex = 0;
let cmdFiltered = [];

function buildCommandItems() {
  const items = [
    {
      id: "nav-film",
      title: "出片与发布",
      subtitle: "预览 B 站 / YouTube / 抖音成片与发布文案",
      cat: "导航",
      ico: "film",
      run: () => navigateToView("film"),
    },
    {
      id: "nav-edit",
      title: "稿件审阅台",
      subtitle: "编辑中英文口播稿、试听配音与核对原文截图",
      cat: "导航",
      ico: "file-text",
      run: () => navigateToView("edit"),
    },
    {
      id: "nav-explainer",
      title: "科普动画工坊",
      subtitle: "编辑暖白手记脚本、豆包试听、增量渲染 1080p 科普动画",
      cat: "导航",
      ico: "sparkles",
      run: () => navigateToView("explainer"),
    },
    {
      id: "nav-tasks",
      title: "任务与流水线",
      subtitle: "查看采集、配音、视频渲染与投稿队列进度",
      cat: "导航",
      ico: "activity",
      run: () => navigateToView("tasks"),
    },
    {
      id: "nav-program",
      title: "节目与视听设置",
      subtitle: "开场收尾词、英文主播音色、视觉风格与背景音",
      cat: "导航",
      ico: "sliders",
      run: () => navigateToView("program"),
    },
    {
      id: "nav-env",
      title: "环境与系统维护",
      subtitle: "依赖检测、多协议大模型、TTS 引擎、新闻源、B 站登录与清理",
      cat: "导航",
      ico: "cpu",
      run: () => navigateToView("environment"),
    },
  ];

  for (const ch of channels) {
    items.push({
      id: `ch-${ch.id}`,
      title: `切换频道 · ${ch.label}`,
      subtitle: ch.source_label,
      cat: "频道",
      ico: "layers",
      run: () => switchChannel(ch.id),
    });
  }

  items.push(
    {
      id: "act-produce",
      title: "制作成片",
      subtitle: "选择日期与平台启动三平台流水线",
      cat: "操作",
      ico: "play",
      run: () => $("start-today").click(),
    },
    {
      id: "act-edition",
      title: "切换期号 / 载入日报",
      subtitle: "浏览历史期号或按日期拉取新日报",
      cat: "操作",
      ico: "calendar",
      run: chooseEdition,
    },
    {
      id: "act-logs",
      title: "查看后台工作日志",
      subtitle: "查看任务 Worker 最近输出",
      cat: "操作",
      ico: "terminal",
      run: openLogs,
    },
    {
      id: "act-shortcuts",
      title: "查看键盘快捷键 (?)",
      subtitle: "快速浏览审稿台与全局快捷键",
      cat: "操作",
      ico: "keyboard",
      run: () => openOverlay("shortcuts-modal"),
    },
    {
      id: "act-theme",
      title: isDarkMode() ? "切换至浅色模式" : "切换至深色模式",
      subtitle: "切换控制台浅色或深色外观",
      cat: "外观",
      ico: isDarkMode() ? "sun" : "moon",
      run: () => $("theme-toggle").click(),
    },
  );

  for (const e of library.slice(0, 6)) {
    items.push({
      id: `ed-${e.id}`,
      title: `载入期号 · ${dateLabel(e.date)}`,
      subtitle: e.id,
      cat: "期号",
      ico: "calendar",
      run: () => reload(e.id),
    });
  }

  if (edition?.stories?.length) {
    edition.stories.forEach((s, idx) => {
      items.push({
        id: `st-${s.id}`,
        title: spaced(s.title),
        subtitle: `${s.section} · 第 ${number(idx + 1)} 条`,
        cat: "选题",
        ico: "align",
        run: async () => {
          await navigateToView("edit");
          choose(idx);
        },
      });
    });
  }

  return items;
}

function renderCommandPalette() {
  const q = $("cmd-input").value.trim().toLowerCase();
  $("cmd-clear").hidden = !q;
  const all = buildCommandItems();
  cmdFiltered = q
    ? all.filter((item) =>
        `${item.title} ${item.subtitle} ${item.cat}`.toLowerCase().includes(q),
      )
    : all.slice(0, 14);
  if (cmdIndex >= cmdFiltered.length) cmdIndex = 0;

  const box = $("cmd-results");
  box.replaceChildren();
  if (!cmdFiltered.length) {
    box.append(node("p", "no-results", "未找到匹配的页面、频道、选题或快捷操作"));
    return;
  }

  cmdFiltered.forEach((item, idx) => {
    const row = node("button", "cmd-item" + (idx === cmdIndex ? " active" : ""));
    row.type = "button";
    const left = node("div", "cmd-item-left");
    const icoWrap = node("span", "cmd-item-ico");
    icoWrap.innerHTML = icon(item.ico);
    const copy = node("div", "cmd-item-copy");
    copy.append(node("strong", "", item.title), node("span", "", item.subtitle));
    left.append(icoWrap, copy);

    const right = node("div", "cmd-item-right");
    right.append(node("span", "cmd-cat", item.cat));
    if (idx === cmdIndex) right.append(node("span", "", "↵"));

    row.append(left, right);
    row.onmouseenter = () => {
      if (cmdIndex === idx) return;
      cmdIndex = idx;
      Array.from(box.children).forEach((el, cIdx) => {
        el.classList.toggle("active", cIdx === cmdIndex);
      });
    };
    row.onclick = attempt(async () => {
      closeOverlay("command-palette");
      await item.run();
    });
    box.append(row);
  });
}

function openCommandPalette() {
  cmdIndex = 0;
  $("cmd-input").value = "";
  openOverlay("command-palette");
  renderCommandPalette();
  requestAnimationFrame(() => $("cmd-input").focus());
}

$("cmd-trigger").onclick = openCommandPalette;
$("sidebar-cmd-btn").onclick = openCommandPalette;
$("cmd-clear").onclick = () => {
  $("cmd-input").value = "";
  cmdIndex = 0;
  renderCommandPalette();
  $("cmd-input").focus();
};
$("cmd-input").oninput = () => {
  cmdIndex = 0;
  renderCommandPalette();
};
$("cmd-input").onkeydown = (e) => {
  if (!cmdFiltered.length) return;
  if (e.key === "ArrowDown") {
    e.preventDefault();
    cmdIndex = (cmdIndex + 1) % cmdFiltered.length;
    renderCommandPalette();
  } else if (e.key === "ArrowUp") {
    e.preventDefault();
    cmdIndex = (cmdIndex - 1 + cmdFiltered.length) % cmdFiltered.length;
    renderCommandPalette();
  } else if (e.key === "Enter") {
    e.preventDefault();
    const chosen = cmdFiltered[cmdIndex];
    if (chosen) {
      closeOverlay("command-palette");
      attempt(() => chosen.run())();
    }
  }
};
$("command-palette").addEventListener("click", (e) => {
  if (e.target === $("command-palette")) closeOverlay("command-palette");
});

/* ===== Keyboard Shortcuts & Hash Navigation ===== */
let suppressHashChange = false;
window.addEventListener("hashchange", () => {
  if (suppressHashChange) return;
  const parsed = parseHashMode();
  if (parsed.taskId) selectedTask = parsed.taskId;
  if (parsed.mode !== mode) {
    void (async () => {
      if (!(await guardUnsavedSettings())) {
        suppressHashChange = true;
        location.hash = mode === "film" ? "#/" : `#/${mode}`;
        requestAnimationFrame(() => {
          suppressHashChange = false;
        });
        return;
      }
      await flushPublishDescSave();
      setMode(parsed.mode);
      if (parsed.mode === "explainer") attempt(() => mountExplainerView({ notice, copyText }))();
      if (parsed.mode === "tasks") attempt(syncTasks)();
      if (parsed.mode === "program") attempt(loadProgramView)();
      if (parsed.mode === "environment") attempt(loadEnvironmentView)();
    })();
  }
});

window.addEventListener("beforeunload", (e) => {
  if (isProgramDirty() || isRuntimeDirty()) {
    e.preventDefault();
    e.returnValue = "";
  }
});

document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    if (isOverlayOpen("command-palette")) closeOverlay("command-palette");
    else openCommandPalette();
    return;
  }
  if (e.key === "Escape") {
    if (closeTopmostOverlay()) e.preventDefault();
    return;
  }
  if (e.key === "Tab" && hasAnyOverlayOpen()) {
    const container = topmostOpenOverlayEl();
    if (container) {
      const focusables = Array.from(
        container.querySelectorAll(
          'button:not([disabled]), [href], input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((el) => el.offsetParent !== null || el.getClientRects().length > 0);
      if (focusables.length) {
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (
          e.shiftKey &&
          (document.activeElement === first || !container.contains(document.activeElement))
        ) {
          e.preventDefault();
          last.focus();
        } else if (
          !e.shiftKey &&
          (document.activeElement === last || !container.contains(document.activeElement))
        ) {
          e.preventDefault();
          first.focus();
        }
      }
    }
    return;
  }
  if (hasAnyOverlayOpen()) return;
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
    if (mode === "edit" && story() && draftFor(story())) {
      e.preventDefault();
      attempt(saveCurrentStory)();
    } else if (isProgramDirty()) {
      e.preventDefault();
      $("program-form").requestSubmit();
    } else if (mode === "environment" && activeEnvTab === "sources" && isSourcesDirty()) {
      e.preventDefault();
      attempt(saveSourcesPanel)();
    } else if (isRuntimeDirty()) {
      e.preventDefault();
      $("runtime-form").requestSubmit();
    } else if (isSourcesDirty()) {
      e.preventDefault();
      attempt(saveSourcesPanel)();
    }
    return;
  }
  const tag = document.activeElement?.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
  if (e.key === "?" || (e.key === "/" && e.shiftKey)) {
    e.preventDefault();
    openOverlay("shortcuts-modal");
    return;
  }
  if (mode === "edit" && edition) {
    if (e.key === "[" && selected > 0) {
      e.preventDefault();
      choose(selected - 1);
    } else if (e.key === "]" && selected < edition.stories.length - 1) {
      e.preventDefault();
      choose(selected + 1);
    } else if (e.code === "Space" && tag !== "BUTTON" && !$("listen").disabled) {
      e.preventDefault();
      $("listen").click();
    }
  }
});

/* ===== Boot ===== */
attempt(async () => {
  let state = await api("library");
  channels = state.channels || [];
  channelActive = state.channel_active || {};
  const saved = (() => {
    try {
      return localStorage.getItem("newsvideostudio.channel.v1") || "";
    } catch {
      return "";
    }
  })();
  if (
    !urlChannel &&
    state.default_channel === "ai" &&
    saved &&
    saved !== state.channel &&
    channels.some((c) => c.id === saved)
  ) {
    currentChannel = saved;
    state = await api("library");
    channelActive = state.channel_active || channelActive;
  } else {
    currentChannel = state.channel || state.default_channel || "ai";
  }
  try {
    localStorage.setItem("newsvideostudio.channel.v1", currentChannel);
  } catch {}
  library = state.editions;
  targets = state.targets;
  paintChannelSwitch();
  buildTargetChoices();
  bootDone = true;
  $("boot-skeleton").hidden = true;
  syncUrlChannel();

  if (library.length) {
    await reload(library[0].id);
  } else {
    clearEmptyEdition();
    setMode(mode);
  }

  if (mode === "explainer") await mountExplainerView({ notice, copyText });
  if (mode === "program") await loadProgramView();
  else if (mode === "environment") {
    await loadEnvironmentView();
    refreshSpeechRate();
  } else {
    refreshEnvCardsOnly();
    refreshSpeechRate();
  }

  refreshControls();
  await syncTasks();
  let pollTimer = null;
  function schedulePoll(delayMs) {
    clearTimeout(pollTimer);
    pollTimer = setTimeout(poll, delayMs);
  }
  async function poll() {
    if (document.hidden) {
      pollTimer = null;
      return;
    }
    try {
      await syncTasks();
    } catch {
      if (mode === "tasks") $("total-tasks").textContent = "连接中断，正在重连";
    }
    if (!document.hidden) {
      schedulePoll(tasks.some(live) || mode === "tasks" ? 1100 : 3500);
    }
  }
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      clearTimeout(pollTimer);
      void poll();
    }
  });
  schedulePoll(1100);
})();
