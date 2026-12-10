import { useEffect, useRef, useState } from "react";
import {
  ExternalLink,
  MoreHorizontal,
  Play,
  Plus,
  RefreshCw,
  Save,
  ShieldCheck,
  Sliders,
  Upload,
  Volume2,
} from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { explainerApi } from "../../lib/api";
import type { ExplainerJob, ExplainerSubtab } from "../../lib/types";
import { Button, Card, SegmentedControl } from "../ui/Primitives";
import { ExplainerAdvancedDrawer } from "./ExplainerAdvancedDrawer";
import { ExplainerDirector } from "./ExplainerDirector";
import { ExplainerOutline } from "./ExplainerOutline";
import { ExplainerStage } from "./ExplainerStage";
import { ExplainerVoiceCover } from "./ExplainerVoiceCover";

export function ExplainerView() {
  const {
    explainerMeta,
    explainerEpisodes,
    explainerCurrentId,
    explainerDetail,
    explainerScript,
    explainerDirty,
    explainerSubtab,
    setExplainerSubtab,
    setExplainerAdvancedOpen,
    setExplainerCreateOpen,
    setExplainerBiliOpen,
    selectExplainerEpisode,
    saveExplainerScript,
    runExplainerCheck,
    trackExplainerJob,
    registerDirtyHandler,
    notice,
  } = useStudio();

  const [expandedScenes, setExpandedScenes] = useState<Set<string>>(new Set());
  const [moreOpen, setMoreOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const moreRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (explainerScript?.scenes?.length && expandedScenes.size === 0) {
      setExpandedScenes(new Set([explainerScript.scenes[0].id]));
    }
  }, [explainerScript?.episode_id]);

  useEffect(() => {
    registerDirtyHandler({
      isDirty: () => explainerDirty,
      title: "放弃未保存的科普脚本？",
      description: "当前科普剧集脚本存在尚未保存的修改，切换离开后这些改动将会丢失。",
    });
    return () => registerDirtyHandler(null);
  }, [explainerDirty, registerDirtyHandler]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        if (explainerDirty && !saving) {
          setSaving(true);
          void saveExplainerScript(true).finally(() => setSaving(false));
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [explainerDirty, saveExplainerScript, saving]);

  useEffect(() => {
    if (!moreOpen) return;
    const onDocClick = (e: MouseEvent) => {
      if (moreRef.current && !moreRef.current.contains(e.target as Node)) {
        setMoreOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [moreOpen]);

  const speakerDisplayName = (speakerId: string) => {
    const all = [
      ...(explainerMeta?.volc_speakers || []),
      ...(explainerMeta?.mlx_speakers || []),
    ];
    return all.find((s) => s.id === speakerId)?.name || speakerId;
  };

  const triggerBuild = async ({
    scenes = null,
    force = false,
    skipRender = false,
  }: {
    scenes?: string[] | null;
    force?: boolean;
    skipRender?: boolean;
  } = {}) => {
    if (!explainerCurrentId || !explainerScript) return;
    try {
      if (explainerDirty) await saveExplainerScript(false);
      const job = await explainerApi<ExplainerJob>(
        `episodes/${encodeURIComponent(explainerCurrentId)}/build`,
        {
          method: "POST",
          body: {
            scenes,
            force,
            skip_render: skipRender,
            verify_frames: true,
          },
        },
      );
      trackExplainerJob(job);
      notice(
        scenes?.length
          ? `开始快速渲染分镜：${scenes.join(", ")}`
          : skipRender
            ? "开始合成配音与时间轴"
            : force
              ? "开始强制全量重新渲染"
              : "开始增量渲染成片",
      );
    } catch (err) {
      notice(err instanceof Error ? err.message : "启动渲染任务失败");
    }
  };

  const summary = explainerDetail?.episode;
  const assets = summary?.assets;
  const latestBili = assets?.latest_bilibili || null;
  const hasVideo = Boolean(assets?.video_url);
  const durStr = summary?.duration_sec != null ? `${summary.duration_sec}s` : "未对齐";

  return (
    <div className="space-y-4">
      {explainerScript ? (
        <>
          {/* Compact Single-Row Episode Header (stacks cleanly on mobile & truncates cleanly on desktop) */}
          <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2.5 gap-y-1">
              {/* Mobile episode selector (desktop already uses left Sidebar) */}
              <select
                value={explainerCurrentId}
                onChange={(e) => void selectExplainerEpisode(e.target.value)}
                aria-label="选择科普剧集"
                className="apple-input h-9 w-full truncate py-1.5 text-[12.5px] font-semibold lg:hidden"
              >
                {explainerEpisodes.map((ep) => (
                  <option key={ep.episode_id} value={ep.episode_id}>
                    EP{ep.episode_number} · {ep.title}
                  </option>
                ))}
              </select>

              <div className="hidden min-w-0 max-w-full items-center gap-2 lg:flex">
                <span className="shrink-0 rounded-md bg-[var(--accent-soft)] px-2 py-0.5 font-mono text-[11px] font-bold text-[var(--accent-text)]">
                  EP{explainerScript.episode_number}
                </span>
                <h2 className="min-w-0 truncate text-[16px] font-bold tracking-[-0.015em] text-[var(--ink)]">
                  {explainerScript.title}
                </h2>
              </div>
              <span className="shrink-0 text-[12px] text-[var(--muted)] tabular-nums">
                {durStr} · {explainerScript.scenes.length} 分镜 ·{" "}
                {speakerDisplayName(explainerScript.default_speaker)}
              </span>
              {latestBili?.url && (
                <a
                  href={latestBili.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex shrink-0 items-center gap-1 rounded-full bg-[var(--green-soft)] px-2 py-0.5 font-mono text-[11px] font-semibold text-[var(--green)] hover:underline"
                >
                  {latestBili.bvid || "已投稿 B 站"}
                  <ExternalLink className="h-3 w-3" />
                </a>
              )}
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2">
              {explainerDirty && (
                <Button
                  size="sm"
                  variant="primary"
                  pill
                  disabled={saving}
                  onClick={() => {
                    setSaving(true);
                    void saveExplainerScript(true).finally(() => setSaving(false));
                  }}
                >
                  <Save className="h-3.5 w-3.5" />
                  {saving ? "保存中…" : "保存修改"}
                </Button>
              )}

              <Button
                size="sm"
                variant="secondary"
                pill
                onClick={() => void triggerBuild()}
              >
                <Play className="h-3.5 w-3.5" />
                增量渲染
              </Button>

              <Button
                size="sm"
                variant="bili"
                pill
                disabled={!hasVideo}
                onClick={() => setExplainerBiliOpen(true)}
              >
                <Upload className="h-3.5 w-3.5" />
                投稿 B 站
              </Button>

              <div className="relative" ref={moreRef}>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => setMoreOpen((v) => !v)}
                  aria-expanded={moreOpen}
                  aria-label="更多剧集操作"
                >
                  <MoreHorizontal className="h-4 w-4" />
                </Button>
                {moreOpen && (
                  <div className="apple-card apple-fade absolute right-0 z-30 mt-1.5 w-56 overflow-hidden py-1 shadow-lg">
                    <button
                      type="button"
                      onClick={() => {
                        setMoreOpen(false);
                        setExplainerAdvancedOpen(true);
                      }}
                      className="flex w-full items-center gap-2 px-3.5 py-2 text-left text-[12.5px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)]"
                    >
                      <Sliders className="h-3.5 w-3.5 text-[var(--accent-text)]" />
                      高级分镜与 JSON 精修
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setMoreOpen(false);
                        setExplainerCreateOpen(true);
                      }}
                      className="flex w-full items-center gap-2 px-3.5 py-2 text-left text-[12.5px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)]"
                    >
                      <Plus className="h-3.5 w-3.5 text-[var(--muted)]" />
                      新建空白剧集
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setMoreOpen(false);
                        void runExplainerCheck(true);
                      }}
                      className="flex w-full items-center gap-2 px-3.5 py-2 text-left text-[12.5px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)]"
                    >
                      <ShieldCheck className="h-3.5 w-3.5 text-[var(--muted)]" />
                      静态预检脚本
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setMoreOpen(false);
                        void triggerBuild({ skipRender: true });
                      }}
                      className="flex w-full items-center gap-2 px-3.5 py-2 text-left text-[12.5px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)]"
                    >
                      <Volume2 className="h-3.5 w-3.5 text-[var(--muted)]" />
                      仅合成配音与时间轴
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setMoreOpen(false);
                        void triggerBuild({ force: true });
                      }}
                      className="flex w-full items-center gap-2 px-3.5 py-2 text-left text-[12.5px] font-medium text-[var(--ink)] hover:bg-[var(--surface-hover)]"
                    >
                      <RefreshCw className="h-3.5 w-3.5 text-[var(--muted)]" />
                      强制全量重渲
                    </button>
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* 2-Column Prompt-First Studio */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1fr)_340px] xl:grid-cols-[minmax(0,1fr)_380px] lg:items-start">
            <div className="min-w-0 space-y-4">
              {/* Sleek Always-Ready Prompt Composer */}
              <ExplainerDirector />

              {/* Only 2 Clean Workspace Tabs */}
              <div className="flex items-center justify-between gap-2">
                <SegmentedControl<ExplainerSubtab>
                  value={explainerSubtab}
                  onChange={setExplainerSubtab}
                  ariaLabel="科普剧本工作区切换"
                  options={[
                    { value: "outline", label: "剧本与分镜" },
                    { value: "voice", label: "音色与封面" },
                  ]}
                />
              </div>

              {explainerSubtab === "outline" ? (
                <ExplainerOutline
                  onPreviewScene={(sid) => void triggerBuild({ scenes: [sid] })}
                  onOpenAdvancedScene={(sid) => {
                    setExpandedScenes(new Set([sid]));
                    setExplainerAdvancedOpen(true);
                  }}
                  onJumpVideoTime={(sec) => {
                    if (videoRef.current) {
                      videoRef.current.currentTime = sec;
                      void videoRef.current.play().catch(() => {});
                    }
                  }}
                />
              ) : (
                <ExplainerVoiceCover />
              )}
            </div>

            <ExplainerStage videoRef={videoRef} />
          </div>

          <ExplainerAdvancedDrawer
            expandedScenes={expandedScenes}
            setExpandedScenes={setExpandedScenes}
          />
        </>
      ) : (
        <div className="mx-auto max-w-[820px] space-y-4">
          <ExplainerDirector />
          <Card className="p-8 text-center">
            <div className="text-[16px] font-bold text-[var(--ink)]">还没有科普动画剧集</div>
            <p className="mt-1.5 text-[13px] text-[var(--muted)]">
              直接在上方输入科普主题点击「一键生成并出片」，或手动创建空白草稿。
            </p>
            <div className="mt-4 flex justify-center gap-2">
              <Button
                variant="secondary"
                pill
                onClick={() => setExplainerCreateOpen(true)}
              >
                <Plus className="h-3.5 w-3.5" />
                新建空白剧集
              </Button>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}
