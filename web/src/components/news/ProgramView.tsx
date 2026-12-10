import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Music, RotateCcw, Save, SlidersHorizontal, Volume2 } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { newsApi } from "../../lib/api";
import { cn } from "../../lib/format";
import type { ProgramSettings } from "../../lib/types";
import { Button, Card, Field, Subcard, Switch } from "../ui/Primitives";

const EN_VOICES: { id: ProgramSettings["en_voice"]; desc: string }[] = [
  { id: "Ryan", desc: "沉稳男性资讯声线（默认）" },
  { id: "Aiden", desc: "清晰青年男性解说" },
  { id: "Serena", desc: "专业理性女声" },
  { id: "Vivian", desc: "明快活泼女声" },
];

export function ProgramView() {
  const {
    currentChannel,
    activeChannel,
    setSpeechRate,
    registerDirtyHandler,
    notice,
  } = useStudio();

  const [form, setForm] = useState<ProgramSettings | null>(null);
  const [baseline, setBaseline] = useState<string>("");
  const [saving, setSaving] = useState(false);
  const turnAudioRef = useRef<HTMLAudioElement | null>(null);

  const loadProgram = useCallback(async () => {
    const data = await newsApi<ProgramSettings>("program", currentChannel);
    setForm(data);
    setBaseline(JSON.stringify(data));
    setSpeechRate(Number(data.speech_rate) || 1);
  }, [currentChannel, setSpeechRate]);

  useEffect(() => {
    void loadProgram().catch((e) => {
      if (e instanceof Error) notice(e.message);
    });
    return () => {
      turnAudioRef.current?.pause();
    };
  }, [loadProgram, notice]);

  const dirty = useMemo(() => {
    if (!form || !baseline) return false;
    return JSON.stringify(form) !== baseline;
  }, [baseline, form]);

  useEffect(() => {
    registerDirtyHandler({
      isDirty: () => dirty,
      title: "放弃未保存的节目设置？",
      description: "「节目与视听」存在未保存的改动，离开页面后将丢失本次修改。",
    });
    return () => registerDirtyHandler(null);
  }, [dirty, registerDirtyHandler]);

  const handleSave = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!form || saving) return;
    setSaving(true);
    try {
      const saved = await newsApi<ProgramSettings>("program", currentChannel, {
        method: "PUT",
        body: form,
      });
      setForm(saved);
      setBaseline(JSON.stringify(saved));
      setSpeechRate(Number(saved.speech_rate) || 1);
      notice("已保存当前频道节目与视听配置");
    } catch (err) {
      notice(err instanceof Error ? err.message : "保存节目设置失败");
    } finally {
      setSaving(false);
    }
  };

  const handlePreviewTurn = () => {
    if (!form) return;
    if (!turnAudioRef.current) {
      turnAudioRef.current = new Audio("/media/page-turn.wav");
    }
    const a = turnAudioRef.current;
    a.volume = Math.min(1, Math.max(0, (Number(form.volume) || 30) / 100));
    a.currentTime = 0;
    void a.play().catch(() => notice("未找到翻页音效预览文件"));
  };

  if (!form) {
    return (
      <Card className="p-8 text-center text-[13px] text-[var(--muted)]">
        正在读取 {activeChannel.label} 节目包装设置…
      </Card>
    );
  }

  return (
    <form onSubmit={handleSave} className="mx-auto max-w-[920px] space-y-4 pb-20">
      {/* Bookends ZH & EN */}
      <Card className="space-y-4 p-5">
        <div>
          <h3 className="text-[15.5px] font-bold text-[var(--ink)]">
            片头与片尾播报词（{activeChannel.label}）
          </h3>
          <p className="mt-0.5 text-[12px] text-[var(--muted)]">
            将自动拼接在整期资讯口播的首尾，建议保持简明节奏感。
          </p>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <Field label="中文片头欢迎词">
            <textarea
              rows={3}
              value={form.opening}
              onChange={(e) => setForm({ ...form, opening: e.target.value })}
              className="apple-input w-full resize-y"
            />
          </Field>
          <Field label="中文片尾结束语">
            <textarea
              rows={3}
              value={form.closing}
              onChange={(e) => setForm({ ...form, closing: e.target.value })}
              className="apple-input w-full resize-y"
            />
          </Field>
          <Field label="英文片头 (Opening EN)">
            <textarea
              rows={3}
              value={form.opening_en}
              onChange={(e) => setForm({ ...form, opening_en: e.target.value })}
              className="apple-input w-full resize-y"
            />
          </Field>
          <Field label="英文片尾 (Closing EN)">
            <textarea
              rows={3}
              value={form.closing_en}
              onChange={(e) => setForm({ ...form, closing_en: e.target.value })}
              className="apple-input w-full resize-y"
            />
          </Field>
        </div>
      </Card>

      {/* Visual Theme & Voice */}
      <div className="grid gap-4 md:grid-cols-2">
        <Card className="space-y-3.5 p-5">
          <h3 className="text-[15px] font-bold text-[var(--ink)]">视频视觉包装风格</h3>
          <div className="grid grid-cols-2 gap-3">
            {[
              {
                id: "cyber" as const,
                title: "暗夜赛博科技",
                desc: "深邃石墨底色 + 霓虹强调线，适合科技/AI/开发者频道",
                previewCls: "from-slate-900 via-slate-800 to-blue-950 text-white",
              },
              {
                id: "paper" as const,
                title: "柔和纸感书刊",
                desc: "暖白/浅灰印刷质感 + 墨色高对比标题，长看舒适不刺眼",
                previewCls: "from-stone-100 via-neutral-50 to-amber-50 text-stone-900",
              },
            ].map((themeOpt) => {
              const selected = form.visual_theme === themeOpt.id;
              return (
                <button
                  key={themeOpt.id}
                  type="button"
                  onClick={() => setForm({ ...form, visual_theme: themeOpt.id })}
                  className={cn(
                    "rounded-[13px] border p-3 text-left transition",
                    selected
                      ? "border-[var(--accent)] ring-2 ring-[var(--accent)]"
                      : "border-[var(--edge)] hover:bg-[var(--surface-hover)]",
                  )}
                >
                  <div
                    className={cn(
                      "mb-2.5 flex h-16 items-center justify-center rounded-[9px] bg-gradient-to-br text-[12px] font-bold shadow-inner",
                      themeOpt.previewCls,
                    )}
                  >
                    {themeOpt.title}
                  </div>
                  <div className="text-[12.5px] font-bold text-[var(--ink)]">{themeOpt.title}</div>
                  <div className="mt-0.5 text-[11px] leading-snug text-[var(--muted)]">
                    {themeOpt.desc}
                  </div>
                </button>
              );
            })}
          </div>

          <div className="space-y-2.5 pt-1">
            {[
              {
                key: "dynamic_opening" as const,
                title: "动态头条预告片头",
                desc: "由大模型在开场总结当日最具爆点的一句话摘要",
              },
              {
                key: "opening_toc" as const,
                title: "开场速览目录条",
                desc: "在开篇几秒列出本期全部核心板块",
              },
              {
                key: "section_cards" as const,
                title: "板块转场全屏卡",
                desc: "切换到新板块时展示独立转场过场卡",
              },
            ].map((item) => (
              <div
                key={item.key}
                className="flex items-center justify-between gap-3 rounded-[10px] border border-[var(--edge)] bg-[var(--surface-sub)] px-3 py-2"
              >
                <div>
                  <div className="text-[12.5px] font-semibold text-[var(--ink)]">{item.title}</div>
                  <div className="text-[11px] text-[var(--muted)]">{item.desc}</div>
                </div>
                <Switch
                  checked={Boolean(form[item.key])}
                  onChange={(v) => setForm({ ...form, [item.key]: v })}
                />
              </div>
            ))}
          </div>
        </Card>

        {/* Audio, Speed, BGM & EN Speaker */}
        <Card className="space-y-4 p-5">
          <div className="flex items-center gap-2">
            <SlidersHorizontal className="h-4 w-4 text-[var(--accent-text)]" />
            <h3 className="text-[15px] font-bold text-[var(--ink)]">配音语速、英文主播与音效</h3>
          </div>

          <Field
            label={
              <span className="flex items-center justify-between">
                <span>播报语速倍率</span>
                <span className="font-mono text-[12px] font-bold text-[var(--accent-text)] tabular-nums">
                  {Number(form.speech_rate).toFixed(2)}×
                </span>
              </span>
            }
          >
            <input
              type="range"
              min={0.85}
              max={1.25}
              step={0.05}
              value={form.speech_rate}
              onChange={(e) => setForm({ ...form, speech_rate: Number(e.target.value) })}
              className="w-full accent-[var(--accent)]"
            />
          </Field>

          <Field label="英文版主导主播 (YouTube)">
            <div className="grid grid-cols-2 gap-2">
              {EN_VOICES.map((v) => {
                const active = form.en_voice === v.id;
                return (
                  <button
                    key={v.id}
                    type="button"
                    onClick={() => setForm({ ...form, en_voice: v.id })}
                    className={cn(
                      "rounded-[10px] border px-3 py-2 text-left transition",
                      active
                        ? "border-[var(--accent)] bg-[var(--accent-soft)]"
                        : "border-[var(--edge)] bg-[var(--surface-sub)] hover:bg-[var(--surface-hover)]",
                    )}
                  >
                    <div className="text-[13px] font-bold text-[var(--ink)]">{v.id}</div>
                    <div className="text-[11px] text-[var(--muted)]">{v.desc}</div>
                  </button>
                );
              })}
            </div>
          </Field>

          <Subcard className="space-y-3 p-3.5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-[13px] font-semibold text-[var(--ink)]">
                <Volume2 className="h-4 w-4 text-[var(--accent-text)]" />
                <span>新闻切换翻页音效</span>
              </div>
              <Switch
                checked={form.page_turn}
                onChange={(v) => setForm({ ...form, page_turn: v })}
              />
            </div>
            <div className="flex items-center gap-3">
              <input
                type="range"
                min={0}
                max={100}
                step={1}
                value={form.volume}
                disabled={!form.page_turn}
                onChange={(e) => setForm({ ...form, volume: Number(e.target.value) })}
                className="flex-1 accent-[var(--accent)]"
              />
              <span className="w-10 text-right font-mono text-[11.5px] text-[var(--muted)] tabular-nums">
                {Math.round(form.volume)}%
              </span>
              <Button size="sm" variant="secondary" onClick={handlePreviewTurn}>
                试听
              </Button>
            </div>
          </Subcard>

          <Subcard className="space-y-3 p-3.5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-[13px] font-semibold text-[var(--ink)]">
                <Music className="h-4 w-4 text-[var(--accent-text)]" />
                <span>全程轻背景音乐 (BGM)</span>
              </div>
              <Switch checked={form.bgm} onChange={(v) => setForm({ ...form, bgm: v })} />
            </div>
            <div className="flex items-center gap-3">
              <input
                type="range"
                min={0}
                max={50}
                step={1}
                value={form.bgm_volume}
                disabled={!form.bgm}
                onChange={(e) => setForm({ ...form, bgm_volume: Number(e.target.value) })}
                className="flex-1 accent-[var(--accent)]"
              />
              <span className="w-10 text-right font-mono text-[11.5px] text-[var(--muted)] tabular-nums">
                {Math.round(form.bgm_volume)}%
              </span>
            </div>
          </Subcard>
        </Card>
      </div>

      {/* Dirty Sticky Bottom Bar */}
      {dirty && (
        <div className="apple-fade fixed bottom-5 left-1/2 z-40 flex -translate-x-1/2 items-center gap-3 rounded-full border border-[var(--edge-strong)] bg-[var(--surface-elevated)] px-5 py-2.5 shadow-[var(--shadow-lg)]">
          <span className="text-[12.5px] font-semibold text-[var(--ink)]">
            「节目与视听」有未保存的更改
          </span>
          <Button
            size="sm"
            variant="ghost"
            pill
            onClick={() => {
              void loadProgram();
              notice("已还原节目设置");
            }}
          >
            <RotateCcw className="h-3.5 w-3.5" />
            放弃
          </Button>
          <Button size="sm" variant="primary" pill type="submit" disabled={saving}>
            <Save className="h-3.5 w-3.5" />
            {saving ? "保存中…" : "保存节目设置"}
          </Button>
        </div>
      )}
    </form>
  );
}
