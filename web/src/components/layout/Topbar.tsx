import { useState } from "react";
import {
  Calendar,
  ChevronDown,
  Menu,
  Play,
  Plus,
  RefreshCw,
  Search,
} from "lucide-react";
import { useStudio, VIEW_LABELS } from "../../context/StudioContext";
import { cn, dateLabel } from "../../lib/format";
import { Button } from "../ui/Primitives";

const EXP_STAGE_SHORT: Record<string, string> = {
  starting: "准备中",
  ai_plan: "AI 编排中",
  tts: "语音合成中",
  align: "对齐混音中",
  render_scenes: "Remotion 渲染中",
  render_scene_preview: "渲染分镜预览",
  mux_audio: "封装成片中",
  audition_tts: "生成试听音色",
  bili_upload: "B 站投稿中",
};

const NEWS_STAGE_SHORT: Record<string, string> = {
  daily: "三平台出片",
  prepare: "准备图文稿",
  translate: "翻译英文稿",
  voice: "生成单条配音",
  voice_all: "批量补齐配音",
  render: "合成视频",
  publish_bilibili: "投稿 B 站",
  publish_youtube: "上传 YouTube",
};

export function Topbar() {
  const {
    workspace,
    view,
    activeChannel,
    edition,
    tasks,
    explainerScript,
    explainerEpisodes,
    explainerCurrentId,
    explainerActiveJob,
    triggerExplainerPrompt,
    setEditionDrawerOpen,
    setCoverageDrawerOpen,
    setCommandPaletteOpen,
    setGlobalTasksOpen,
    setProduceDrawerOpen,
    setMobileSidebarOpen,
    refreshAll,
    notice,
  } = useStudio();

  const [refreshing, setRefreshing] = useState(false);

  const isEditionView = view === "film" || view === "edit";
  const activeExpEp = explainerEpisodes.find(
    (e) => e.episode_id === explainerCurrentId,
  );
  const expNum = explainerScript?.episode_number || activeExpEp?.episode_number || "";
  const expTitle = explainerScript?.title || activeExpEp?.title || "";

  let crumbGroup = activeChannel.label;
  let crumbPage = VIEW_LABELS[view];
  if (view === "environment") {
    crumbGroup = "全局系统";
    crumbPage = "环境与维护";
  } else if (workspace === "explainer") {
    crumbGroup = "科普动画工坊";
    crumbPage = expNum ? `EP${expNum}${expTitle ? ` · ${expTitle}` : ""}` : "剧集工作区";
  }

  // Unified status across News + Explainer
  const liveNews = tasks.find((t) => t.state === "running") ||
    tasks.find((t) => t.state === "queued");
  const failedNews = !liveNews && tasks[0]?.state === "failed";
  const liveExp =
    explainerActiveJob &&
    (explainerActiveJob.state === "running" || explainerActiveJob.state === "queued")
      ? explainerActiveJob
      : null;
  const failedExp = !liveExp && explainerActiveJob?.state === "failed";

  let pillTone: "ready" | "running" | "error" = "ready";
  let pillLabel = view === "explainer" ? "工坊就绪" : "系统就绪";

  if (liveExp && (view === "explainer" || !liveNews)) {
    pillTone = "running";
    const stage = liveExp.progress?.stage || "";
    const cur = liveExp.progress?.current || 0;
    const tot = liveExp.progress?.total || 0;
    const pct =
      stage === "bili_upload" ? ` ${cur}%` : tot > 1 ? ` (${cur}/${tot})` : "";
    pillLabel = (EXP_STAGE_SHORT[stage] || "科普任务中") + pct;
  } else if (liveNews) {
    pillTone = "running";
    pillLabel = `${NEWS_STAGE_SHORT[liveNews.kind] || liveNews.kind}`;
  } else if (failedExp && view === "explainer") {
    pillTone = "error";
    pillLabel = "科普任务异常";
  } else if (failedNews) {
    pillTone = "error";
    pillLabel = "最近任务异常";
  } else if (failedExp) {
    pillTone = "error";
    pillLabel = "科普任务异常";
  }

  const handleRefresh = async () => {
    setRefreshing(true);
    try {
      await refreshAll();
    } catch (e) {
      if (e instanceof Error) notice(e.message);
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <header className="header-glass z-20 flex h-14 w-full min-w-0 shrink-0 items-center justify-between gap-3 border-b border-[var(--edge)] px-4 select-none lg:px-6">
      <div className="flex min-w-0 flex-1 items-center gap-2.5 overflow-hidden">
        <button
          type="button"
          onClick={() => setMobileSidebarOpen(true)}
          aria-label="打开导航栏"
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--surface-hover)] lg:hidden"
        >
          <Menu className="h-4 w-4" />
        </button>

        <div className="hidden min-w-0 flex-1 items-center gap-1.5 overflow-hidden text-[12px] text-[var(--muted)] sm:flex">
          <span className="shrink-0">{crumbGroup}</span>
          <span className="text-[var(--crumb-sep)]" aria-hidden="true">
            ›
          </span>
          <strong className="min-w-0 truncate text-[14px] font-semibold tracking-[-0.015em] text-[var(--ink)]">
            {crumbPage}
          </strong>
        </div>

        {isEditionView && (
          <button
            type="button"
            onClick={() => setEditionDrawerOpen(true)}
            className="inline-flex h-[30px] items-center gap-1.5 rounded-full border border-[var(--edge-strong)] bg-[var(--surface)] px-3 text-[12px] font-semibold whitespace-nowrap text-[var(--ink-2)] shadow-[0_1px_2px_rgba(0,0,0,0.03)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]"
          >
            <Calendar className="h-3.5 w-3.5 text-[var(--muted)]" />
            <span>{edition ? dateLabel(edition.date) : "选择期号"}</span>
            <ChevronDown className="h-3 w-3 text-[var(--muted)]" />
          </button>
        )}

        {isEditionView && edition?.coverage && (
          <button
            type="button"
            onClick={() => setCoverageDrawerOpen(true)}
            className={cn(
              "hidden h-7 items-center rounded-full px-2.5 text-[11.5px] font-semibold whitespace-nowrap md:inline-flex",
              edition.coverage.failed
                ? "bg-[var(--amber-soft)] text-[var(--amber)]"
                : "bg-[var(--green-soft)] text-[var(--green)]",
            )}
          >
            {edition.coverage.failed
              ? `信源 ${edition.coverage.ok}/${edition.coverage.total}（${edition.coverage.failed} 异常）`
              : `信源 ${edition.coverage.ok}/${edition.coverage.total} 正常`}
          </button>
        )}
      </div>

      <div className="flex shrink-0 items-center gap-2">
        <button
          type="button"
          onClick={() => setCommandPaletteOpen(true)}
          aria-label="打开快捷指令面板"
          className="inline-flex h-[30px] items-center gap-2 rounded-full border border-[var(--edge-strong)] bg-[var(--surface)] px-2.5 text-[12px] text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)] xl:w-[190px] xl:justify-between xl:px-3"
        >
          <span className="flex items-center gap-1.5">
            <Search className="h-3.5 w-3.5" />
            <span className="hidden xl:inline">搜索 / 跳转...</span>
          </span>
          <kbd className="hidden rounded bg-[var(--surface-sub)] px-1.5 py-[1px] font-[var(--mono)] text-[10.5px] font-semibold text-[var(--muted)] xl:inline">
            ⌘K
          </kbd>
        </button>

        <button
          type="button"
          id="live-status-pill"
          onClick={() => setGlobalTasksOpen(true)}
          title="打开全站任务中心抽屉"
          className={cn(
            "hidden h-[30px] items-center gap-1.5 rounded-full border px-2.5 text-[12px] font-semibold whitespace-nowrap transition sm:inline-flex",
            pillTone === "running"
              ? "border-[var(--accent)]/25 bg-[var(--accent-soft)] text-[var(--accent-text)]"
              : pillTone === "error"
                ? "border-[var(--red)]/25 bg-[var(--red-soft)] text-[var(--red)]"
                : "border-[var(--edge)] bg-[var(--surface)] text-[var(--ink-2)] hover:bg-[var(--surface-hover)]",
          )}
        >
          <span
            className={cn(
              "h-2 w-2 rounded-full",
              pillTone === "running"
                ? "animate-pulse bg-[var(--accent)]"
                : pillTone === "error"
                  ? "bg-[var(--red)]"
                  : "bg-[var(--green-dot)]",
            )}
          />
          <span>{pillLabel}</span>
        </button>

        <button
          type="button"
          onClick={handleRefresh}
          disabled={refreshing}
          title="刷新当前数据"
          aria-label="刷新当前数据"
          className="inline-flex h-[30px] w-[30px] items-center justify-center rounded-full border border-[var(--edge-strong)] bg-[var(--surface)] text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]"
        >
          <RefreshCw className={cn("h-3.5 w-3.5", refreshing && "animate-spin text-[var(--accent)]")} />
        </button>

        {workspace === "news" && view !== "environment" && (
          <Button
            variant="primary"
            size="sm"
            pill
            onClick={() => setProduceDrawerOpen(true)}
            className="h-[30px] px-3"
          >
            <Play className="h-3 w-3 fill-current" />
            <span>制作成片</span>
          </Button>
        )}

        {view === "explainer" && (
          <Button
            variant="primary"
            size="sm"
            pill
            onClick={() => triggerExplainerPrompt({ mode: "new", text: "" })}
            className="h-[30px] px-3"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>新建科普</span>
          </Button>
        )}
      </div>
    </header>
  );
}
