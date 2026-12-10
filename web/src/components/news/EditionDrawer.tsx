import React, { useEffect, useState } from "react";
import { Calendar, Check, FileText, Sparkles } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { cn, dateLabel, shanghaiToday } from "../../lib/format";
import { Button, Field, SlideDrawer, Subcard } from "../ui/Primitives";

export function EditionDrawer() {
  const {
    editionDrawerOpen,
    setEditionDrawerOpen,
    activeChannel,
    library,
    edition,
    reloadEdition,
    launchNewsJob,
    notice,
  } = useStudio();

  const [day, setDay] = useState(shanghaiToday());
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (editionDrawerOpen) {
      setDay(shanghaiToday());
    }
  }, [editionDrawerOpen]);

  const handlePrepare = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!day || busy) return;
    setBusy(true);
    try {
      await launchNewsJob({ kind: "prepare", day });
      setEditionDrawerOpen(false);
      notice(`已开始拉取 ${day} 期稿件`);
    } catch (err) {
      notice(err instanceof Error ? err.message : "启动拉取失败");
    } finally {
      setBusy(false);
    }
  };

  const handleSelectEdition = async (eid: string) => {
    try {
      await reloadEdition(eid, false);
      setEditionDrawerOpen(false);
    } catch (err) {
      notice(err instanceof Error ? err.message : "切换期号失败");
    }
  };

  return (
    <SlideDrawer
      open={editionDrawerOpen}
      onClose={() => setEditionDrawerOpen(false)}
      title="期号库与新期准备"
      subtitle={`${activeChannel.label} · 切换历史期号或按日期抓取生成新稿`}
      width="sm"
    >
      <div className="space-y-5">
        <Subcard className="p-4">
          <div className="mb-3 flex items-center gap-2 text-[13px] font-bold text-[var(--ink)]">
            <Sparkles className="h-4 w-4 text-[var(--accent-text)]" />
            <span>准备指定日期的新期稿件</span>
          </div>
          <form onSubmit={handlePrepare} className="space-y-3">
            <Field label="目标日期（Asia/Shanghai）">
              <div className="flex items-center gap-2">
                <div className="relative flex-1">
                  <input
                    type="date"
                    value={day}
                    onChange={(e) => setDay(e.target.value)}
                    className="apple-input w-full"
                    required
                  />
                </div>
                <Button type="submit" variant="primary" disabled={busy || !day}>
                  {busy ? "启动中…" : "拉取并编撰"}
                </Button>
              </div>
            </Field>
            <p className="text-[11.5px] leading-relaxed text-[var(--muted)]">
              抓取该日资讯源与配图，由大模型自动筛选排序并编写中文播报词，可在审阅台修改后再渲染成片。
            </p>
          </form>
        </Subcard>

        <div>
          <div className="mb-2 flex items-center justify-between">
            <span className="text-[12px] font-semibold text-[var(--muted)]">
              已存档期号（{library.length}）
            </span>
          </div>
          {!library.length ? (
            <Subcard className="p-6 text-center text-[13px] text-[var(--muted)]">
              当前频道暂无历史期号，请上方选择日期准备第一期。
            </Subcard>
          ) : (
            <div className="space-y-1.5">
              {library.map((item) => {
                const active = edition?.id === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => handleSelectEdition(item.id)}
                    className={cn(
                      "flex w-full items-center justify-between rounded-[12px] border px-3.5 py-2.5 text-left transition",
                      active
                        ? "border-[var(--accent)] bg-[var(--accent-soft)]"
                        : "border-[var(--edge)] bg-[var(--surface-sub)] hover:bg-[var(--surface-hover)]",
                    )}
                  >
                    <div className="flex items-center gap-2.5">
                      <Calendar
                        className={cn(
                          "h-4 w-4 shrink-0",
                          active ? "text-[var(--accent-text)]" : "text-[var(--muted)]",
                        )}
                      />
                      <div>
                        <div className="text-[13.5px] font-semibold text-[var(--ink)]">
                          {dateLabel(item.date)}
                        </div>
                        <div className="font-mono text-[11px] text-[var(--muted)] tabular-nums">
                          {item.id}
                        </div>
                      </div>
                    </div>
                    {active ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-[var(--accent)] px-2.5 py-0.5 text-[11px] font-semibold text-white">
                        <Check className="h-3 w-3" />
                        当前
                      </span>
                    ) : (
                      <FileText className="h-4 w-4 text-[var(--muted)]" />
                    )}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </SlideDrawer>
  );
}
