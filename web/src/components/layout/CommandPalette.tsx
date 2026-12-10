import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlignLeft,
  Calendar,
  Cpu,
  FileText,
  Film,
  Keyboard,
  Layers,
  Moon,
  Play,
  RefreshCw,
  Search,
  Sliders,
  Sparkles,
  Sun,
  Terminal,
  X,
} from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { cn, dateLabel, spaced } from "../../lib/format";

interface CmdItem {
  id: string;
  title: string;
  subtitle: string;
  cat: string;
  icon: React.ReactNode;
  run: () => void | Promise<unknown>;
}

export function CommandPalette() {
  const {
    commandPaletteOpen,
    setCommandPaletteOpen,
    theme,
    toggleTheme,
    workspace,
    activeChannel,
    channels,
    library,
    edition,
    explainerEpisodes,
    switchWorkspace,
    navigateToView,
    switchChannel,
    refreshAll,
    reloadEdition,
    setSelectedStoryIdx,
    setProduceDrawerOpen,
    setEditionDrawerOpen,
    triggerExplainerPrompt,
    setExplainerAdvancedOpen,
    setExplainerCreateOpen,
    setLogsOpen,
    setShortcutsOpen,
    notice,
  } = useStudio();

  const [query, setQuery] = useState("");
  const [activeIdx, setActiveIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (commandPaletteOpen) {
      setQuery("");
      setActiveIdx(0);
      requestAnimationFrame(() => inputRef.current?.focus());
    }
  }, [commandPaletteOpen]);

  const items = useMemo<CmdItem[]>(() => {
    const list: CmdItem[] = [
      {
        id: "ws-news",
        title: "切换至资讯简报工坊",
        subtitle: `当前频道：${activeChannel.label}`,
        cat: "工坊",
        icon: <Film className="h-4 w-4" />,
        run: () => switchWorkspace("news"),
      },
      {
        id: "ws-explainer",
        title: "切换至科普动画工坊",
        subtitle: "AI 导演策划、暖白手记分镜、Remotion 增量渲染与 B 站直传",
        cat: "工坊",
        icon: <Sparkles className="h-4 w-4" />,
        run: () => switchWorkspace("explainer"),
      },
      {
        id: "nav-film",
        title: "出片与发布",
        subtitle: "预览 B 站 / YouTube / 抖音成片与发布文案",
        cat: "资讯频道",
        icon: <Film className="h-4 w-4" />,
        run: () => navigateToView("film"),
      },
      {
        id: "nav-edit",
        title: "稿件审阅台",
        subtitle: "编辑中英文口播稿、试听波形配音与核对原文截图",
        cat: "资讯频道",
        icon: <FileText className="h-4 w-4" />,
        run: () => navigateToView("edit"),
      },
      {
        id: "nav-tasks",
        title: "任务与流水线",
        subtitle: "查看采集、配音、视频渲染与投稿队列进度",
        cat: "资讯频道",
        icon: <Activity className="h-4 w-4" />,
        run: () => navigateToView("tasks"),
      },
      {
        id: "nav-program",
        title: "节目与视听设置",
        subtitle: "开场收尾词、英文主播音色、视觉风格与背景音",
        cat: "资讯频道",
        icon: <Sliders className="h-4 w-4" />,
        run: () => navigateToView("program"),
      },
      {
        id: "nav-env",
        title: "环境与系统维护",
        subtitle: "依赖检测、大模型、TTS 引擎、资讯源、B 站登录与清理",
        cat: "全局系统",
        icon: <Cpu className="h-4 w-4" />,
        run: () => navigateToView("environment"),
      },
    ];

    for (const ch of channels) {
      list.push({
        id: `ch-${ch.id}`,
        title: `切换频道 · ${ch.label}`,
        subtitle: ch.source_label,
        cat: "资讯频道",
        icon: <Layers className="h-4 w-4" />,
        run: () => switchChannel(ch.id),
      });
    }

    for (const ep of explainerEpisodes.slice(0, 8)) {
      list.push({
        id: `exp-${ep.episode_id}`,
        title: `科普剧集 · EP${ep.episode_number || ""} ${ep.title || ep.episode_id}`,
        subtitle: `${ep.series_title || "科普系列"}${ep.duration_sec != null ? ` · ${ep.duration_sec}s` : ""}`,
        cat: "科普剧集",
        icon: <Sparkles className="h-4 w-4" />,
        run: () => switchWorkspace("explainer", { episodeId: ep.episode_id }),
      });
    }

    if (workspace === "news") {
      list.push(
        {
          id: "act-produce",
          title: "制作成片",
          subtitle: "选择日期与平台启动三平台流水线",
          cat: "操作",
          icon: <Play className="h-4 w-4" />,
          run: () => setProduceDrawerOpen(true),
        },
        {
          id: "act-edition",
          title: "切换期号 / 载入日报",
          subtitle: "浏览历史期号或按日期拉取新日报",
          cat: "操作",
          icon: <Calendar className="h-4 w-4" />,
          run: () => setEditionDrawerOpen(true),
        },
      );
    } else {
      list.push(
        {
          id: "act-exp-prompt-new",
          title: "AI 导演 · 提示词新建科普",
          subtitle: "通过一句话主题生成完整分镜与科普动画",
          cat: "操作",
          icon: <Sparkles className="h-4 w-4" />,
          run: async () => {
            await switchWorkspace("explainer");
            triggerExplainerPrompt({ mode: "new", text: "" });
          },
        },
        {
          id: "act-exp-adv",
          title: "高级分镜与 JSON 精修（开发者）",
          subtitle: "编辑 Remotion 组件类型、Props 参数与触发 Cue",
          cat: "操作",
          icon: <Sliders className="h-4 w-4" />,
          run: async () => {
            await switchWorkspace("explainer");
            setExplainerAdvancedOpen(true);
          },
        },
        {
          id: "act-exp-new",
          title: "新建空白科普剧集",
          subtitle: "在科普动画工坊创建一个空白草稿",
          cat: "操作",
          icon: <Sparkles className="h-4 w-4" />,
          run: async () => {
            await switchWorkspace("explainer");
            setExplainerCreateOpen(true);
          },
        },
      );
    }

    list.push(
      {
        id: "act-refresh",
        title: "刷新当前数据",
        subtitle: "重新同步期号、科普剧集与环境状态",
        cat: "操作",
        icon: <RefreshCw className="h-4 w-4" />,
        run: () => refreshAll(),
      },
      {
        id: "act-logs",
        title: "查看后台工作日志",
        subtitle: "查看任务 Worker 最近输出",
        cat: "操作",
        icon: <Terminal className="h-4 w-4" />,
        run: () => setLogsOpen(true),
      },
      {
        id: "act-shortcuts",
        title: "查看键盘快捷键 (?)",
        subtitle: "快速浏览审稿台与全局快捷键",
        cat: "操作",
        icon: <Keyboard className="h-4 w-4" />,
        run: () => setShortcutsOpen(true),
      },
      {
        id: "act-theme",
        title: theme === "dark" ? "切换至浅色模式" : "切换至深色模式",
        subtitle: "切换控制台浅色或深色外观",
        cat: "外观",
        icon: theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />,
        run: toggleTheme,
      },
    );

    for (const e of library.slice(0, 6)) {
      list.push({
        id: `ed-${e.id}`,
        title: `载入期号 · ${dateLabel(e.date)}`,
        subtitle: e.id,
        cat: "期号",
        icon: <Calendar className="h-4 w-4" />,
        run: async () => {
          await navigateToView("film");
          await reloadEdition(e.id);
        },
      });
    }

    if (edition?.stories?.length) {
      edition.stories.forEach((s, idx) => {
        list.push({
          id: `st-${s.id}`,
          title: spaced(s.title),
          subtitle: `${s.section} · 第 ${String(idx + 1).padStart(2, "0")} 条`,
          cat: "选题",
          icon: <AlignLeft className="h-4 w-4" />,
          run: async () => {
            await navigateToView("edit");
            setSelectedStoryIdx(idx);
          },
        });
      });
    }

    return list;
  }, [
    activeChannel.label,
    channels,
    edition?.stories,
    explainerEpisodes,
    library,
    navigateToView,
    refreshAll,
    reloadEdition,
    setEditionDrawerOpen,
    setExplainerAdvancedOpen,
    setExplainerCreateOpen,
    setLogsOpen,
    setProduceDrawerOpen,
    setSelectedStoryIdx,
    setShortcutsOpen,
    switchChannel,
    switchWorkspace,
    theme,
    toggleTheme,
    triggerExplainerPrompt,
    workspace,
  ]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items.slice(0, 14);
    return items.filter((item) =>
      `${item.title} ${item.subtitle} ${item.cat}`.toLowerCase().includes(q),
    );
  }, [items, query]);

  const execute = (item?: CmdItem) => {
    if (!item) return;
    setCommandPaletteOpen(false);
    void Promise.resolve(item.run()).catch((e) => {
      if (e instanceof Error) notice(e.message);
    });
  };

  if (!commandPaletteOpen) return null;

  return (
    <div
      className="fixed inset-0 z-[70] flex items-start justify-center bg-black/40 px-4 pt-[12vh] backdrop-blur-[5px]"
      role="dialog"
      aria-modal="true"
      aria-label="快捷指令面板"
      onClick={(e) => {
        if (e.target === e.currentTarget) setCommandPaletteOpen(false);
      }}
    >
      <div className="apple-card apple-fade w-full max-w-[600px] overflow-hidden shadow-[var(--shadow-cmd)]">
        <div className="flex items-center gap-2.5 border-b border-[var(--edge)] px-4 py-3">
          <Search className="h-4 w-4 shrink-0 text-[var(--muted)]" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActiveIdx(0);
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                setCommandPaletteOpen(false);
              } else if (e.key === "ArrowDown" && filtered.length) {
                e.preventDefault();
                setActiveIdx((i) => (i + 1) % filtered.length);
              } else if (e.key === "ArrowUp" && filtered.length) {
                e.preventDefault();
                setActiveIdx((i) => (i - 1 + filtered.length) % filtered.length);
              } else if (e.key === "Enter" && filtered.length) {
                e.preventDefault();
                execute(filtered[activeIdx] || filtered[0]);
              }
            }}
            placeholder="搜索页面、频道、科普剧集、期号或快捷操作..."
            className="w-full bg-transparent text-[14px] text-[var(--ink)] outline-none placeholder:text-[var(--tertiary)]"
          />
          {query && (
            <button
              type="button"
              onClick={() => {
                setQuery("");
                setActiveIdx(0);
                inputRef.current?.focus();
              }}
              aria-label="清空搜索"
              className="inline-flex h-6 w-6 items-center justify-center rounded text-[var(--muted)] hover:bg-[var(--surface-hover)]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
          <span className="rounded bg-[var(--surface-sub)] px-1.5 py-0.5 font-[var(--mono)] text-[10.5px] font-semibold text-[var(--muted)]">
            ESC
          </span>
        </div>

        <div className="max-h-[54vh] overflow-y-auto p-1.5">
          {filtered.length === 0 ? (
            <p className="py-8 text-center text-[13px] text-[var(--muted)]">
              未找到匹配的页面、频道、剧集或快捷操作
            </p>
          ) : (
            filtered.map((item, idx) => {
              const active = idx === activeIdx;
              return (
                <button
                  key={item.id}
                  type="button"
                  onMouseEnter={() => setActiveIdx(idx)}
                  onClick={() => execute(item)}
                  className={cn(
                    "flex w-full items-center justify-between gap-3 rounded-[10px] px-3 py-2.5 text-left transition",
                    active ? "bg-[var(--accent)] text-white" : "hover:bg-[var(--surface-hover)]",
                  )}
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <span
                      className={cn(
                        "flex h-7 w-7 shrink-0 items-center justify-center rounded-lg",
                        active
                          ? "bg-white/20 text-white"
                          : "bg-[var(--surface-sub)] text-[var(--muted)]",
                      )}
                    >
                      {item.icon}
                    </span>
                    <div className="flex min-w-0 flex-col">
                      <strong className="truncate text-[13px] font-semibold">{item.title}</strong>
                      <span
                        className={cn(
                          "truncate text-[11.5px]",
                          active ? "text-white/80" : "text-[var(--muted)]",
                        )}
                      >
                        {item.subtitle}
                      </span>
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <span
                      className={cn(
                        "rounded-full px-2 py-0.5 text-[10.5px] font-semibold",
                        active
                          ? "bg-white/20 text-white"
                          : "bg-[var(--surface-sub)] text-[var(--muted)]",
                      )}
                    >
                      {item.cat}
                    </span>
                    {active && <span className="text-[12px]">↵</span>}
                  </div>
                </button>
              );
            })
          )}
        </div>

        <div className="flex items-center justify-between border-t border-[var(--edge)] bg-[var(--surface-elevated)] px-4 py-2 text-[11px] text-[var(--muted)]">
          <div className="flex items-center gap-3">
            <span>↑↓ 选择</span>
            <span>↵ 执行</span>
            <span>ESC 关闭</span>
          </div>
          <span>CueStudio 快捷指令 · ⌘K</span>
        </div>
      </div>
    </div>
  );
}
