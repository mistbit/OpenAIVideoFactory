import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Settings2, Sparkles } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { explainerApi } from "../../lib/api";
import { cn } from "../../lib/format";
import type { ExplainerJob } from "../../lib/types";
import { Button, Switch } from "../ui/Primitives";

const QUICK_CHIPS = {
  revise: [
    {
      label: "精简台词加快节奏",
      prompt: "把整体台词节奏压得更紧凑有力，减少铺垫，每句控制在 25 字以内",
    },
    {
      label: "加柱状图对比",
      prompt: "新增一幕概率柱状图对比，直观展示模型预测候选分布差异",
    },
    {
      label: "加 3 条总结卡",
      prompt: "在结尾增加一组 3 条核心工程直觉总结卡片，方便观众截图收藏",
    },
  ],
  new: [
    {
      label: "Transformer ÷√d_k",
      prompt: "为什么 Transformer 注意力计算要除以 √d_k？用反直觉现象切入再拆解原理",
    },
    {
      label: "KV Cache 10倍提速",
      prompt: "KV Cache 为什么能让大模型推理速度提升 10 倍？结合显存与重复计算讲清楚",
    },
    {
      label: "大模型幻觉原理",
      prompt: "大模型为什么会一本正经地胡说八道？从自回归概率采样原理解释幻觉",
    },
  ],
};

function formatDurShort(sec: number): string {
  if (sec < 60) return `${sec}s`;
  const mins = sec / 60;
  return Number.isInteger(mins) ? `${mins}m` : `${mins.toFixed(1)}m`;
}

export function ExplainerDirector() {
  const {
    explainerMeta,
    explainerScript,
    explainerDirty,
    explainerActiveJob,
    explainerPromptIntent,
    saveExplainerScript,
    trackExplainerJob,
    navigateToView,
    notice,
  } = useStudio();

  const [promptMode, setPromptMode] = useState<"new" | "revise">(() =>
    explainerScript ? "revise" : "new",
  );
  const [promptText, setPromptText] = useState("");
  const [durationSec, setDurationSec] = useState(180);
  const [speaker, setSpeaker] = useState("");
  const [autoBuild, setAutoBuild] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [focused, setFocused] = useState(false);
  const [optsOpen, setOptsOpen] = useState(false);

  const dockRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const initializedRef = useRef(false);

  const speakers = explainerMeta?.volc_speakers || [];

  useEffect(() => {
    if (!initializedRef.current && explainerScript) {
      initializedRef.current = true;
      setPromptMode("revise");
    } else if (!explainerScript) {
      setPromptMode("new");
    }
  }, [explainerScript]);

  useEffect(() => {
    if (!speaker && explainerScript?.default_speaker) {
      setSpeaker(explainerScript.default_speaker);
    } else if (!speaker && speakers.length) {
      setSpeaker(speakers[0].id);
    }
  }, [explainerScript?.default_speaker, speaker, speakers]);

  // Auto-resize floating prompt textarea smoothly across edits and container resizes
  const syncPromptHeight = useCallback(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "0px";
    el.style.height = `${Math.min(120, Math.max(26, el.scrollHeight))}px`;
  }, []);

  useLayoutEffect(() => {
    syncPromptHeight();
  }, [promptText, syncPromptHeight]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => syncPromptHeight());
    ro.observe(el);
    return () => ro.disconnect();
  }, [syncPromptHeight]);

  // Outside click closes popover & blurs suggestion strip
  useEffect(() => {
    const onDocDown = (e: MouseEvent) => {
      if (dockRef.current && !dockRef.current.contains(e.target as Node)) {
        setOptsOpen(false);
        setFocused(false);
      }
    };
    document.addEventListener("mousedown", onDocDown);
    return () => document.removeEventListener("mousedown", onDocDown);
  }, []);

  useEffect(() => {
    if (!explainerPromptIntent) return;
    const nextMode =
      explainerPromptIntent.mode === "revise" && explainerScript ? "revise" : "new";
    setPromptMode(nextMode);
    if (explainerPromptIntent.text !== undefined) {
      setPromptText(explainerPromptIntent.text);
    }
    setFocused(true);
    window.requestAnimationFrame(() => {
      const ta = textareaRef.current;
      if (ta) {
        ta.focus();
        const len = ta.value.length;
        ta.setSelectionRange(len, len);
      }
    });
  }, [explainerPromptIntent, explainerScript]);

  const isRevise = promptMode === "revise" && Boolean(explainerScript);
  const llm = explainerMeta?.llm;
  const rawModel = llm?.model || llm?.provider || "";
  const shortModel = rawModel.split("/").pop() || rawModel;
  const chips = QUICK_CHIPS[isRevise ? "revise" : "new"];

  const handleGenerate = async () => {
    const cleanPrompt = promptText.trim();
    if (cleanPrompt.length < 2) {
      notice("请先输入描述视频主题或修改要求的提示词");
      setFocused(true);
      textareaRef.current?.focus();
      return;
    }
    if (submitting) return;
    setSubmitting(true);
    setOptsOpen(false);
    try {
      if (isRevise && explainerDirty) {
        await saveExplainerScript(false);
      }
      const job = await explainerApi<ExplainerJob>("generate", {
        method: "POST",
        body: {
          prompt: cleanPrompt,
          mode: isRevise ? "revise" : "new",
          episode_id: isRevise ? explainerScript?.episode_id : null,
          target_duration_sec: durationSec,
          speaker: speaker || null,
          auto_build: autoBuild,
        },
      });
      trackExplainerJob(job);
      notice(
        autoBuild
          ? "AI 已开始按提示词编排剧本并渲染成片"
          : "AI 已开始按提示词生成分镜剧本",
      );
    } catch (err) {
      notice(err instanceof Error ? err.message : "启动 AI 导演失败");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      ref={dockRef}
      id="exp-prompt-hero"
      className="sticky bottom-4 z-20 mx-auto mt-5 w-full max-w-[760px]"
    >
      {/* Floating Settings Popover (opens upwards above bar) */}
      {optsOpen && (
        <div className="apple-card apple-fade absolute right-0 bottom-full mb-2 w-72 space-y-3 p-3.5 shadow-xl">
          <div className="flex items-center justify-between text-[12px]">
            <span className="font-semibold text-[var(--ink)]">生成参数</span>
            {llm?.ready ? (
              <span
                title={rawModel}
                className="inline-flex items-center gap-1 font-mono text-[11px] text-[var(--muted)]"
              >
                <span className="h-1.5 w-1.5 rounded-full bg-[var(--green-dot)]" />
                <span className="max-w-[140px] truncate">{shortModel}</span>
              </span>
            ) : (
              <button
                type="button"
                onClick={() => navigateToView("environment")}
                className="text-[11px] font-semibold text-[var(--amber)] hover:underline"
              >
                配置模型 Key →
              </button>
            )}
          </div>

          <div className="flex items-center justify-between gap-2 text-[12px]">
            <span className="text-[var(--muted)]">目标时长</span>
            <select
              value={durationSec}
              onChange={(e) => setDurationSec(Number(e.target.value))}
              aria-label="目标时长"
              className="apple-input w-36 py-1 text-[12px]"
            >
              <option value={45}>45 秒（速览）</option>
              <option value={60}>1 分钟（精简）</option>
              <option value={120}>2 分钟（标准）</option>
              <option value={180}>3 分钟（深度）</option>
              <option value={240}>4 分钟（专题）</option>
              <option value={300}>5 分钟（完整）</option>
              <option value={420}>7 分钟（长视频）</option>
            </select>
          </div>

          {!isRevise && speakers.length > 0 && (
            <div className="flex items-center justify-between gap-2 text-[12px]">
              <span className="text-[var(--muted)]">配音音色</span>
              <select
                value={speaker}
                onChange={(e) => setSpeaker(e.target.value)}
                aria-label="配音音色"
                className="apple-input w-32 py-1 text-[12px]"
              >
                {speakers.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </div>
          )}

          <label className="flex cursor-pointer items-center justify-between text-[12px]">
            <span className="text-[var(--muted)]">生成后自动渲染成片</span>
            <Switch checked={autoBuild} onChange={setAutoBuild} />
          </label>
        </div>
      )}

      {/* Floating Glass Pill Dock */}
      <div
        className={cn(
          "apple-glass rounded-[20px] border transition-shadow",
          focused
            ? "border-[var(--accent)] shadow-[0_14px_44px_rgba(0,122,255,0.14)]"
            : "border-[var(--edge-strong)] shadow-[0_12px_36px_rgba(0,0,0,0.12)] dark:shadow-[0_16px_44px_rgba(0,0,0,0.5)]",
        )}
      >
        {/* Active AI job progress line */}
        {explainerActiveJob && explainerActiveJob.kind === "ai_generate" && (
          <div className="flex items-center gap-2 border-b border-[var(--edge)] px-4 py-1.5 text-[11.5px]">
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[var(--accent)]" />
            <span className="font-semibold text-[var(--accent-text)]">
              {explainerActiveJob.progress?.stage || explainerActiveJob.state}
            </span>
            {explainerActiveJob.logs?.length ? (
              <span className="truncate font-mono text-[11px] text-[var(--muted)]">
                {explainerActiveJob.logs[explainerActiveJob.logs.length - 1]}
              </span>
            ) : null}
          </div>
        )}

        {/* Suggestion chips only when focused & empty */}
        {focused && !promptText.trim() && (
          <div className="flex flex-wrap items-center gap-1.5 border-b border-[var(--edge)] px-3.5 py-2">
            {chips.map((c) => (
              <button
                key={c.label}
                type="button"
                onClick={() => {
                  setPromptText(c.prompt);
                  textareaRef.current?.focus();
                }}
                className="rounded-full border border-[var(--edge)] bg-[var(--surface)]/80 px-2.5 py-0.5 text-[11px] font-medium text-[var(--ink-2)] transition hover:border-[var(--accent)] hover:text-[var(--accent-text)]"
              >
                {c.label}
              </button>
            ))}
          </div>
        )}

        {/* Compact Input Row (wraps cleanly on < sm mobile; single horizontal dock on >= sm) */}
        <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1.5 px-3 py-2 sm:flex-nowrap sm:items-end">
          <div
            role="tablist"
            aria-label="AI 导演模式"
            className="order-2 inline-flex shrink-0 items-center rounded-full bg-[var(--seg-track)] p-0.5 text-[11.5px] sm:order-1"
          >
            <button
              type="button"
              role="tab"
              aria-selected={isRevise}
              disabled={!explainerScript}
              onClick={() => explainerScript && setPromptMode("revise")}
              className={cn(
                "rounded-full px-2.5 py-1 transition disabled:opacity-40",
                isRevise
                  ? "bg-[var(--seg-active)] font-semibold text-[var(--ink)] shadow-xs"
                  : "text-[var(--muted)] hover:text-[var(--ink)]",
              )}
            >
              改当前集
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={!isRevise}
              onClick={() => setPromptMode("new")}
              className={cn(
                "rounded-full px-2.5 py-1 transition",
                !isRevise
                  ? "bg-[var(--seg-active)] font-semibold text-[var(--ink)] shadow-xs"
                  : "text-[var(--muted)] hover:text-[var(--ink)]",
              )}
            >
              新建一集
            </button>
          </div>

          <textarea
            ref={textareaRef}
            rows={1}
            value={promptText}
            onFocus={() => setFocused(true)}
            onChange={(e) => setPromptText(e.target.value)}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              if (
                ((e.metaKey || e.ctrlKey) && e.key === "Enter") ||
                (e.key === "Enter" && !e.shiftKey)
              ) {
                e.preventDefault();
                void handleGenerate();
              }
            }}
            placeholder={
              isRevise
                ? "告诉 AI 怎么改这一集…（Enter 发送）"
                : "输入科普主题，AI 生成脚本并出片…（Enter 发送）"
            }
            className="order-1 w-full resize-none overflow-hidden border-0 bg-transparent py-1 text-[13px] leading-snug text-[var(--ink)] placeholder:truncate placeholder:text-[var(--muted)] focus:outline-none sm:order-2 sm:w-auto sm:min-w-0 sm:flex-1"
          />

          <div className="order-3 flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              aria-label="生成参数设置"
              title="时长 / 音色 / 模型参数"
              onClick={() => setOptsOpen((v) => !v)}
              className={cn(
                "inline-flex h-8 items-center justify-center gap-1 rounded-full px-2.5 text-[11.5px] font-medium tabular-nums text-[var(--muted)] transition hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]",
                optsOpen && "bg-[var(--accent-soft)] text-[var(--accent-text)]",
              )}
            >
              <Settings2 className="h-3.5 w-3.5" />
              <span>{formatDurShort(durationSec)}</span>
            </button>

            <Button
              size="sm"
              variant="primary"
              pill
              disabled={submitting}
              onClick={handleGenerate}
              className="h-8 px-3.5"
            >
              <Sparkles className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">
                {isRevise
                  ? autoBuild
                    ? "改写并出片"
                    : "改写脚本"
                  : autoBuild
                    ? "生成并出片"
                    : "生成脚本"}
              </span>
              <span className="sm:hidden">{isRevise ? "改写" : "生成"}</span>
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
