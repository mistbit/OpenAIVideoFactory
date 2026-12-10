import { useCallback, useEffect, useLayoutEffect, useRef } from "react";
import { AlertCircle, Settings2, Sparkles, Zap } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { cn, formatPadTwo } from "../../lib/format";
import { Button, Card, Subcard } from "../ui/Primitives";

const COMP_DOT: Record<string, string> = {
  ChatBugScene: "bg-[var(--accent)]",
  TitleRevealScene: "bg-[var(--amber)]",
  TokenSplitScene: "bg-[var(--green-dot)]",
  AlgoStepBoardScene: "bg-[var(--indigo)]",
  BarDistributionScene: "bg-[var(--accent)]",
  TakeawaySheetScene: "bg-[var(--green-dot)]",
};

function cleanChapterLabel(chapter: string): string {
  return String(chapter || "")
    .replace(/^\s*0?\d+\s*[·.\-、:：]\s*/, "")
    .trim();
}

function AutoResizeTextarea({
  value,
  onChange,
  ariaLabel,
}: {
  value: string;
  onChange: (next: string) => void;
  ariaLabel: string;
}) {
  const ref = useRef<HTMLTextAreaElement | null>(null);

  const syncHeight = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "0px";
    el.style.height = `${Math.max(36, el.scrollHeight)}px`;
  }, []);

  useLayoutEffect(() => {
    syncHeight();
  }, [value, syncHeight]);

  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => syncHeight());
    ro.observe(el);
    return () => ro.disconnect();
  }, [syncHeight]);

  return (
    <textarea
      ref={ref}
      rows={1}
      aria-label={ariaLabel}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="w-full resize-none overflow-hidden rounded-[9px] border border-transparent bg-transparent px-2.5 py-1.5 text-[14px] leading-[1.7] text-[var(--ink)] transition-colors hover:bg-[var(--surface-hover)] focus:border-[var(--edge-strong)] focus:bg-[var(--surface-sub)]/70 focus:outline-none"
    />
  );
}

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

      {/* Single Serene De-Boxed Script Document Surface */}
      <Card className="divide-y divide-[var(--edge)] px-5 py-2">
        {explainerScript.scenes.map((sc, sIdx) => {
          const dotCls = COMP_DOT[sc.component] || "bg-[var(--accent)]";
          const tls = tlMap.get(sc.id);
          const durSec = tls ? `${(tls.duration_frames / fps).toFixed(1)}s` : "";
          const seekSec = tls ? tls.start_frame / fps : null;
          const chapterClean = cleanChapterLabel(sc.chapter);

          return (
            <section
              key={sc.id}
              id={`exp-outline-scene-${sc.id}`}
              className="group py-4 first:pt-3 last:pb-3"
            >
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <span className={cn("h-2 w-2 shrink-0 rounded-full", dotCls)} />
                  <span className="font-mono text-[11.5px] font-semibold text-[var(--muted)] tabular-nums">
                    {formatPadTwo(sIdx + 1)}
                  </span>
                  <h3 className="truncate text-[14.5px] font-bold text-[var(--ink)]">
                    {sc.title || chapterClean || sc.id}
                  </h3>
                  {chapterClean && chapterClean !== sc.title && (
                    <span className="truncate text-[12px] text-[var(--muted)]">
                      {chapterClean}
                    </span>
                  )}
                  {durSec && (
                    <button
                      type="button"
                      onClick={() => {
                        if (seekSec !== null) onJumpVideoTime(seekSec);
                      }}
                      title="跳转到此幕视频位置"
                      className="rounded-full bg-[var(--surface-sub)] px-2 py-0.5 font-mono text-[11px] font-medium text-[var(--muted)] tabular-nums hover:bg-[var(--accent-soft)] hover:text-[var(--accent-text)]"
                    >
                      {durSec}
                    </button>
                  )}
                </div>

                <div className="flex shrink-0 items-center gap-1 opacity-100 transition-opacity sm:opacity-0 sm:group-hover:opacity-100 sm:group-focus-within:opacity-100">
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() =>
                      triggerExplainerPrompt({
                        mode: "revise",
                        text: `针对第 ${formatPadTwo(sIdx + 1)} 幕「${sc.title || chapterClean}」：`,
                      })
                    }
                  >
                    <Sparkles className="h-3.5 w-3.5 text-[var(--accent-text)]" />
                    AI 改这幕
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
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

              <div className="space-y-1 pl-3">
                {sc.lines.map((line, lIdx) => {
                  const pron = pronMap.get(`${sc.id}/${line.id}`);
                  return (
                    <div key={line.id}>
                      <AutoResizeTextarea
                        ariaLabel={`第 ${sIdx + 1} 幕台词`}
                        value={line.text}
                        onChange={(nextVal) => {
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
                      />
                      {pron && pron.source !== "same" && (
                        <div className="px-2.5 pb-1 text-[11.5px] text-[var(--muted)]">
                          注音：{pron.resolved_spoken}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </section>
          );
        })}
      </Card>
    </div>
  );
}
