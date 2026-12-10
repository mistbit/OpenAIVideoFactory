import { ExternalLink, Globe } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { Button, SlideDrawer, StatusPill, Subcard } from "../ui/Primitives";

export function CoverageDrawer() {
  const { coverageDrawerOpen, setCoverageDrawerOpen, edition, activeChannel } =
    useStudio();

  const coverage = edition?.coverage || null;
  const sources = coverage?.sources || [];

  return (
    <SlideDrawer
      open={coverageDrawerOpen}
      onClose={() => setCoverageDrawerOpen(false)}
      title="信息源抓取覆盖报告"
      subtitle={`${activeChannel.label}${edition ? ` · ${edition.date}` : ""}`}
      width="lg"
      footer={
        <div className="flex w-full justify-end">
          <Button variant="secondary" pill onClick={() => setCoverageDrawerOpen(false)}>
            关闭
          </Button>
        </div>
      }
    >
      {!coverage ? (
        <Subcard className="p-6 text-center text-[13px] text-[var(--muted)]">
          当前期号暂无分源覆盖率记录（仅多源订阅频道会生成详细抓取清单）。
        </Subcard>
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-3 gap-3">
            <Subcard className="p-3.5">
              <div className="text-[11.5px] font-medium text-[var(--muted)]">配置信源总数</div>
              <div className="mt-1 text-[22px] font-bold tracking-tight text-[var(--ink)] tabular-nums">
                {coverage.total}
              </div>
            </Subcard>
            <Subcard className="p-3.5">
              <div className="text-[11.5px] font-medium text-[var(--muted)]">成功返回</div>
              <div className="mt-1 text-[22px] font-bold tracking-tight text-[var(--green)] tabular-nums">
                {coverage.ok}
              </div>
            </Subcard>
            <Subcard className="p-3.5">
              <div className="text-[11.5px] font-medium text-[var(--muted)]">抓取失败</div>
              <div className="mt-1 text-[22px] font-bold tracking-tight text-[var(--red)] tabular-nums">
                {coverage.failed}
              </div>
            </Subcard>
          </div>

          <div className="space-y-2">
            {sources.map((src, idx) => {
              const ok = src.state === "ok";
              return (
                <Subcard
                  key={`${src.name || src.url || idx}`}
                  className="flex flex-col gap-1.5 p-3.5 sm:flex-row sm:items-center sm:justify-between"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <Globe className="h-3.5 w-3.5 shrink-0 text-[var(--muted)]" />
                      <span className="truncate text-[13px] font-semibold text-[var(--ink)]">
                        {src.name || src.url || `信源 #${idx + 1}`}
                      </span>
                      <StatusPill tone={ok ? "ready" : "error"}>
                        {ok ? "正常" : src.state || "失败"}
                      </StatusPill>
                    </div>
                    {src.url && (
                      <a
                        href={src.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mt-1 inline-flex items-center gap-1 truncate font-mono text-[11px] text-[var(--muted)] hover:text-[var(--accent-text)]"
                      >
                        <span className="truncate">{src.url}</span>
                        <ExternalLink className="h-3 w-3 shrink-0" />
                      </a>
                    )}
                    {src.error && (
                      <p className="mt-1 text-[11.5px] text-[var(--red)]">{src.error}</p>
                    )}
                  </div>
                  <div className="flex shrink-0 items-center gap-3 text-[12px] text-[var(--muted)] tabular-nums">
                    <span>候选 {src.received ?? 0} 条</span>
                    <span className="font-semibold text-[var(--ink)]">
                      入选 {src.selected ?? 0} 条
                    </span>
                  </div>
                </Subcard>
              );
            })}
          </div>
        </div>
      )}
    </SlideDrawer>
  );
}
