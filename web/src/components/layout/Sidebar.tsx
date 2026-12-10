import {
  Activity,
  Command,
  Cpu,
  FileText,
  Film,
  Moon,
  Plus,
  Sliders,
  Sparkles,
  Sun,
  Terminal,
  Waves,
  X,
} from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { cn } from "../../lib/format";
import type { ExplainerSubtab, NewsViewId } from "../../lib/types";
import { BrandLogo } from "../ui/BrandLogo";

const CHANNEL_SHORT: Record<string, string> = {
  ai: "AI",
  hardtech: "硬核",
  dev: "开发",
  auto: "汽车",
  leaderboards: "周榜",
};

export function Sidebar() {
  const {
    theme,
    toggleTheme,
    workspace,
    view,
    navigateToView,
    switchWorkspace,
    channels,
    channelActive,
    currentChannel,
    activeChannel,
    edition,
    targets,
    tasks,
    switchChannel,
    explainerEpisodes,
    explainerCurrentId,
    explainerScript,
    explainerSubtab,
    setExplainerSubtab,
    explainerActiveJob,
    selectExplainerEpisode,
    setExplainerCreateOpen,
    envHealthy,
    setLogsOpen,
    setCommandPaletteOpen,
    mobileSidebarOpen,
    setMobileSidebarOpen,
    notice,
  } = useStudio();

  const isGlobalView = view === "environment";
  const readyFilms = edition
    ? targets.filter((t) => Boolean(edition.deliveries?.[t.id]?.film)).length
    : 0;
  const activeTaskCount = tasks.filter(
    (t) => t.state === "running" || t.state === "queued",
  ).length;

  const activeEpSummary =
    explainerEpisodes.find((e) => e.episode_id === explainerCurrentId) || null;
  const currentEpNum =
    explainerScript?.episode_number || activeEpSummary?.episode_number || "";
  const currentScenesCount =
    explainerScript?.scenes?.length ?? activeEpSummary?.scenes_count ?? 0;

  const newsItems: Array<{
    id: NewsViewId;
    label: string;
    icon: typeof Film;
    tone: string;
    badge?: string;
    accentBadge?: boolean;
  }> = [
    {
      id: "film",
      label: "出片与发布",
      icon: Film,
      tone: "text-[#007aff]",
      badge: edition && targets.length ? `${readyFilms}/${targets.length}` : undefined,
    },
    {
      id: "edit",
      label: "稿件审阅台",
      icon: FileText,
      tone: "text-[#34c759]",
      badge: edition ? String(edition.stories.length) : undefined,
    },
    {
      id: "tasks",
      label: "任务与流水线",
      icon: Activity,
      tone: "text-[#ff9500]",
      badge: activeTaskCount > 0 ? String(activeTaskCount) : undefined,
      accentBadge: true,
    },
    {
      id: "program",
      label: "节目与视听",
      icon: Sliders,
      tone: "text-[#5856d6]",
    },
  ];

  const explainerItems: Array<{
    id: ExplainerSubtab;
    label: string;
    icon: typeof FileText;
    tone: string;
    badge?: string;
  }> = [
    {
      id: "outline",
      label: "剧本与分镜",
      icon: FileText,
      tone: "text-[#007aff]",
      badge: currentScenesCount ? String(currentScenesCount) : undefined,
    },
    { id: "voice", label: "音色与封面", icon: Waves, tone: "text-[#34c759]" },
  ];

  const handleAction = (fn: () => Promise<unknown>) => {
    void fn()
      .then((res) => {
        if (res !== false) setMobileSidebarOpen(false);
      })
      .catch((e) => {
        if (e instanceof Error) notice(e.message);
      });
  };

  let lastSeries = "";

  return (
    <>
      {mobileSidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/35 backdrop-blur-[4px] lg:hidden"
          onClick={() => setMobileSidebarOpen(false)}
        />
      )}

      <aside
        aria-label="主导航"
        className={cn(
          "apple-glass fixed inset-y-0 left-0 z-40 flex w-[252px] shrink-0 flex-col border-r border-[var(--edge)] select-none transition-transform duration-200 lg:static lg:h-full lg:translate-x-0 lg:transition-none",
          mobileSidebarOpen ? "translate-x-0 shadow-2xl" : "-translate-x-full",
        )}
      >
        {/* Brand Header */}
        <div className="flex h-14 shrink-0 items-center justify-between gap-2 border-b border-[var(--edge)] px-4">
          <a
            href="#/"
            onClick={(e) => {
              e.preventDefault();
              handleAction(() => switchWorkspace("news"));
            }}
            className="flex min-w-0 items-center gap-2.5 text-[var(--ink)] no-underline"
          >
            <BrandLogo size={34} />
            <div className="flex min-w-0 flex-col">
              <strong className="truncate text-[14px] leading-tight font-bold tracking-[-0.02em]">
                CueStudio
              </strong>
              <span className="truncate text-[11px] leading-tight font-medium text-[var(--muted)]">
                AI 视频制片工作室
              </span>
            </div>
          </a>
          <button
            type="button"
            onClick={() => setMobileSidebarOpen(false)}
            aria-label="关闭导航栏"
            className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--surface-hover)] lg:hidden"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Dual Workspace Switcher */}
        <div className="shrink-0 px-3 pt-2.5 pb-1">
          <div
            role="tablist"
            aria-label="切换制片工坊"
            className="grid w-full grid-cols-2 gap-0.5 rounded-[11px] bg-[var(--seg-track)] p-[3px]"
          >
            <button
              id="ws-news-btn"
              type="button"
              role="tab"
              aria-selected={workspace === "news"}
              onClick={() => handleAction(() => switchWorkspace("news"))}
              className={cn(
                "flex h-[30px] items-center justify-center gap-1.5 rounded-[8px] px-2 text-[12.5px] whitespace-nowrap transition",
                workspace === "news"
                  ? "bg-[var(--seg-active)] font-semibold text-[var(--ink)] shadow-[var(--seg-shadow)]"
                  : "font-medium text-[var(--muted)] hover:text-[var(--ink)]",
              )}
            >
              <Film className="h-3.5 w-3.5 shrink-0" />
              <span>资讯简报</span>
            </button>

            <button
              id="ws-explainer-btn"
              type="button"
              role="tab"
              aria-selected={workspace === "explainer"}
              onClick={() => handleAction(() => switchWorkspace("explainer"))}
              className={cn(
                "flex h-[30px] items-center justify-center gap-1.5 rounded-[8px] px-2 text-[12.5px] whitespace-nowrap transition",
                workspace === "explainer"
                  ? "bg-[var(--seg-active)] font-semibold text-[var(--ink)] shadow-[var(--seg-shadow)]"
                  : "font-medium text-[var(--muted)] hover:text-[var(--ink)]",
              )}
            >
              <Sparkles className="h-3.5 w-3.5 shrink-0" />
              <span>科普动画</span>
              {explainerEpisodes.length > 0 && (
                <span
                  className={cn(
                    "inline-flex h-4 min-w-4 items-center justify-center rounded-full px-1.5 text-[10.5px] leading-none font-semibold",
                    workspace === "explainer"
                      ? "bg-[var(--accent-soft)] text-[var(--accent-text)]"
                      : "bg-[var(--surface-hover)] text-[var(--muted)]",
                  )}
                >
                  {explainerEpisodes.length}
                </span>
              )}
            </button>
          </div>
        </div>

        {/* Dynamic Scope Navigation */}
        <nav className="flex flex-1 flex-col gap-4 overflow-y-auto px-3 py-3">
          {workspace === "news" ? (
            <div id="sidebar-news-pane" className="flex flex-col gap-4">
              {channels.length > 0 && (
                <div>
                  <div className="px-3 pb-1.5 text-[11px] font-semibold tracking-[0.04em] text-[var(--muted)] uppercase">
                    频道矩阵
                  </div>
                  <div className="flex flex-col gap-0.5" role="group" aria-label="频道切换">
                    {channels.map((ch) => {
                      const isCurrent = ch.id === currentChannel;
                      const busy = channelActive[ch.id] || 0;
                      return (
                        <button
                          key={ch.id}
                          type="button"
                          aria-pressed={isCurrent && !isGlobalView}
                          onClick={() => handleAction(() => switchChannel(ch.id))}
                          className={cn(
                            "flex w-full items-center justify-between gap-2 rounded-[9px] px-3 py-[7px] text-left text-[13px] transition",
                            isCurrent && !isGlobalView
                              ? "bg-[var(--surface)] font-semibold text-[var(--ink)] shadow-[0_1px_3px_rgba(0,0,0,0.08),0_0_0_1px_var(--edge)] dark:bg-white/11"
                              : isCurrent && isGlobalView
                                ? "bg-black/[0.045] font-medium text-[var(--ink)] shadow-[inset_0_0_0_1px_var(--edge)] dark:bg-white/[0.06]"
                                : "font-medium text-[var(--ink-2)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]",
                          )}
                        >
                          <span className="flex min-w-0 items-center gap-2.5">
                            <span
                              className="h-2 w-2 shrink-0 rounded-full ring-2 ring-black/5 dark:ring-white/10"
                              style={{ background: ch.accent || "#007aff" }}
                            />
                            <span className="truncate">{ch.label}</span>
                          </span>
                          {busy > 0 && (
                            <span className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-[var(--accent)] px-1.5 text-[11px] leading-none font-semibold text-white">
                              {busy}
                            </span>
                          )}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              <div>
                <div className="flex items-center justify-between gap-2 px-3 pb-1.5">
                  <span className="text-[11px] font-semibold tracking-[0.04em] text-[var(--muted)] uppercase">
                    当前频道
                  </span>
                  <span className="inline-flex max-w-[120px] items-center gap-1.5 text-[11px] font-semibold text-[var(--muted)]">
                    <span
                      className="h-1.5 w-1.5 shrink-0 rounded-full"
                      style={{ background: activeChannel.accent || "#007aff" }}
                    />
                    <span className="truncate">{activeChannel.label}</span>
                  </span>
                </div>
                <div className="flex flex-col gap-0.5">
                  {newsItems.map((item) => {
                    const Icon = item.icon;
                    const active = view === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        aria-current={active ? "page" : undefined}
                        onClick={() => handleAction(() => navigateToView(item.id))}
                        className={cn(
                          "flex w-full items-center justify-between gap-2 rounded-[9px] px-3 py-[7px] text-left text-[13px] transition",
                          active
                            ? "bg-[var(--accent)] font-semibold text-white shadow-[0_1px_3px_rgba(0,0,0,0.14)]"
                            : "font-medium text-[var(--ink-2)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]",
                        )}
                      >
                        <span className="flex min-w-0 items-center gap-2.5">
                          <Icon
                            className={cn(
                              "h-4 w-4 shrink-0",
                              active ? "text-white" : item.tone,
                            )}
                          />
                          <span className="truncate">{item.label}</span>
                        </span>
                        {item.badge && (
                          <span
                            className={cn(
                              "inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-full px-1.5 text-[11px] leading-none font-semibold",
                              active
                                ? "bg-white/22 text-white"
                                : item.accentBadge
                                  ? "bg-[var(--accent)] text-white"
                                  : "bg-[var(--surface-hover)] text-[var(--muted)]",
                            )}
                          >
                            {item.badge}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          ) : (
            <div id="sidebar-explainer-pane" className="flex flex-col gap-4">
              <div>
                <div className="flex items-center justify-between gap-2 px-3 pb-1.5">
                  <span className="text-[11px] font-semibold tracking-[0.04em] text-[var(--muted)] uppercase">
                    剧集列表
                  </span>
                  <button
                    type="button"
                    onClick={() =>
                      handleAction(async () => {
                        if (view !== "explainer") await switchWorkspace("explainer");
                        setExplainerCreateOpen(true);
                        setMobileSidebarOpen(false);
                      })
                    }
                    className="inline-flex items-center gap-0.5 rounded-md px-1.5 py-0.5 text-[11.5px] font-semibold text-[var(--accent-text)] hover:bg-[var(--accent-soft)]"
                  >
                    <Plus className="h-3 w-3" />
                    <span>新建</span>
                  </button>
                </div>

                <div className="flex flex-col gap-1" role="list" aria-label="科普动画剧集列表">
                  {explainerEpisodes.length === 0 ? (
                    <div className="mx-1 rounded-[10px] border border-dashed border-[var(--edge-strong)] p-3 text-center text-[12px] leading-relaxed text-[var(--muted)]">
                      暂无剧集，点击右上角「+ 新建」或使用 AI 导演生成
                    </div>
                  ) : (
                    explainerEpisodes.map((ep) => {
                      const series = ep.series_title || "科普系列";
                      const showSeries = series !== lastSeries;
                      lastSeries = series;
                      const isCurrent = ep.episode_id === explainerCurrentId;
                      const isRunning =
                        explainerActiveJob &&
                        explainerActiveJob.episode_id === ep.episode_id &&
                        (explainerActiveJob.state === "running" ||
                          explainerActiveJob.state === "queued");

                      return (
                        <div key={ep.episode_id}>
                          {showSeries && (
                            <div className="truncate px-3 pt-1 pb-0.5 text-[10.5px] font-semibold tracking-[0.02em] text-[var(--tertiary)]">
                              {series}
                            </div>
                          )}
                          <button
                            type="button"
                            role="listitem"
                            aria-current={isCurrent && !isGlobalView ? "true" : undefined}
                            onClick={() =>
                              handleAction(async () => {
                                if (view !== "explainer") {
                                  await switchWorkspace("explainer", {
                                    episodeId: ep.episode_id,
                                  });
                                } else {
                                  await selectExplainerEpisode(ep.episode_id);
                                }
                                setMobileSidebarOpen(false);
                              })
                            }
                            className={cn(
                              "flex w-full flex-col gap-1 rounded-[10px] px-2.5 py-2 text-left transition",
                              isCurrent && !isGlobalView
                                ? "bg-[var(--surface)] text-[var(--ink)] shadow-[0_1px_3px_rgba(0,0,0,0.08),0_0_0_1px_var(--edge)] dark:bg-white/11"
                                : isCurrent && isGlobalView
                                  ? "bg-black/[0.045] text-[var(--ink)] shadow-[inset_0_0_0_1px_var(--edge)] dark:bg-white/[0.06]"
                                  : "text-[var(--ink-2)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]",
                            )}
                          >
                            <div className="flex items-center justify-between gap-1.5">
                              <span className="rounded-full bg-[#c85a32]/12 px-1.5 py-[1px] font-[var(--mono)] text-[10.5px] font-bold text-[#c85a32] dark:bg-[#c85a32]/22 dark:text-[#ff9f78]">
                                EP{ep.episode_number || "--"}
                              </span>
                              <div className="flex items-center gap-1.5 font-[var(--mono)] text-[11px] text-[var(--muted)]">
                                {ep.assets?.latest_bilibili?.bvid && (
                                  <span className="rounded-full bg-[var(--green-soft)] px-1.5 py-[1px] font-sans text-[10px] font-semibold text-[var(--green)]">
                                    B站
                                  </span>
                                )}
                                {ep.duration_sec != null && <span>{ep.duration_sec}s</span>}
                                <span
                                  className={cn(
                                    "h-1.5 w-1.5 rounded-full",
                                    isRunning
                                      ? "animate-pulse bg-[var(--amber-dot)] ring-2 ring-[var(--amber-dot)]/25"
                                      : ep.assets?.has_video
                                        ? "bg-[var(--green-dot)]"
                                        : "bg-[var(--tertiary)]",
                                  )}
                                />
                              </div>
                            </div>
                            <span
                              className={cn(
                                "line-clamp-2 text-[12.5px] leading-snug break-words",
                                isCurrent ? "font-semibold" : "font-medium",
                              )}
                            >
                              {ep.title || ep.episode_id}
                            </span>
                          </button>
                        </div>
                      );
                    })
                  )}
                </div>
              </div>

              <div>
                <div className="flex items-center justify-between gap-2 px-3 pb-1.5">
                  <span className="text-[11px] font-semibold tracking-[0.04em] text-[var(--muted)] uppercase">
                    当前剧集
                  </span>
                  {currentEpNum && (
                    <span className="font-[var(--mono)] text-[11px] font-semibold text-[var(--muted)]">
                      EP{currentEpNum}
                    </span>
                  )}
                </div>
                <div className="flex flex-col gap-0.5">
                  {explainerItems.map((item) => {
                    const Icon = item.icon;
                    const active = view === "explainer" && explainerSubtab === item.id;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        aria-current={active ? "page" : undefined}
                        onClick={() =>
                          handleAction(async () => {
                            if (view !== "explainer") {
                              await switchWorkspace("explainer", { subtab: item.id });
                            } else {
                              setExplainerSubtab(item.id);
                            }
                            setMobileSidebarOpen(false);
                          })
                        }
                        className={cn(
                          "flex w-full items-center justify-between gap-2 rounded-[9px] px-3 py-[7px] text-left text-[13px] transition",
                          active
                            ? "bg-[var(--accent)] font-semibold text-white shadow-[0_1px_3px_rgba(0,0,0,0.14)]"
                            : "font-medium text-[var(--ink-2)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]",
                        )}
                      >
                        <span className="flex min-w-0 items-center gap-2.5">
                          <Icon
                            className={cn(
                              "h-4 w-4 shrink-0",
                              active ? "text-white" : item.tone,
                            )}
                          />
                          <span className="truncate">{item.label}</span>
                        </span>
                        {item.badge && (
                          <span
                            className={cn(
                              "inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-full px-1.5 text-[11px] leading-none font-semibold",
                              active
                                ? "bg-white/22 text-white"
                                : "bg-[var(--surface-hover)] text-[var(--muted)]",
                            )}
                          >
                            {item.badge}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          )}

          {/* Global System Pinned Bottom */}
          <div className="mt-auto border-t border-[var(--edge)] pt-3">
            <div className="px-3 pb-1.5 text-[11px] font-semibold tracking-[0.04em] text-[var(--muted)] uppercase">
              全局系统
            </div>
            <button
              id="env-tab"
              type="button"
              aria-current={view === "environment" ? "page" : undefined}
              onClick={() => handleAction(() => navigateToView("environment"))}
              className={cn(
                "flex w-full items-center justify-between gap-2 rounded-[9px] px-3 py-[7px] text-left text-[13px] transition",
                view === "environment"
                  ? "bg-[var(--accent)] font-semibold text-white shadow-[0_1px_3px_rgba(0,0,0,0.14)]"
                  : "font-medium text-[var(--ink-2)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]",
              )}
            >
              <span className="flex items-center gap-2.5">
                <Cpu
                  className={cn(
                    "h-4 w-4 shrink-0",
                    view === "environment" ? "text-white" : "text-[var(--muted)]",
                  )}
                />
                <span>环境与维护</span>
              </span>
              <span
                className={cn(
                  "h-[7px] w-[7px] rounded-full",
                  view === "environment"
                    ? envHealthy
                      ? "bg-white"
                      : "bg-[var(--amber-dot)] ring-2 ring-white/75"
                    : envHealthy
                      ? "bg-[var(--green-dot)] ring-[3px] ring-[var(--green-dot)]/20"
                      : "bg-[var(--amber-dot)] ring-[3px] ring-[var(--amber-dot)]/20",
                )}
                aria-hidden="true"
              />
            </button>
          </div>
        </nav>

        {/* Footer Identity & Quick Tools */}
        <div className="flex shrink-0 items-center justify-between gap-2 border-t border-[var(--edge)] bg-white/45 px-3.5 py-2.5 dark:bg-white/[0.025]">
          <div className="flex min-w-0 items-center gap-2.5">
            {isGlobalView ? (
              <>
                <span className="inline-flex h-[30px] w-[30px] shrink-0 items-center justify-center rounded-full bg-[var(--ink)] text-[11px] font-bold text-[var(--canvas)]">
                  全局
                </span>
                <div className="flex min-w-0 flex-col">
                  <strong className="truncate text-[12px] font-semibold text-[var(--ink)]">
                    全局系统
                  </strong>
                  <span className="truncate font-[var(--mono)] text-[10.5px] text-[var(--muted)]">
                    全站共享底座
                  </span>
                </div>
              </>
            ) : workspace === "explainer" ? (
              <>
                <span className="inline-flex h-[30px] w-[30px] shrink-0 items-center justify-center rounded-full bg-[#c85a32] text-[10.5px] font-bold text-white">
                  {currentEpNum ? `EP${currentEpNum}` : "动画"}
                </span>
                <div className="flex min-w-0 flex-col">
                  <strong className="truncate text-[12px] font-semibold text-[var(--ink)]">
                    {explainerScript?.series_title ||
                      activeEpSummary?.series_title ||
                      "科普动画工坊"}
                  </strong>
                  <span className="truncate font-[var(--mono)] text-[10.5px] text-[var(--muted)]">
                    {[
                      activeEpSummary?.duration_sec != null
                        ? `${activeEpSummary.duration_sec}s`
                        : "",
                      currentScenesCount ? `${currentScenesCount} 分镜` : "",
                    ]
                      .filter(Boolean)
                      .join(" · ") || (explainerEpisodes.length ? "未对齐" : "暂无剧集")}
                  </span>
                </div>
              </>
            ) : (
              <>
                <span
                  className="inline-flex h-[30px] w-[30px] shrink-0 items-center justify-center rounded-full text-[11px] font-bold text-white"
                  style={{ background: activeChannel.accent || "#007aff" }}
                >
                  {CHANNEL_SHORT[activeChannel.id] || activeChannel.label.slice(0, 2)}
                </span>
                <div className="flex min-w-0 flex-col">
                  <strong className="truncate text-[12px] font-semibold text-[var(--ink)]">
                    {activeChannel.label}
                  </strong>
                  <span className="truncate font-[var(--mono)] text-[10.5px] text-[var(--muted)]">
                    {edition
                      ? `${edition.date} · ${edition.id.split("_")[1]?.slice(0, 6) || ""}`
                      : "未载入期号"}
                  </span>
                </div>
              </>
            )}
          </div>

          <div className="flex shrink-0 items-center gap-0.5">
            <button
              id="theme-toggle"
              type="button"
              onClick={toggleTheme}
              title={theme === "dark" ? "切换浅色模式" : "切换深色模式"}
              aria-label="切换深浅色模式"
              className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]"
            >
              {theme === "dark" ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
            </button>
            <button
              type="button"
              onClick={() => setLogsOpen(true)}
              title="查看后台工作日志"
              aria-label="查看后台工作日志"
              className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]"
            >
              <Terminal className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setCommandPaletteOpen(true)}
              title="快捷指令面板 (⌘K)"
              aria-label="快捷指令面板"
              className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]"
            >
              <Command className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </aside>
    </>
  );
}
