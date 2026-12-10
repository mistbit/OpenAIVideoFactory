import { AlertCircle, Settings2, Sparkles, Zap } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { cn, formatPadTwo } from "../../lib/format";
import { Button, Card, Subcard } from "../ui/Primitives";

const COMP_BORDER: Record<string, string> = {
  ChatBugScene: "border-l-[var(--accent)]",
  TitleRevealScene: "border-l-[var(--amber)]",
  TokenSplitScene: "border-l-[var(--green)]",
  AlgoStepBoardScene: "border-l-[var(--indigo)]",
  BarDistributionScene: "border-l-[var(--accent)]",
  TakeawaySheetScene: "border-l-[var(--green)]",
};

export function ExplainerOutline({
  onPreviewScene,
  onOpenAdvancedScene,
  onJumpVideoTime,
}: {
  onPreviewScene: (sceneId: string) => void;
  onOpenAdvancedScene: (sceneId: string) => void;
  onJumpVideoTime: (seconds: number) => void;
}) {
  const {
    explainerDetail,
    explainerScript,
    explainerCheck,
    updateExplainerScript,
    triggerExplainerPrompt,
  } = useStudio();

  if (!explainerScript) return null;
  const timeline = explainerDetail?.timeline;
  const fps = Number(timeline?.fps || explainerScript.fps || 30);
  const tlMap = new Map((timeline?.scenes || []).map((s) => [s.id, s]));
  const pronMap = new Map(
    (explainerCheck?.pronunciation_preview || []).map((p) => [
      `${p.scene_id}/${p.line_id}`,
      p,
    ]),
  );

  const hasIssues = Boolean(
    explainerCheck && (!explainerCheck.ok || explainerCheck.warnings.length > 0),
  );

  return (
    <div className="min-w-0 space-y-3">
      {/* Compact Clickable Timeline Ribbon */}
      {explainerScript.scenes.length > 0 && (
        <div className="flex w-full min-w-0 gap-2 overflow-x-auto pb-1">
          {explainerScript.scenes.map((sc, idx) => {
            const tls = tlMap.get(sc.id);
            const durSec = tls ? (tls.duration_frames / fps).toFixed(1) : "--";
            const seekSec = tls ? tls.start_frame / fps : null;
            return (
              <button
                key={sc.id}
                type="button"
                onClick={() => {
                  if (seekSec !== null) onJumpVideoTime(seekSec);
                  document
                    .getElementById(`exp-outline-scene-${sc.id}`)
                    ?.scrollIntoView({ behavior: "smooth", block: "nearest" });
                }}
                style={{ flex: tls ? Math.max(1, tls.duration_frames) : 1 }}
                className="apple-card min-w-[130px] px-3 py-2 text-left transition hover:border-[var(--accent)] hover:bg-[var(--surface-hover)]"
              >
                <div className="flex items-center justify-between gap-2 font-mono text-[11px] font-semibold text-[var(--muted)] tabular-nums">
                  <span>
                    {formatPadTwo(idx + 1)} · {sc.chapter || sc.id}
                  </span>
                  <span>{durSec}s</span>
                </div>
                <div className="mt-0.5 truncate text-[12px] font-semibold text-[var(--ink)]">
                  {sc.title || sc.component}
                </div>
              </button>
            );
          })}
        </div>
      )}

      {/* Conditional Warning/Error Banner Only */}
      {hasIssues && explainerCheck && (
        <Subcard
          className={cn(
            "px-4 py-2.5 text-[12.5px]",
            !explainerCheck.ok
              ? "border-[var(--red)]/35 bg-[var(--red-soft)] text-[var(--red)]"
              : "border-[var(--amber)]/35 bg-[var(--amber-soft)] text-[var(--ink)]",
          )}
        >
          {!explainerCheck.ok ? (
            <div className="space-y-1">
              <div className="flex items-center gap-1.5 font-bold">
                <AlertCircle className="h-4 w-4 shrink-0" />
                <span>发现 {explainerCheck.errors.length} 处对齐或结构问题</span>
              </div>
              <ul className="list-disc pl-5 text-[12px]">
                {explainerCheck.errors.map((err, i) => (
                  <li key={i}>{err}</li>
                ))}
              </ul>
            </div>
          ) : (
            <div className="space-y-1">
              <div className="font-semibold text-[var(--amber)]">
                提示 · {explainerCheck.warnings.length} 条优化建议
              </div>
              <ul className="list-disc pl-5 text-[12px] text-[var(--ink-2)]">
                {explainerCheck.warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </div>
          )}
        </Subcard>
      )}

      {/* Clean Storyboard Transcript Cards */}
      <div className="space-y-3">
        {explainerScript.scenes.map((sc, sIdx) => {
          const borderCls = COMP_BORDER[sc.component] || "border-l-[var(--accent)]";
          return (
            <Card
              key={sc.id}
              id={`exp-outline-scene-${sc.id}`}
              className={cn("border-l-[3px] p-3.5", borderCls)}
            >
              <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2">
                <div className="flex min-w-0 items-center gap-2.5">
                  <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-[7px] bg-[var(--accent-soft)] font-mono text-[11.5px] font-bold text-[var(--accent-text)] tabular-nums">
                    {formatPadTwo(sIdx + 1)}
                  </span>
                  <div className="min-w-0">
                    <div className="truncate text-[13.5px] font-bold text-[var(--ink)]">
                      {sc.title || sc.chapter || sc.id}
                    </div>
                    {sc.chapter && (
                      <div className="truncate text-[11px] text-[var(--muted)]">{sc.chapter}</div>
                    )}
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-1">
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() =>
                      triggerExplainerPrompt({
                        mode: "revise",
                        text: `针对第 ${formatPadTwo(sIdx + 1)} 幕「${sc.title || sc.chapter}」：`,
                      })
                    }
                  >
                    <Sparkles className="h-3.5 w-3.5 text-[var(--accent-text)]" />
                    AI 改这幕
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => onPreviewScene(sc.id)}
                  >
                    <Zap className="h-3.5 w-3.5 text-[var(--amber)]" />
                    预览
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    title="调整此分镜底层参数（开发者）"
                    aria-label="调整底层参数"
                    onClick={() => onOpenAdvancedScene(sc.id)}
                  >
                    <Settings2 className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>

              <div className="space-y-2">
                {sc.lines.map((line, lIdx) => {
                  const pron = pronMap.get(`${sc.id}/${line.id}`);
                  return (
                    <div key={line.id} className="space-y-1">
                      <textarea
                        rows={2}
                        aria-label="分镜台词"
                        value={line.text}
                        onChange={(e) => {
                          const nextVal = e.target.value;
                          updateExplainerScript((prev) => {
                            const nextScenes = [...prev.scenes];
                            const targetScene = { ...nextScenes[sIdx] };
                            const nextLines = [...targetScene.lines];
                            nextLines[lIdx] = { ...nextLines[lIdx], text: nextVal };
                            targetScene.lines = nextLines;
                            nextScenes[sIdx] = targetScene;
                            return { ...prev, scenes: nextScenes };
                          });
                        }}
                        className="apple-input w-full resize-y bg-[var(--surface-sub)]/75 text-[13px] leading-relaxed"
                      />
                      {pron && pron.source !== "same" && (
                        <div className="flex flex-wrap gap-1.5 pl-0.5">
                          <span className="inline-flex items-center gap-1 rounded-full bg-[var(--indigo-soft)] px-2 py-0.5 text-[11px] font-medium text-[var(--indigo)]">
                            读音：{pron.resolved_spoken}
                          </span>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
