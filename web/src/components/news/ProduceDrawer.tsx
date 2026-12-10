import React, { useEffect, useState } from "react";
import { AlertTriangle, Clapperboard } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { cn, shanghaiToday } from "../../lib/format";
import type { TargetId } from "../../lib/types";
import { Button, Field, SlideDrawer, StatusPill, Subcard } from "../ui/Primitives";

export function ProduceDrawer() {
  const {
    produceDrawerOpen,
    setProduceDrawerOpen,
    activeChannel,
    edition,
    targets,
    hasUnsavedLang,
    launchNewsJob,
    notice,
  } = useStudio();

  const [day, setDay] = useState(edition?.date || shanghaiToday());
  const [selected, setSelected] = useState<TargetId[]>([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!produceDrawerOpen) return;
    setDay(edition?.date || shanghaiToday());
    setSelected(targets.map((t) => t.id));
  }, [edition?.date, produceDrawerOpen, targets]);

  const toggleTarget = (id: TargetId) => {
    setSelected((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id],
    );
  };

  const selectedNeedsZh = selected.some((tid) => {
    const t = targets.find((x) => x.id === tid);
    return !t || t.lang === "zh";
  });
  const selectedNeedsEn = selected.some((tid) => {
    const t = targets.find((x) => x.id === tid);
    return t?.lang === "en";
  });
  const unsavedWarn =
    (selectedNeedsZh && hasUnsavedLang("zh")) || (selectedNeedsEn && hasUnsavedLang("en"));

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!day || !selected.length || busy) return;
    setBusy(true);
    try {
      await launchNewsJob({
        kind: "daily",
        day,
        targets: selected,
        ...(edition?.date === day && edition?.id ? { edition: edition.id } : {}),
      });
      setProduceDrawerOpen(false);
      notice("已启动全自动一键制片流水线");
    } catch (err) {
      notice(err instanceof Error ? err.message : "启动制片任务失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <SlideDrawer
      open={produceDrawerOpen}
      onClose={() => setProduceDrawerOpen(false)}
      title="一键全自动制片"
      subtitle={`${activeChannel.label} · 抓稿、翻译、配音、证据截图与多平台剪辑`}
      width="sm"
      footer={
        <>
          <Button variant="secondary" pill onClick={() => setProduceDrawerOpen(false)}>
            取消
          </Button>
          <Button
            variant="mono"
            pill
            disabled={!day || !selected.length || busy}
            onClick={handleSubmit}
          >
            <Clapperboard className="h-3.5 w-3.5" />
            {busy ? "启动中…" : `开始制片（${selected.length} 平台）`}
          </Button>
        </>
      }
    >
      <form onSubmit={handleSubmit} className="space-y-5">
        <Field
          label="目标日期"
          hint="若该日期尚未编撰稿件将自动抓取编撰；若已有稿件则沿用审阅台改稿结果。"
        >
          <input
            type="date"
            value={day}
            onChange={(e) => setDay(e.target.value)}
            className="apple-input w-full"
            required
          />
        </Field>

        <div>
          <div className="mb-2 text-[12px] font-semibold text-[var(--muted)]">
            选择交付平台
          </div>
          <div className="space-y-2">
            {targets.map((t) => {
              const checked = selected.includes(t.id);
              return (
                <label
                  key={t.id}
                  className={cn(
                    "flex cursor-pointer items-center justify-between rounded-[12px] border px-3.5 py-2.5 transition",
                    checked
                      ? "border-[var(--accent)] bg-[var(--accent-soft)]"
                      : "border-[var(--edge)] bg-[var(--surface-sub)] hover:bg-[var(--surface-hover)]",
                  )}
                >
                  <div className="flex items-center gap-2.5">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleTarget(t.id)}
                      className="h-4 w-4 accent-[var(--accent)]"
                    />
                    <div>
                      <div className="text-[13.5px] font-semibold text-[var(--ink)]">
                        {t.label}
                      </div>
                      <div className="text-[11.5px] text-[var(--muted)] tabular-nums">
                        {t.dimensions[0]}×{t.dimensions[1]} · {t.aspect}
                        {t.story_limit ? ` · 精选前 ${t.story_limit} 条` : ""}
                      </div>
                    </div>
                  </div>
                  <StatusPill tone={t.lang === "en" ? "indigo" : "neutral"}>
                    {t.lang === "en" ? "EN 英文" : "ZH 中文"}
                  </StatusPill>
                </label>
              );
            })}
          </div>
        </div>

        {unsavedWarn && (
          <Subcard className="border-[var(--amber)]/35 bg-[var(--amber-soft)] p-3.5">
            <div className="flex items-start gap-2.5">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--amber)]" />
              <div className="text-[12.5px] leading-relaxed text-[var(--ink)]">
                <strong>审阅台存在未保存草稿。</strong>
                制片流水线只会读取已保存进磁盘的文稿，建议先前往稿件审阅台保存后再制片。
              </div>
            </div>
          </Subcard>
        )}
      </form>
    </SlideDrawer>
  );
}
