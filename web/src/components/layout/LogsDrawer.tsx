import { useCallback, useEffect, useState } from "react";
import { Copy, RefreshCw } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { newsApi } from "../../lib/api";
import { cn, copyToClipboard } from "../../lib/format";
import { Button, SlideDrawer } from "../ui/Primitives";

export function LogsDrawer() {
  const { logsOpen, setLogsOpen, currentChannel, notice } = useStudio();
  const [logs, setLogs] = useState("暂无日志");
  const [follow, setFollow] = useState(false);

  const loadLogs = useCallback(async () => {
    try {
      const res = await newsApi<{ logs: string }>("tasks/logs?lines=120", currentChannel);
      setLogs(res.logs || "暂无日志");
    } catch (e) {
      if (e instanceof Error) notice(e.message);
    }
  }, [currentChannel, notice]);

  useEffect(() => {
    if (!logsOpen) {
      setFollow(false);
      return;
    }
    void loadLogs();
  }, [loadLogs, logsOpen]);

  useEffect(() => {
    if (!logsOpen || !follow) return;
    const id = window.setInterval(() => void loadLogs(), 1800);
    return () => window.clearInterval(id);
  }, [follow, loadLogs, logsOpen]);

  return (
    <SlideDrawer
      open={logsOpen}
      onClose={() => setLogsOpen(false)}
      width="xl"
      title="后台工作日志"
      subtitle="最近 120 行持久化任务 Worker 输出（已自动脱敏）"
      headerActions={
        <>
          <button
            type="button"
            onClick={() => setFollow((f) => !f)}
            aria-pressed={follow}
            className={cn(
              "inline-flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-[11.5px] font-semibold",
              follow
                ? "border-[var(--accent)]/30 bg-[var(--accent-soft)] text-[var(--accent-text)]"
                : "border-[var(--edge-strong)] bg-[var(--surface-sub)] text-[var(--muted)]",
            )}
          >
            <span
              className={cn(
                "h-1.5 w-1.5 rounded-full",
                follow ? "animate-pulse bg-[var(--accent)]" : "bg-[var(--tertiary)]",
              )}
            />
            <span>自动追踪</span>
          </button>
          <Button
            size="sm"
            onClick={() =>
              void copyToClipboard(logs).then(() => notice("已复制工作日志"))
            }
          >
            <Copy className="h-3.5 w-3.5" />
            <span>复制</span>
          </Button>
          <Button size="sm" onClick={() => void loadLogs()}>
            <RefreshCw className="h-3.5 w-3.5" />
            <span>刷新</span>
          </Button>
        </>
      }
    >
      <pre className="min-h-[60vh] overflow-auto rounded-xl bg-[#15171c] p-4 font-[var(--mono)] text-[11.5px] leading-relaxed text-slate-200 whitespace-pre-wrap">
        {logs}
      </pre>
    </SlideDrawer>
  );
}
