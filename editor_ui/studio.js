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

let library = [],
  edition = null,
  editorLang = "zh",
  previewVariant = "zh",
  selected = 0,
  proofIndex = 0,
  mode = location.hash.startsWith("#tasks") ? "tasks" : "edit",
  tasks = [],
  selectedTask = location.hash.match(/^#tasks\/([0-9a-f]{32})$/)?.[1] || null,
  taskFilter = "all",
  timer = null,
  pending = false,
  peaks = [],
  seconds = 0;

let pendingText = {};
const draftsKey = "videofactory.pending.v1";
try {
  pendingText = JSON.parse(localStorage.getItem(draftsKey) || "{}") || {};
} catch {}

const keepDrafts = () => {
  try {
    localStorage.setItem(draftsKey, JSON.stringify(pendingText));
  } catch {}
};

const story = () => edition?.stories[selected];
const variantNames = { zh: "中文版", en: "英文版", short: "中文竖屏版" };
const copyLang = () => edition?.lang || editorLang;
const languageFor = (variant) => (variant === "en" ? "en" : "zh");
const versionButtons = document.querySelectorAll("[data-variant]");
const languageButtons = document.querySelectorAll(".lang-pill");
const keyFor = (s) => edition.id + "/" + copyLang() + "/" + s.id;
const draftFor = (s) => (s ? pendingText[keyFor(s)] : null);
const maxCopyLen = () => (copyLang() === "en" ? 360 : 92);
const maxTitleLen = () => (copyLang() === "en" ? 95 : 38);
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
  $("toast").textContent = text;
  $("toast").hidden = false;
  timer = setTimeout(() => ($("toast").hidden = true), 3800);
}

async function api(path, method = "GET", body) {
  const opts = { method, headers: { "X-Editor": "studio" } };
  if (body) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const r = await fetch("/api/" + path, opts);
  if (!r.ok) {
    const error = await r.json().catch(() => ({}));
    const problem = Error(
      typeof error.detail === "string"
        ? error.detail
        : "操作失败，请检查输入后重试",
    );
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
  for (let i = 0; i < count; i++) {
    const raw = peaks.length
      ? peaks[Math.min(peaks.length - 1, Math.floor((i * peaks.length) / count))]
      : 0;
    const shaped = peaks.length ? Math.pow(Math.max(0.06, raw), 0.72) : 0.08;
    const bh = Math.max(3, shaped * (h - 6)),
      bw = Math.max(2.2, Math.min(3.2, step * 0.54));
    const played = ratio > 0 && i / count <= ratio;
    ctx.fillStyle = played
      ? "#0071e3"
      : peaks.length
        ? "rgba(0, 113, 227, 0.28)"
        : "rgba(0, 0, 0, 0.12)";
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

/* ===== Toolbar Summary & Story Sidebar ===== */
function summary() {
  const target = $("summary");
  target.replaceChildren();
  const push = (s) => {
    if (target.children.length) target.append(node("i"));
    target.append(node("span", "", s));
  };
  if (mode === "tasks") {
    push("北京时间 " + dateLabel(shanghaiToday()));
    push(tasks.filter((t) => t.state === "running").length + " 个运行中");
    push(tasks.filter((t) => t.state === "queued").length + " 个排队");
    return;
  }
  if (!edition) return;
  if (mode === "edit" && editorLang === "zh") push("中文稿用于中文横屏和中文竖屏");
  const excludedCount = edition.stories.filter((s) => s.excluded).length;
  push(
    excludedCount
      ? edition.stories.length - excludedCount + " / " + edition.stories.length + " 条播报"
      : edition.stories.length + " 条选题",
  );
  push(new Set(edition.stories.map((s) => s.section)).size + " 个栏目");
}

function list() {
  const target = $("story-list"),
    q = $("search").value.trim().toLocaleLowerCase();
  target.replaceChildren();
  let section = "";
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
    item.setAttribute("aria-current", String(i === selected));
    const titleEl = node("span", "topic-title", spaced(s.title));
    titleEl.title = spaced(s.title);
    item.append(node("span", "num", number(i + 1)), titleEl);
    if (s.excluded) {
      item.append(node("span", "skip-badge", "已跳过"));
    } else if (s.audio) {
      const dot = node("i", "topic-dot");
      dot.title = "配音就绪";
      item.append(dot);
    }
    item.onclick = () => choose(i);
    target.append(item);
  });
  if (!target.children.length)
    target.append(node("p", "no-results", "没有匹配的选题"));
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
  const busy = pending || loadingEdition;
  $("start-today").disabled = busy;
  $("workspace").setAttribute("aria-busy", String(loadingEdition));
  $("film-panel").setAttribute("aria-busy", String(loadingEdition));
  for (const button of [...versionButtons, ...languageButtons]) button.disabled = pending;
  for (const id of ["edit-tab", "film-tab", "tasks-tab", "editions", "jump-tasks"]) {
    $(id).disabled = pending;
  }
  $("generate-en-btn").disabled = busy;
  $("film-generate-en").disabled = busy;
  $("save").disabled = !hasScript || !dirty || busy || !canWrite || conflict;
  $("voice").disabled = !hasScript || !s || busy || !canWrite;
  $("voice-all").disabled = !hasScript || !edition || busy;
  $("export").disabled = !hasScript || !edition || busy;
  $("move-up").disabled = !hasScript || !s || busy || selected === 0;
  $("move-down").disabled =
    !hasScript || !s || busy || !edition || selected >= edition.stories.length - 1;
  $("toggle-exclude").disabled = !hasScript || !s || busy;
  $("toggle-exclude").textContent = s?.excluded ? "恢复播报" : "跳过此条";
  $("listen").disabled = !s?.audio || dirty;
  $("seek").disabled = $("listen").disabled;

  const isEn = copyLang() === "en";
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

  $("char-count").textContent =
    Array.from($("copy").value).length + " / " + maxCopyLen();
  $("headline-count").textContent =
    Array.from($("headline-input").value).length + " / " + maxTitleLen();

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
  $("sequence").textContent =
    number(i + 1) + " / " + number(edition.stories.length);
  $("headline").textContent = spaced(s.topic.replace(/[。.]$/, ""));
  $("previous").disabled = i === 0;
  $("next").disabled = i === edition.stories.length - 1;
  document.querySelector(".sidebar").classList.remove("open");
  list();
  evidence();
  refreshControls();
  if (s.audio) {
    audio.src = s.audio;
    fetch(s.audio + "?peaks=true")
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
  audio.pause();
};
$("headline-input").oninput = syncDraftFromInputs;

async function savePlanChange(patch) {
  const currentId = story()?.id;
  await withPending(async () => {
    await api("edition/" + edition.id + "/plan", "PUT", {
      ...patch,
      lang: copyLang(),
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
  document.querySelector(".sidebar").classList.toggle("open");
  document.querySelector(".sidebar").scrollIntoView({ block: "nearest" });
};
$("zoom").onclick = () => $("image-dialog").showModal();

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
      lang: copyLang(),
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

function paintLangSwitch() {
  for (const pill of languageButtons) {
    const active = pill.dataset.lang === editorLang;
    pill.classList.toggle("active", active);
    pill.setAttribute("aria-pressed", String(active));
  }
}

for (const pill of languageButtons) {
  pill.onclick = attempt(() => {
    if (edition) return reload(edition.id, true, "edit", pill.dataset.lang);
  });
}

let editionRequest = 0;
let loadingEdition = false;
async function reload(eid, retain = false, nextMode = mode, variant = nextMode === "film" ? previewVariant : editorLang) {
  const request = ++editionRequest;
  loadingEdition = true;
  refreshControls();
  try {
    const result = await api("edition/" + eid + "?lang=" + variant);
    if (request !== editionRequest) return;
    if (!retain) {
      selected = 0;
      $("search").value = "";
    }
    if (nextMode === "edit") editorLang = languageFor(variant);
    if (nextMode === "film" && (mode !== "film" || previewVariant !== variant)) {
      previewVariant = variant;
      descMode = variant === "short" ? "short" : "long";
      $("title-style-hint").value = "";
    }
    edition = result;
    paintLangSwitch();
    $("count").textContent = edition.stories.length;
    if (nextMode === "edit" && edition.stories.length) {
      choose(Math.min(selected, edition.stories.length - 1));
    }
    setMode(nextMode);
  } finally {
    if (request === editionRequest) {
      loadingEdition = false;
      refreshControls();
    }
  }
}

/* ===== Active Chapter Highlight in Film Mode ===== */
function highlightActiveChapter() {
  const chapters = edition?.film?.chapters;
  if (!chapters?.length || mode !== "film") return;
  const t = video.currentTime || 0;
  let activeIdx = 0;
  for (let i = 0; i < chapters.length; i++) {
    if (t >= chapters[i].start - 0.15) activeIdx = i;
  }
  const nodes = $("chapters").children;
  for (let i = 0; i < nodes.length; i++) {
    nodes[i].classList.toggle("active", i === activeIdx);
  }
}
video.addEventListener("timeupdate", highlightActiveChapter);

/* ===== Navigation Modes ===== */
function setMode(next) {
  mode = next;
  $("page-title").textContent =
    { edit: "AI 新闻编辑室", film: "成片预览", tasks: "制作任务中心" }[mode];
  $("lang-switch").hidden = mode !== "edit" || !edition;
  $("open-logs").hidden = mode !== "tasks";
  $("date-label").textContent = edition ? dateLabel(edition.date) : "选择期号";

  history.replaceState(
    null,
    "",
    mode === "tasks"
      ? "#tasks" + (selectedTask ? "/" + selectedTask : "")
      : location.pathname,
  );
  summary();

  const missingScript = edition?.has_script === false;
  $("tasks-panel").hidden = mode !== "tasks";
  $("en-missing-panel").hidden = mode !== "edit" || !missingScript;
  $("workspace").hidden = !edition || mode !== "edit" || missingScript;
  $("film-panel").hidden = !edition || mode !== "film";
  $("empty").hidden = Boolean(edition) || mode === "tasks";

  for (const tab of ["edit", "tasks", "film"]) {
    $(tab + "-tab").classList.toggle("active", mode === tab);
    $(tab + "-tab").setAttribute("aria-pressed", String(mode === tab));
  }

  paintTasks();
  if (mode !== "film") video.pause();
  if (mode !== "edit") audio.pause();
  if (mode === "edit") requestAnimationFrame(drawWave);
  if (mode === "film" && edition) renderFilms();
}

function filmStatus(variant, info) {
  if (!info.has_script) return ["待生成稿件", ""];
  if (!info.film) return ["待合成", ""];
  if (!info.film.current) return ["稿件已更新", "dirty"];
  const draftPrefix = edition.id + "/" + languageFor(variant) + "/";
  if (Object.keys(pendingText).some((key) => key.startsWith(draftPrefix))) {
    return ["有未保存改动", "dirty"];
  }
  return ["可下载", "ready"];
}

function renderFilms() {
  for (const button of versionButtons) {
    const variant = button.dataset.variant;
    const info = edition.films[variant];
    const film = info.film;
    button.setAttribute("aria-pressed", String(variant === previewVariant));
    const thumb = button.querySelector("img");
    if (film?.cover && thumb.getAttribute("src") !== film.cover) thumb.src = film.cover;
    if (!film?.cover) thumb.removeAttribute("src");
    thumb.hidden = !film?.cover;
    button.querySelector(".version-meta").textContent =
      info.aspect + (film ? "   " + format(Math.round(film.seconds)) : "");
    const [label, status] = filmStatus(variant, info);
    const statusEl = button.querySelector(".version-status");
    statusEl.textContent = label;
    statusEl.className = "version-status " + status;
  }

  const { film, has_script: hasScript } = edition.films[previewVariant];
  const variantName = variantNames[previewVariant];
  const stale = film && filmStatus(previewVariant, edition.films[previewVariant])[1] === "dirty";
  $("film-name").textContent = variantName;
  $("film-status").hidden = !film;
  $("film-status").textContent = stale ? "上一版成片" : "当前稿件成片";
  $("film-status").className = "status-pill " + (stale ? "dirty" : "ready");
  $("video-stage").classList.toggle("portrait", previewVariant === "short");
  $("video-stage").hidden = !film;
  $("film-empty").hidden = Boolean(film);
  $("film-empty").textContent = hasScript ? "该版本尚未合成" : "先生成英文稿，再合成英文版";
  $("download").hidden = !film;
  $("download-srt").hidden = !film;
  $("export").hidden = !hasScript;
  $("export").innerHTML = icon("clap") + (film ? "重新合成" : "合成" + variantName);
  $("film-generate-en").hidden = hasScript || previewVariant !== "en";
  $("film-publish").hidden = !hasScript;
  $("title-style-hint").placeholder = previewVariant === "en" ? "如：YouTube 科技解读" : "如：偏 B 站硬核";
  $("film-chapters").hidden = !film?.chapters?.length;
  $("chapters").replaceChildren();
  $("chapter-count").textContent = film?.chapters?.length ? film.chapters.length + " 章" : "";

  if (film) {
    if (video.getAttribute("src") !== film.url) {
      video.pause();
      video.src = film.url;
    }
    if (film.cover) video.poster = film.cover;
    else video.removeAttribute("poster");
    $("download").href = film.url;
    $("download-srt").href = film.url.replace("video.mp4", "captions.srt");
  } else if (video.hasAttribute("src")) {
    video.pause();
    video.removeAttribute("src");
    video.removeAttribute("poster");
    video.load();
    $("download").removeAttribute("href");
    $("download-srt").removeAttribute("href");
  }

  if (hasScript) renderPublishPack();
  for (const c of film?.chapters || []) {
    const chapter = node("button", "chapter");
    chapter.type = "button";
    chapter.append(node("span", "", format(c.start)), document.createTextNode(spaced(c.title)));
    chapter.onclick = attempt(async () => {
      video.currentTime = c.start;
      highlightActiveChapter();
      await video.play();
    });
    $("chapters").append(chapter);
  }
  highlightActiveChapter();
}

for (const button of versionButtons) {
  button.onclick = attempt(() => reload(edition.id, true, "film", button.dataset.variant));
}
$("edit-tab").onclick = attempt(() => edition ? reload(edition.id, true, "edit") : setMode("edit"));
$("film-tab").onclick = attempt(() => edition ? reload(edition.id, true, "film") : setMode("film"));
$("generate-en-btn").onclick = attempt(() => launch("translate"));
$("film-generate-en").onclick = $("generate-en-btn").onclick;

/* ===== Publish Title Generator ===== */
async function copyText(text, label = "已复制到剪贴板") {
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
  notice(label);
}

function safeFileName(title, fallback = "AI新闻") {
  const cleaned = (title || "")
    .replace(/[\\/:*?"<>|]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned || fallback;
}

let descMode = "long";

function currentDescription(pack) {
  if (!pack) return "";
  return descMode === "short"
    ? pack.description_short || pack.summary || ""
    : pack.description_long || pack.summary || pack.description_short || "";
}

function renderDescriptionBox() {
  const pack = edition?.publish;
  const text = currentDescription(pack);
  $("publish-desc").value = text;
  $("desc-count").textContent = Array.from(text).length + " 字";
  document.querySelectorAll(".desc-tab").forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.descTab === descMode);
  });
}

document.querySelectorAll(".desc-tab").forEach((tab) => {
  tab.onclick = () => {
    descMode = tab.dataset.descTab;
    renderDescriptionBox();
  };
});

function renderPublishPack() {
  const pack = edition?.publish;
  const hasTitles = Boolean(pack?.titles?.length);
  $("titles-empty").hidden = hasTitles;
  $("titles-content").hidden = !hasTitles;
  $("copy-desc-btn").hidden = !hasTitles;
  $("gen-titles-btn").innerHTML =
    icon("sparkles") + (hasTitles ? "换一批标题与简介" : "生成标题与简介");
  $("publish-hint").textContent = hasTitles
    ? `${pack.titles.length} 个候选标题 + 双版本简介 · 点击可设为本期主标题`
    : "一键生成 5 个标题 + 双版本简介";

  const defaultName = copyLang() === "en" ? "AI_Daily_Briefing" : "AI新闻";
  const suffix = previewVariant === "short" ? "-中文竖屏版" : "";
  if (!hasTitles) {
    const defName = defaultName + suffix;
    $("download").download = defName + ".mp4";
    $("download-srt").download = defName + ".srt";
    return;
  }

  const activeTitle = pack.selected || pack.titles[0].title;
  const baseName = safeFileName(activeTitle, defaultName) + suffix;
  $("download").download = baseName + ".mp4";
  $("download-srt").download = baseName + ".srt";

  const listEl = $("title-options");
  listEl.replaceChildren();
  for (const opt of pack.titles) {
    const isSelected = opt.title === activeTitle;
    const row = node("div", "title-option" + (isSelected ? " selected" : ""));
    row.setAttribute("role", "button");
    row.tabIndex = 0;

    const body = node("div", "title-option-body");
    body.append(node("span", "title-option-text", opt.title));
    if (opt.reason) body.append(node("span", "title-option-reason", opt.reason));

    const copyBtn = node("button", "btn secondary compact");
    copyBtn.type = "button";
    copyBtn.innerHTML = icon("copy") + "复制";
    copyBtn.onclick = attempt(async (e) => {
      e.stopPropagation();
      await copyText(opt.title, "已复制标题");
    });

    const pick = attempt(async () => {
      edition.publish = await api("edition/" + edition.id + "/titles", "PUT", {
        selected: opt.title,
        lang: copyLang(),
      });
      renderPublishPack();
      notice("已设为本期主标题（下载文件名已同步）");
    });
    row.onclick = pick;
    row.onkeydown = (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        pick();
      }
    };

    row.append(node("span", "title-style-chip", opt.style), body, copyBtn);
    listEl.append(row);
  }

  renderDescriptionBox();
  const tagsBox = $("publish-tags");
  tagsBox.replaceChildren();
  for (const tag of pack.tags || []) {
    const chipBtn = node("button", "tag-chip", "#" + tag);
    chipBtn.type = "button";
    chipBtn.onclick = attempt(() => copyText("#" + tag, "已复制 #" + tag));
    tagsBox.append(chipBtn);
  }
}

$("publish-desc").oninput = () => {
  $("desc-count").textContent = Array.from($("publish-desc").value).length + " 字";
};

$("publish-desc").onchange = attempt(async () => {
  if (!edition?.publish) return;
  const val = $("publish-desc").value.trim();
  const patch =
    descMode === "short"
      ? { description_short: val, lang: copyLang() }
      : { description_long: val, lang: copyLang() };
  edition.publish = await api("edition/" + edition.id + "/titles", "PUT", patch);
  renderDescriptionBox();
  notice("简介修改已保存");
});

$("copy-summary-only").onclick = attempt(async () => {
  const val = $("publish-desc").value.trim();
  if (!val) return;
  await copyText(val, descMode === "short" ? "已复制精简版简介" : "已复制详细版简介");
});

$("gen-titles-btn").onclick = attempt(async () => {
  if (!edition) return;
  const btn = $("gen-titles-btn");
  const hadTitles = Boolean(edition.publish?.titles?.length);
  btn.disabled = true;
  btn.innerHTML = '<span class="spinner"></span>正在构思标题与简介…';
  try {
    const hint = $("title-style-hint").value.trim();
    edition.publish = await api("edition/" + edition.id + "/titles", "POST", {
      refresh: hadTitles,
      style_hint: hint,
      lang: copyLang(),
    });
    renderPublishPack();
    notice(
      copyLang() === "en"
        ? "已生成 5 个英文 YouTube 标题与简介"
        : "已生成 5 个发布标题与双版本简介",
    );
  } finally {
    btn.disabled = false;
    renderPublishPack();
  }
});

$("copy-tags-btn").onclick = attempt(async () => {
  const tags = edition?.publish?.tags || [];
  if (!tags.length) return;
  await copyText(tags.map((t) => "#" + t).join(" "), "已复制全部话题标签");
});

$("copy-desc-btn").onclick = attempt(async () => {
  const pack = edition?.publish;
  if (!pack) return;
  const lines = [];
  if (pack.selected) lines.push(pack.selected, "");
  const desc = $("publish-desc").value.trim() || currentDescription(pack);
  if (desc) lines.push(desc, "");
  const chapters = edition?.film?.chapters || [];
  if (descMode === "long" && chapters.length) {
    lines.push(copyLang() === "en" ? "Chapters:" : "【章节时间轴】");
    for (const c of chapters) {
      lines.push(
        `${format(c.start)} ${copyLang() === "en" ? c.title : spaced(c.title)}`,
      );
    }
    lines.push("");
  }
  if (pack.tags?.length) {
    lines.push(pack.tags.map((t) => "#" + t).join(" "));
  }
  await copyText(
    lines.join("\n").trim(),
    descMode === "short" ? "已复制短视频发布文案（标题+精简简介+标签）" : "已复制完整发布文案（含章节时间轴）",
  );
});

/* ===== Editorial operations ===== */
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
  daily: "每日完整流水线",
  prepare: "准备审稿素材",
  translate: "生成英文版稿件",
  render: "合成整期",
  voice: "单条重新配音",
  voice_all: "批量补齐配音",
};
const stepNames = {
  collect: "采集日报",
  write: "撰写口播稿",
  evidence: "抓取证据截图",
  voice: "生成配音",
  render: "合成画面与字幕",
  verify: "校验成片",
};
const states = {
  pending: "待执行",
  queued: "排队中",
  running: "进行中",
  done: "已完成",
  failed: "失败",
  cancelled: "已取消",
};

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
    .map(([k]) => stepNames[k])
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
function paintTasks(force = false) {
  const active = tasks.filter(live),
    running = active.find((t) => t.state === "running") || active[0];
  $("active-count").textContent = active.length;
  $("active-count").hidden = !active.length;

  const latestFailure = !running && tasks[0]?.state === "failed";
  $("job-line").hidden = (!running && !latestFailure) || mode === "tasks";
  $("job-line").querySelector(".spinner").hidden = Boolean(latestFailure);
  $("job-text").textContent = running
    ? (kindNames[running.kind] || running.kind) +
      " · " +
      stageLabel(running) +
      " · " +
      progressOf(running)
    : latestFailure
      ? "最近的任务执行失败，请前往任务中心查看原因并重试。"
      : "";

  if (mode !== "tasks") return;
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
    const langSuffix = item.lang === "all" ? " · 三个版本" : item.lang === "short" ? " · 中文竖屏" : item.lang === "en" ? " [EN]" : "";
    head.append(node("strong", "", (kindNames[item.kind] || item.kind) + langSuffix), chip(item.state));
    const meta = node(
      "span",
      "task-row-meta",
      item.day +
        " · " +
        clock(item.created) +
        (positions.has(item.id)
          ? " · 队列第 " + positions.get(item.id) + " 位"
          : "") +
        (item.story ? " · " + item.story : "") +
        (item.aspect ? " · " + item.aspect : ""),
    );
    b.append(head, meta);
    b.onclick = () => {
      selectedTask = item.id;
      history.replaceState(null, "", "#tasks/" + item.id);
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
          : "点击右上角「开始今日流水线」，从当期日报自动生成完整 MP4。",
      ),
    );
    return;
  }

  const heading = node("div", "task-heading");
  const taskLangSuffix = task.lang === "en" ? " [EN]" : "";
  heading.append(
    node("h2", "", (kindNames[task.kind] || task.kind) + taskLangSuffix),
    chip(task.state),
  );
  detail.append(heading);

  const sub = node("div", "task-sub");
  const subParts = [task.day + " 期"];
  if (task.lang === "en") subParts.push("English");
  if (task.aspect) subParts.push(task.aspect);
  if (task.story) subParts.push(task.story);
  subParts.push("创建于 " + timestamp(task.created));
  if (task.finished) subParts.push("结束于 " + clock(task.finished));
  else if (task.started) subParts.push("开始于 " + clock(task.started));
  if (task.started && task.finished) {
    const elapsed = Math.max(
      0,
      Math.round((Date.parse(task.finished) - Date.parse(task.started)) / 1000),
    );
    subParts.push(
      "用时 " +
        (elapsed >= 60 ? Math.floor(elapsed / 60) + " 分 " : "") +
        (elapsed % 60) +
        " 秒",
    );
  }
  subParts.forEach((part, idx) => {
    if (idx) sub.append(node("span", "", "·"));
    sub.append(node("span", "", part));
  });
  detail.append(sub);

  const steps = Object.entries(task.steps);
  const line = node("div", "flow-caption");
  line.append(
    node("strong", "", "执行进度"),
    node("span", "", progressOf(task)),
  );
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
    copy.append(node("strong", "", stepNames[name]));
    const unit = ["voice", "render"].includes(name) ? " 段" : " 条";
    const extra = [
      s.note,
      s.reused ? "复用 " + s.reused + unit : "",
      s.total != null ? (s.done || 0) + " / " + s.total + unit : "",
      !s.note && s.total == null && name === "verify" && s.state === "done"
        ? "音画时长与章节起点校验通过"
        : "",
    ].filter(Boolean);
    if (extra.length) copy.append(node("small", "", extra.join(" · ")));
    row.append(marker, copy, node("span", "step-state", states[s.state]));
    timeline.append(row);
  }
  detail.append(timeline);

  if (task.error) detail.append(node("p", "task-error", task.error));
  if (task.error_detail)
    detail.append(node("pre", "task-error-detail", task.error_detail));

  const actions = node("div", "task-actions");
  const films = task.result?.films || (task.result?.film ? { [task.result.lang || "zh"]: task.result } : {});
  for (const variant of Object.keys(films)) {
    actions.append(
      button(
        "预览" + variantNames[variant],
        async () => {
          await reload(task.result.edition, task.result.edition === edition?.id, "film", variant);
        },
        "primary",
      ),
    );
  }
  if (task.result?.audio) {
    const a = node("audio");
    a.controls = true;
    a.src = task.result.audio;
    actions.append(a);
  }
  if (task.result?.edition)
    actions.append(
      button("打开本期编辑台", async () => {
        const lang = task.result.lang === "en" || task.result.lang === "short"
          ? languageFor(task.result.lang)
          : editorLang;
        await reload(task.result.edition, false, "edit", lang);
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
          await api("tasks/" + task.id + "/cancel", "POST");
          await syncTasks();
          notice("已发送中止指令");
        },
        "danger",
      ),
    );
  }
  if (kindNames[task.kind] && ["failed", "cancelled"].includes(task.state))
    actions.append(
      button(
        "重试任务",
        async () => {
          const next = await api("tasks/" + task.id + "/retry", "POST");
          await focusTask(next);
        },
        "primary",
      ),
    );
  if (actions.children.length) detail.append(actions);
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

let pollSequence = 0;
async function syncTasks() {
  const seq = ++pollSequence;
  const next = await api("tasks");
  if (seq !== pollSequence) return;
  const completed = next.filter(
    (t) =>
      t.state === "done" &&
      tasks.some((prev) => prev.id === t.id && live(prev)),
  );
  tasks = next;
  paintTasks();
  if (completed.length) {
    const state = await api("library");
    library = state.editions;
    if (!edition && !loadingEdition && completed[0].result?.edition)
      await reload(completed[0].result.edition);
    const result = completed.find((t) => t.result?.edition === edition?.id);
    if (result && !loadingEdition && !pending && mode !== "tasks")
      await reload(edition.id, true);
    notice(kindNames[completed[0].kind] + "已完成");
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
    let payload = { kind, day, lang: "all" };
    if (kind === "translate") {
      payload = { kind: "translate", edition: edition.id, lang: "en" };
    }
    if (kind === "daily" && edition?.date === shanghaiToday() && edition?.has_script) {
      for (const s of edition.stories) await persist(s);
    }
    if (kind === "voice" || kind === "voice_all" || kind === "render") {
      const s = story(),
        id = edition.id;
      for (const row of kind === "voice" ? [s] : edition.stories)
        await persist(row);
      await reload(id, true);
      payload = {
        kind,
        edition: id,
        story: kind === "voice" ? s.id : "",
        version: edition.version,
        lang: kind === "render" ? previewVariant : copyLang(),
      };
    }
    if (kind === "daily") audio.pause();
    const task = await api("jobs", "POST", payload);
    await focusTask(task);
  });
}

const shanghaiToday = () =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Shanghai" }).format(
    new Date(),
  );

$("tasks-tab").onclick = attempt(async () => {
  editionRequest++;
  loadingEdition = false;
  refreshControls();
  setMode("tasks");
  await syncTasks();
});
$("jump-tasks").onclick = $("tasks-tab").onclick;
$("start-today").onclick = attempt(() => launch("daily"));
$("voice").onclick = attempt(() => launch("voice"));
$("voice-all").onclick = attempt(() => launch("voice_all"));
$("export").onclick = attempt(() => launch("render"));

/* ===== Logs Modal ===== */
async function loadLogs() {
  const data = await api("tasks/logs?lines=120");
  $("worker-logs").textContent = data.logs || "暂无工作日志";
  $("worker-logs").scrollTop = $("worker-logs").scrollHeight;
}
async function openLogs() {
  await loadLogs();
  $("logs-dialog").showModal();
}
$("open-logs").onclick = attempt(openLogs);
$("refresh-logs").onclick = attempt(loadLogs);

/* ===== Program Settings Modal ===== */
const turnPreview = new Audio();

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
  pill.onclick = () => selectSpeed(pill.dataset.speed);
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
  pill.onclick = () => selectEnVoice(pill.dataset.enVoice);
});

$("program-button").onclick = attempt(async () => {
  const settings = await api("program");
  $("program-opening").value = settings.opening;
  $("program-closing").value = settings.closing;
  $("program-opening-en").value = settings.opening_en ?? "";
  $("program-closing-en").value = settings.closing_en ?? "";
  selectEnVoice(settings.en_voice || "Ryan");
  $("program-turn").checked = settings.page_turn;
  $("program-volume").value = settings.volume;
  selectSpeed(settings.speech_rate ?? 1);
  $("program-dynamic-opening").checked = Boolean(settings.dynamic_opening);
  $("program-section-cards").checked = Boolean(settings.section_cards);
  $("program-bgm").checked = Boolean(settings.bgm);
  $("program-bgm-volume").value = settings.bgm_volume ?? 12;
  updateTurnControls();
  $("program-dialog").showModal();
});

$("program-turn").onchange = updateTurnControls;
$("program-volume").oninput = updateTurnControls;
$("program-bgm").onchange = updateTurnControls;
$("program-bgm-volume").oninput = updateTurnControls;

$("program-listen").onclick = attempt(async () => {
  audio.pause();
  video.pause();
  if (!turnPreview.src) turnPreview.src = "/media/page-turn.wav";
  turnPreview.currentTime = 0;
  await turnPreview.play();
});
$("program-dialog").onclose = () => turnPreview.pause();

$("program-form").onsubmit = attempt(async (event) => {
  event.preventDefault();
  await api("program", "PUT", {
    opening: $("program-opening").value,
    closing: $("program-closing").value,
    opening_en: $("program-opening-en").value,
    closing_en: $("program-closing-en").value,
    en_voice: $("program-en-voice").value,
    language: copyLang(),
    page_turn: $("program-turn").checked,
    volume: Number($("program-volume").value),
    speech_rate: Number($("program-speed").value),
    dynamic_opening: $("program-dynamic-opening").checked,
    section_cards: $("program-section-cards").checked,
    bgm: $("program-bgm").checked,
    bgm_volume: Number($("program-bgm-volume").value),
  });
  $("program-dialog").close();
  if (edition) await reload(edition.id, true);
  notice("节目设置已保存");
});

/* ===== Environment & Maintenance Modal ===== */
function renderDiskSummary(d) {
  const box = $("disk-metrics");
  box.replaceChildren();
  const items = [
    ["可用空间", d.volume_free_human, "外部磁盘剩余"],
    ["渲染成片", d.renders_human, d.render_versions + " 个版本"],
    ["配音缓存", d.audio_human, d.audio_files + " 段语音"],
    ["运行缓存", d.cache_human, "日志 " + d.logs_human],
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
}

$("env-button").onclick = attempt(async () => {
  const [rows, rt, disk] = await Promise.all([
    api("environment"),
    api("settings/runtime"),
    api("maintenance/disk"),
  ]);
  const el = $("environment-list");
  el.replaceChildren();
  for (const row of rows) {
    const card = node("section", "env-card"),
      head = node("div", "env-card-head");
    card.title = row.hint;
    head.append(
      node("i", "env-dot" + (row.ready ? " ready" : "")),
      node("strong", "", row.label),
    );
    card.append(
      head,
      node(
        "span",
        "env-card-state" + (row.ready ? " ready" : ""),
        row.ready ? "已就绪" : row.optional ? "可选" : "待配置",
      ),
    );
    el.append(card);
  }
  $("rt-model").value = rt.magpie_model || "";
  $("rt-effort").value = rt.magpie_reasoning_effort || "low";
  $("rt-encoder").value = rt.video_encoder || "auto";
  $("rt-skip-hosts").value = rt.capture_skip_hosts || "";
  $("rt-magpie-status").textContent = rt.magpie_key_configured
    ? `当前网关：${rt.magpie_base_url}（点击「测试连通」可拉取全部可用模型）`
    : "尚未配置 MAGPIE_API_KEY";
  $("rt-hint").textContent = rt.videotoolbox_available
    ? "已检测到 Apple Silicon VideoToolbox 硬编支持"
    : "保存后写入 .env 并立即生效";
  renderDiskSummary(disk);
  $("env-dialog").showModal();
});

$("rt-test-magpie").onclick = attempt(async () => {
  $("rt-magpie-status").textContent = "正在测试连通并拉取模型列表…";
  const res = await api("settings/magpie/models");
  if (!res.ok) {
    $("rt-magpie-status").textContent = "连接失败：" + res.error;
    return;
  }
  const listEl = $("rt-model-list");
  listEl.replaceChildren();
  for (const m of res.models) {
    const opt = document.createElement("option");
    opt.value = m.id;
    opt.label = m.label;
    listEl.append(opt);
  }
  $("rt-magpie-status").textContent = `连通正常，共获取到 ${res.models.length} 个可用模型（可在上方输入框下拉选择）`;
});

$("runtime-form").onsubmit = attempt(async (event) => {
  event.preventDefault();
  await api("settings/runtime", "PUT", {
    magpie_model: $("rt-model").value.trim(),
    magpie_reasoning_effort: $("rt-effort").value,
    video_encoder: $("rt-encoder").value,
    capture_skip_hosts: $("rt-skip-hosts").value.trim(),
  });
  notice("运行参数已保存并热生效");
});

$("cleanup-btn").onclick = attempt(async () => {
  const res = await api("maintenance/cleanup", "POST", {
    keep_renders: 2,
    prune_audio: true,
  });
  renderDiskSummary(res.summary);
  notice(
    `清理完成：删除 ${res.removed_renders} 个旧成片、${res.removed_audio} 个无引用配音，释放 ${res.freed_human}`,
  );
});

/* ===== Edition Picker Modal ===== */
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
      $("edition-dialog").close();
    });
    listEl.append(item);
  }
  $("day").value = shanghaiToday();
  $("load-form").querySelector("button").disabled = pending;
  $("edition-dialog").showModal();
}

$("editions").onclick = chooseEdition;
$("empty-start").onclick = chooseEdition;
$("load-form").onsubmit = attempt(async (e) => {
  e.preventDefault();
  const day = $("day").value;
  if (!day) return;
  $("edition-dialog").close();
  await launch("prepare", day);
});

/* ===== Modal Close & Backdrop Click ===== */
document.querySelectorAll("[data-close]").forEach((btn) => {
  btn.onclick = () => btn.closest("dialog")?.close();
});

for (const d of document.querySelectorAll("dialog"))
  d.addEventListener("click", (e) => {
    if (e.target === d) {
      const b = d.getBoundingClientRect();
      if (
        e.clientX < b.left ||
        e.clientX > b.right ||
        e.clientY < b.top ||
        e.clientY > b.bottom
      )
        d.close();
    }
  });

/* ===== Keyboard Shortcuts ===== */
document.addEventListener("keydown", (e) => {
  if (document.querySelector("dialog[open]")) return;
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
    if (mode === "edit" && !loadingEdition && story() && draftFor(story())) {
      e.preventDefault();
      attempt(saveCurrentStory)();
    }
    return;
  }
  const tag = document.activeElement?.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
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
  const state = await api("library");
  library = state.editions;
  if (library.length) await reload(library[0].id);
  else {
    setMode("edit");
    refreshControls();
  }
  await syncTasks();
  async function poll() {
    try {
      await syncTasks();
    } catch {
      if (mode === "tasks") $("total-tasks").textContent = "连接中断，正在重连";
    }
    setTimeout(
      poll,
      document.hidden
        ? 4500
        : tasks.some(live) || mode === "tasks"
          ? 1100
          : 3500,
    );
  }
  setTimeout(poll, 1100);
})();
