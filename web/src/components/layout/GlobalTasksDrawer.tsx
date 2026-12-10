import { useState } from "react";
import { Activity, ExternalLink, RotateCcw, Sparkles, XCircle } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { newsApi } from "../../lib/api";
import { formatLiveElapsed } from "../../lib/format";
import type { ExplainerJob, TaskItem } from "../../lib/types";
import { Button, SegmentedControl, SlideDrawer, StatusPill } from "../ui/Primitives";

const KIND_LABELS: Record<string, string> = {
  daily: "制作三平台成片",
  prepare: "准备今日口播与截图",
  translate: "生成英文口播稿",
  voice: "生成单条配音",
  voice_all: "批量补齐配音",
  render: "合成视频成片",
  publish_bilibili: "投稿到 B 站",
  publish_youtube: "上传到 YouTube",
};

const EXP_KIND_LABELS: Record<string, string> = {
  ai_generate: "AI 提示词制片",
  audition: "音色试听对比",
  build: "科普动画构建",
  bilibili_publish: "B 站直传投稿",
};

function toneForState(state: string) {
  if (state === "done") return "ready" as const;
  if (state === "running" || state === "queued") return "working" as const;
  if (state === "failed") return "error" as const;
  return "neutral" as const;
}

function stateLabel(state: string) {
  if (state === "done") return "已完成";
  if (state === "running") return "执行中";
  if (state === "queued") return "排队中";
  if (state === "failed") return "失败";
  if (state === "cancelled") return "已取消";
  return state;
}

export function GlobalTasksDrawer() {
  const {
    globalTasksOpen,
    setGlobalTasksOpen,
    activeChannel,
    currentChannel,
    tasks,
    syncNewsTasks,
    setSelectedTaskId,
    navigateToView,
    explainerJobs,
    switchWorkspace,
    notice,
  } = useStudio();

  const [tab, setTab] = useState<"news" | "explainer">("news");
  const [expandedExpLog, setExpandedExpLog] = useState<string | null>(null);

  const handleCancelNews = async (t: TaskItem) => {
    try {
      await newsApi(`tasks/${t.id}/cancel`, currentChannel, { method: "POST" });
      await syncNewsTasks();
      notice("已请求取消任务");
    } catch (e) {
      if (e instanceof Error) notice(e.message);
    }
  };

  const handleRetryNews = async (t: TaskItem) => {
    try {
      const next = await newsApi<TaskItem>(`tasks/${t.id}/retry`, currentChannel, {
        method: "POST",
      });
      await syncNewsTasks();
      setSelectedTaskId(next.id);
      notice("已提交重试任务");
    } catch (e) {
      if (e instanceof Error) notice(e.message);
    }
  };

  return (
    <SlideDrawer
      open={globalTasksOpen}
      onClose={() => setGlobalTasksOpen(false)}
      width="md"
      title="全站任务中心"
      subtitle="统一追踪资讯频道流水线与科普动画后台任务"
      headerActions={
        <Button
          size="sm"
          variant="ghost"
          onClick={() => {
            setGlobalTasksOpen(false);
            void navigateToView("tasks");
          }}
        >
          <span>完整任务页</span>
          <ExternalLink className="h-3.5 w-3.5" />
        </Button>
      }
    >
      <div className="mb-4 flex items-center justify-between gap-3">
        <SegmentedControl
          value={tab}
          onChange={setTab}
          options={[
            {
              value: "news",
              label: (
                <span className="inline-flex items-center gap-1.5">
                  <Activity className="h-3.5 w-3.5" />
                  <span>{activeChannel.label} ({tasks.length})</span>
                </span>
              ),
            },
            {
              value: "explainer",
              label: (
                <span className="inline-flex items-center gap-1.5">
                  <Sparkles className="h-3.5 w-3.5" />
                  <span>科普工坊 ({explainerJobs.length})</span>
                </span>
              ),
            },
          ]}
        />
      </div>

      {tab === "news" ? (
        <div className="flex flex-col gap-2.5">
          {tasks.length === 0 ? (
            <div className="apple-subcard p-6 text-center text-[13px] text-[var(--muted)]">
              当前频道暂无任务记录
            </div>
          ) : (
            tasks.slice(0, 20).map((t) => {
              const live = t.state === "running" || t.state === "queued";
              return (
                <div key={t.id} className="apple-subcard flex flex-col gap-2 p-3.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <strong className="text-[13px] font-semibold text-[var(--ink)]">
                          {KIND_LABELS[t.kind] || t.kind}
                        </strong>
                        <StatusPill tone={toneForState(t.state)}>
                          {stateLabel(t.state)}
                        </StatusPill>
                      </div>
                      <p className="mt-0.5 font-[var(--mono)] text-[11px] text-[var(--muted)]">
                        {[t.day, t.target, live && t.started ? formatLiveElapsed(t.started) : t.finished || t.created]
                          .filter(Boolean)
                          .join(" · ")}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-1">
                      {live && (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => void handleCancelNews(t)}
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          <span>取消</span>
                        </Button>
                      )}
                      {(t.state === "failed" || t.state === "cancelled") && (
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => void handleRetryNews(t)}
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          <span>重试</span>
                        </Button>
                      )}
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => {
                          setGlobalTasksOpen(false);
                          void navigateToView("tasks", { taskId: t.id });
                        }}
                      >
                        详情
                      </Button>
                    </div>
                  </div>
                  {t.error && (
                    <p className="rounded-lg bg-[var(--red-soft)] px-2.5 py-1.5 text-[12px] text-[var(--red)]">
                      {t.error}
                    </p>
                  )}
                </div>
              );
            })
          )}
        </div>
      ) : (
        <div className="flex flex-col gap-2.5">
          {explainerJobs.length === 0 ? (
            <div className="apple-subcard p-6 text-center text-[13px] text-[var(--muted)]">
              暂无科普动画后台任务
            </div>
          ) : (
            explainerJobs.map((job: ExplainerJob) => {
              const showLogs = expandedExpLog === job.job_id;
              return (
                <div key={job.job_id} className="apple-subcard flex flex-col gap-2 p-3.5">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <strong className="text-[13px] font-semibold text-[var(--ink)]">
                          {EXP_KIND_LABELS[job.kind] || job.kind} · {job.episode_id}
                        </strong>
                        <StatusPill tone={toneForState(job.state)}>
                          {job.progress?.stage || stateLabel(job.state)}
                        </StatusPill>
                      </div>
                      <p className="mt-0.5 font-[var(--mono)] text-[11px] text-[var(--muted)]">
                        {job.started_at || job.created_at || ""}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-1">
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() =>
                          setExpandedExpLog(showLogs ? null : job.job_id)
                        }
                      >
                        {showLogs ? "收起日志" : "日志"}
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => {
                          setGlobalTasksOpen(false);
                          void switchWorkspace("explainer", {
                            episodeId: job.episode_id,
                          });
                        }}
                      >
                        前往
                      </Button>
                    </div>
                  </div>
                  {job.error && (
                    <p className="rounded-lg bg-[var(--red-soft)] px-2.5 py-1.5 text-[12px] text-[var(--red)]">
                      {job.error}
                    </p>
                  )}
                  {showLogs && (
                    <pre className="max-h-48 overflow-y-auto rounded-lg bg-[#16181d] p-2.5 font-[var(--mono)] text-[11px] leading-relaxed text-slate-200">
                      {(job.logs || []).join("\n") || "暂无日志"}
                    </pre>
                  )}
                </div>
              );
            })
          )}
        </div>
      )}
    </SlideDrawer>
  );
}
