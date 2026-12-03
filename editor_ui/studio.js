const $ = (id) => document.getElementById(id);
const paths = {
  calendar:
    '<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18"/>',
  "chevron-down": '<path d="m6 9 6 6 6-6"/>',
  "chevron-left": '<path d="m14 6-6 6 6 6"/>',
  "chevron-right": '<path d="m10 6 6 6-6 6"/>',
  clap: '<path d="M3 10h18v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 10l-1-5 17-3 1 5zM7 4l3 4m4-5 3 4"/>',
  list: '<path d="M8 6h12M8 12h12M8 18h12M3 6h.3M3 12h.3M3 18h.3"/>',
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4.5 4.5"/>',
  wave: '<path d="M2 10v4m4-8v12m4-15v18m4-15v12m4-10v8m4-6v4"/>',
  play: '<path d="m7 4 13 8-13 8z"/>',
  pause: '<path d="M7 5h3v14H7zm7 0h3v14h-3z"/>',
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
};
const icon = (name) =>
  '<svg aria-hidden="true" class="ico" viewBox="0 0 24 24">' +
  paths[name] +
  "</svg>";
document
  .querySelectorAll("[data-icon]")
  .forEach((n) => (n.innerHTML = icon(n.dataset.icon)));
const audio = $("audio"),
  video = $("film");
let library = [],
  edition = null,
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
const keyFor = (s) => edition.id + "/" + s.id;
const draftFor = (s) => pendingText[keyFor(s)];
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
  timer = setTimeout(() => ($("toast").hidden = true), 4200);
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
    weekday: "long",
    timeZone: "Asia/Shanghai",
  }).format(new Date(day + "T12:00:00+08:00"));
}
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
  $("listen-label").textContent = audio.paused ? "播放试听" : "暂停播放";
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
  const count = Math.max(12, Math.floor(w / 5)),
    step = w / count,
    ratio = seconds ? audio.currentTime / seconds : 0;
  const gradient = ctx.createLinearGradient(0, 0, w, 0);
  gradient.addColorStop(0, "#7b57d1");
  gradient.addColorStop(0.58, "#9774e8");
  gradient.addColorStop(1, "#b59cec");
  for (let i = 0; i < count; i++) {
    const amp = peaks.length
      ? peaks[
          Math.min(peaks.length - 1, Math.floor((i * peaks.length) / count))
        ]
      : 0;
    const bh = Math.max(2, amp * (h - 8)),
      bw = Math.max(2, step * 0.6);
    ctx.fillStyle = i / count < ratio ? "#4e2ba5" : gradient;
    ctx.beginPath();
    ctx.roundRect(i * step, (h - bh) / 2, bw, bh, bw / 2);
    ctx.fill();
  }
}
new ResizeObserver(drawWave).observe($("waveform"));
for (const event of ["timeupdate", "play", "pause", "ended"])
  audio.addEventListener(event, updateTime);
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
function summary() {
  const target = $("summary");
  target.replaceChildren();
  const push = (s) => {
    if (target.children.length) target.append(node("i"));
    target.append(node("span", "", s));
  };
  if (mode === "tasks") {
    push("北京时间");
    push(tasks.filter((t) => t.state === "running").length + " 个运行中");
    push(tasks.filter((t) => t.state === "queued").length + " 个排队");
    return;
  }
  if (!edition) return;
  push("何夕2077 日报");
  const excludedCount = edition.stories.filter((s) => s.excluded).length;
  push(
    excludedCount
      ? edition.stories.length - excludedCount + " / " + edition.stories.length + " 条播报"
      : edition.stories.length + " 条选题",
  );
  push(new Set(edition.stories.map((s) => s.section)).size + " 个栏目");
  if (edition.film) push("成片 " + format(Math.round(edition.film.seconds)));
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
      "topic" + (i === selected ? " selected" : "") + (s.excluded ? " excluded" : ""),
    );
    item.type = "button";
    item.setAttribute("aria-current", String(i === selected));
    item.append(
      node("span", "num", number(i + 1)),
      node("span", "", spaced(s.title)),
    );
    if (s.excluded) item.append(node("span", "skip-badge", "已跳过"));
    item.onclick = () => choose(i);
    target.append(item);
  });
  if (!target.children.length)
    target.append(node("p", "no-results", "没有匹配的选题"));
}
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
    b.setAttribute("aria-pressed", String(i === proofIndex));
    b.onclick = () => {
      proofIndex = i;
      evidence();
    };
    tabs.append(b);
  });
  const selected = items[proofIndex];
  $("source-link").href = selected.url;
  $("evidence-img").src = selected.image;
  $("full-image").src = selected.image;
}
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
  $("start-today").disabled = pending;
  $("save").disabled = !dirty || pending || !canWrite || conflict;
  $("voice").disabled = !s || pending || !canWrite;
  $("voice-all").disabled = !edition || pending;
  $("export").disabled = !edition || pending;
  $("move-up").disabled = !s || pending || selected === 0;
  $("move-down").disabled =
    !s || pending || !edition || selected >= edition.stories.length - 1;
  $("toggle-exclude").disabled = !s || pending;
  $("toggle-exclude").textContent = s?.excluded ? "恢复播报" : "跳过此条";
  $("listen").disabled = !s?.audio || dirty;
  $("seek").disabled = $("listen").disabled;
  $("voice-status").textContent = s?.excluded
    ? "已跳过播报"
    : dirty
      ? "稿件有修改"
      : s?.audio
        ? "配音就绪"
        : "等待配音";
  $("char-count").textContent = Array.from($("copy").value).length + " / 92";
  $("headline-count").textContent =
    Array.from($("headline-input").value).length + " / 38";
  $("saved").replaceChildren();
  if (s) {
    if (!dirty) {
      const x = node("span");
      x.innerHTML = icon("check");
      $("saved").append(x);
    }
    $("saved").append(dirty ? "未保存" : "已保存");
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
          seconds = audio.duration || 0;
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
    await api("edition/" + edition.id + "/plan", "PUT", patch);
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
  if (draft.title !== undefined && !draft.title.trim()) throw Error("标题不能为空");
  try {
    await api("edition/" + edition.id + "/" + s.id, "PUT", draft);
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
async function reload(eid, retain = false) {
  const result = await api("edition/" + eid);
  if (!retain) {
    selected = 0;
    $("search").value = "";
  }
  edition = result;
  $("count").textContent = edition.stories.length;
  $("date-label").textContent = dateLabel(edition.date);
  summary();
  choose(Math.min(selected, edition.stories.length - 1));
  setMode(mode);
}
function setMode(next) {
  mode = next;
  document.querySelector(".hero h1").textContent =
    mode === "tasks" ? "制作任务中心" : "AI 新闻编辑室";
  $("date-label").textContent =
    mode === "tasks"
      ? dateLabel(shanghaiToday())
      : edition
        ? dateLabel(edition.date)
        : "播报工作区";
  $("editions").hidden = mode === "tasks";
  document.querySelector(".date-line .sep").hidden = mode === "tasks";
  history.replaceState(
    null,
    "",
    mode === "tasks"
      ? "#tasks" + (selectedTask ? "/" + selectedTask : "")
      : location.pathname,
  );
  summary();
  $("tasks-panel").hidden = mode !== "tasks";
  paintTasks();
  $("tasks-tab").classList.toggle("active", mode === "tasks");
  $("export").hidden = mode === "tasks" || !edition;
  $("workspace").hidden = !edition || mode !== "edit";
  $("film-panel").hidden = !edition || mode !== "film";
  $("empty").hidden = Boolean(edition) || mode === "tasks";
  $("edit-tab").classList.toggle("active", mode === "edit");
  $("film-tab").classList.toggle("active", mode === "film");
  if (mode === "tasks") {
    video.pause();
    audio.pause();
    paintTasks();
    return;
  }
  if (mode === "edit") {
    video.pause();
    requestAnimationFrame(drawWave);
    return;
  }
  audio.pause();
  const film = edition?.film;
  if (!edition) return;
  $("film-status").textContent = film
    ? film.current && !edition.stories.some(draftFor)
      ? "当前稿件成片"
      : "上次合成的版本"
    : "本期尚未合成";
  video.hidden = !film;
  $("download").hidden = !film;
  $("chapters").replaceChildren();
  document.querySelector(".film-tools").hidden = !film;
  if (!film) {
    video.removeAttribute("src");
    video.load();
    return;
  }
  if (video.getAttribute("src") !== film.url) {
    video.src = film.url;
    video.poster = film.url.replace("video.mp4", "cover.jpg");
  }
  $("download").href = film.url;
  film.chapters.forEach((c) => {
    const b = node("button", "chapter");
    b.append(
      node("span", "", format(c.start)),
      document.createTextNode(spaced(c.title)),
    );
    b.onclick = attempt(async () => {
      video.currentTime = c.start;
      await video.play();
      video.scrollIntoView({ block: "center" });
    });
    $("chapters").append(b);
  });
}
$("edit-tab").onclick = () => setMode("edit");
$("film-tab").onclick = () => setMode("film");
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
$("save").onclick = attempt(() =>
  withPending(async () => {
    await persist(story());
    await reload(edition.id, true);
    notice("稿件已保存");
  }),
);
const kindNames = {
  daily: "每日完整流水线",
  prepare: "准备审稿素材",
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
function button(text, action) {
  const el = node("button", "btn compact", text);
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
    ? kindNames[running.kind] +
      " · " +
      stageLabel(running) +
      " · " +
      progressOf(running)
    : latestFailure
      ? "最近的任务失败，可到任务中心查看原因并重试。"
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
  const list = $("task-list"),
    detail = $("task-detail");
  list.replaceChildren();
  detail.replaceChildren();
  const waiting = tasks.filter((t) => t.state === "queued").reverse();
  const positions = new Map(waiting.map((t, index) => [t.id, index + 1]));
  for (const item of shown) {
    const b = node("button", "task-row" + (item === task ? " selected" : ""));
    b.setAttribute("aria-current", String(item === task));
    const head = node("span", "task-row-head");
    head.append(node("strong", "", kindNames[item.kind]), chip(item.state));
    const meta = node(
      "span",
      "task-row-meta",
      item.day +
        "  ·  " +
        clock(item.created) +
        (positions.has(item.id)
          ? "  ·  队列第 " + positions.get(item.id) + " 位"
          : "") +
        (item.story ? "  ·  " + item.story : ""),
    );
    b.append(head, meta);
    b.onclick = () => {
      selectedTask = item.id;
      history.replaceState(null, "", "#tasks/" + item.id);
      paintTasks();
    };
    list.append(b);
  }
  if (!task) {
    list.append(
      node("p", "no-results", tasks.length ? "此分类暂无任务" : "暂无任务记录"),
    );
    detail.append(
      node("h2", "", tasks.length ? "此分类暂无任务" : "开始今天的制作"),
      node(
        "p",
        "task-sub",
        tasks.length
          ? "选择其他分类查看已有记录。"
          : "点击「开始今日流水线」，从当期日报一路制作到可播放的 MP4。",
      ),
    );
    return;
  }
  const heading = node("div", "task-heading");
  heading.append(node("h2", "", kindNames[task.kind]), chip(task.state));
  detail.append(heading);
  detail.append(
    node(
      "p",
      "task-sub",
      task.day +
        " 期" +
        (task.story ? " · " + task.story : "") +
        " · 创建于 " +
        timestamp(task.created) +
        (task.finished
          ? " · 结束于 " + clock(task.finished)
          : task.started
            ? " · 开始于 " + clock(task.started)
            : ""),
    ),
  );
  if (task.started && task.finished) {
    const elapsed = Math.max(
      0,
      Math.round((Date.parse(task.finished) - Date.parse(task.started)) / 1000),
    );
    detail.lastElementChild.append(
      " · 用时 " +
        (elapsed >= 60 ? Math.floor(elapsed / 60) + " 分 " : "") +
        (elapsed % 60) +
        " 秒",
    );
  }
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
  if (task.result?.film) {
    const link = node("a", "btn compact", "播放本次成片");
    link.href = task.result.film;
    link.target = "_blank";
    link.rel = "noopener";
    actions.append(link);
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
    const stopBtn = button("中止任务", async () => {
      await api("tasks/" + task.id + "/cancel", "POST");
      await syncTasks();
      notice("已发送中止指令");
    });
    stopBtn.classList.add("danger");
    actions.append(stopBtn);
  }
  if (["failed", "cancelled"].includes(task.state))
    actions.append(
      button("重试任务", async () => {
        const next = await api("tasks/" + task.id + "/retry", "POST");
        await focusTask(next);
      }),
    );
  actions.append(button("查看工作日志", openLogs));
  detail.append(actions);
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
    if (!edition && completed[0].result?.edition)
      await reload(completed[0].result.edition);
    const result = completed.find((t) => t.result?.edition === edition?.id);
    if (result && mode !== "tasks" && !edition.stories.some(draftFor))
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
    let payload = { kind, day };
    if (kind === "daily" && edition?.date === shanghaiToday()) {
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
  setMode("tasks");
  await syncTasks();
});
$("jump-tasks").onclick = $("tasks-tab").onclick;
$("start-today").onclick = attempt(() => launch("daily"));
$("voice").onclick = attempt(() => launch("voice"));
$("voice-all").onclick = attempt(() => launch("voice_all"));
$("export").onclick = attempt(() => launch("render"));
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
const turnPreview = new Audio();
function updateTurnControls() {
  const enabled = $("program-turn").checked;
  const volume = Number($("program-volume").value);
  $("program-percent").value = volume + "%";
  $("program-volume").disabled = !enabled;
  $("program-listen").disabled = !enabled || !volume;
  turnPreview.volume = volume / 100;
  if (!enabled) turnPreview.pause();
  const bgmOn = $("program-bgm").checked;
  const bgmVol = Number($("program-bgm-volume").value);
  $("program-bgm-percent").value = bgmVol + "%";
  $("program-bgm-volume").disabled = !bgmOn;
}
$("program-button").onclick = attempt(async () => {
  const settings = await api("program");
  $("program-opening").value = settings.opening;
  $("program-closing").value = settings.closing;
  $("program-turn").checked = settings.page_turn;
  $("program-volume").value = settings.volume;
  $("program-aspect").value = settings.aspect || "16:9";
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
    page_turn: $("program-turn").checked,
    volume: Number($("program-volume").value),
    aspect: $("program-aspect").value,
    bgm: $("program-bgm").checked,
    bgm_volume: Number($("program-bgm-volume").value),
  });
  $("program-dialog").close();
  if (edition) await reload(edition.id, true);
  notice("节目设置已保存");
});
function renderDiskSummary(d) {
  $("disk-summary").textContent =
    `可用空间 ${d.volume_free_human} · 输出目录 ${d.output_human}（渲染 ${d.renders_human} / ${d.render_versions} 版，配音缓存 ${d.audio_human} / ${d.audio_files} 条，运行缓存 ${d.cache_human}）`;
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
    const section = node("section", "env-item"),
      head = node("div", "task-row-head");
    head.append(
      node("strong", "", row.label),
      node(
        "span",
        "state-chip " + (row.ready ? "done" : "pending"),
        row.ready ? "已就绪" : row.optional ? "可选" : "待配置",
      ),
    );
    section.append(head, node("p", "task-sub", row.hint));
    el.append(section);
  }
  $("rt-model").value = rt.magpie_model || "";
  $("rt-effort").value = rt.magpie_reasoning_effort || "low";
  $("rt-encoder").value = rt.video_encoder || "auto";
  $("rt-skip-hosts").value = rt.capture_skip_hosts || "";
  $("rt-magpie-status").textContent = rt.magpie_key_configured
    ? `当前网关：${rt.magpie_base_url}（点击「测试连通」可拉取全部可用模型）`
    : "尚未配置 MAGPIE_API_KEY";
  $("rt-hint").textContent = rt.videotoolbox_available
    ? "已检测到 Apple Silicon VideoToolbox 硬编支持，保存即热生效。"
    : "保存后写入 .env 并立即生效。";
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
function chooseEdition() {
  const list = $("edition-list");
  list.replaceChildren();
  for (const e of library) {
    const item = node("button", "edition-choice", e.date);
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
    list.append(item);
  }
  $("day").value = new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Asia/Shanghai",
  }).format(new Date());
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
