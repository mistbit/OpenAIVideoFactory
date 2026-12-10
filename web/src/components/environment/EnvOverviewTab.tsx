import { ArrowRight, CheckCircle2, Cpu, Globe, Settings, Sparkles } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import type { EnvTabId } from "../../lib/types";
import { Card, StatusPill } from "../ui/Primitives";

export function EnvOverviewTab({
  onJumpTab,
}: {
  onJumpTab: (tab: EnvTabId) => void;
}) {
  const { envCards } = useStudio();

  return (
    <div className="space-y-4">
      <Card className="p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-[15.5px] font-bold text-[var(--ink)]">核心运行依赖与环境健康</h3>
            <p className="text-[12px] text-[var(--muted)]">
              必需依赖就绪即可完整制作新闻短片；可选模块仅在启用科普动画或直传投稿时需要。
            </p>
          </div>
          <CheckCircle2 className="h-5 w-5 text-[var(--green)] opacity-80" />
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {envCards.map((row) => {
            const tone = row.degraded
              ? "dirty"
              : row.ready
                ? "ready"
                : row.optional
                  ? "neutral"
                  : "error";
            const statusText = row.degraded
              ? "降级可用"
              : row.ready
                ? "就绪"
                : row.optional
                  ? "可选"
                  : "缺失";
            return (
              <div
                key={row.label}
                className="flex min-w-0 flex-col justify-between gap-2 rounded-[13px] border border-[var(--edge)] bg-[var(--surface-sub)] p-3.5"
              >
                <div className="flex min-w-0 items-start justify-between gap-2">
                  <span className="min-w-0 break-words text-[13px] font-bold text-[var(--ink)]">
                    {row.label}
                  </span>
                  <StatusPill tone={tone}>{statusText}</StatusPill>
                </div>
                <p className="min-w-0 break-words [overflow-wrap:anywhere] text-[12px] leading-relaxed text-[var(--muted)]">
                  {row.hint}
                </p>
              </div>
            );
          })}
        </div>
      </Card>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[
          {
            tab: "llm" as EnvTabId,
            title: "写稿模型与语音",
            desc: "配置 OpenAI / Anthropic / Gemini 网关及 TTS 后端",
            icon: Sparkles,
          },
          {
            tab: "models" as EnvTabId,
            title: "本地模型与音色",
            desc: "管理 Apple Silicon MLX 权重下载与参考克隆音色",
            icon: Cpu,
          },
          {
            tab: "sources" as EnvTabId,
            title: "频道与资讯源",
            desc: "定制自定义资讯频道、RSS/API 源与 AI 大模型周榜",
            icon: Globe,
          },
          {
            tab: "system" as EnvTabId,
            title: "账号定时与系统",
            desc: "B 站扫码登录、macOS 定时排班、代理、编码与磁盘清理",
            icon: Settings,
          },
        ].map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.tab}
              type="button"
              onClick={() => onJumpTab(item.tab)}
              className="apple-card flex flex-col justify-between gap-3 p-4 text-left transition hover:border-[var(--accent)] hover:bg-[var(--surface-hover)]"
            >
              <div className="flex items-center justify-between">
                <span className="inline-flex h-8 w-8 items-center justify-center rounded-[10px] bg-[var(--accent-soft)] text-[var(--accent-text)]">
                  <Icon className="h-4 w-4" />
                </span>
                <ArrowRight className="h-4 w-4 text-[var(--muted)]" />
              </div>
              <div>
                <div className="text-[13.5px] font-bold text-[var(--ink)]">{item.title}</div>
                <div className="mt-0.5 text-[11.5px] leading-snug text-[var(--muted)]">
                  {item.desc}
                </div>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
