import { useEffect, useRef, useState } from "react";
import { Sparkles } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { explainerApi } from "../../lib/api";
import type { ExplainerJob } from "../../lib/types";
import {
  Button,
  Card,
  SegmentedControl,
  Switch,
} from "../ui/Primitives";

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
      label: "Transformer 为何 ÷√d_k",
      prompt: "为什么 Transformer 注意力计算要除以 √d_k？用反直觉现象切入再拆解原理",
    },
    {
      label: "KV Cache 10倍提速",
      prompt: "KV Cache 为什么能让大模型推理速度提升 10 倍？结合显存与重复计算讲清楚",
    },
    {
      label: "大模型为何产生幻觉",
      prompt: "大模型为什么会一本正经地胡说八道？从自回归概率采样原理解释幻觉",
    },
  ],
};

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
  const [durationSec, setDurationSec] = useState(60);
  const [speaker, setSpeaker] = useState("");
  const [autoBuild, setAutoBuild] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  const cardRef = useRef<HTMLDivElement | null>(null);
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

  useEffect(() => {
    if (!explainerPromptIntent) return;
    const nextMode =
      explainerPromptIntent.mode === "revise" && explainerScript ? "revise" : "new";
    setPromptMode(nextMode);
    if (explainerPromptIntent.text !== undefined) {
      setPromptText(explainerPromptIntent.text);
    }
    cardRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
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
      textareaRef.current?.focus();
      return;
    }
    if (submitting) return;
    setSubmitting(true);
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
    <div ref={cardRef}>
      <Card className="space-y-2.5 p-3.5" id="exp-prompt-hero">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <SegmentedControl<"revise" | "new">
            value={isRevise ? "revise" : "new"}
            onChange={(m) => {
              if (m === "revise" && !explainerScript) return;
              setPromptMode(m);
            }}
            ariaLabel="AI 导演创作模式"
            options={[
              { value: "revise", label: "改写当前集", disabled: !explainerScript },
              { value: "new", label: "新建一集" },
            ]}
          />
          <span className="hidden items-center gap-1 text-[11.5px] text-[var(--muted)] sm:inline-flex">
            <Sparkles className="h-3.5 w-3.5 text-[var(--accent-text)]" />
            <span>提示词直驱分镜与成片</span>
          </span>
        </div>

        {llm?.ready ? (
          <span
            title={rawModel}
            className="inline-flex items-center gap-1.5 rounded-full border border-[var(--edge)] bg-[var(--surface-sub)] px-2.5 py-0.5 text-[11px] font-medium text-[var(--muted)]"
          >
            <span className="h-1.5 w-1.5 rounded-full bg-[var(--green-dot)]" />
            <span className="max-w-[160px] truncate">{shortModel}</span>
          </span>
        ) : (
          <button
            type="button"
            onClick={() => navigateToView("environment")}
            className="rounded-full bg-[var(--amber-soft)] px-2.5 py-0.5 text-[11px] font-semibold text-[var(--amber)] hover:underline"
          >
            配置模型 Key →
          </button>
        )}
      </div>

      <textarea
        ref={textareaRef}
        rows={2}
        value={promptText}
        onChange={(e) => setPromptText(e.target.value)}
        onKeyDown={(e) => {
          if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
            e.preventDefault();
            void handleGenerate();
          }
        }}
        placeholder={
          isRevise
            ? `描述想怎么改这一集（如：把第 2 幕台词改紧凑、加一个概率对比图…），⌘+Enter 提交`
            : "描述想创作的科普主题或粘贴灵感文稿（如：用 1 分钟讲清 KV Cache 原理…），⌘+Enter 生成"
        }
        className="apple-input w-full resize-y text-[13.5px] leading-relaxed"
      />

      {!promptText.trim() && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] text-[var(--muted)]">常用指令：</span>
          {chips.map((c) => (
            <button
              key={c.label}
              type="button"
              onClick={() => {
                setPromptText(c.prompt);
                textareaRef.current?.focus();
              }}
              className="rounded-full border border-[var(--edge)] bg-[var(--surface-sub)] px-2.5 py-0.5 text-[11.5px] text-[var(--ink-2)] transition hover:border-[var(--accent)] hover:text-[var(--accent-text)]"
            >
              {c.label}
            </button>
          ))}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <select
            value={durationSec}
            onChange={(e) => setDurationSec(Number(e.target.value))}
            aria-label="目标时长"
            className="apple-input w-auto py-1 text-[12px]"
          >
            <option value={45}>45 秒</option>
            <option value={60}>60 秒</option>
            <option value={90}>90 秒</option>
            <option value={150}>2.5 分钟</option>
          </select>

          {!isRevise && speakers.length > 0 && (
            <select
              value={speaker}
              onChange={(e) => setSpeaker(e.target.value)}
              aria-label="配音音色"
              className="apple-input w-auto py-1 text-[12px]"
            >
              {speakers.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          )}

          <label className="inline-flex cursor-pointer items-center gap-1.5 text-[12px] text-[var(--muted)]">
            <Switch checked={autoBuild} onChange={setAutoBuild} />
            <span>自动出片</span>
          </label>
        </div>

        <Button
          size="sm"
          variant="primary"
          pill
          disabled={submitting}
          onClick={handleGenerate}
        >
          <Sparkles className="h-3.5 w-3.5" />
          {isRevise
            ? autoBuild
              ? "改写并重新出片"
              : "AI 改写脚本"
            : autoBuild
              ? "一键生成并出片"
              : "生成分镜脚本"}
        </Button>
      </div>

      {explainerActiveJob && explainerActiveJob.kind === "ai_generate" && (
        <div className="flex flex-wrap items-center gap-2 rounded-[10px] border border-[var(--edge)] bg-[var(--surface-sub)] px-3 py-1.5 text-[12px]">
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
      </Card>
    </div>
  );
}
