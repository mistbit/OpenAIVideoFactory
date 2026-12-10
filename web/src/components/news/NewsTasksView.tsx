import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Clock,
  ExternalLink,
  RefreshCw,
  RotateCcw,
  ScrollText,
  StopCircle,
  XCircle,
} from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { newsApi } from "../../lib/api";
import { cn, formatLiveElapsed } from "../../lib/format";
import type { TargetId, TaskItem } from "../../lib/types";
import {
  Button,
  Card,
  SegmentedControl,
  StatusPill,
  Subcard,
} from "../ui/Primitives";

const KIND_LABELS: Record<string, string> = {
  daily: "制作平台成片",
  prepare: "准备审稿素材",
  translate: "补写口播稿",
  render: "制作成片",
  voice: "单条重新配音",
  voice_all: "批量补齐配音",
  publish_bilibili: "投稿到 B 站",
  publish_youtube: "上传到 YouTube",
};

const STEP_LABELS: Record<string, string> = {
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

const STATE_LABELS: Record<string, string> = {
  pending: "待执行",
  queued: "排队中",
  running: "进行中",
  done: "已完成",
  failed: "失败",
  cancelled: "已取消",
};

type TaskFilter = "all" | "active" | "done" | "error";

function isLive(t: TaskItem): boolean {
  return t.state === "queued" || t.state === "running";
}

function formatClock(iso: string | null): string {
  if (!iso) return "";
  try {
    return new Date(iso).toLocaleTimeString("zh-CN", {
      timeZone: "Asia/Shanghai",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hour12: false,
    });
  } catch {
    return iso;
  }
}

function stepTone(state: string): "neutral" | "working" | "ready" | "error" | "dirty" {
  if (state === "done") return "ready";
  if (state === "running") return "working";
  if (state === "failed") return "error";
  if (state === "cancelled") return "dirty";
  return "neutral";
}

export function NewsTasksView() {
  const {
    currentChannel,
    tasks,
    targets,
    selectedTaskId,
    setSelectedTaskId,
    syncNewsTasks,
    setSelectedTarget,
    switchLang,
    reloadEdition,
    navigateToView,
    setLogsOpen,
    setSelectedStoryIdx,
    confirm,
    notice,
  } = useStudio();

  const [filter, setFilter] = useState<TaskFilter>("all");
  const [inlineLogsOpen, setInlineLogsOpen] = useState(false);
  const [inlineLogs, setInlineLogs] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const targetMap = useMemo(
    () => new Map(targets.map((t) => [t.id, t.label])),
    [targets],
  );

  const taskTitle = useCallback(
    (task: TaskItem) => {
      if (task.kind === "publish_youtube") {
        const t = (task as unknown as { publish?: { snippet?: { title?: string } } }).publish
          ?.snippet?.title;
        return "上传到 YouTube" + (t ? `：${t.slice(0, 22)}` : "");
      }
      if (task.kind === "publish_bilibili") {
        const t = (task as unknown as { publish?: { title?: string } }).publish?.title;
        return "投稿到 B 站" + (t ? `：${t.slice(0, 22)}` : "");
      }
      const ids = task.targets || (task.target ? [task.target] : []);
      const base = KIND_LABELS[task.kind] || task.kind;
      if (ids.length) {
        return `${base}：${ids.map((id) => targetMap.get(id) || id).join("、")}`;
      }
      return task.lang === "en" ? `${base}（英文）` : base;
    },
    [targetMap],
  );

  const activeTasks = useMemo(() => tasks.filter(isLive), [tasks]);
  const doneCount = useMemo(() => tasks.filter((t) => t.state === "done").length, [tasks]);
  const errCount = useMemo(
    () => tasks.filter((t) => t.state === "failed" || t.state === "cancelled").length,
    [tasks],
  );

  const filteredTasks = useMemo(
    () =>
      tasks.filter((t) => {
        if (filter === "active") return isLive(t);
        if (filter === "done") return t.state === "done";
        if (filter === "error") return t.state === "failed" || t.state === "cancelled";
        return true;
      }),
    [filter, tasks],
  );

  const activeTask = useMemo(
    () => filteredTasks.find((t) => t.id === selectedTaskId) || filteredTasks[0] || null,
    [filteredTasks, selectedTaskId],
  );

  const loadInlineLogs = useCallback(async () => {
    try {
      const res = await newsApi<{ logs: string }>("tasks/logs?lines=60", currentChannel);
      setInlineLogs(res.logs || "暂无工作日志");
    } catch {
      setInlineLogs("读取工作日志失败");
    }
  }, [currentChannel]);

  useEffect(() => {
    if (!inlineLogsOpen) return;
    void loadInlineLogs();
    if (!activeTask || !isLive(activeTask)) return;
    const id = window.setInterval(() => {
      void loadInlineLogs();
    }, 2000);
    return () => window.clearInterval(id);
  }, [activeTask, inlineLogsOpen, loadInlineLogs]);

  const handleManualRefresh = async () => {
    setRefreshing(true);
    try {
      await syncNewsTasks();
    } finally {
      setRefreshing(false);
    }
  };

  const handleCancel = async (task: TaskItem) => {
    if (task.state === "running") {
      const ok = await confirm({
        title: "确认中止任务？",
        description: "将向后台任务 Worker 发送中止信号，已生成的部分配音或渲染缓存仍会保留。",
        confirmLabel: "中止任务",
        destructive: true,
      });
      if (!ok) return;
    }
    try {
      await newsApi(`tasks/${task.id}/cancel`, currentChannel, { method: "POST" });
      await syncNewsTasks();
      notice("已发送中止指令");
    } catch (err) {
      notice(err instanceof Error ? err.message : "中止失败");
    }
  };

  const handleRetry = async (task: TaskItem) => {
    try {
      const next = await newsApi<TaskItem>(`tasks/${task.id}/retry`, currentChannel, {
        method: "POST",
      });
      await syncNewsTasks();
      setSelectedTaskId(next.id);
      notice("已重新入队执行");
    } catch (err) {
      notice(err instanceof Error ? err.message : "重试失败");
    }
  };

  const result = activeTask?.result || null;
  const resultDeliveries =
    result && typeof result.deliveries === "object" && result.deliveries
      ? Object.keys(result.deliveries as Record<string, unknown>)
      : [];
  const previewTargets = [...resultDeliveries];
  if (result?.film && previewTargets.length === 0) {
    previewTargets.push(
      (result.target as string) || (result.lang === "en" ? "youtube" : "bilibili"),
    );
  }
  const failures =
    result && typeof result.failures === "object" && result.failures
      ? (result.failures as Record<string, string>)
      : {};

  return (
    <div className="space-y-4">
      {/* KPI Cards */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[
          { id: "all" as const, label: "全部任务", count: tasks.length, tone: "text-[var(--ink)]" },
          {
            id: "active" as const,
            label: "进行中 / 排队",
            count: activeTasks.length,
            tone: "text-[var(--accent-text)]",
          },
          { id: "done" as const, label: "已完成", count: doneCount, tone: "text-[var(--green)]" },
          {
            id: "error" as const,
            label: "失败 / 取消",
            count: errCount,
            tone: "text-[var(--red)]",
          },
        ].map((kpi) => {
          const active = filter === kpi.id;
          return (
            <button
              key={kpi.id}
              type="button"
              onClick={() => setFilter(kpi.id)}
              className={cn(
                "apple-card px-4 py-3 text-left transition",
                active
                  ? "ring-2 ring-[var(--accent)] border-[var(--accent)]"
                  : "hover:bg-[var(--surface-hover)]",
              )}
            >
              <div className="text-[11.5px] font-semibold text-[var(--muted)]">{kpi.label}</div>
              <div
                className={cn(
                  "mt-1 text-[24px] font-bold tracking-tight tabular-nums",
                  kpi.tone,
                )}
              >
                {kpi.count}
              </div>
            </button>
          );
        })}
      </div>

      {/* Filter & Actions Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <SegmentedControl<TaskFilter>
          value={filter}
          onChange={setFilter}
          options={[
            { value: "all", label: `全部 (${tasks.length})` },
            { value: "active", label: `进行中 (${activeTasks.length})` },
            { value: "done", label: `已完成 (${doneCount})` },
            { value: "error", label: `异常 (${errCount})` },
          ]}
        />
        <div className="flex items-center gap-2">
          <Button size="sm" variant="secondary" pill onClick={() => setLogsOpen(true)}>
            <ScrollText className="h-3.5 w-3.5" />
            全局完整日志
          </Button>
          <Button size="sm" variant="secondary" pill onClick={handleManualRefresh}>
            <RefreshCw className={cn("h-3.5 w-3.5", refreshing && "animate-spin")} />
            刷新队列
          </Button>
        </div>
      </div>

      {/* Master-Detail Task Panel */}
      <div className="grid gap-4 lg:grid-cols-[330px_minmax(0,1fr)] lg:items-start">
        <Card className="max-h-[680px] divide-y divide-[var(--edge)] overflow-y-auto">
          {!filteredTasks.length ? (
            <div className="p-8 text-center text-[13px] text-[var(--muted)]">
              当前筛选下没有任务记录
            </div>
          ) : (
            filteredTasks.map((t) => {
              const selected = activeTask?.id === t.id;
              return (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setSelectedTaskId(t.id)}
                  className={cn(
                    "flex w-full flex-col gap-1.5 px-4 py-3 text-left transition",
                    selected
                      ? "bg-[var(--accent-soft)]"
                      : "hover:bg-[var(--surface-hover)]",
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-[13px] font-semibold text-[var(--ink)]">
                      {taskTitle(t)}
                    </span>
                    <StatusPill tone={stepTone(t.state)}>
                      {STATE_LABELS[t.state] || t.state}
                    </StatusPill>
                  </div>
                  <div className="flex items-center justify-between text-[11.5px] text-[var(--muted)] tabular-nums">
                    <span>{t.day || t.edition || "-"}</span>
                    <span>
                      {t.state === "running" && t.started
                        ? formatLiveElapsed(t.started)
                        : formatClock(t.created)}
                    </span>
                  </div>
                </button>
              );
            })
          )}
        </Card>

        {activeTask ? (
          <Card className="space-y-4 p-5">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--edge)] pb-3.5">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-[16px] font-bold text-[var(--ink)]">
                    {taskTitle(activeTask)}
                  </h3>
                  <StatusPill tone={stepTone(activeTask.state)}>
                    {STATE_LABELS[activeTask.state] || activeTask.state}
                  </StatusPill>
                </div>
                <div className="mt-1 flex flex-wrap gap-3 font-mono text-[11.5px] text-[var(--muted)] tabular-nums">
                  {activeTask.day && <span>日期 {activeTask.day}</span>}
                  {activeTask.edition && <span>期号 {activeTask.edition}</span>}
                  <span>创建 {formatClock(activeTask.created)}</span>
                  {activeTask.finished && <span>结束 {formatClock(activeTask.finished)}</span>}
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {isLive(activeTask) && (
                  <Button
                    size="sm"
                    variant="danger"
                    pill
                    onClick={() => handleCancel(activeTask)}
                  >
                    <StopCircle className="h-3.5 w-3.5" />
                    {activeTask.state === "queued" ? "取消排队" : "中止任务"}
                  </Button>
                )}
                {(activeTask.state === "failed" || activeTask.state === "cancelled") &&
                  KIND_LABELS[activeTask.kind] && (
                    <Button
                      size="sm"
                      variant="primary"
                      pill
                      onClick={() => handleRetry(activeTask)}
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      {Object.keys(failures).length ? "重试失败版本" : "重试任务"}
                    </Button>
                  )}
              </div>
            </div>

            {/* Steps Timeline */}
            <div className="space-y-2">
              <div className="text-[12px] font-semibold text-[var(--muted)]">流水线阶段进度</div>
              <div className="space-y-2">
                {Object.entries(activeTask.steps || {}).map(([key, step]) => {
                  const pct =
                    step.total && step.total > 0
                      ? Math.min(100, Math.max(0, Math.round(((step.done || 0) / step.total) * 100)))
                      : null;
                  return (
                    <Subcard key={key} className="p-3">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          {step.state === "done" ? (
                            <CheckCircle2 className="h-4 w-4 text-[var(--green)]" />
                          ) : step.state === "running" ? (
                            <Activity className="h-4 w-4 animate-pulse text-[var(--accent-text)]" />
                          ) : step.state === "failed" ? (
                            <XCircle className="h-4 w-4 text-[var(--red)]" />
                          ) : (
                            <Clock className="h-4 w-4 text-[var(--muted)]" />
                          )}
                          <span className="text-[13px] font-semibold text-[var(--ink)]">
                            {targetMap.get(key as TargetId) || STEP_LABELS[key] || key}
                          </span>
                        </div>
                        <div className="flex items-center gap-2">
                          {step.total && step.total > 0 ? (
                            <span className="font-mono text-[11.5px] text-[var(--muted)] tabular-nums">
                              {step.done || 0} / {step.total}
                            </span>
                          ) : null}
                          <StatusPill tone={stepTone(step.state)}>
                            {STATE_LABELS[step.state] || step.state}
                          </StatusPill>
                        </div>
                      </div>
                      {pct !== null && (
                        <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[var(--edge)]">
                          <div
                            className="h-full rounded-full bg-[var(--accent)] transition-all"
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      )}
                      {step.detail && (
                        <p className="mt-1.5 text-[12px] text-[var(--muted)]">{step.detail}</p>
                      )}
                      {step.error && (
                        <p className="mt-1.5 text-[12px] text-[var(--red)]">{step.error}</p>
                      )}
                    </Subcard>
                  );
                })}
              </div>
            </div>

            {/* Errors & Warnings */}
            {activeTask.error && (
              <Subcard className="border-[var(--red)]/35 bg-[var(--red-soft)] p-3.5">
                <div className="flex items-start gap-2 text-[13px] font-semibold text-[var(--red)]">
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>{activeTask.error}</span>
                </div>
                {activeTask.error_detail && (
                  <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-[var(--ink-2)]">
                    {activeTask.error_detail}
                  </pre>
                )}
              </Subcard>
            )}

            {Object.entries(failures).map(([key, msg]) => (
              <div
                key={key}
                className="rounded-[10px] border border-[var(--red)]/30 bg-[var(--red-soft)] px-3 py-2 text-[12px] text-[var(--red)]"
              >
                {targetMap.get(key as TargetId) || STEP_LABELS[key] || key}：{msg}
              </div>
            ))}

            {/* Quick actions on result */}
            {result && (
              <div className="flex flex-wrap items-center gap-2">
                {activeTask.kind === "publish_bilibili" && typeof result.url === "string" && (
                  <a
                    href={result.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex h-8 items-center gap-1.5 rounded-full bg-[var(--bili)] px-3.5 text-[12px] font-semibold text-white"
                  >
                    打开 B 站稿件 ({String(result.bvid || "查看")})
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                )}
                {activeTask.kind === "publish_youtube" && typeof result.url === "string" && (
                  <a
                    href={result.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex h-8 items-center gap-1.5 rounded-full bg-[var(--accent)] px-3.5 text-[12px] font-semibold text-white"
                  >
                    打开 YouTube Studio
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                )}
                {previewTargets.map((key) => (
                  <Button
                    key={key}
                    size="sm"
                    variant="primary"
                    pill
                    onClick={async () => {
                      setSelectedTarget(key as TargetId);
                      if (typeof result.edition === "string") {
                        await reloadEdition(result.edition, true);
                      }
                      await navigateToView("film");
                    }}
                  >
                    预览 {targetMap.get(key as TargetId) || key} 成片
                  </Button>
                ))}
                {typeof result.edition === "string" && (
                  <Button
                    size="sm"
                    variant="secondary"
                    pill
                    onClick={async () => {
                      if (result.lang === "en" || result.lang === "zh") {
                        await switchLang(result.lang);
                      }
                      await reloadEdition(result.edition as string, false);
                      if (typeof result.story === "string") {
                        setSelectedStoryIdx(0);
                      }
                      await navigateToView("edit");
                    }}
                  >
                    打开本期审稿台
                  </Button>
                )}
                {typeof result.audio === "string" && (
                  <audio controls src={result.audio} className="h-8" />
                )}
              </div>
            )}

            {/* Collapsible Inline Worker Log */}
            <div className="rounded-[12px] border border-[var(--edge)]">
              <button
                type="button"
                onClick={() => setInlineLogsOpen((v) => !v)}
                className="flex w-full items-center justify-between px-3.5 py-2.5 text-[12.5px] font-semibold text-[var(--ink)] hover:bg-[var(--surface-hover)]"
              >
                <span>后台 Worker 实时日志（已脱敏）</span>
                <StatusPill tone="neutral">
                  {inlineLogsOpen ? "点击收起" : "点击展开"}
                </StatusPill>
              </button>
              {inlineLogsOpen && (
                <div className="border-t border-[var(--edge)] p-3">
                  <div className="mb-2 flex justify-end">
                    <Button size="sm" variant="ghost" onClick={() => void loadInlineLogs()}>
                      <RefreshCw className="h-3.5 w-3.5" />
                      刷新日志
                    </Button>
                  </div>
                  <pre className="max-h-60 overflow-auto whitespace-pre-wrap rounded-[10px] bg-[var(--log-bg)] p-3 font-mono text-[11px] leading-relaxed text-[var(--log-ink)]">
                    {inlineLogs || "加载中…"}
                  </pre>
                </div>
              )}
            </div>
          </Card>
        ) : (
          <Card className="p-10 text-center text-[13px] text-[var(--muted)]">
            请在左侧选择一条任务查看流水线详情与实时日志。
          </Card>
        )}
      </div>
    </div>
  );
}
