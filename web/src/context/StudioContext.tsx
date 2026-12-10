import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { explainerApi, newsApi, rootApi } from "../lib/api";
import {
  readPendingDrafts,
  readStoredChannel,
  readStoredTheme,
  readStoredWorkspace,
  writePendingDrafts,
  writeStoredChannel,
  writeStoredTheme,
  writeStoredWorkspace,
} from "../lib/storage";
import type {
  ChannelInfo,
  EditionData,
  EditionSummary,
  EnvCard,
  ExplainerCheckReport,
  ExplainerDetail,
  ExplainerEpisodeSummary,
  ExplainerJob,
  ExplainerMeta,
  ExplainerScript,
  ExplainerSubtab,
  LangCode,
  LibraryResponse,
  NewsViewId,
  TargetId,
  TargetProfile,
  TaskItem,
  ThemeMode,
  ViewId,
  WorkspaceId,
} from "../lib/types";

export const VIEW_LABELS: Record<ViewId, string> = {
  film: "出片与发布",
  edit: "稿件审阅台",
  tasks: "任务与流水线",
  program: "节目与视听",
  explainer: "科普动画工坊",
  environment: "环境与维护",
};

const CHANNEL_FALLBACK: ChannelInfo = {
  id: "ai",
  label: "AI 快讯",
  label_en: "AI Daily",
  scope: "",
  source_label: "何夕 2077 日报",
  source_kind: "hex2077",
  accent: "#007aff",
  douyin_tags: "#AI快讯 #科技资讯",
  sections: [],
  builtin: true,
};

function parseHash(hash: string): { view: ViewId; taskId: string | null } {
  const clean = (hash || "").replace(/^#\/?/, "");
  if (clean.startsWith("tasks")) {
    const m = clean.match(/^tasks\/([0-9a-f]{32})$/);
    return { view: "tasks", taskId: m ? m[1] : null };
  }
  if (clean.startsWith("explainer")) return { view: "explainer", taskId: null };
  if (clean.startsWith("edit")) return { view: "edit", taskId: null };
  if (clean.startsWith("program")) return { view: "program", taskId: null };
  if (clean.startsWith("environment")) return { view: "environment", taskId: null };
  return { view: "film", taskId: null };
}

function isNewsView(v: ViewId): v is NewsViewId {
  return v === "film" || v === "edit" || v === "tasks" || v === "program";
}

function isLiveTask(t: TaskItem): boolean {
  return t.state === "queued" || t.state === "running";
}

export interface ExplainerPromptIntent {
  mode: "new" | "revise";
  text?: string;
  nonce: number;
}

export interface DirtyHandler {
  isDirty: () => boolean;
  title?: string;
  description?: string;
  save?: () => Promise<void>;
}

export interface ConfirmState {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  destructive?: boolean;
}

interface StudioContextValue {
  // Theme & Shell
  theme: ThemeMode;
  toggleTheme: () => void;
  workspace: WorkspaceId;
  view: ViewId;
  lastNewsView: NewsViewId;
  navigateToView: (next: ViewId, opts?: { taskId?: string | null }) => Promise<boolean>;
  switchWorkspace: (
    next: WorkspaceId,
    opts?: { episodeId?: string; subtab?: ExplainerSubtab },
  ) => Promise<void>;

  // News Workspace State
  booting: boolean;
  channels: ChannelInfo[];
  channelActive: Record<string, number>;
  currentChannel: string;
  activeChannel: ChannelInfo;
  library: EditionSummary[];
  targets: TargetProfile[];
  edition: EditionData | null;
  currentLang: LangCode;
  selectedTarget: TargetId;
  setSelectedTarget: (t: TargetId) => void;
  selectedStoryIdx: number;
  setSelectedStoryIdx: (idx: number) => void;
  tasks: TaskItem[];
  selectedTaskId: string | null;
  setSelectedTaskId: (id: string | null) => void;
  pendingDrafts: Record<string, string>;
  draftKeyFor: (storyId: string, lang?: LangCode, editionId?: string) => string;
  getStoryDraft: (storyId: string) => string | undefined;
  setStoryDraft: (storyId: string, text: string | undefined) => void;
  hasUnsavedLang: (lang: LangCode) => boolean;
  switchChannel: (nextId: string) => Promise<void>;
  switchLang: (nextLang: LangCode) => Promise<void>;
  reloadEdition: (eid: string, retainSelection?: boolean) => Promise<void>;
  refreshAll: () => Promise<void>;
  syncNewsTasks: () => Promise<void>;
  launchNewsJob: (payload: Record<string, unknown>) => Promise<TaskItem>;
  setChannels: React.Dispatch<React.SetStateAction<ChannelInfo[]>>;

  // Explainer Workspace State
  explainerMeta: ExplainerMeta | null;
  explainerEpisodes: ExplainerEpisodeSummary[];
  explainerCurrentId: string;
  explainerDetail: ExplainerDetail | null;
  explainerScript: ExplainerScript | null;
  explainerCheck: ExplainerCheckReport | null;
  explainerDirty: boolean;
  explainerSubtab: ExplainerSubtab;
  setExplainerSubtab: (tab: ExplainerSubtab) => void;
  explainerActiveJob: ExplainerJob | null;
  explainerJobs: ExplainerJob[];
  explainerPromptIntent: ExplainerPromptIntent | null;
  triggerExplainerPrompt: (opts: { mode: "new" | "revise"; text?: string }) => void;
  explainerAdvancedOpen: boolean;
  setExplainerAdvancedOpen: React.Dispatch<React.SetStateAction<boolean>>;
  explainerCreateOpen: boolean;
  setExplainerCreateOpen: React.Dispatch<React.SetStateAction<boolean>>;
  explainerBiliOpen: boolean;
  setExplainerBiliOpen: React.Dispatch<React.SetStateAction<boolean>>;
  loadExplainerOverview: (preferredId?: string | null) => Promise<void>;
  selectExplainerEpisode: (episodeId: string) => Promise<void>;
  updateExplainerScript: (
    updater: (prev: ExplainerScript) => ExplainerScript,
    runCheck?: boolean,
  ) => void;
  saveExplainerScript: (showToast?: boolean) => Promise<void>;
  runExplainerCheck: (announce?: boolean) => Promise<void>;
  trackExplainerJob: (job: ExplainerJob) => void;

  // Global Environment & UI Overlays
  envCards: EnvCard[];
  envHealthy: boolean;
  refreshEnvCards: () => Promise<void>;
  globalTasksOpen: boolean;
  setGlobalTasksOpen: React.Dispatch<React.SetStateAction<boolean>>;
  logsOpen: boolean;
  setLogsOpen: React.Dispatch<React.SetStateAction<boolean>>;
  commandPaletteOpen: boolean;
  setCommandPaletteOpen: React.Dispatch<React.SetStateAction<boolean>>;
  shortcutsOpen: boolean;
  setShortcutsOpen: React.Dispatch<React.SetStateAction<boolean>>;
  editionDrawerOpen: boolean;
  setEditionDrawerOpen: React.Dispatch<React.SetStateAction<boolean>>;
  produceDrawerOpen: boolean;
  setProduceDrawerOpen: React.Dispatch<React.SetStateAction<boolean>>;
  coverageDrawerOpen: boolean;
  setCoverageDrawerOpen: React.Dispatch<React.SetStateAction<boolean>>;
  biliNewsDrawerOpen: boolean;
  setBiliNewsDrawerOpen: React.Dispatch<React.SetStateAction<boolean>>;
  youtubeDrawerOpen: boolean;
  setYoutubeDrawerOpen: React.Dispatch<React.SetStateAction<boolean>>;
  mobileSidebarOpen: boolean;
  setMobileSidebarOpen: React.Dispatch<React.SetStateAction<boolean>>;
  lightbox: { url: string; title: string } | null;
  setLightbox: React.Dispatch<React.SetStateAction<{ url: string; title: string } | null>>;

  // Feedback, Guards & Shortcuts
  toastMessage: string | null;
  notice: (msg: string) => void;
  confirmState: ConfirmState;
  resolveConfirm: (accepted: boolean) => void;
  confirm: (opts: Omit<ConfirmState, "open">) => Promise<boolean>;
  registerDirtyHandler: (handler: DirtyHandler | null) => void;
  speechRate: number;
  setSpeechRate: React.Dispatch<React.SetStateAction<number>>;
}

const StudioContext = createContext<StudioContextValue | null>(null);

export function StudioProvider({ children }: { children: React.ReactNode }) {
  const initialUrl = useMemo(() => {
    const params = new URLSearchParams(window.location.search);
    const urlChannel = params.get("channel") || "";
    const parsed = parseHash(window.location.hash);
    const savedWs = readStoredWorkspace();
    const ws: WorkspaceId =
      parsed.view === "explainer"
        ? "explainer"
        : parsed.view === "environment" && !urlChannel && savedWs === "explainer"
          ? "explainer"
          : "news";
    const lastNews: NewsViewId = isNewsView(parsed.view) ? parsed.view : "film";
    return { urlChannel, view: parsed.view, taskId: parsed.taskId, ws, lastNews };
  }, []);

  const [theme, setTheme] = useState<ThemeMode>(() => readStoredTheme());
  const [workspace, setWorkspace] = useState<WorkspaceId>(initialUrl.ws);
  const [view, setView] = useState<ViewId>(initialUrl.view);
  const [lastNewsView, setLastNewsView] = useState<NewsViewId>(initialUrl.lastNews);

  const [booting, setBooting] = useState(true);
  const [channels, setChannels] = useState<ChannelInfo[]>([]);
  const [channelActive, setChannelActive] = useState<Record<string, number>>({});
  const [currentChannel, setCurrentChannel] = useState<string>(
    initialUrl.urlChannel || readStoredChannel() || "ai",
  );
  const [library, setLibrary] = useState<EditionSummary[]>([]);
  const [targets, setTargets] = useState<TargetProfile[]>([]);
  const [edition, setEdition] = useState<EditionData | null>(null);
  const [currentLang, setCurrentLang] = useState<LangCode>("zh");
  const [selectedTarget, setSelectedTarget] = useState<TargetId>("bilibili");
  const [selectedStoryIdx, setSelectedStoryIdx] = useState<number>(0);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(initialUrl.taskId);
  const [pendingDrafts, setPendingDrafts] = useState<Record<string, string>>(() =>
    readPendingDrafts(),
  );
  const [speechRate, setSpeechRate] = useState<number>(1);

  // Explainer state
  const [explainerMeta, setExplainerMeta] = useState<ExplainerMeta | null>(null);
  const [explainerEpisodes, setExplainerEpisodes] = useState<ExplainerEpisodeSummary[]>([]);
  const [explainerCurrentId, setExplainerCurrentId] = useState<string>("");
  const [explainerDetail, setExplainerDetail] = useState<ExplainerDetail | null>(null);
  const [explainerScript, setExplainerScript] = useState<ExplainerScript | null>(null);
  const [explainerSavedJson, setExplainerSavedJson] = useState<string>("");
  const [explainerCheck, setExplainerCheck] = useState<ExplainerCheckReport | null>(null);
  const [explainerSubtab, setExplainerSubtab] = useState<ExplainerSubtab>("outline");
  const [explainerJobs, setExplainerJobs] = useState<ExplainerJob[]>([]);
  const [explainerActiveJob, setExplainerActiveJob] = useState<ExplainerJob | null>(null);
  const [explainerPromptIntent, setExplainerPromptIntent] =
    useState<ExplainerPromptIntent | null>(null);
  const [explainerAdvancedOpen, setExplainerAdvancedOpen] = useState(false);
  const [explainerCreateOpen, setExplainerCreateOpen] = useState(false);
  const [explainerBiliOpen, setExplainerBiliOpen] = useState(false);

  // Global & Overlay states
  const [envCards, setEnvCards] = useState<EnvCard[]>([]);
  const [globalTasksOpen, setGlobalTasksOpen] = useState(false);
  const [logsOpen, setLogsOpen] = useState(false);
  const [commandPaletteOpen, setCommandPaletteOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [editionDrawerOpen, setEditionDrawerOpen] = useState(false);
  const [produceDrawerOpen, setProduceDrawerOpen] = useState(false);
  const [coverageDrawerOpen, setCoverageDrawerOpen] = useState(false);
  const [biliNewsDrawerOpen, setBiliNewsDrawerOpen] = useState(false);
  const [youtubeDrawerOpen, setYoutubeDrawerOpen] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [lightbox, setLightbox] = useState<{ url: string; title: string } | null>(null);

  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const toastTimerRef = useRef<number | null>(null);

  const [confirmState, setConfirmState] = useState<ConfirmState>({
    open: false,
    title: "",
    description: "",
    confirmLabel: "确认",
    destructive: false,
  });
  const confirmResolveRef = useRef<((accepted: boolean) => void) | null>(null);
  const dirtyHandlerRef = useRef<DirtyHandler | null>(null);
  const editionSeqRef = useRef(0);
  const expCheckTimerRef = useRef<number | null>(null);
  const suppressHashRef = useRef(false);

  const notice = useCallback((msg: string) => {
    if (!msg) return;
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    setToastMessage(msg);
    toastTimerRef.current = window.setTimeout(() => setToastMessage(null), 3600);
  }, []);

  const confirm = useCallback((opts: Omit<ConfirmState, "open">) => {
    return new Promise<boolean>((resolve) => {
      confirmResolveRef.current = resolve;
      setConfirmState({ ...opts, open: true });
    });
  }, []);

  const resolveConfirm = useCallback((accepted: boolean) => {
    setConfirmState((prev) => ({ ...prev, open: false }));
    const fn = confirmResolveRef.current;
    confirmResolveRef.current = null;
    fn?.(accepted);
  }, []);

  const registerDirtyHandler = useCallback((handler: DirtyHandler | null) => {
    dirtyHandlerRef.current = handler;
  }, []);

  const activeChannel = useMemo(
    () => channels.find((c) => c.id === currentChannel) || channels[0] || CHANNEL_FALLBACK,
    [channels, currentChannel],
  );

  const explainerDirty = useMemo(() => {
    if (!explainerScript || !explainerSavedJson) return false;
    return JSON.stringify(explainerScript) !== explainerSavedJson;
  }, [explainerScript, explainerSavedJson]);

  const envHealthy = useMemo(() => {
    if (!envCards.length) return true;
    return envCards.filter((r) => !r.optional).every((r) => r.ready && !r.degraded);
  }, [envCards]);

  // Apply theme to DOM
  useEffect(() => {
    document.documentElement.classList.toggle("dark", theme === "dark");
    document.documentElement.style.colorScheme = theme;
    writeStoredTheme(theme);
  }, [theme]);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next = prev === "dark" ? "light" : "dark";
      notice(next === "dark" ? "已切换至深色模式" : "已切换至浅色模式");
      return next;
    });
  }, [notice]);

  // Sync body attributes, URL, and document title
  useEffect(() => {
    document.body.dataset.view = view;
    document.body.dataset.workspace = workspace;
    document.body.dataset.channel = activeChannel.id;
    writeStoredWorkspace(workspace);
    writeStoredChannel(currentChannel);

    const url = new URL(window.location.href);
    if (workspace === "news" && currentChannel && currentChannel !== "ai") {
      url.searchParams.set("channel", currentChannel);
    } else {
      url.searchParams.delete("channel");
    }
    const nextHash =
      view === "tasks"
        ? "#tasks" + (selectedTaskId ? "/" + selectedTaskId : "")
        : view === "film"
          ? ""
          : "#" + view;
    url.hash = nextHash;
    const targetUrl = url.pathname + url.search + url.hash;
    if (window.location.pathname + window.location.search + window.location.hash !== targetUrl) {
      suppressHashRef.current = true;
      window.history.replaceState(null, "", targetUrl);
      window.requestAnimationFrame(() => {
        suppressHashRef.current = false;
      });
    }

    if (view === "environment") {
      document.title = "CueStudio · 环境与维护";
    } else if (workspace === "explainer") {
      const epNum = explainerScript?.episode_number || "";
      const epTitle = explainerScript?.title || "";
      document.title = epNum
        ? `CueStudio · EP${epNum} ${epTitle}`
        : "CueStudio · 科普动画工坊";
    } else {
      document.title = `CueStudio · ${activeChannel.label}`;
    }
  }, [
    view,
    workspace,
    activeChannel.id,
    activeChannel.label,
    currentChannel,
    selectedTaskId,
    explainerScript?.episode_number,
    explainerScript?.title,
  ]);

  const guardUnsaved = useCallback(async () => {
    if (view === "explainer" && explainerDirty) {
      return confirm({
        title: "放弃未保存的科普脚本？",
        description: "当前科普剧集脚本存在尚未保存的修改，切换离开后这些改动将会丢失。",
        confirmLabel: "放弃并离开",
        destructive: true,
      });
    }
    const handler = dirtyHandlerRef.current;
    if (handler && handler.isDirty()) {
      return confirm({
        title: handler.title || "放弃未保存的更改？",
        description:
          handler.description || "当前页面存在尚未保存的配置修改，切换离开后这些改动将会丢失。",
        confirmLabel: "放弃并离开",
        destructive: true,
      });
    }
    return true;
  }, [confirm, explainerDirty, view]);

  const draftKeyFor = useCallback(
    (storyId: string, lang = currentLang, eid = edition?.id || "") =>
      `${currentChannel || "ai"}/${eid}/${lang}/${storyId}`,
    [currentChannel, currentLang, edition?.id],
  );

  const getStoryDraft = useCallback(
    (storyId: string) => {
      if (!edition) return undefined;
      return pendingDrafts[draftKeyFor(storyId)];
    },
    [draftKeyFor, edition, pendingDrafts],
  );

  const setStoryDraft = useCallback(
    (storyId: string, text: string | undefined) => {
      if (!edition) return;
      const key = draftKeyFor(storyId);
      setPendingDrafts((prev) => {
        const next = { ...prev };
        if (text === undefined) delete next[key];
        else next[key] = text;
        writePendingDrafts(next);
        return next;
      });
    },
    [draftKeyFor, edition],
  );

  const hasUnsavedLang = useCallback(
    (lang: LangCode) => {
      if (!edition) return false;
      const prefix = `${currentChannel || "ai"}/${edition.id}/${lang}/`;
      return Object.keys(pendingDrafts).some((k) => k.startsWith(prefix));
    },
    [currentChannel, edition, pendingDrafts],
  );

  const refreshEnvCards = useCallback(async () => {
    try {
      const cards = await rootApi<EnvCard[]>("environment");
      setEnvCards(cards);
    } catch {
      // Non-fatal background check
    }
  }, []);

  const loadEditionWithChannel = useCallback(
    async (
      eid: string,
      ch: string,
      lang: LangCode,
      retainSelection = false,
    ): Promise<EditionData | null> => {
      const seq = ++editionSeqRef.current;
      const data = await newsApi<EditionData>(`edition/${eid}?lang=${lang}`, ch);
      if (seq !== editionSeqRef.current) return null;
      setEdition(data);
      if (!retainSelection) {
        setSelectedStoryIdx(0);
      } else if (data.stories.length) {
        setSelectedStoryIdx((prev) => Math.min(prev, data.stories.length - 1));
      }
      return data;
    },
    [],
  );

  const reloadEdition = useCallback(
    async (eid: string, retainSelection = false) => {
      await loadEditionWithChannel(eid, currentChannel, currentLang, retainSelection);
    },
    [currentChannel, currentLang, loadEditionWithChannel],
  );

  const syncNewsTasksForChannel = useCallback(async (ch: string) => {
    const [taskList, activity] = await Promise.all([
      newsApi<TaskItem[]>("tasks", ch),
      rootApi<Record<string, number>>("channels/activity").catch(() => null),
    ]);
    setTasks(taskList);
    if (activity) setChannelActive(activity);
    return taskList;
  }, []);

  const syncNewsTasks = useCallback(async () => {
    await syncNewsTasksForChannel(currentChannel);
  }, [currentChannel, syncNewsTasksForChannel]);

  const loadExplainerEpisode = useCallback(async (episodeId: string) => {
    const res = await explainerApi<ExplainerDetail>(
      `episodes/${encodeURIComponent(episodeId)}`,
    );
    setExplainerCurrentId(episodeId);
    setExplainerDetail(res);
    setExplainerScript(res.script);
    setExplainerSavedJson(JSON.stringify(res.script));
    setExplainerCheck(res.check);
    setExplainerEpisodes((prev) => {
      const idx = prev.findIndex((e) => e.episode_id === res.episode.episode_id);
      if (idx >= 0) {
        const copy = [...prev];
        copy[idx] = res.episode;
        return copy;
      }
      return [res.episode, ...prev];
    });
  }, []);

  const loadExplainerOverview = useCallback(
    async (preferredId?: string | null) => {
      const [meta, list] = await Promise.all([
        explainerApi<ExplainerMeta>("meta"),
        explainerApi<{ episodes: ExplainerEpisodeSummary[]; jobs: ExplainerJob[] }>(
          "episodes",
        ),
      ]);
      setExplainerMeta(meta);
      const eps = list.episodes || [];
      setExplainerEpisodes(eps);
      setExplainerJobs(list.jobs || []);
      const running = (list.jobs || []).find(
        (j) => j.state === "running" || j.state === "queued",
      );
      if (running) setExplainerActiveJob(running);

      const targetId =
        preferredId && eps.some((e) => e.episode_id === preferredId)
          ? preferredId
          : explainerCurrentId && eps.some((e) => e.episode_id === explainerCurrentId)
            ? explainerCurrentId
            : eps[0]?.episode_id || "";
      if (targetId) {
        await loadExplainerEpisode(targetId);
      } else {
        setExplainerCurrentId("");
        setExplainerDetail(null);
        setExplainerScript(null);
        setExplainerSavedJson("");
        setExplainerCheck(null);
      }
    },
    [explainerCurrentId, loadExplainerEpisode],
  );

  const saveExplainerScript = useCallback(
    async (showToast = true, scriptOverride?: ExplainerScript) => {
      const targetScript = scriptOverride || explainerScript;
      if (!targetScript || !targetScript.episode_id) return;
      const res = await explainerApi<ExplainerDetail>(
        `episodes/${encodeURIComponent(targetScript.episode_id)}`,
        { method: "PUT", body: targetScript },
      );
      setExplainerScript(res.script);
      setExplainerSavedJson(JSON.stringify(res.script));
      setExplainerDetail(res);
      setExplainerCheck(res.check);
      setExplainerEpisodes((prev) =>
        prev.map((e) => (e.episode_id === res.episode.episode_id ? res.episode : e)),
      );
      if (showToast) notice("已保存科普脚本 JSON");
    },
    [explainerScript, notice],
  );

  const selectExplainerEpisode = useCallback(
    async (episodeId: string) => {
      if (!episodeId) return;
      if (episodeId === explainerCurrentId && explainerScript) return;
      if (explainerDirty) {
        await saveExplainerScript(false);
      }
      await loadExplainerEpisode(episodeId);
    },
    [
      explainerCurrentId,
      explainerDirty,
      explainerScript,
      loadExplainerEpisode,
      saveExplainerScript,
    ],
  );

  const runExplainerCheck = useCallback(
    async (announce = false, scriptToCheck?: ExplainerScript) => {
      const target = scriptToCheck || explainerScript;
      if (!target || !target.episode_id) return;
      try {
        const report = await explainerApi<ExplainerCheckReport>(
          `episodes/${encodeURIComponent(target.episode_id)}/check`,
          { method: "POST", body: { script: target } },
        );
        setExplainerCheck(report);
        if (announce) {
          notice(
            report.ok
              ? `预检通过：${report.scenes_checked} 分镜 / ${report.lines_checked} 句 / ${report.cues_checked} 节点`
              : `发现 ${report.errors.length} 处脚本问题`,
          );
        }
      } catch (err) {
        if (announce && err instanceof Error) notice(err.message);
      }
    },
    [explainerScript, notice],
  );

  const updateExplainerScript = useCallback(
    (updater: (prev: ExplainerScript) => ExplainerScript, runCheck = true) => {
      setExplainerScript((prev) => {
        if (!prev) return prev;
        const next = updater(prev);
        if (runCheck) {
          if (expCheckTimerRef.current) window.clearTimeout(expCheckTimerRef.current);
          expCheckTimerRef.current = window.setTimeout(() => {
            void runExplainerCheck(false, next);
          }, 260);
        }
        return next;
      });
    },
    [runExplainerCheck],
  );

  const trackExplainerJob = useCallback((job: ExplainerJob) => {
    setExplainerActiveJob(job);
    setExplainerJobs((prev) => [job, ...prev.filter((j) => j.job_id !== job.job_id)]);
  }, []);

  const triggerExplainerPrompt = useCallback(
    (opts: { mode: "new" | "revise"; text?: string }) => {
      setExplainerPromptIntent({
        mode: opts.mode,
        text: opts.text,
        nonce: Date.now() + Math.random(),
      });
    },
    [],
  );

  const navigateToView = useCallback(
    async (next: ViewId, opts?: { taskId?: string | null }) => {
      if (next === view && !opts?.taskId) {
        setMobileSidebarOpen(false);
        return true;
      }
      if (!(await guardUnsaved())) return false;
      setMobileSidebarOpen(false);
      if (isNewsView(next)) {
        setWorkspace("news");
        setLastNewsView(next);
      } else if (next === "explainer") {
        setWorkspace("explainer");
      }
      if (opts?.taskId !== undefined) setSelectedTaskId(opts.taskId);
      setView(next);
      if (next === "explainer") {
        void loadExplainerOverview().catch((e) => {
          if (e instanceof Error) notice(e.message);
        });
      }
      return true;
    },
    [guardUnsaved, loadExplainerOverview, notice, view],
  );

  const switchWorkspace = useCallback(
    async (
      nextWs: WorkspaceId,
      opts?: { episodeId?: string; subtab?: ExplainerSubtab },
    ) => {
      if (nextWs === "explainer") {
        if (opts?.subtab) setExplainerSubtab(opts.subtab);
        if (view === "explainer") {
          if (opts?.episodeId) await selectExplainerEpisode(opts.episodeId);
          setMobileSidebarOpen(false);
          return;
        }
        if (!(await guardUnsaved())) return;
        setMobileSidebarOpen(false);
        setWorkspace("explainer");
        setView("explainer");
        await loadExplainerOverview(opts?.episodeId || null);
        return;
      }

      if (isNewsView(view)) {
        setMobileSidebarOpen(false);
        return;
      }
      if (!(await guardUnsaved())) return;
      setMobileSidebarOpen(false);
      setWorkspace("news");
      setView(lastNewsView || "film");
    },
    [
      guardUnsaved,
      lastNewsView,
      loadExplainerOverview,
      selectExplainerEpisode,
      view,
    ],
  );

  const switchChannel = useCallback(
    async (nextId: string) => {
      const inNews = isNewsView(view);
      if (nextId === currentChannel && inNews) {
        setMobileSidebarOpen(false);
        return;
      }
      if (!(await guardUnsaved())) return;
      setMobileSidebarOpen(false);
      if (nextId === currentChannel) {
        setWorkspace("news");
        setView(lastNewsView || "film");
        return;
      }
      setWorkspace("news");
      if (!inNews) setView(lastNewsView || "film");
      setCurrentChannel(nextId);
      setSelectedTaskId(null);
      const state = await newsApi<LibraryResponse>("library", nextId);
      setChannels(state.channels || []);
      setChannelActive(state.channel_active || {});
      setLibrary(state.editions || []);
      setTargets(state.targets || []);
      if (state.editions?.length) {
        await loadEditionWithChannel(state.editions[0].id, nextId, currentLang, false);
      } else {
        setEdition(null);
      }
      await syncNewsTasksForChannel(nextId);
      try {
        const p = await newsApi<{ speech_rate?: number }>("program", nextId);
        setSpeechRate(Number(p?.speech_rate) || 1);
      } catch {
        // ignore
      }
    },
    [
      currentChannel,
      currentLang,
      guardUnsaved,
      lastNewsView,
      loadEditionWithChannel,
      syncNewsTasksForChannel,
      view,
    ],
  );

  const switchLang = useCallback(
    async (nextLang: LangCode) => {
      if (nextLang === currentLang) return;
      setCurrentLang(nextLang);
      if (edition) {
        await loadEditionWithChannel(edition.id, currentChannel, nextLang, true);
      }
    },
    [currentChannel, currentLang, edition, loadEditionWithChannel],
  );

  const launchNewsJob = useCallback(
    async (payload: Record<string, unknown>) => {
      const task = await newsApi<TaskItem>("jobs", currentChannel, {
        method: "POST",
        body: payload,
      });
      await syncNewsTasks();
      setSelectedTaskId(task.id);
      setWorkspace("news");
      setLastNewsView("tasks");
      setView("tasks");
      return task;
    },
    [currentChannel, syncNewsTasks],
  );

  const refreshAll = useCallback(async () => {
    const state = await newsApi<LibraryResponse>("library", currentChannel);
    setChannels(state.channels || []);
    setChannelActive(state.channel_active || {});
    setLibrary(state.editions || []);
    setTargets(state.targets || []);
    if (edition && state.editions.some((e) => e.id === edition.id)) {
      await loadEditionWithChannel(edition.id, currentChannel, currentLang, true);
    } else if (state.editions.length) {
      await loadEditionWithChannel(state.editions[0].id, currentChannel, currentLang, false);
    } else {
      setEdition(null);
    }
    await syncNewsTasks();
    if (view === "explainer") {
      await loadExplainerOverview();
    }
    await refreshEnvCards();
    notice("已刷新当前数据");
  }, [
    currentChannel,
    currentLang,
    edition,
    loadEditionWithChannel,
    loadExplainerOverview,
    notice,
    refreshEnvCards,
    syncNewsTasks,
    view,
  ]);

  // Initial Boot
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const storedCh = initialUrl.urlChannel ? "" : readStoredChannel();
        let lib = await newsApi<LibraryResponse>("library", initialUrl.urlChannel || "ai");
        let chosenCh = lib.channel || lib.default_channel || "ai";
        if (
          !initialUrl.urlChannel &&
          lib.default_channel === "ai" &&
          storedCh &&
          storedCh !== chosenCh &&
          lib.channels.some((c) => c.id === storedCh)
        ) {
          chosenCh = storedCh;
          lib = await newsApi<LibraryResponse>("library", chosenCh);
        }
        if (cancelled) return;
        setCurrentChannel(chosenCh);
        setChannels(lib.channels || []);
        setChannelActive(lib.channel_active || {});
        setLibrary(lib.editions || []);
        setTargets(lib.targets || []);

        if (lib.editions?.length) {
          await loadEditionWithChannel(lib.editions[0].id, chosenCh, "zh", false);
        }
        if (cancelled) return;
        await syncNewsTasksForChannel(chosenCh);
        void refreshEnvCards();
        void newsApi<{ speech_rate?: number }>("program", chosenCh)
          .then((p) => {
            if (!cancelled) setSpeechRate(Number(p?.speech_rate) || 1);
          })
          .catch(() => {});

        if (initialUrl.view === "explainer") {
          await loadExplainerOverview();
        } else {
          void explainerApi<{ episodes: ExplainerEpisodeSummary[]; jobs: ExplainerJob[] }>(
            "episodes",
          )
            .then((res) => {
              if (cancelled) return;
              setExplainerEpisodes(res.episodes || []);
              setExplainerJobs(res.jobs || []);
              const active = (res.jobs || []).find(
                (j) => j.state === "running" || j.state === "queued",
              );
              if (active) setExplainerActiveJob(active);
              if (!explainerCurrentId && res.episodes?.length) {
                setExplainerCurrentId(res.episodes[0].episode_id);
              }
            })
            .catch(() => {});
        }
      } catch (e) {
        if (e instanceof Error) notice(e.message);
      } finally {
        if (!cancelled) setBooting(false);
      }
    })();
    return () => {
      cancelled = true;
    };
    // Boot runs once on mount
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Poll News tasks + Explainer jobs smoothly
  const hasLiveNews = useMemo(() => tasks.some(isLiveTask), [tasks]);
  useEffect(() => {
    let timer: number | null = null;
    const poll = async () => {
      if (document.hidden) return;
      try {
        await syncNewsTasks();
      } catch {
        // ignore transient network glitches
      }
      if (!document.hidden) {
        const delay = hasLiveNews || view === "tasks" ? 1100 : 3500;
        timer = window.setTimeout(poll, delay);
      }
    };
    const onVis = () => {
      if (!document.hidden) {
        if (timer) window.clearTimeout(timer);
        void poll();
      }
    };
    document.addEventListener("visibilitychange", onVis);
    timer = window.setTimeout(poll, hasLiveNews || view === "tasks" ? 1100 : 3500);
    return () => {
      if (timer) window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [hasLiveNews, syncNewsTasks, view]);

  // Refresh edition after news task finishes
  const prevTasksSigRef = useRef("");
  useEffect(() => {
    const running = tasks.find((t) => t.state === "running");
    const sig = tasks
      .slice(0, 5)
      .map((t) => `${t.id}:${t.state}`)
      .join(",");
    if (prevTasksSigRef.current && prevTasksSigRef.current !== sig && !running) {
      const done = tasks.find((t) => t.state === "done");
      if (done) {
        void (async () => {
          const lib = await newsApi<LibraryResponse>("library", currentChannel);
          setLibrary(lib.editions || []);
          const targetEid =
            done.edition ||
            (typeof done.result?.edition === "string" ? done.result.edition : "") ||
            edition?.id ||
            lib.editions?.[0]?.id;
          if (targetEid && lib.editions.some((e) => e.id === targetEid)) {
            await loadEditionWithChannel(targetEid, currentChannel, currentLang, true);
          }
        })().catch(() => {});
      }
    }
    prevTasksSigRef.current = sig;
  }, [currentChannel, currentLang, edition?.id, loadEditionWithChannel, tasks]);

  // Poll active Explainer job
  const activeExpJobId =
    explainerActiveJob &&
    (explainerActiveJob.state === "running" || explainerActiveJob.state === "queued")
      ? explainerActiveJob.job_id
      : null;

  useEffect(() => {
    if (!activeExpJobId) return;
    let cancelled = false;
    let timer: number | null = null;
    const poll = async () => {
      try {
        const job = await explainerApi<ExplainerJob>(
          `jobs/${encodeURIComponent(activeExpJobId)}`,
        );
        if (cancelled) return;
        setExplainerActiveJob(job);
        setExplainerJobs((prev) => [job, ...prev.filter((j) => j.job_id !== job.job_id)]);
        if (job.state === "running" || job.state === "queued") {
          timer = window.setTimeout(poll, 1200);
          return;
        }
        if (job.state === "done") {
          const msg =
            job.kind === "audition"
              ? "音色试听对比已生成"
              : job.kind === "bilibili_publish"
                ? `B 站投稿完成：${job.result?.bvid || job.result?.aid || "已提交"}`
                : job.kind === "ai_generate"
                  ? `提示词创作完成：${job.result?.episode_id || job.episode_id}`
                  : "科普动画渲染与混音完成";
          notice(msg);
          const targetId = job.result?.episode_id || job.episode_id;
          await loadExplainerOverview(targetId);
        } else if (job.state === "failed") {
          notice(`科普任务失败：${job.error || "请展开日志查看原因"}`);
        }
      } catch (e) {
        if (!cancelled && e instanceof Error) notice(e.message);
      }
    };
    timer = window.setTimeout(poll, 900);
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [activeExpJobId, loadExplainerOverview, notice]);

  // Hashchange listener
  useEffect(() => {
    const onHashChange = () => {
      if (suppressHashRef.current) return;
      const parsed = parseHash(window.location.hash);
      if (parsed.taskId) setSelectedTaskId(parsed.taskId);
      if (parsed.view !== view) {
        void navigateToView(parsed.view, { taskId: parsed.taskId });
      }
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, [navigateToView, view]);

  // beforeunload guard
  useEffect(() => {
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      const dirty =
        (view === "explainer" && explainerDirty) || Boolean(dirtyHandlerRef.current?.isDirty());
      if (dirty) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [explainerDirty, view]);

  // Global keyboard shortcuts (⌘K, ⌘S, ?)
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCommandPaletteOpen((prev) => !prev);
        return;
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
        if (view === "explainer" && explainerDirty) {
          e.preventDefault();
          void saveExplainerScript(true).catch((err) => {
            if (err instanceof Error) notice(err.message);
          });
          return;
        }
        const handler = dirtyHandlerRef.current;
        if (handler?.isDirty() && handler.save) {
          e.preventDefault();
          void handler.save().catch((err) => {
            if (err instanceof Error) notice(err.message);
          });
        }
        return;
      }
      const tag = document.activeElement?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      if (e.key === "?" || (e.key === "/" && e.shiftKey)) {
        e.preventDefault();
        setShortcutsOpen(true);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [explainerDirty, notice, saveExplainerScript, view]);

  const value: StudioContextValue = {
    theme,
    toggleTheme,
    workspace,
    view,
    lastNewsView,
    navigateToView,
    switchWorkspace,
    booting,
    channels,
    channelActive,
    currentChannel,
    activeChannel,
    library,
    targets,
    edition,
    currentLang,
    selectedTarget,
    setSelectedTarget,
    selectedStoryIdx,
    setSelectedStoryIdx,
    tasks,
    selectedTaskId,
    setSelectedTaskId,
    pendingDrafts,
    draftKeyFor,
    getStoryDraft,
    setStoryDraft,
    hasUnsavedLang,
    switchChannel,
    switchLang,
    reloadEdition,
    refreshAll,
    syncNewsTasks,
    launchNewsJob,
    setChannels,
    explainerMeta,
    explainerEpisodes,
    explainerCurrentId,
    explainerDetail,
    explainerScript,
    explainerCheck,
    explainerDirty,
    explainerSubtab,
    setExplainerSubtab,
    explainerActiveJob,
    explainerJobs,
    explainerPromptIntent,
    triggerExplainerPrompt,
    explainerAdvancedOpen,
    setExplainerAdvancedOpen,
    explainerCreateOpen,
    setExplainerCreateOpen,
    explainerBiliOpen,
    setExplainerBiliOpen,
    loadExplainerOverview,
    selectExplainerEpisode,
    updateExplainerScript,
    saveExplainerScript,
    runExplainerCheck,
    trackExplainerJob,
    envCards,
    envHealthy,
    refreshEnvCards,
    globalTasksOpen,
    setGlobalTasksOpen,
    logsOpen,
    setLogsOpen,
    commandPaletteOpen,
    setCommandPaletteOpen,
    shortcutsOpen,
    setShortcutsOpen,
    editionDrawerOpen,
    setEditionDrawerOpen,
    produceDrawerOpen,
    setProduceDrawerOpen,
    coverageDrawerOpen,
    setCoverageDrawerOpen,
    biliNewsDrawerOpen,
    setBiliNewsDrawerOpen,
    youtubeDrawerOpen,
    setYoutubeDrawerOpen,
    mobileSidebarOpen,
    setMobileSidebarOpen,
    lightbox,
    setLightbox,
    toastMessage,
    notice,
    confirmState,
    resolveConfirm,
    confirm,
    registerDirtyHandler,
    speechRate,
    setSpeechRate,
  };

  return <StudioContext.Provider value={value}>{children}</StudioContext.Provider>;
}

export function useStudio(): StudioContextValue {
  const ctx = useContext(StudioContext);
  if (!ctx) throw new Error("useStudio must be used inside StudioProvider");
  return ctx;
}
