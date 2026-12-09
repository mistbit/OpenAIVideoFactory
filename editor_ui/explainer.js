/* 科普动画工坊 · Prompt-First Studio + B 站直传投稿 */

const PROMPT_IDEAS = {
  new: [
    "为什么 Transformer 注意力计算要除以 √d_k？",
    "KV Cache 为什么能让大模型推理速度提升 10 倍？",
    "大模型为什么会产生一本正经胡说八道的“幻觉”？",
  ],
  revise: [
    "把整体台词节奏压得更紧凑有力，减少铺垫",
    "新增一幕概率柱状图对比，展示模型预测候选分布",
    "在末尾增加一组 3 条核心工程直觉总结卡片",
  ],
};

const COMP_TONES = {
  ChatBugScene: "blue",
  TitleRevealScene: "amber",
  TokenSplitScene: "green",
  AlgoStepBoardScene: "indigo",
  BarDistributionScene: "blue",
  TakeawaySheetScene: "green",
};

const state = {
  mounted: false,
  meta: null,
  episodes: [],
  currentId: "",
  summary: null,
  script: null,
  savedJson: "",
  check: null,
  timeline: null,
  chaptersText: "",
  srtText: "",
  // Prompt composer state
  promptMode: "new", // "new" | "revise"
  promptText: "",
  promptDuration: 60,
  promptSpeaker: "zh_female_tianmeixiaoyuan_uranus_bigtts",
  promptAutoBuild: true,
  // Studio tabs & toggles
  subtab: "outline", // "outline" | "scenes" | "voice"
  expandedScenes: new Set(),
  expandedSpoken: new Set(),
  moreMenuOpen: false,
  logsExpanded: false,
  activeJob: null,
  pollTimer: null,
  checkTimer: null,
  selectedMedia: "final", // "final" | `preview:${sceneId}` | "cover" | "frames"
  createOpen: false,
  lightboxUrl: "",
  // Bilibili state
  biliStatus: null,
  biliPreview: null,
  biliSeasons: [],
  biliDrawerOpen: false,
  biliQrTimer: null,
  biliDryRunOutput: "",
  biliError: "",
  notice: (msg) => console.info(msg),
  copyText: async () => {},
};

document.addEventListener("click", (e) => {
  if (!state.moreMenuOpen) return;
  if (e.target instanceof Element && e.target.closest(".exp-more-wrap")) return;
  state.moreMenuOpen = false;
  const menu = document.getElementById("exp-more-menu");
  const btn = document.getElementById("exp-more-btn");
  if (menu) menu.hidden = true;
  if (btn) btn.setAttribute("aria-expanded", "false");
});

const esc = (v) =>
  String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");

async function expApi(path, method = "GET", body = undefined) {
  const opts = { method, headers: { "X-Editor": "studio" } };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const resp = await fetch("/api/explainer/" + path, opts);
  return _handleJsonResp(resp, "科普工坊请求失败");
}

async function rootApi(path, method = "GET", body = undefined) {
  const opts = { method, headers: { "X-Editor": "studio" } };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const resp = await fetch("/api/" + path, opts);
  return _handleJsonResp(resp, "操作失败");
}

async function _handleJsonResp(resp, fallbackMsg) {
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({}));
    let msg = fallbackMsg;
    if (typeof err.detail === "string" && err.detail) msg = err.detail;
    else if (err.detail?.message) msg = err.detail.message;
    else if (Array.isArray(err.detail)) {
      msg = err.detail
        .map((item) => item?.msg || JSON.stringify(item))
        .filter(Boolean)
        .join("；");
    }
    throw new Error(msg);
  }
  return resp.json();
}

function isDirty() {
  if (!state.script) return false;
  return JSON.stringify(state.script) !== state.savedJson;
}

function updateDirtyIndicator() {
  const pill = document.getElementById("exp-dirty-badge");
  const saveBtn = document.getElementById("exp-save-btn");
  const dirty = isDirty();
  if (pill) pill.hidden = !dirty;
  if (saveBtn) {
    saveBtn.hidden = !dirty;
    saveBtn.disabled = !dirty;
  }
}

function stopJobPoll() {
  if (state.pollTimer) {
    clearTimeout(state.pollTimer);
    state.pollTimer = null;
  }
}

function stopBiliQrPoll() {
  if (state.biliQrTimer) {
    clearTimeout(state.biliQrTimer);
    state.biliQrTimer = null;
  }
}

function scheduleCheck() {
  clearTimeout(state.checkTimer);
  state.checkTimer = setTimeout(() => {
    void runLiveCheck(false);
  }, 240);
}

async function runLiveCheck(announce = false) {
  if (!state.currentId || !state.script) return;
  try {
    const report = await expApi(
      `episodes/${encodeURIComponent(state.currentId)}/check`,
      "POST",
      { script: state.script },
    );
    state.check = report;
    patchCheckDisplays();
    if (announce) {
      state.notice(
        report.ok
          ? `预检通过：${report.scenes_checked} 分镜 / ${report.lines_checked} 句 / ${report.cues_checked} 节点`
          : `发现 ${report.errors.length} 处脚本问题`,
      );
    }
  } catch (err) {
    if (announce) state.notice(err.message);
  }
}

function patchCheckDisplays() {
  const report = state.check;
  const banner = document.getElementById("exp-check-banner");
  if (banner && report) {
    const hasIssues = Boolean(report.errors.length || report.warnings.length);
    banner.hidden = !hasIssues;
    if (hasIssues) {
      banner.className = `exp-check-banner ${report.errors.length ? "err" : "warn"}`;
      const rows = [
        ...report.errors.map((e) => `<li><strong>[错误]</strong> ${esc(e)}</li>`),
        ...report.warnings.map((w) => `<li>[提示] ${esc(w)}</li>`),
      ];
      banner.innerHTML =
        `<strong>脚本校验发现 ${report.errors.length} 处错误 / ${report.warnings.length} 条提示</strong>` +
        `<ul class="exp-check-list">${rows.join("")}</ul>`;
    }
  }

  if (!report) return;
  const previewMap = new Map();
  for (const item of report.pronunciation_preview || []) {
    previewMap.set(`${item.scene_id}/${item.line_id}`, item);
  }
  document.querySelectorAll("[data-pron-key]").forEach((el) => {
    const item = previewMap.get(el.dataset.pronKey);
    if (!item) return;
    if (el.dataset.compact === "1") {
      // In Storyboard Outline view, only display the pronunciation diff when modified
      if (item.source === "same") {
        el.hidden = true;
      } else {
        el.hidden = false;
        const tag = item.source === "explicit" ? "自定义读音" : "自动注音";
        el.innerHTML = `<span class="exp-pron-pill is-${esc(item.source)}">${tag}</span><span>${esc(item.resolved_spoken)}</span>`;
      }
      return;
    }
    const tag =
      item.source === "explicit"
        ? "手动覆写"
        : item.source === "auto"
          ? "自动注音"
          : "原文直读";
    el.innerHTML =
      `<span class="exp-pron-pill is-${esc(item.source)}">${tag}</span>` +
      `<span class="exp-pron-text">${esc(item.resolved_spoken)}</span>`;
  });
}

async function saveScriptIfNeeded(showToast = true) {
  if (!state.script || !state.currentId) return;
  const res = await expApi(
    `episodes/${encodeURIComponent(state.currentId)}`,
    "PUT",
    state.script,
  );
  state.script = res.script;
  state.summary = res.episode;
  state.check = res.check;
  state.savedJson = JSON.stringify(res.script);
  updateDirtyIndicator();
  patchCheckDisplays();
  if (showToast) state.notice("已保存科普脚本 JSON");
}

async function pollJob(jobId) {
  stopJobPoll();
  try {
    const job = await expApi(`jobs/${encodeURIComponent(jobId)}`);
    state.activeJob = job;
    if (job.state === "failed") state.logsExpanded = true;
    patchJobCard();
    if (job.state === "running" || job.state === "queued") {
      state.pollTimer = setTimeout(() => {
        void pollJob(jobId);
      }, 1200);
      return;
    }
    if (job.state === "done") {
      const doneMsg =
        job.kind === "audition"
          ? "音色试听对比已生成"
          : job.kind === "bilibili_publish"
            ? `B 站投稿完成：${job.result?.bvid || job.result?.aid || "已提交"}`
            : job.kind === "ai_generate"
              ? `提示词创作完成：${job.result?.episode_id || job.episode_id}`
              : "科普动画渲染与混音完成";
      state.notice(doneMsg);
      if (job.kind === "ai_generate") {
        state.promptText = "";
        const targetId = job.result?.episode_id || job.episode_id;
        state.currentId = targetId;
        state.selectedMedia = "final";
        await refreshExplainerView();
        return;
      }
      if (job.result?.mode === "scene_preview" && job.result?.rendered_scenes?.length) {
        state.selectedMedia = `preview:${job.result.rendered_scenes[0]}`;
      } else if (job.result?.mode === "full") {
        state.selectedMedia = "final";
      }
      await loadEpisode(state.currentId);
    } else if (job.state === "failed") {
      state.notice(`任务失败：${job.error || "请展开日志查看原因"}`);
    }
  } catch (err) {
    state.notice(err.message);
  }
}

function patchJobCard() {
  const card = document.getElementById("exp-job-strip");
  if (!card) return;
  const job = state.activeJob;
  if (!job) {
    card.hidden = true;
    return;
  }
  card.hidden = false;
  const badge = card.querySelector("[data-job-state]");
  const titleEl = card.querySelector("[data-job-title]");
  const logEl = card.querySelector("[data-job-logs]");
  const toggleBtn = card.querySelector("#exp-toggle-logs");

  const stageMap = {
    starting: "准备中",
    ai_plan: "AI 编排分镜与台词中",
    tts: "合成口播语音中",
    align: "强制对齐与立体声混音",
    render_scenes: "Remotion 增量渲染中",
    render_scene_preview: "渲染单分镜预览",
    mux_audio: "封装成片与 -13 LUFS 母带",
    audition_tts: "生成试听音色对比",
    bili_upload: "上传视频到 B 站",
    done: "已完成",
    failed: "失败",
  };
  const kindLabels = {
    ai_generate: "AI 提示词制片",
    audition: "音色试听",
    build: "视频构建",
    bilibili_publish: "B 站直传",
  };
  const prog = job.progress || {};
  const label = stageMap[prog.stage] || prog.stage || job.state;
  const pct =
    prog.stage === "bili_upload"
      ? ` ${prog.current || 0}%`
      : prog.total > 1
        ? ` (${prog.current || 0}/${prog.total})`
        : "";
  const extra =
    job.state === "done" && job.result?.bvid ? ` · ${job.result.bvid}` : "";

  if (badge) {
    badge.textContent = label + pct + extra;
    badge.className =
      "badge " +
      (job.state === "done" ? "ok" : job.state === "failed" ? "err" : "run");
  }
  if (titleEl) {
    titleEl.textContent = `${kindLabels[job.kind] || "后台任务"} · ${job.episode_id}`;
  }
  if (toggleBtn) {
    toggleBtn.textContent = state.logsExpanded ? "收起日志 ▴" : "查看日志 ▾";
  }
  if (logEl) {
    logEl.hidden = !state.logsExpanded;
    logEl.textContent = (job.logs || []).join("\n");
    if (state.logsExpanded) logEl.scrollTop = logEl.scrollHeight;
  }
}

async function triggerPromptGenerate() {
  const prompt = (state.promptText || "").trim();
  if (prompt.length < 2) {
    state.notice("请先输入描述视频主题或修改要求的提示词");
    document.getElementById("exp-prompt-input")?.focus();
    return;
  }
  if (state.promptMode === "revise" && isDirty()) {
    await saveScriptIfNeeded(false);
  }
  const body = {
    prompt,
    mode: state.promptMode,
    episode_id: state.promptMode === "revise" ? state.currentId : null,
    target_duration_sec: Number(state.promptDuration) || 60,
    speaker: state.promptSpeaker || null,
    auto_build: Boolean(state.promptAutoBuild),
  };
  const job = await expApi("generate", "POST", body);
  state.activeJob = job;
  state.logsExpanded = true;
  patchJobCard();
  state.notice(
    state.promptAutoBuild
      ? "AI 已开始按提示词编排剧本并渲染成片"
      : "AI 已开始按提示词生成分镜剧本",
  );
  void pollJob(job.job_id);
}

async function triggerBuild({ scenes = null, force = false, skipRender = false } = {}) {
  if (!state.currentId || !state.script) return;
  if (isDirty()) await saveScriptIfNeeded(false);
  const res = await expApi(
    `episodes/${encodeURIComponent(state.currentId)}/build`,
    "POST",
    {
      scenes,
      force,
      skip_render: skipRender,
      verify_frames: true,
    },
  );
  state.activeJob = res;
  state.logsExpanded = false;
  patchJobCard();
  state.notice(
    scenes?.length
      ? `开始快速渲染分镜：${scenes.join(", ")}`
      : skipRender
        ? "开始合成配音与时间轴"
        : force
          ? "开始强制全量重新渲染"
          : "开始增量渲染成片",
  );
  void pollJob(res.job_id);
}

async function triggerAudition() {
  if (!state.currentId || !state.script) return;
  if (isDirty()) await saveScriptIfNeeded(false);
  const checked = Array.from(
    document.querySelectorAll("input[data-aud-speaker]:checked"),
  ).map((el) => el.value);
  const speakers = checked.length ? checked : [state.script.default_speaker];
  const res = await expApi(
    `episodes/${encodeURIComponent(state.currentId)}/audition`,
    "POST",
    {
      speakers,
      provider: state.script.tts_provider,
      speech_rate: state.script.speech_rate,
      tts_context: state.script.tts_context,
      with_bgm: true,
    },
  );
  state.activeJob = res;
  patchJobCard();
  state.notice(`开始合成 ${speakers.length} 个音色试听对比`);
  void pollJob(res.job_id);
}

async function loadEpisode(episodeId) {
  const res = await expApi(`episodes/${encodeURIComponent(episodeId)}`);
  state.currentId = episodeId;
  state.summary = res.episode;
  state.script = res.script;
  state.savedJson = JSON.stringify(res.script);
  state.check = res.check;
  state.timeline = res.timeline;
  state.chaptersText = res.chapters_text || "";
  state.srtText = res.srt_text || "";
  if (res.script?.default_speaker && !state.promptSpeaker) {
    state.promptSpeaker = res.script.default_speaker;
  }
  if (state.expandedScenes.size === 0 && res.script?.scenes?.length) {
    state.expandedScenes.add(res.script.scenes[0].id);
  }
  const navBadge = document.getElementById("nav-explainer-count");
  if (navBadge) {
    navBadge.textContent = String(state.episodes.length || "");
    navBadge.hidden = !state.episodes.length;
  }
  renderAll();
}

export async function refreshExplainerView() {
  const [meta, list, biliSt] = await Promise.all([
    expApi("meta"),
    expApi("episodes"),
    fetch("/api/bilibili/status").then((r) => (r.ok ? r.json() : null)).catch(() => null),
  ]);
  state.meta = meta;
  state.episodes = list.episodes || [];
  if (biliSt) state.biliStatus = biliSt;
  const runningJob = (list.jobs || []).find(
    (j) => j.state === "running" || j.state === "queued",
  );
  if (runningJob) {
    state.activeJob = runningJob;
    void pollJob(runningJob.job_id);
  }
  if (!state.currentId || !state.episodes.some((e) => e.episode_id === state.currentId)) {
    state.currentId = state.episodes[0]?.episode_id || "";
  }
  if (state.currentId) {
    await loadEpisode(state.currentId);
  } else {
    renderAll();
  }
}

export async function mountExplainerView(helpers = {}) {
  if (helpers.notice) state.notice = helpers.notice;
  if (helpers.copyText) state.copyText = helpers.copyText;
  if (!state.mounted) state.mounted = true;
  await refreshExplainerView();
}

export function leaveExplainerView() {
  stopJobPoll();
  stopBiliQrPoll();
  state.moreMenuOpen = false;
  state.biliDrawerOpen = false;
  state.createOpen = false;
  state.lightboxUrl = "";
  const portals = document.getElementById("exp-portals");
  if (portals) portals.replaceChildren();
  const vid = document.getElementById("exp-video-player");
  if (vid) vid.pause();
  document
    .querySelectorAll("#explainer-panel audio")
    .forEach((a) => a.pause());
}

/* ===== Portal & Bilibili Drawer Helpers ===== */

function getPortalRoot() {
  let root = document.getElementById("exp-portals");
  if (!root) {
    root = document.createElement("div");
    root.id = "exp-portals";
    document.body.appendChild(root);
  }
  return root;
}

function defaultBiliDatetimeValue() {
  const target = new Date(Date.now() + 5 * 3600 * 1000);
  const pad = (n) => String(n).padStart(2, "0");
  return (
    `${target.getFullYear()}-${pad(target.getMonth() + 1)}-${pad(target.getDate())}` +
    `T${pad(target.getHours())}:${pad(target.getMinutes())}`
  );
}

async function openBilibiliDrawer() {
  if (!state.currentId) return;
  if (isDirty()) await saveScriptIfNeeded(false);
  state.biliError = "";
  state.biliDryRunOutput = "";
  state.biliDrawerOpen = true;
  renderAll();
  try {
    const res = await expApi(
      `episodes/${encodeURIComponent(state.currentId)}/bilibili/preview`,
    );
    state.biliStatus = res.status;
    state.biliPreview = res.preview;
    if (res.missing_reason && !res.preview) state.biliError = res.missing_reason;
    if (res.status?.ready && !state.biliSeasons.length) {
      rootApi("bilibili/seasons")
        .then((s) => {
          state.biliSeasons = s.items || [];
          renderAll();
        })
        .catch(() => {});
    }
  } catch (err) {
    state.biliError = err.message;
  }
  renderAll();
}

function closeBilibiliDrawer() {
  stopBiliQrPoll();
  state.biliDrawerOpen = false;
  const overlay = document.getElementById("exp-bili-drawer");
  if (overlay) overlay.hidden = true;
}

function renderBiliStatusPill(st) {
  if (!st) return { cls: "status-pill", text: "检测中…" };
  if (st.ready) {
    const uid = st.cookies?.uid_masked ? ` · UID ${st.cookies.uid_masked}` : "";
    return { cls: "status-pill ready", text: `已登录 B 站${uid}` };
  }
  if (!st.binary?.runnable) return { cls: "status-pill error", text: "未安装 biliup" };
  return { cls: "status-pill dirty", text: "需扫码登录" };
}

/* ===== Section HTML Builders ===== */

function speakerDisplayName(speakerId) {
  const all = [
    ...(state.meta?.volc_speakers || []),
    ...(state.meta?.mlx_speakers || []),
  ];
  return all.find((s) => s.id === speakerId)?.name || speakerId;
}

function renderPromptHeroHtml() {
  const llm = state.meta?.llm || {};
  const speakers = state.meta?.volc_speakers || [];
  const isRevise = state.promptMode === "revise" && Boolean(state.script);
  const ideas = PROMPT_IDEAS[isRevise ? "revise" : "new"];
  const llmPill = llm.ready
    ? `<span class="exp-llm-pill ready">✓ 模型就绪 · ${esc(llm.model || llm.provider)}</span>`
    : `<a class="exp-llm-pill warn" href="#environment">⚠ 未配置大模型 API Key · 点击去配置 →</a>`;

  const placeholder = isRevise
    ? `描述你想如何改写当前剧集（EP${state.script?.episode_number || ""}），例如：删掉重复铺垫、新增一段概率柱状图对比、把语速改快……（⌘+Enter 立即执行）`
    : "输入你想做的科普主题或详细脚本文案，例如：用 1 分钟讲清楚为什么 Transformer 注意力要除以 √d_k？面向 B 站技术爱好者，先抛出反直觉现象再拆解原理……（⌘+Enter 立即生成）";

  return `
    <section class="apple-card exp-prompt-hero" id="exp-prompt-hero">
      <div class="exp-prompt-top">
        <div class="exp-prompt-title-group">
          <span class="exp-notebook-pill">暖白手记风 · AI 导演</span>
          <h2 class="exp-prompt-heading">通过提示词生成或改写科普动画</h2>
        </div>
        <div class="exp-prompt-controls-top">
          ${llmPill}
          <div class="apple-segmented-track" role="tablist" aria-label="创作模式">
            <button type="button" class="${!isRevise ? "active" : ""}" data-act="prompt-mode" data-pmode="new">新建一集</button>
            <button type="button" class="${isRevise ? "active" : ""}" data-act="prompt-mode" data-pmode="revise" ${state.script ? "" : "disabled"}>改写当前集</button>
          </div>
        </div>
      </div>

      <textarea id="exp-prompt-input" class="apple-input exp-prompt-textarea" placeholder="${esc(placeholder)}">${esc(state.promptText)}</textarea>

      <div class="exp-prompt-chips">
        <span class="exp-chips-label">灵感试写：</span>
        ${ideas
          .map(
            (txt) =>
              `<button type="button" class="exp-prompt-chip" data-act="pick-idea" data-idea="${esc(txt)}">${esc(txt)}</button>`,
          )
          .join("")}
      </div>

      <div class="exp-prompt-foot">
        <div class="exp-prompt-opts">
          <select id="exp-prompt-duration" class="apple-input select-input exp-inline-select" aria-label="目标时长">
            <option value="45" ${Number(state.promptDuration) === 45 ? "selected" : ""}>目标 45 秒（短视频）</option>
            <option value="60" ${Number(state.promptDuration) === 60 ? "selected" : ""}>目标 60 秒（标准）</option>
            <option value="90" ${Number(state.promptDuration) === 90 ? "selected" : ""}>目标 90 秒（深度）</option>
            <option value="150" ${Number(state.promptDuration) === 150 ? "selected" : ""}>目标 2.5 分钟（完整）</option>
          </select>

          ${
            !isRevise
              ? `<select id="exp-prompt-speaker" class="apple-input select-input exp-inline-select" aria-label="配音音色">
                  ${speakers
                    .map(
                      (s) =>
                        `<option value="${esc(s.id)}" ${state.promptSpeaker === s.id ? "selected" : ""}>${esc(s.name)}</option>`,
                    )
                    .join("")}
                </select>`
              : ""
          }

          <label class="exp-auto-build-toggle">
            <input id="exp-prompt-autobuild" class="switch-input" type="checkbox" ${state.promptAutoBuild ? "checked" : ""} />
            <span>生成后自动配音并渲染成片</span>
          </label>
        </div>

        <button type="button" id="exp-generate-btn" class="btn primary pill exp-generate-cta" ${llm.ready ? "" : "title=\"请先到环境与维护中配置文稿大模型 Key\""}>
          ${
            isRevise
              ? state.promptAutoBuild
                ? "✨ 改写并重新出片"
                : "✨ AI 改写脚本"
              : state.promptAutoBuild
                ? "✨ 一键生成并出片"
                : "✨ 生成分镜脚本"
          }
        </button>
      </div>
    </section>
  `;
}

function renderTimelineStripHtml() {
  const scenes = state.script?.scenes || [];
  if (!scenes.length) return "";
  const tlScenes = state.timeline?.scenes || [];
  const fps = Number(state.timeline?.fps || state.script?.fps || 30);
  const tlMap = new Map(tlScenes.map((s) => [s.id, s]));

  return `
    <div class="exp-timeline-track">
      ${scenes
        .map((sc, idx) => {
          const tls = tlMap.get(sc.id);
          const durSec = tls ? (tls.duration_frames / fps).toFixed(1) : "--";
          const weight = tls ? Math.max(1, tls.duration_frames) : 1;
          const active = state.expandedScenes.has(sc.id);
          const seekSec = tls ? (tls.start_frame / fps).toFixed(2) : "";
          return `
            <button type="button" class="exp-timeline-seg ${active ? "active" : ""}" style="flex:${weight}" data-act="jump-scene" data-scene-id="${esc(sc.id)}" data-scene-idx="${idx}" data-seek="${esc(seekSec)}">
              <div class="exp-timeline-seg-top">
                <span>${String(idx + 1).padStart(2, "0")} · ${esc(sc.chapter || sc.id)}</span>
                <span>${esc(durSec)}s</span>
              </div>
              <div class="exp-timeline-seg-sub">${esc(sc.title || sc.component)}</div>
            </button>
          `;
        })
        .join("")}
    </div>
  `;
}

function renderOutlineTabHtml() {
  const script = state.script;
  const comps = state.meta?.components || {};
  return `
    ${renderTimelineStripHtml()}
    <div id="exp-check-banner" class="exp-check-banner warn" hidden></div>
    <div class="exp-outline-list">
      ${(script.scenes || [])
        .map((sc, sIdx) => {
          const tone = COMP_TONES[sc.component] || "blue";
          const compLabel = comps[sc.component]?.label || sc.component;
          return `
            <article class="apple-card exp-outline-card" data-comp-tone="${esc(tone)}" data-scene-idx="${sIdx}">
              <div class="exp-outline-head">
                <div class="exp-scene-title-group">
                  <span class="exp-scene-num">${String(sIdx + 1).padStart(2, "0")}</span>
                  <div>
                    <div class="exp-scene-heading">${esc(sc.title || sc.chapter || sc.id)}</div>
                    <div style="font-size:12px;color:var(--muted)">${esc(sc.chapter)} · ${esc(compLabel)}</div>
                  </div>
                </div>
                <div class="exp-scene-actions">
                  <button type="button" class="btn secondary compact" data-act="preview-scene" data-scene-id="${esc(sc.id)}">⚡ 预览</button>
                  <button type="button" class="btn ghost compact" data-act="refine-scene" data-scene-id="${esc(sc.id)}" data-scene-idx="${sIdx}">精修 →</button>
                </div>
              </div>

              <div class="exp-outline-lines">
                ${(sc.lines || [])
                  .map((line, lIdx) => {
                    const lineKey = `${sc.id}/${line.id}`;
                    return `
                      <div class="exp-outline-line">
                        <textarea class="apple-input exp-outline-textarea" aria-label="分镜台词" data-s="${sIdx}" data-l="${lIdx}" data-line-field="text">${esc(line.text)}</textarea>
                        <div class="exp-outline-meta">
                          <span data-pron-key="${esc(lineKey)}" data-compact="1" hidden></span>
                          ${(line.cues || [])
                            .map(
                              (c) =>
                                `<span class="exp-cue-chip"><i class="exp-cue-dot"></i>${esc(c.match)}</span>`,
                            )
                            .join("")}
                        </div>
                      </div>
                    `;
                  })
                  .join("")}
              </div>
            </article>
          `;
        })
        .join("")}
    </div>
  `;
}

function renderAdvancedScenesTabHtml() {
  const script = state.script;
  const comps = state.meta?.components || {};
  const sfxList = state.meta?.sfx_list || [];

  const sceneCards = (script.scenes || [])
    .map((sc, sIdx) => {
      const open = state.expandedScenes.has(sc.id);
      const compMeta = comps[sc.component] || {};
      const tone = COMP_TONES[sc.component] || "blue";
      const linesHtml = (sc.lines || [])
        .map((line, lIdx) => {
          const lineKey = `${sc.id}/${line.id}`;
          const showSpoken =
            Boolean((line.spoken || "").trim()) || state.expandedSpoken.has(lineKey);
          const cuesHtml = (line.cues || [])
            .map(
              (cue, cIdx) => `
              <div class="exp-cue-row">
                <input class="apple-input" data-s="${sIdx}" data-l="${lIdx}" data-c="${cIdx}" data-cue-field="id" value="${esc(cue.id)}" placeholder="节点 ID" />
                <input class="apple-input" data-s="${sIdx}" data-l="${lIdx}" data-c="${cIdx}" data-cue-field="match" value="${esc(cue.match)}" placeholder="语音触发词" />
                <select class="apple-input select-input" data-s="${sIdx}" data-l="${lIdx}" data-c="${cIdx}" data-cue-field="sfx">
                  <option value="">无音效</option>
                  ${sfxList
                    .map(
                      (s) =>
                        `<option value="${esc(s.id)}" ${cue.sfx === s.id ? "selected" : ""}>${esc(s.label)} (${esc(s.id)})</option>`,
                    )
                    .join("")}
                </select>
                <button type="button" class="btn ghost compact" data-act="del-cue" data-s="${sIdx}" data-l="${lIdx}" data-c="${cIdx}">删除</button>
              </div>
            `,
            )
            .join("");

          return `
            <div class="exp-line-card">
              <div class="exp-line-top">
                <div class="exp-line-meta">
                  <strong>台词 ${esc(line.id)}</strong>
                  <label style="font-size:12px;color:var(--muted)">停顿(秒)</label>
                  <input type="number" step="0.02" min="0" max="5" class="apple-input exp-mini-input" data-s="${sIdx}" data-l="${lIdx}" data-line-field="hold" value="${esc(line.hold ?? 0.2)}" />
                  <select class="apple-input select-input exp-mini-input" style="width:145px" data-s="${sIdx}" data-l="${lIdx}" data-line-field="sfx_at_start">
                    <option value="">句首无音效</option>
                    ${sfxList
                      .map(
                        (s) =>
                          `<option value="${esc(s.id)}" ${line.sfx_at_start === s.id ? "selected" : ""}>${esc(s.label)}</option>`,
                      )
                      .join("")}
                  </select>
                </div>
                <button type="button" class="btn ghost compact" data-act="del-line" data-s="${sIdx}" data-l="${lIdx}" ${sc.lines.length <= 1 ? "disabled" : ""}>移除台词</button>
              </div>

              <div class="exp-field">
                <textarea class="apple-input exp-line-textarea" aria-label="台词展示文本" data-s="${sIdx}" data-l="${lIdx}" data-line-field="text">${esc(line.text)}</textarea>
              </div>

              ${
                showSpoken
                  ? `<div class="exp-field">
                      <label>手动口播覆写 spoken（留空将自动按规则转写）</label>
                      <input class="apple-input" data-s="${sIdx}" data-l="${lIdx}" data-line-field="spoken" value="${esc(line.spoken || "")}" placeholder="例如：九点一一其实比九点九更大" />
                    </div>`
                  : ""
              }

              <div class="exp-pron-box">
                <div class="exp-pron-left" data-pron-key="${esc(lineKey)}">
                  <span class="exp-pron-pill is-same">读音预览</span>
                  <span class="exp-pron-text">${esc(line.spoken || line.text)}</span>
                </div>
                ${
                  showSpoken
                    ? ""
                    : `<button type="button" class="link-btn" style="font-size:11.5px;flex-shrink:0;" data-act="toggle-spoken" data-line-key="${esc(lineKey)}">+ 自定义读音</button>`
                }
              </div>

              <div class="exp-cues-list">
                <div style="display:flex;align-items:center;justify-content:space-between;">
                  <span style="font-size:12px;font-weight:600;color:var(--muted);">视听节拍触发节点 (Cues)</span>
                  <button type="button" class="btn secondary compact" data-act="add-cue" data-s="${sIdx}" data-l="${lIdx}">+ 添加节点</button>
                </div>
                ${cuesHtml || '<span style="font-size:12px;color:var(--muted);">暂无触发节点</span>'}
              </div>
            </div>
          `;
        })
        .join("");

      return `
        <article class="apple-card exp-scene-card" data-comp-tone="${esc(tone)}" data-scene-idx="${sIdx}">
          <div class="exp-scene-head">
            <div class="exp-scene-title-group">
              <span class="exp-scene-num">${String(sIdx + 1).padStart(2, "0")}</span>
              <div>
                <div class="exp-scene-heading">${esc(sc.chapter || sc.id)} · ${esc(sc.title || "未命名分镜")}</div>
                <div style="font-size:12px;color:var(--muted)">ID: ${esc(sc.id)} · ${(sc.lines || []).length} 句台词</div>
              </div>
              <span class="exp-comp-tag">${esc(sc.component)}</span>
            </div>
            <div class="exp-scene-actions">
              <button type="button" class="btn secondary compact" data-act="preview-scene" data-scene-id="${esc(sc.id)}">⚡ 预览此分镜</button>
              <button type="button" class="btn ghost compact" data-act="move-scene" data-s="${sIdx}" data-dir="-1" ${sIdx === 0 ? "disabled" : ""}>↑</button>
              <button type="button" class="btn ghost compact" data-act="move-scene" data-s="${sIdx}" data-dir="1" ${sIdx === script.scenes.length - 1 ? "disabled" : ""}>↓</button>
              <button type="button" class="btn ghost compact" data-act="toggle-scene" data-scene-id="${esc(sc.id)}">${open ? "收起" : "展开"}</button>
              <button type="button" class="btn ghost compact" data-act="del-scene" data-s="${sIdx}" ${script.scenes.length <= 1 ? "disabled" : ""}>删除</button>
            </div>
          </div>

          <div class="exp-scene-body" ${open ? "" : "hidden"}>
            <div class="exp-field-grid-3">
              <div class="exp-field">
                <label>分镜 ID</label>
                <input class="apple-input" data-s="${sIdx}" data-scene-field="id" value="${esc(sc.id)}" />
              </div>
              <div class="exp-field">
                <label>视觉组件</label>
                <select class="apple-input select-input" data-s="${sIdx}" data-scene-field="component">
                  ${Object.entries(comps)
                    .map(
                      ([cid, meta]) =>
                        `<option value="${esc(cid)}" ${sc.component === cid ? "selected" : ""}>${esc(meta.label || cid)} (${esc(cid)})</option>`,
                    )
                    .join("")}
                </select>
              </div>
              <div class="exp-field">
                <label>章节标题 (B站进度条)</label>
                <input class="apple-input" data-s="${sIdx}" data-scene-field="chapter" value="${esc(sc.chapter)}" />
              </div>
            </div>

            ${compMeta.description ? `<div style="font-size:12px;color:var(--muted);">组件说明：${esc(compMeta.description)}</div>` : ""}

            <div class="exp-field-grid-3">
              <div class="exp-field">
                <label>主标题</label>
                <input class="apple-input" data-s="${sIdx}" data-scene-field="title" value="${esc(sc.title || "")}" />
              </div>
              <div class="exp-field">
                <label>副标题</label>
                <input class="apple-input" data-s="${sIdx}" data-scene-field="subtitle" value="${esc(sc.subtitle || "")}" />
              </div>
              <div class="exp-field">
                <label>入场转场音效</label>
                <select class="apple-input select-input" data-s="${sIdx}" data-scene-field="transition_sfx">
                  <option value="">无转场音效</option>
                  ${sfxList
                    .map(
                      (s) =>
                        `<option value="${esc(s.id)}" ${sc.transition_sfx === s.id ? "selected" : ""}>${esc(s.label)} (${esc(s.id)})</option>`,
                    )
                    .join("")}
                </select>
              </div>
            </div>

            <div class="exp-lines-wrap">
              ${linesHtml}
              <button type="button" class="btn secondary compact" style="width:fit-content" data-act="add-line" data-s="${sIdx}">+ 添加台词</button>
            </div>

            <details class="exp-props-details">
              <summary>视觉组件 Props (JSON)</summary>
              <textarea class="apple-input exp-props-textarea" data-s="${sIdx}" data-scene-props="1">${esc(JSON.stringify(sc.props || {}, null, 2))}</textarea>
              <div style="display:flex;align-items:center;justify-content:space-between;margin-top:6px;">
                <span class="exp-props-status" data-props-status="${sIdx}">JSON 格式合法</span>
                <button type="button" class="btn ghost compact" data-act="reset-props" data-s="${sIdx}">填充默认模板 Props</button>
              </div>
            </details>
          </div>
        </article>
      `;
    })
    .join("");

  return `
    <div id="exp-check-banner" class="exp-check-banner warn" hidden></div>
    <div class="exp-scene-list">${sceneCards}</div>
    <div class="apple-card exp-add-scene-bar">
      <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
        <span style="font-size:13px;font-weight:600;">新增动画分镜</span>
        <select id="exp-new-scene-comp" class="apple-input select-input" style="min-width:240px;width:auto;">
          ${Object.entries(comps)
            .map(
              ([cid, meta]) =>
                `<option value="${esc(cid)}">${esc(meta.label || cid)} (${esc(cid)})</option>`,
            )
            .join("")}
        </select>
      </div>
      <button type="button" class="btn primary compact pill" id="exp-add-scene-btn">+ 添加分镜</button>
    </div>
  `;
}

function buildCoverHeadlineMarkup(headline, highlight) {
  const rawH = String(headline || "");
  const rawHi = String(highlight || "").trim();
  if (!rawHi) return esc(rawH);
  const idx = rawH.indexOf(rawHi);
  if (idx < 0) return esc(rawH);
  return (
    esc(rawH.slice(0, idx)) +
    `<span class="exp-cover-mock-hl">${esc(rawHi)}</span>` +
    esc(rawH.slice(idx + rawHi.length))
  );
}

function renderVoiceAndCoverTabHtml() {
  const script = state.script;
  const meta = state.meta || {};
  const speakers =
    script.tts_provider === "mlx" ? meta.mlx_speakers || [] : meta.volc_speakers || [];
  const glossaryEntries = Object.entries(script.pronunciation_map || {});
  const auditions = state.summary?.assets?.auditions || [];
  const headline = script.cover_headline || script.title;
  const badge = script.cover_badge || script.series_title;

  return `
    <div class="apple-card exp-panel-card">
      <div class="exp-card-title">配音引擎与音色参数</div>
      <div class="exp-field-grid-2">
        <div class="exp-field">
          <label>配音后端 (tts_provider)</label>
          <select id="exp-provider-select" class="apple-input select-input">
            <option value="volc" ${script.tts_provider === "volc" ? "selected" : ""}>火山引擎豆包语音 (volc)</option>
            <option value="mlx" ${script.tts_provider === "mlx" ? "selected" : ""}>本机 Apple Silicon Qwen3-TTS (mlx)</option>
          </select>
        </div>
        <div class="exp-field">
          <label>豆包语速 (${esc(script.speech_rate)}，建议 +12)</label>
          <input id="exp-speech-rate" type="range" min="-50" max="100" step="1" value="${esc(script.speech_rate)}" />
        </div>
      </div>

      <div class="exp-speaker-grid">
        ${speakers
          .map(
            (sp) => `
            <button type="button" class="exp-speaker-item ${script.default_speaker === sp.id ? "active" : ""}" data-act="pick-speaker" data-speaker="${esc(sp.id)}">
              <div class="exp-speaker-top">
                <span class="exp-speaker-name">${esc(sp.name)}</span>
                <span class="exp-speaker-tag">${esc(sp.tag || sp.resource)}</span>
              </div>
              <div class="exp-speaker-note">${esc(sp.note || sp.id)}</div>
            </button>
          `,
          )
          .join("")}
      </div>

      <div class="exp-field">
        <label>豆包 2.0 语气风格指令 (tts_context)</label>
        <textarea id="exp-tts-context" class="apple-input" rows="2">${esc(script.tts_context || "")}</textarea>
      </div>

      <div class="exp-field-grid-2">
        <label class="switch-row" style="margin:0;">
          <span class="switch-copy">
            <strong>105 BPM 立体声背景音</strong>
            <small>人声段自动轻柔闪避 (-13.0 LUFS)</small>
          </span>
          <input id="exp-bgm-enabled" class="switch-input" type="checkbox" ${script.bgm_enabled ? "checked" : ""} />
        </label>
        <div class="exp-field">
          <label>BGM 增益 (${Number(script.bgm_gain || 0).toFixed(2)})</label>
          <input id="exp-bgm-gain" type="range" min="0" max="0.6" step="0.01" value="${esc(script.bgm_gain)}" />
        </div>
      </div>
    </div>

    <div class="apple-card exp-panel-card">
      <div class="exp-card-title">封面实时预览与排版字段</div>
      <div class="exp-cover-preview-card" id="exp-cover-live-mock">
        <div class="exp-cover-mock-top">
          <div class="exp-cover-mock-badges">
            <span class="exp-cover-mock-pill">${esc(script.series_title)} · EP${esc(script.episode_number)}</span>
            <span class="exp-cover-mock-pill blue" data-cover-badge>${esc(badge)}</span>
          </div>
          <span class="exp-cover-mock-pill">ExplainerCover</span>
        </div>
        <div class="exp-cover-mock-headline" data-cover-headline>
          ${buildCoverHeadlineMarkup(headline, script.cover_highlight)}
        </div>
        <div class="exp-cover-mock-foot">
          <span data-cover-full-title>${esc(script.title)}</span>
          <span>${esc(script.width)}×${esc(script.height)} · ${esc(script.fps)}fps</span>
        </div>
      </div>

      <div class="exp-field-grid-2">
        <div class="exp-field">
          <label>系列名</label>
          <input class="apple-input" data-meta-field="series_title" value="${esc(script.series_title)}" />
        </div>
        <div class="exp-field">
          <label>期号</label>
          <input class="apple-input" data-meta-field="episode_number" value="${esc(script.episode_number)}" />
        </div>
      </div>
      <div class="exp-field">
        <label>完整剧集标题</label>
        <input class="apple-input" data-meta-field="title" value="${esc(script.title)}" />
      </div>
      <div class="exp-field">
        <label>封面主标语 (cover_headline)</label>
        <input class="apple-input" data-meta-field="cover_headline" value="${esc(script.cover_headline || "")}" />
      </div>
      <div class="exp-field-grid-2">
        <div class="exp-field">
          <label>封面高亮词</label>
          <input class="apple-input" data-meta-field="cover_highlight" value="${esc(script.cover_highlight || "")}" />
        </div>
        <div class="exp-field">
          <label>封面角标</label>
          <input class="apple-input" data-meta-field="cover_badge" value="${esc(script.cover_badge || "")}" />
        </div>
      </div>
    </div>

    <div class="apple-card exp-panel-card">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;">
        <div>
          <div class="exp-card-title">多音色试听对比与专词词典</div>
          <div class="exp-card-sub">试听前 3 句干声/BGM 混音，或自定义专词读音 (pronunciation_map)</div>
        </div>
        <div style="display:flex;gap:8px;">
          <button type="button" id="exp-add-glossary" class="btn secondary compact">+ 注音词条</button>
          <button type="button" id="exp-audition-btn" class="btn primary compact pill">生成试听</button>
        </div>
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:12px;">
        ${speakers
          .map(
            (sp) => `
            <label style="display:inline-flex;align-items:center;gap:6px;font-size:12px;">
              <input type="checkbox" data-aud-speaker="1" value="${esc(sp.id)}" ${sp.recommended || sp.id === script.default_speaker ? "checked" : ""} />
              <span>${esc(sp.name)}</span>
            </label>
          `,
          )
          .join("")}
      </div>
      ${
        auditions.length
          ? `<div class="exp-audition-list">
              ${auditions
                .map(
                  (a) => `
                <div class="exp-audition-row">
                  <div style="font-size:12px;font-weight:600;color:var(--ink-2)">${esc(a.filename)} ${a.is_bgm_mix ? "· 含 105 BPM BGM" : "· 纯人声"}</div>
                  <audio controls preload="none" src="${esc(a.url)}"></audio>
                </div>
              `,
                )
                .join("")}
            </div>`
          : ""
      }
      ${
        glossaryEntries.length
          ? `<div class="exp-glossary-list">
              ${glossaryEntries
                .map(
                  ([k, v], gIdx) => `
                  <div class="exp-glossary-row">
                    <input class="apple-input" data-g="${gIdx}" data-g-field="key" value="${esc(k)}" placeholder="原词" />
                    <input class="apple-input" data-g="${gIdx}" data-g-field="val" value="${esc(v)}" placeholder="口播读音" />
                    <button type="button" class="btn ghost compact" data-act="del-glossary" data-g-key="${esc(k)}">删除</button>
                  </div>
                `,
                )
                .join("")}
            </div>`
          : ""
      }
    </div>
  `;
}

function renderSidePreviewHtml() {
  const assets = state.summary?.assets || {};
  const previews = assets.previews || [];
  const frames = assets.preview_frames || [];
  const chapters = state.chaptersText || "";
  const srt = state.srtText || "";
  const latestBili = assets.latest_bilibili || null;
  const biliPill = renderBiliStatusPill(state.biliStatus);

  let mode = state.selectedMedia || "final";
  if (mode === "cover" && !assets.cover_url) mode = "final";
  if (mode === "frames" && !frames.length) mode = "final";

  let activeVideoUrl = assets.video_url || "";
  if (mode.startsWith("preview:")) {
    const sid = mode.slice("preview:".length);
    const hit = previews.find((p) => p.scene_id === sid);
    if (hit) activeVideoUrl = hit.url;
  } else if (!activeVideoUrl && previews.length && mode === "final") {
    activeVideoUrl = previews[0].url;
  }

  let stageHtml = "";
  if (mode === "cover" && assets.cover_url) {
    stageHtml = `<div class="exp-media-box"><img src="${esc(assets.cover_url)}" alt="科普动画封面" /></div>`;
  } else if (mode === "frames" && frames.length) {
    stageHtml = `
      <div class="exp-frames-grid">
        ${frames
          .map(
            (f) => `
            <button type="button" class="exp-frame-tile" data-act="open-frame" data-url="${esc(f.url)}">
              <img src="${esc(f.url)}" alt="${esc(f.filename)}" loading="lazy" />
              <div class="exp-frame-cap">${esc(f.filename)}</div>
            </button>
          `,
          )
          .join("")}
      </div>
    `;
  } else {
    stageHtml = `
      <div class="exp-media-box">
        ${
          activeVideoUrl
            ? `<video id="exp-video-player" controls preload="metadata" ${assets.cover_url ? `poster="${esc(assets.cover_url)}"` : ""} src="${esc(activeVideoUrl)}"></video>`
            : `<div class="exp-media-empty">在上方输入提示词点击「一键生成并出片」，成品会直接显示在这里。</div>`
        }
      </div>
    `;
  }

  return `
    <div class="apple-card exp-panel-card">
      <div class="exp-stage-head">
        <div class="exp-card-title">成片与素材舞台</div>
        ${
          assets.video_size_mb
            ? `<span class="badge ok">${esc(assets.video_size_mb)} MB · 1080p</span>`
            : `<span class="badge">等待出片</span>`
        }
      </div>

      <div class="exp-source-pills">
        ${
          assets.video_url
            ? `<button type="button" class="exp-source-pill ${mode === "final" ? "active" : ""}" data-act="pick-media" data-media="final">完整成片</button>`
            : ""
        }
        ${previews
          .map(
            (p) =>
              `<button type="button" class="exp-source-pill ${mode === "preview:" + p.scene_id ? "active" : ""}" data-act="pick-media" data-media="preview:${esc(p.scene_id)}">分镜 ${esc(p.scene_id)}</button>`,
          )
          .join("")}
        ${
          assets.cover_url
            ? `<button type="button" class="exp-source-pill ${mode === "cover" ? "active" : ""}" data-act="pick-media" data-media="cover">封面静帧</button>`
            : ""
        }
        ${
          frames.length
            ? `<button type="button" class="exp-source-pill ${mode === "frames" ? "active" : ""}" data-act="pick-media" data-media="frames">关键帧 (${frames.length})</button>`
            : ""
        }
      </div>

      ${stageHtml}

      ${
        assets.master_audio_url
          ? `<audio class="exp-audio-player" controls preload="none" src="${esc(assets.master_audio_url)}" title="母带立体声音轨"></audio>`
          : ""
      }

      ${
        assets.video_url || assets.cover_url || assets.master_audio_url || assets.srt_url
          ? `<div class="exp-links-row">
              ${assets.video_url ? `<a class="btn secondary compact" download href="${esc(assets.video_url)}">下载 MP4</a>` : ""}
              ${assets.cover_url ? `<a class="btn secondary compact" download href="${esc(assets.cover_url)}">封面 JPG</a>` : ""}
              ${assets.master_audio_url ? `<a class="btn secondary compact" download href="${esc(assets.master_audio_url)}">音轨 WAV</a>` : ""}
              ${assets.srt_url ? `<a class="btn secondary compact" download href="${esc(assets.srt_url)}">字幕 SRT</a>` : ""}
            </div>`
          : ""
      }
    </div>

    <div class="apple-card exp-panel-card" id="exp-bili-summary-card">
      <div class="exp-stage-head">
        <div>
          <div class="exp-card-title">B 站直传发布</div>
          <div class="exp-card-sub">自动附带 MP4、cover.jpg、章节与标签</div>
        </div>
        <span class="${esc(biliPill.cls)}">${esc(biliPill.text)}</span>
      </div>

      ${
        latestBili
          ? `<div class="exp-bili-receipt">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:8px;">
                <span>最近投稿：${
                  latestBili.url
                    ? `<a href="${esc(latestBili.url)}" target="_blank" rel="noopener noreferrer">${esc(latestBili.bvid || latestBili.aid || "查看稿件")}</a>`
                    : `<strong>${esc(latestBili.bvid || "已提交")}</strong>`
                }</span>
                <span class="badge ok">${esc(latestBili.publish_mode === "only_self" ? "仅自己可见" : latestBili.publish_mode === "scheduled" ? "定时发布" : "公开")}</span>
              </div>
              <span style="font-size:11.5px;color:var(--muted);">${esc(latestBili.published_at || "")} · 分区 tid=${esc(latestBili.tid)}</span>
            </div>`
          : ""
      }

      <div class="exp-links-row">
        <button type="button" class="btn compact pill exp-bili-cta" id="exp-card-bili-btn" ${assets.video_url ? "" : "disabled"}>打开 B 站投稿面板</button>
        <button type="button" class="btn secondary compact" id="exp-copy-chapters" ${chapters ? "" : "disabled"}>复制章节</button>
      </div>

      ${
        chapters
          ? `<details class="exp-props-details">
              <summary>查看 B 站章节时间戳 (${chapters.split("\n").length} 章)</summary>
              <textarea readonly class="apple-input exp-chapters-area">${esc(chapters)}</textarea>
            </details>`
          : ""
      }

      ${
        srt
          ? `<details class="exp-props-details">
              <summary>查看 captions.srt 字幕全文</summary>
              <textarea readonly class="apple-input exp-props-textarea" style="min-height:110px;">${esc(srt)}</textarea>
            </details>`
          : ""
      }
    </div>
  `;
}

function renderBiliDrawerHtml() {
  if (!state.biliDrawerOpen) return "";
  const st = state.biliStatus || {};
  const pill = renderBiliStatusPill(state.biliStatus);
  const p = state.biliPreview;
  const partitions = st.partitions || [
    { tid: 231, label: "科技 · 计算机技术" },
    { tid: 201, label: "知识 · 科学科普" },
  ];
  const lines = st.lines || ["auto", "bda2", "bldsa", "tx", "alia"];
  const submits = st.submits || ["web", "app", "b-cut-android"];
  const titleVal = p?.title || `【${state.script?.series_title || ""} EP${state.script?.episode_number || ""}】${state.script?.title || ""}`;
  const baseDescVal = p?.base_desc || "";
  const tagsVal = (p?.tags || ["科普动画", "人工智能", "计算机科普"]).join(", ");
  const tidVal = p?.tid ?? 231;
  const pubMode = p?.publish_mode || "only_self";
  const includeCh = p?.include_chapters ?? true;
  const dup = p?.existing_receipt;
  const history = p?.history || state.summary?.assets?.bilibili_history || [];

  return `
    <div id="exp-bili-drawer" class="drawer-overlay" role="dialog" aria-modal="true" aria-labelledby="exp-bili-title">
      <div class="drawer-panel drawer-lg apple-drawer">
        <div class="drawer-header apple-drawer-header">
          <div class="drawer-header-copy">
            <div class="dialog-title-line">
              <h2 id="exp-bili-title">投稿到 B 站</h2>
              <span class="exp-notebook-pill">EP${esc(state.script?.episode_number || "01")}</span>
              <span class="${esc(pill.cls)}">${esc(pill.text)}</span>
            </div>
            <p class="dialog-sub">复用本机 biliup 登录态直传 ${esc(state.currentId)}.mp4，默认「仅自己可见」防误发。</p>
          </div>
          <button class="drawer-close" type="button" id="exp-bili-close" aria-label="关闭抽屉">×</button>
        </div>

        <form id="exp-bili-form" class="drawer-form">
          <div class="drawer-body">
            ${
              st.ready
                ? ""
                : `<div class="bili-setup-box">
                    <p>${
                      !st.binary?.runnable
                        ? "未检测到可执行 biliup CLI，点击一键安装后即可浏览器扫码登录。"
                        : "已检测到 biliup，但尚未找到有效的 B 站 cookies.json，请扫码完成登录。"
                    }</p>
                    <div class="bili-env-actions">
                      ${!st.binary?.runnable ? `<button id="exp-bili-install-btn" class="btn primary compact pill" type="button">一键安装 biliup</button>` : ""}
                      ${st.binary?.runnable ? `<button id="exp-bili-qr-btn" class="btn primary compact pill" type="button">浏览器内扫码登录</button>` : ""}
                      <button id="exp-bili-refresh-btn" class="btn secondary compact" type="button">重新检测</button>
                    </div>
                    <div id="exp-bili-qr-box" class="bili-qr-box" hidden>
                      <img id="exp-bili-qr-img" alt="B站扫码登录二维码" />
                      <p id="exp-bili-qr-msg">请使用手机 B 站 App 扫描二维码</p>
                      <button id="exp-bili-qr-cancel" class="btn ghost compact" type="button">取消扫码</button>
                    </div>
                    <details class="bili-cli-fallback">
                      <summary>或在终端执行登录命令</summary>
                      <div class="bili-cmd-row">
                        <code>./studio bilibili login</code>
                      </div>
                    </details>
                  </div>`
            }

            ${
              dup
                ? `<div class="bili-dup-banner">
                    <p>当前成片版本已投稿至 B 站（${esc(dup.bvid || dup.aid || "已有回执")} · ${esc(dup.published_at || "")}）。重新渲染视频后会自动解除拦截。</p>
                    <label class="bili-force-check">
                      <input id="exp-bili-force" name="force" type="checkbox" />
                      <span>确认重复投稿此成片</span>
                    </label>
                  </div>`
                : ""
            }

            <div class="apple-subcard settings-group">
              <div class="field-row">
                <div class="desc-head">
                  <label for="exp-bili-input-title">视频标题</label>
                  <span id="exp-bili-title-count" class="char-pill">${titleVal.length} / 80</span>
                </div>
                <input id="exp-bili-input-title" name="title" class="apple-input" type="text" maxlength="80" required value="${esc(titleVal)}" />
              </div>

              <div class="field-row">
                <div class="desc-head">
                  <label for="exp-bili-input-desc">视频简介正文</label>
                  <span id="exp-bili-desc-count" class="char-pill">${baseDescVal.length} / 2000</span>
                </div>
                <textarea id="exp-bili-input-desc" name="desc" class="apple-input" rows="4" maxlength="2000">${esc(baseDescVal)}</textarea>
              </div>

              <label class="switch-row">
                <span class="switch-copy">
                  <strong>自动附带 B 站章节时间轴</strong>
                  <small>${state.chaptersText ? "将在投稿简介末尾自动追加 00:00 章节看点" : "暂无时间轴章节（可先对齐音频）"}</small>
                </span>
                <input id="exp-bili-include-chapters" name="include_chapters" class="switch-input" type="checkbox" ${includeCh ? "checked" : ""} />
              </label>

              <div class="field-row">
                <label for="exp-bili-input-tags">话题标签（逗号分隔，最多 10 个）</label>
                <input id="exp-bili-input-tags" name="tags" class="apple-input" type="text" value="${esc(tagsVal)}" />
              </div>

              <div class="field-row">
                <label for="exp-bili-tid-preset">投稿分区（科普/计算机推荐 231 或 201）</label>
                <div class="bili-inline-tid">
                  <select id="exp-bili-tid-preset" class="apple-input select-input">
                    ${partitions
                      .map(
                        (pt) => `<option value="${esc(pt.tid)}" ${Number(tidVal) === Number(pt.tid) ? "selected" : ""}>${esc(pt.label)} (${esc(pt.tid)})</option>`,
                      )
                      .join("")}
                    <option value="custom" ${partitions.some((pt) => Number(pt.tid) === Number(tidVal)) ? "" : "selected"}>自定义分区 ID…</option>
                  </select>
                  <input id="exp-bili-tid" name="tid" class="apple-input" type="number" min="1" required value="${esc(tidVal)}" />
                </div>
              </div>
            </div>

            <div class="apple-subcard settings-group">
              <div class="speed-row">
                <span class="speed-label">发布可见性</span>
                <input id="exp-bili-pubmode" name="publish_mode" type="hidden" value="${esc(pubMode)}" />
                <div class="apple-segmented-track seg-pills" role="radiogroup" aria-label="发布可见性">
                  <button type="button" class="exp-bili-mode-pill ${pubMode === "only_self" ? "active" : ""}" data-bili-mode="only_self">仅自己可见</button>
                  <button type="button" class="exp-bili-mode-pill ${pubMode === "scheduled" ? "active" : ""}" data-bili-mode="scheduled">定时发布</button>
                  <button type="button" class="exp-bili-mode-pill ${pubMode === "public" ? "active" : ""}" data-bili-mode="public">立即公开</button>
                </div>
              </div>
              <div id="exp-bili-sched-row" class="field-row" ${pubMode === "scheduled" ? "" : "hidden"}>
                <label for="exp-bili-dtime">定时发布时间（须晚于当前 ≥ 4 小时）</label>
                <input id="exp-bili-dtime" name="dtime" class="apple-input" type="datetime-local" value="${defaultBiliDatetimeValue()}" />
              </div>
              <div class="field-row">
                <label for="exp-bili-dynamic">空间动态文案（可选）</label>
                <input id="exp-bili-dynamic" name="dynamic" class="apple-input" type="text" maxlength="233" value="${esc(p?.dynamic || "")}" placeholder="留空则不自定义动态正文" />
              </div>
            </div>

            <details class="bili-advanced">
              <summary>高级参数（版权、线路、合集归档、保存为默认）</summary>
              <div class="apple-subcard settings-group">
                <div class="exp-field-grid-2">
                  <div class="exp-field">
                    <label>稿件类型</label>
                    <select id="exp-bili-copyright" name="copyright" class="apple-input select-input">
                      <option value="1" ${(p?.copyright ?? 1) === 1 ? "selected" : ""}>自制</option>
                      <option value="2" ${p?.copyright === 2 ? "selected" : ""}>转载</option>
                    </select>
                  </div>
                  <div class="exp-field">
                    <label>禁止转载 (仅自制有效)</label>
                    <select name="no_reprint" class="apple-input select-input">
                      <option value="true" ${p?.no_reprint !== false ? "selected" : ""}>开启禁止转载</option>
                      <option value="false" ${p?.no_reprint === false ? "selected" : ""}>允许转载</option>
                    </select>
                  </div>
                </div>
                <div class="exp-field" id="exp-bili-source-row" ${p?.copyright === 2 ? "" : "hidden"}>
                  <label>转载来源 URL 或出处</label>
                  <input name="source" class="apple-input" value="${esc(p?.source || "")}" placeholder="https://..." />
                </div>
                <div class="exp-field-grid-2">
                  <div class="exp-field">
                    <label>提交接口</label>
                    <select name="submit" class="apple-input select-input">
                      ${submits.map((m) => `<option value="${esc(m)}" ${p?.submit === m ? "selected" : ""}>${esc(m)}</option>`).join("")}
                    </select>
                  </div>
                  <div class="exp-field">
                    <label>上传线路</label>
                    <select name="line" class="apple-input select-input">
                      ${lines.map((l) => `<option value="${esc(l)}" ${p?.line === l ? "selected" : ""}>${esc(l)}</option>`).join("")}
                    </select>
                  </div>
                </div>
                <div class="exp-field">
                  <label>加入 B 站合集小节（可选）</label>
                  <div class="bili-season-row">
                    <select id="exp-bili-season-sel" class="apple-input select-input">
                      <option value="">不加入合集</option>
                      ${state.biliSeasons
                        .map(
                          (item) => `<option value="${esc(item.section_id)}" ${Number(p?.section_id) === Number(item.section_id) ? "selected" : ""}>${esc(item.label || `${item.season_name} / ${item.section_name}`)}</option>`,
                        )
                        .join("")}
                    </select>
                    <input id="exp-bili-section-id" name="section_id" class="apple-input" type="number" min="1" value="${esc(p?.section_id || "")}" placeholder="小节ID" />
                    <button id="exp-bili-load-seasons" class="btn secondary compact" type="button">读取合集</button>
                  </div>
                </div>
                <div style="display:flex;justify-content:flex-end;">
                  <button id="exp-bili-save-cfg" class="btn secondary compact" type="button">保存为科普默认投稿参数</button>
                </div>
              </div>
            </details>

            ${
              history.length
                ? `<details class="bili-advanced">
                    <summary>本剧集投稿历史回执 (${history.length})</summary>
                    <div class="apple-subcard settings-group">
                      ${history
                        .map(
                          (h) => `<div style="font-size:12px;display:flex;justify-content:space-between;gap:8px;">
                            <span>${h.url ? `<a href="${esc(h.url)}" target="_blank" rel="noopener noreferrer">${esc(h.bvid || h.aid)}</a>` : esc(h.bvid || "已提交")} · ${esc(h.title || "")}</span>
                            <span style="color:var(--muted);flex-shrink:0;">${esc(h.published_at || "")}</span>
                          </div>`,
                        )
                        .join("")}
                    </div>
                  </details>`
                : ""
            }

            ${state.biliDryRunOutput ? `<pre class="exp-dryrun-pre">${esc(state.biliDryRunOutput)}</pre>` : ""}
            <p class="form-error" id="exp-bili-error" role="alert" ${state.biliError ? "" : "hidden"}>${esc(state.biliError)}</p>
          </div>

          <div class="drawer-footer">
            <div class="dialog-footer-actions" style="justify-content:space-between;width:100%;">
              <button id="exp-bili-dryrun-btn" class="btn secondary compact" type="button" ${p ? "" : "disabled"}>预演命令 (Dry Run)</button>
              <div style="display:flex;gap:8px;">
                <button class="btn secondary compact" type="button" id="exp-bili-cancel-btn">取消</button>
                <button id="exp-bili-submit-btn" class="btn compact pill exp-bili-cta" type="submit" ${st.ready && p ? "" : "disabled"}>确认投稿到 B 站</button>
              </div>
            </div>
          </div>
        </form>
      </div>
    </div>
  `;
}

function renderAll() {
  const host = document.getElementById("explainer-panel");
  if (!host) return;
  const portals = getPortalRoot();

  const episodes = state.episodes || [];
  const script = state.script;
  const assets = state.summary?.assets || {};
  const hasVideo = Boolean(assets.video_url);
  const latestBili = assets.latest_bilibili || null;
  const durStr =
    state.summary?.duration_sec != null
      ? `${state.summary.duration_sec}s`
      : "未对齐";

  host.innerHTML = `
    <div class="exp-shell">
      ${renderPromptHeroHtml()}

      ${
        script
          ? `<div class="exp-utility-bar">
              <div class="exp-utility-left">
                <select id="exp-ep-select" class="apple-input select-input exp-ep-select" aria-label="选择科普剧集">
                  ${episodes
                    .map(
                      (ep) =>
                        `<option value="${esc(ep.episode_id)}" ${ep.episode_id === state.currentId ? "selected" : ""}>EP${esc(ep.episode_number)} · ${esc(ep.title)}</option>`,
                    )
                    .join("")}
                </select>
                <span class="exp-meta-inline">${esc(durStr)} · ${script.scenes.length} 分镜 · ${esc(speakerDisplayName(script.default_speaker))}</span>
                ${
                  latestBili?.url
                    ? `<a class="exp-bv-badge" href="${esc(latestBili.url)}" target="_blank" rel="noopener noreferrer">${esc(latestBili.bvid || "已投稿 B 站")} ↗</a>`
                    : ""
                }
              </div>

              <div class="exp-utility-right">
                <span id="exp-dirty-badge" class="exp-dirty-pill" ${isDirty() ? "" : "hidden"}>未保存</span>
                <button type="button" class="btn primary compact pill" id="exp-save-btn" ${isDirty() ? "" : "hidden disabled"}>保存修改</button>
                <button type="button" class="btn secondary compact pill" id="exp-build-btn">增量渲染</button>
                <button type="button" class="btn compact pill exp-bili-cta" id="exp-open-bili-btn" ${hasVideo ? "" : "disabled"}>投稿 B 站</button>
                <div class="exp-more-wrap">
                  <button type="button" class="btn secondary compact" id="exp-more-btn" aria-expanded="${state.moreMenuOpen}">⋯</button>
                  <div class="exp-more-menu" id="exp-more-menu" ${state.moreMenuOpen ? "" : "hidden"}>
                    <button type="button" id="exp-new-btn">+ 新建空白剧集</button>
                    <button type="button" id="exp-check-btn">静态预检脚本</button>
                    <button type="button" id="exp-audio-only-btn">仅合成配音与时间轴</button>
                    <button type="button" id="exp-force-btn">强制全量重渲</button>
                  </div>
                </div>
              </div>
            </div>

            <div id="exp-job-strip" class="apple-card exp-job-strip" hidden>
              <div class="exp-job-row">
                <div class="exp-job-summary">
                  <strong data-job-title>任务状态</strong>
                  <span data-job-state class="badge run">运行中</span>
                </div>
                <button type="button" class="btn ghost compact" id="exp-toggle-logs">查看日志 ▾</button>
              </div>
              <pre data-job-logs class="exp-log-box" hidden></pre>
            </div>

            <div class="exp-grid">
              <div class="exp-col-main">
                <div class="exp-subtabs-row">
                  <div class="exp-subtabs" role="tablist">
                    <button type="button" class="exp-subtab ${state.subtab === "outline" ? "active" : ""}" data-act="subtab" data-tab="outline">脚本大纲</button>
                    <button type="button" class="exp-subtab ${state.subtab === "scenes" ? "active" : ""}" data-act="subtab" data-tab="scenes">高级精修</button>
                    <button type="button" class="exp-subtab ${state.subtab === "voice" ? "active" : ""}" data-act="subtab" data-tab="voice">音色与封面</button>
                  </div>
                </div>
                ${
                  state.subtab === "outline"
                    ? renderOutlineTabHtml()
                    : state.subtab === "scenes"
                      ? renderAdvancedScenesTabHtml()
                      : renderVoiceAndCoverTabHtml()
                }
              </div>

              <aside class="exp-col-side">
                ${renderSidePreviewHtml()}
              </aside>
            </div>`
          : `<div id="exp-job-strip" class="apple-card exp-job-strip" hidden>
              <div class="exp-job-row">
                <div class="exp-job-summary">
                  <strong data-job-title>任务状态</strong>
                  <span data-job-state class="badge run">运行中</span>
                </div>
                <button type="button" class="btn ghost compact" id="exp-toggle-logs">查看日志 ▾</button>
              </div>
              <pre data-job-logs class="exp-log-box" hidden></pre>
            </div>
            <div class="apple-card exp-panel-card" style="align-items:flex-start;">
              <strong>还没有科普动画剧集</strong>
              <span class="exp-card-sub">在上方输入任意主题提示词点击「一键生成并出片」，或手动创建一个空白剧集。</span>
              <button type="button" class="btn secondary compact" id="exp-new-btn">+ 新建空白剧集</button>
            </div>`
      }
    </div>
  `;

  portals.innerHTML = `
    <div id="exp-create-modal" class="exp-modal-backdrop" ${state.createOpen ? "" : "hidden"}>
      <form id="exp-create-form" class="apple-card exp-modal-card">
        <div style="display:flex;align-items:center;justify-content:space-between;">
          <h3 style="margin:0;font-size:17px;">新建空白科普剧集</h3>
          <button type="button" class="btn ghost compact" id="exp-create-close">关闭</button>
        </div>
        <div class="exp-field-grid-2">
          <div class="exp-field">
            <label>剧集 ID (英文/数字)</label>
            <input name="episode_id" class="apple-input" required pattern="[A-Za-z0-9][A-Za-z0-9._-]*" placeholder="ep02-attention" />
          </div>
          <div class="exp-field">
            <label>期号</label>
            <input name="episode_number" class="apple-input" required value="${String(episodes.length + 1).padStart(2, "0")}" />
          </div>
        </div>
        <div class="exp-field">
          <label>系列名</label>
          <input name="series_title" class="apple-input" required value="AI 黑盒手记" />
        </div>
        <div class="exp-field">
          <label>剧集主标题</label>
          <input name="title" class="apple-input" required placeholder="例如：1 分钟看懂 Self-Attention 是怎么对齐词与词的？" />
        </div>
        <div style="display:flex;justify-content:flex-end;gap:8px;">
          <button type="button" class="btn secondary compact" id="exp-create-cancel">取消</button>
          <button type="submit" class="btn primary compact pill">创建并载入</button>
        </div>
      </form>
    </div>

    ${renderBiliDrawerHtml()}

    <div id="exp-lightbox" class="exp-modal-backdrop" ${state.lightboxUrl ? "" : "hidden"}>
      <img class="exp-lightbox-img" src="${esc(state.lightboxUrl)}" alt="关键帧放大预览" />
    </div>
  `;

  patchCheckDisplays();
  patchJobCard();
  bindPanelEvents(host, portals);
}

/* ===== Event Binding ===== */

function collectBiliFormRequest(form) {
  const fd = new FormData(form);
  const modeVal = String(fd.get("publish_mode") || "only_self");
  const req = {
    title: String(fd.get("title") || "").trim(),
    desc: String(fd.get("desc") || "").trim(),
    tags: String(fd.get("tags") || "").trim(),
    tid: Number(fd.get("tid") || 231),
    publish_mode: modeVal,
    include_chapters: Boolean(form.querySelector("#exp-bili-include-chapters")?.checked),
    dynamic: String(fd.get("dynamic") || "").trim(),
    copyright: Number(fd.get("copyright") || 1),
    no_reprint: String(fd.get("no_reprint") || "true") === "true",
    source: String(fd.get("source") || "").trim(),
    submit: String(fd.get("submit") || "web"),
    line: String(fd.get("line") || "auto"),
    force: Boolean(form.querySelector("#exp-bili-force")?.checked),
  };
  const secRaw = String(fd.get("section_id") || "").trim();
  if (secRaw) req.section_id = Number(secRaw);
  if (modeVal === "scheduled") req.dtime = String(fd.get("dtime") || "").trim();
  return req;
}

function bindPanelEvents(host, portals = getPortalRoot()) {
  const safe = (fn) => async (e) => {
    try {
      await fn(e);
    } catch (err) {
      state.notice(err.message);
    }
  };

  // Prompt Composer bindings
  const promptInput = host.querySelector("#exp-prompt-input");
  promptInput?.addEventListener("input", (e) => {
    state.promptText = e.target.value;
  });
  promptInput?.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
      e.preventDefault();
      void safe(() => triggerPromptGenerate())(e);
    }
  });
  host.querySelector("#exp-prompt-duration")?.addEventListener("change", (e) => {
    state.promptDuration = Number(e.target.value) || 60;
  });
  host.querySelector("#exp-prompt-speaker")?.addEventListener("change", (e) => {
    state.promptSpeaker = e.target.value;
  });
  host.querySelector("#exp-prompt-autobuild")?.addEventListener("change", (e) => {
    state.promptAutoBuild = Boolean(e.target.checked);
    const cta = host.querySelector("#exp-generate-btn");
    if (cta) {
      const isRevise = state.promptMode === "revise" && Boolean(state.script);
      cta.textContent = isRevise
        ? state.promptAutoBuild
          ? "✨ 改写并重新出片"
          : "✨ AI 改写脚本"
        : state.promptAutoBuild
          ? "✨ 一键生成并出片"
          : "✨ 生成分镜脚本";
    }
  });
  host.querySelector("#exp-generate-btn")?.addEventListener(
    "click",
    safe(() => triggerPromptGenerate()),
  );

  // Episode switcher & utility toolbar
  host.querySelector("#exp-ep-select")?.addEventListener(
    "change",
    safe(async (e) => {
      if (isDirty()) await saveScriptIfNeeded(false);
      await loadEpisode(e.target.value);
    }),
  );

  host.querySelector("#exp-new-btn")?.addEventListener("click", () => {
    state.moreMenuOpen = false;
    state.createOpen = true;
    renderAll();
  });

  host.querySelector("#exp-more-btn")?.addEventListener("click", (e) => {
    e.stopPropagation();
    state.moreMenuOpen = !state.moreMenuOpen;
    const menu = host.querySelector("#exp-more-menu");
    if (menu) menu.hidden = !state.moreMenuOpen;
    e.currentTarget.setAttribute("aria-expanded", String(state.moreMenuOpen));
  });

  host.querySelector("#exp-toggle-logs")?.addEventListener("click", () => {
    state.logsExpanded = !state.logsExpanded;
    patchJobCard();
  });

  const closeModal = () => {
    state.createOpen = false;
    const modal = portals.querySelector("#exp-create-modal");
    if (modal) modal.hidden = true;
  };
  portals.querySelector("#exp-create-close")?.addEventListener("click", closeModal);
  portals.querySelector("#exp-create-cancel")?.addEventListener("click", closeModal);
  portals.querySelector("#exp-create-form")?.addEventListener(
    "submit",
    safe(async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const body = {
        episode_id: String(fd.get("episode_id") || "").trim(),
        episode_number: String(fd.get("episode_number") || "02").trim(),
        series_title: String(fd.get("series_title") || "AI 黑盒手记").trim(),
        title: String(fd.get("title") || "").trim(),
      };
      const created = await expApi("episodes", "POST", body);
      state.createOpen = false;
      const list = await expApi("episodes");
      state.episodes = list.episodes || [];
      await loadEpisode(created.episode.episode_id);
      state.notice(`已创建空白剧集 ${created.episode.episode_id}`);
    }),
  );

  host.querySelector("#exp-check-btn")?.addEventListener("click", () => {
    state.moreMenuOpen = false;
    void runLiveCheck(true);
  });
  host.querySelector("#exp-save-btn")?.addEventListener(
    "click",
    safe(() => saveScriptIfNeeded(true)),
  );
  host.querySelector("#exp-audio-only-btn")?.addEventListener(
    "click",
    safe(() => {
      state.moreMenuOpen = false;
      return triggerBuild({ skipRender: true });
    }),
  );
  host.querySelector("#exp-build-btn")?.addEventListener(
    "click",
    safe(() => triggerBuild({ force: false })),
  );
  host.querySelector("#exp-force-btn")?.addEventListener(
    "click",
    safe(() => {
      state.moreMenuOpen = false;
      return triggerBuild({ force: true });
    }),
  );
  host.querySelector("#exp-audition-btn")?.addEventListener(
    "click",
    safe(() => triggerAudition()),
  );
  host.querySelector("#exp-copy-chapters")?.addEventListener(
    "click",
    safe(async (e) => {
      await state.copyText(state.chaptersText, "已复制 B 站章节时间戳", e.currentTarget);
    }),
  );

  host.querySelector("#exp-open-bili-btn")?.addEventListener(
    "click",
    safe(() => openBilibiliDrawer()),
  );
  host.querySelector("#exp-card-bili-btn")?.addEventListener(
    "click",
    safe(() => openBilibiliDrawer()),
  );

  // Bilibili Drawer interactions
  const drawer = portals.querySelector("#exp-bili-drawer");
  if (drawer) {
    drawer.addEventListener("click", (e) => {
      if (e.target === drawer) closeBilibiliDrawer();
    });
    drawer.querySelector("#exp-bili-close")?.addEventListener("click", closeBilibiliDrawer);
    drawer.querySelector("#exp-bili-cancel-btn")?.addEventListener("click", closeBilibiliDrawer);

    const titleIn = drawer.querySelector("#exp-bili-input-title");
    const descIn = drawer.querySelector("#exp-bili-input-desc");
    titleIn?.addEventListener("input", () => {
      const el = drawer.querySelector("#exp-bili-title-count");
      if (el) el.textContent = `${titleIn.value.length} / 80`;
    });
    descIn?.addEventListener("input", () => {
      const el = drawer.querySelector("#exp-bili-desc-count");
      if (el) el.textContent = `${descIn.value.length} / 2000`;
    });

    const tidPreset = drawer.querySelector("#exp-bili-tid-preset");
    const tidInput = drawer.querySelector("#exp-bili-tid");
    tidPreset?.addEventListener("change", () => {
      if (tidPreset.value !== "custom" && tidInput) tidInput.value = tidPreset.value;
    });
    tidInput?.addEventListener("input", () => {
      if (!tidPreset) return;
      const hit = Array.from(tidPreset.options).some((o) => o.value === tidInput.value);
      tidPreset.value = hit ? tidInput.value : "custom";
    });

    drawer.querySelectorAll(".exp-bili-mode-pill").forEach((pillBtn) => {
      pillBtn.addEventListener("click", () => {
        const nextMode = pillBtn.dataset.biliMode;
        const hiddenInput = drawer.querySelector("#exp-bili-pubmode");
        const schedRow = drawer.querySelector("#exp-bili-sched-row");
        if (hiddenInput) hiddenInput.value = nextMode;
        if (schedRow) schedRow.hidden = nextMode !== "scheduled";
        drawer.querySelectorAll(".exp-bili-mode-pill").forEach((b) => {
          b.classList.toggle("active", b === pillBtn);
        });
      });
    });

    const cpSelect = drawer.querySelector("#exp-bili-copyright");
    cpSelect?.addEventListener("change", () => {
      const srcRow = drawer.querySelector("#exp-bili-source-row");
      if (srcRow) srcRow.hidden = cpSelect.value !== "2";
    });

    const secSelect = drawer.querySelector("#exp-bili-season-sel");
    const secInput = drawer.querySelector("#exp-bili-section-id");
    secSelect?.addEventListener("change", () => {
      if (secInput) secInput.value = secSelect.value;
    });

    drawer.querySelector("#exp-bili-load-seasons")?.addEventListener(
      "click",
      safe(async (e) => {
        const btn = e.currentTarget;
        const prev = btn.textContent;
        btn.disabled = true;
        btn.textContent = "读取中…";
        try {
          const res = await rootApi("bilibili/seasons");
          state.biliSeasons = res.items || [];
          if (secSelect) {
            const cur = secInput?.value || "";
            secSelect.replaceChildren();
            const none = document.createElement("option");
            none.value = "";
            none.textContent = "不加入合集";
            secSelect.append(none);
            for (const item of state.biliSeasons) {
              const opt = document.createElement("option");
              opt.value = String(item.section_id);
              opt.textContent =
                item.label || `${item.season_name} / ${item.section_name}`;
              secSelect.append(opt);
            }
            secSelect.value = cur;
          }
          state.notice(`已加载 ${state.biliSeasons.length} 个合集小节`);
        } finally {
          btn.disabled = false;
          btn.textContent = prev;
        }
      }),
    );

    drawer.querySelector("#exp-bili-refresh-btn")?.addEventListener(
      "click",
      safe(() => openBilibiliDrawer()),
    );

    drawer.querySelector("#exp-bili-install-btn")?.addEventListener(
      "click",
      safe(async (e) => {
        e.currentTarget.disabled = true;
        e.currentTarget.textContent = "安装中…";
        const res = await rootApi("bilibili/install", "POST");
        state.biliStatus = res.status;
        renderAll();
        state.notice("biliup 安装完成");
      }),
    );

    drawer.querySelector("#exp-bili-qr-btn")?.addEventListener(
      "click",
      safe(async () => {
        stopBiliQrPoll();
        const qrBox = drawer.querySelector("#exp-bili-qr-box");
        const qrImg = drawer.querySelector("#exp-bili-qr-img");
        const qrMsg = drawer.querySelector("#exp-bili-qr-msg");
        const started = await rootApi("bilibili/login/start", "POST");
        if (qrBox && qrImg && qrMsg) {
          qrBox.hidden = false;
          qrImg.src = started.qr_data_url;
          qrMsg.textContent = started.message || "请使用手机 B 站 App 扫码登录";
        }
        const pollQr = async () => {
          if (!state.biliDrawerOpen) return;
          try {
            const st = await rootApi("bilibili/login/status");
            if (st.state === "waiting") {
              state.biliQrTimer = setTimeout(pollQr, 1500);
              return;
            }
            stopBiliQrPoll();
            if (st.status) state.biliStatus = st.status;
            if (st.state === "done") {
              state.notice("B 站扫码登录成功");
              await openBilibiliDrawer();
            } else if (qrMsg) {
              qrMsg.textContent = st.message || "扫码未完成，请重试";
            }
          } catch (err) {
            stopBiliQrPoll();
            if (qrMsg) qrMsg.textContent = err.message;
          }
        };
        state.biliQrTimer = setTimeout(pollQr, 1500);
      }),
    );

    drawer.querySelector("#exp-bili-qr-cancel")?.addEventListener(
      "click",
      safe(async () => {
        stopBiliQrPoll();
        await rootApi("bilibili/login/cancel", "POST");
        await openBilibiliDrawer();
      }),
    );

    const formEl = drawer.querySelector("#exp-bili-form");
    drawer.querySelector("#exp-bili-save-cfg")?.addEventListener(
      "click",
      safe(async () => {
        const req = collectBiliFormRequest(formEl);
        await expApi("bilibili/config", "PUT", {
          tid: req.tid,
          copyright: req.copyright,
          source: req.source,
          submit: req.submit,
          line: req.line,
          publish_mode: req.publish_mode,
          no_reprint: req.no_reprint,
          include_chapters: req.include_chapters,
          dynamic_template: req.dynamic,
          section_id: req.section_id || null,
        });
        state.notice("已保存为科普动画默认 B 站投稿参数");
      }),
    );

    drawer.querySelector("#exp-bili-dryrun-btn")?.addEventListener("click", async () => {
      try {
        const req = collectBiliFormRequest(formEl);
        req.dry_run = true;
        const res = await expApi(
          `episodes/${encodeURIComponent(state.currentId)}/bilibili/publish`,
          "POST",
          req,
        );
        state.biliError = "";
        state.biliDryRunOutput = (res.command || []).join(" ");
        renderAll();
        document.querySelector(".exp-dryrun-pre")?.scrollIntoView({ block: "nearest" });
      } catch (err) {
        state.biliError = err.message;
        renderAll();
      }
    });

    formEl?.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const req = collectBiliFormRequest(formEl);
        const job = await expApi(
          `episodes/${encodeURIComponent(state.currentId)}/bilibili/publish`,
          "POST",
          req,
        );
        closeBilibiliDrawer();
        state.activeJob = job;
        state.logsExpanded = false;
        patchJobCard();
        state.notice(`已开始上传 ${state.currentId}.mp4 到 B 站`);
        void pollJob(job.job_id);
      } catch (err) {
        state.biliError = err.message;
        const errEl = drawer.querySelector("#exp-bili-error");
        if (errEl) {
          errEl.textContent = err.message;
          errEl.hidden = false;
        }
      }
    });
  }

  // Lightbox close
  const lb = portals.querySelector("#exp-lightbox");
  lb?.addEventListener("click", () => {
    state.lightboxUrl = "";
    lb.hidden = true;
  });

  // Action buttons
  host.querySelectorAll("[data-act]").forEach((btn) => {
    btn.addEventListener(
      "click",
      safe(async () => {
        const act = btn.dataset.act;
        if (act === "prompt-mode") {
          state.promptMode = btn.dataset.pmode;
          renderAll();
          document.getElementById("exp-prompt-input")?.focus();
        } else if (act === "pick-idea") {
          state.promptText = btn.dataset.idea || "";
          const ta = document.getElementById("exp-prompt-input");
          if (ta) {
            ta.value = state.promptText;
            ta.focus();
          }
        } else if (act === "subtab") {
          state.subtab = btn.dataset.tab;
          renderAll();
        } else if (act === "refine-scene") {
          state.subtab = "scenes";
          state.expandedScenes.add(btn.dataset.sceneId);
          renderAll();
          document
            .querySelector(`.exp-scene-card[data-scene-idx="${btn.dataset.sceneIdx}"]`)
            ?.scrollIntoView({ behavior: "smooth", block: "nearest" });
        } else if (act === "jump-scene") {
          const sid = btn.dataset.sceneId;
          const idx = btn.dataset.sceneIdx;
          state.expandedScenes.add(sid);
          const seek = Number(btn.dataset.seek);
          const vid = document.getElementById("exp-video-player");
          if (vid && Number.isFinite(seek) && state.selectedMedia === "final") {
            vid.currentTime = seek;
          }
          renderAll();
          const selector =
            state.subtab === "outline"
              ? `.exp-outline-card[data-scene-idx="${idx}"]`
              : `.exp-scene-card[data-scene-idx="${idx}"]`;
          document
            .querySelector(selector)
            ?.scrollIntoView({ behavior: "smooth", block: "nearest" });
        } else if (act === "toggle-scene") {
          const sid = btn.dataset.sceneId;
          if (state.expandedScenes.has(sid)) state.expandedScenes.delete(sid);
          else state.expandedScenes.add(sid);
          renderAll();
        } else if (act === "toggle-spoken") {
          state.expandedSpoken.add(btn.dataset.lineKey);
          renderAll();
        } else if (act === "preview-scene") {
          await triggerBuild({ scenes: [btn.dataset.sceneId] });
        } else if (act === "move-scene") {
          const idx = Number(btn.dataset.s);
          const dir = Number(btn.dataset.dir);
          const arr = state.script.scenes;
          const next = idx + dir;
          if (next >= 0 && next < arr.length) {
            [arr[idx], arr[next]] = [arr[next], arr[idx]];
            renderAll();
            scheduleCheck();
          }
        } else if (act === "del-scene") {
          const idx = Number(btn.dataset.s);
          if (state.script.scenes.length > 1) {
            state.script.scenes.splice(idx, 1);
            renderAll();
            scheduleCheck();
          }
        } else if (act === "add-line") {
          const sc = state.script.scenes[Number(btn.dataset.s)];
          const nextNum = sc.lines.length + 1;
          sc.lines.push({
            id: `l${nextNum}_${Date.now() % 1000}`,
            text: "这里填写新一句核心解说词。",
            spoken: null,
            direction: "",
            hold: 0.2,
            sfx_at_start: null,
            cues: [],
          });
          renderAll();
          scheduleCheck();
        } else if (act === "del-line") {
          const sc = state.script.scenes[Number(btn.dataset.s)];
          if (sc.lines.length > 1) {
            sc.lines.splice(Number(btn.dataset.l), 1);
            renderAll();
            scheduleCheck();
          }
        } else if (act === "add-cue") {
          const line =
            state.script.scenes[Number(btn.dataset.s)].lines[Number(btn.dataset.l)];
          line.cues = line.cues || [];
          line.cues.push({
            id: `cue_${Date.now() % 10000}`,
            match: line.text.slice(0, 4) || "核心",
            sfx: "wood_tick",
          });
          renderAll();
          scheduleCheck();
        } else if (act === "del-cue") {
          const line =
            state.script.scenes[Number(btn.dataset.s)].lines[Number(btn.dataset.l)];
          line.cues.splice(Number(btn.dataset.c), 1);
          renderAll();
          scheduleCheck();
        } else if (act === "reset-props") {
          const sc = state.script.scenes[Number(btn.dataset.s)];
          const defProps = state.meta?.components?.[sc.component]?.default_props;
          if (defProps) {
            sc.props = structuredClone(defProps);
            renderAll();
            scheduleCheck();
          }
        } else if (act === "pick-speaker") {
          state.script.default_speaker = btn.dataset.speaker;
          renderAll();
        } else if (act === "del-glossary") {
          delete state.script.pronunciation_map[btn.dataset.gKey];
          renderAll();
          scheduleCheck();
        } else if (act === "pick-media") {
          state.selectedMedia = btn.dataset.media;
          renderAll();
        } else if (act === "open-frame") {
          state.lightboxUrl = btn.dataset.url;
          const modal = portals.querySelector("#exp-lightbox");
          if (modal) {
            modal.querySelector("img").src = state.lightboxUrl;
            modal.hidden = false;
          }
        }
      }),
    );
  });

  // Add scene
  host.querySelector("#exp-add-scene-btn")?.addEventListener("click", () => {
    const comp = host.querySelector("#exp-new-scene-comp")?.value || "AlgoStepBoardScene";
    const meta = state.meta?.components?.[comp] || {};
    const num = state.script.scenes.length + 1;
    const newId = `s${String(num).padStart(2, "0")}_${comp.replace(/Scene$/, "").toLowerCase()}`;
    state.script.scenes.push({
      id: newId,
      component: comp,
      chapter: `${String(num).padStart(2, "0")} · ${meta.label || comp}`,
      title: meta.label || "新增分镜",
      subtitle: "",
      transition_sfx: "page_turn",
      lead_in: 0.12,
      tail_out: 0.24,
      props: structuredClone(meta.default_props || {}),
      lines: [
        {
          id: `l${num}_1`,
          text: "这一幕，我们用动画直观展示关键机制变化。",
          spoken: null,
          direction: "",
          hold: 0.22,
          sfx_at_start: null,
          cues: (meta.default_cues || []).slice(0, 1).map((cid) => ({
            id: cid,
            match: "关键机制",
            sfx: "wood_tick",
          })),
        },
      ],
    });
    state.expandedScenes.add(newId);
    renderAll();
    scheduleCheck();
  });

  // Scene / line / cue / props / voice / meta bindings
  host.querySelectorAll("[data-scene-field]").forEach((el) => {
    const evt = el.tagName === "SELECT" ? "change" : "input";
    el.addEventListener(evt, () => {
      const sc = state.script.scenes[Number(el.dataset.s)];
      const field = el.dataset.sceneField;
      sc[field] = el.value === "" && field === "transition_sfx" ? null : el.value;
      updateDirtyIndicator();
      scheduleCheck();
    });
  });

  host.querySelectorAll("[data-line-field]").forEach((el) => {
    const evt = el.tagName === "SELECT" ? "change" : "input";
    el.addEventListener(evt, () => {
      const line = state.script.scenes[Number(el.dataset.s)].lines[Number(el.dataset.l)];
      const field = el.dataset.lineField;
      if (field === "hold") line.hold = Math.max(0, Number(el.value) || 0);
      else if (field === "spoken" || field === "sfx_at_start") {
        line[field] = el.value.trim() ? el.value : null;
      } else {
        line[field] = el.value;
      }
      updateDirtyIndicator();
      scheduleCheck();
    });
  });

  host.querySelectorAll("[data-cue-field]").forEach((el) => {
    const evt = el.tagName === "SELECT" ? "change" : "input";
    el.addEventListener(evt, () => {
      const cue =
        state.script.scenes[Number(el.dataset.s)].lines[Number(el.dataset.l)].cues[
          Number(el.dataset.c)
        ];
      const field = el.dataset.cueField;
      cue[field] = el.value === "" && field === "sfx" ? null : el.value;
      updateDirtyIndicator();
      scheduleCheck();
    });
  });

  host.querySelectorAll("[data-scene-props]").forEach((el) => {
    el.addEventListener("input", () => {
      const sIdx = Number(el.dataset.s);
      const statusEl = host.querySelector(`[data-props-status="${sIdx}"]`);
      try {
        const parsed = JSON.parse(el.value);
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
          throw new Error("必须是 JSON 对象");
        }
        state.script.scenes[sIdx].props = parsed;
        if (statusEl) {
          statusEl.textContent = "JSON 格式合法";
          statusEl.className = "exp-props-status";
        }
        updateDirtyIndicator();
        scheduleCheck();
      } catch (err) {
        if (statusEl) {
          statusEl.textContent = `JSON 语法错误：${err.message}`;
          statusEl.className = "exp-props-status is-err";
        }
      }
    });
  });

  host.querySelector("#exp-provider-select")?.addEventListener("change", (e) => {
    state.script.tts_provider = e.target.value;
    state.script.default_speaker =
      e.target.value === "mlx"
        ? "Vivian"
        : "zh_female_tianmeixiaoyuan_uranus_bigtts";
    renderAll();
  });
  host.querySelector("#exp-speech-rate")?.addEventListener("input", (e) => {
    state.script.speech_rate = Number(e.target.value);
    const label = e.target.previousElementSibling;
    if (label) label.textContent = `豆包语速 (${state.script.speech_rate}，建议 +12)`;
    updateDirtyIndicator();
  });
  host.querySelector("#exp-tts-context")?.addEventListener("input", (e) => {
    state.script.tts_context = e.target.value;
    updateDirtyIndicator();
  });
  host.querySelector("#exp-bgm-enabled")?.addEventListener("change", (e) => {
    state.script.bgm_enabled = Boolean(e.target.checked);
    updateDirtyIndicator();
  });
  host.querySelector("#exp-bgm-gain")?.addEventListener("input", (e) => {
    state.script.bgm_gain = Number(e.target.value);
    const label = e.target.previousElementSibling;
    if (label) label.textContent = `BGM 增益 (${state.script.bgm_gain.toFixed(2)})`;
    updateDirtyIndicator();
  });

  host.querySelector("#exp-add-glossary")?.addEventListener("click", () => {
    state.script.pronunciation_map = state.script.pronunciation_map || {};
    state.script.pronunciation_map[`词条${Object.keys(state.script.pronunciation_map).length + 1}`] =
      "示例读音";
    renderAll();
    scheduleCheck();
  });
  host.querySelectorAll("[data-g-field]").forEach((el) => {
    el.addEventListener("change", () => {
      const rows = Array.from(host.querySelectorAll(".exp-glossary-row"));
      const nextMap = {};
      for (const row of rows) {
        const k = row.querySelector('[data-g-field="key"]')?.value.trim();
        const v = row.querySelector('[data-g-field="val"]')?.value.trim();
        if (k && v) nextMap[k] = v;
      }
      state.script.pronunciation_map = nextMap;
      updateDirtyIndicator();
      scheduleCheck();
    });
  });

  host.querySelectorAll("[data-meta-field]").forEach((el) => {
    el.addEventListener("input", () => {
      const f = el.dataset.metaField;
      if (f === "fps" || f === "width" || f === "height") {
        state.script[f] = Number(el.value) || state.script[f];
      } else {
        state.script[f] = el.value;
      }
      const mock = host.querySelector("#exp-cover-live-mock");
      if (mock) {
        const hlEl = mock.querySelector("[data-cover-headline]");
        const badgeEl = mock.querySelector("[data-cover-badge]");
        const fullEl = mock.querySelector("[data-cover-full-title]");
        if (hlEl) {
          hlEl.innerHTML = buildCoverHeadlineMarkup(
            state.script.cover_headline || state.script.title,
            state.script.cover_highlight,
          );
        }
        if (badgeEl) badgeEl.textContent = state.script.cover_badge || state.script.series_title;
        if (fullEl) fullEl.textContent = state.script.title;
      }
      updateDirtyIndicator();
    });
  });
}
