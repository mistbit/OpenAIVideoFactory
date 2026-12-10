import { useEffect, useState } from "react";
import { ChevronDown, Plus, SlidersHorizontal, Trash2, Volume2 } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { explainerApi } from "../../lib/api";
import { cn } from "../../lib/format";
import type { ExplainerJob } from "../../lib/types";
import { Button, Card, Field, Subcard, Switch } from "../ui/Primitives";

function renderHighlightedHeadline(headline: string, highlight: string): React.ReactNode {
  const h = headline || "";
  const hi = (highlight || "").trim();
  if (!hi) return h;
  const idx = h.indexOf(hi);
  if (idx < 0) return h;
  return (
    <>
      {h.slice(0, idx)}
      <span className="rounded bg-[#ff6b35]/15 px-1.5 py-0.5 text-[#ff6b35]">{hi}</span>
      {h.slice(idx + hi.length)}
    </>
  );
}

export function ExplainerVoiceCover() {
  const {
    explainerMeta,
    explainerDetail,
    explainerScript,
    explainerDirty,
    updateExplainerScript,
    saveExplainerScript,
    trackExplainerJob,
    notice,
  } = useStudio();

  const auditions = explainerDetail?.episode?.assets?.auditions || [];
  const [audSpeakers, setAudSpeakers] = useState<string[]>([]);
  const [auditioning, setAuditioning] = useState(false);
  const [showAudition, setShowAudition] = useState(auditions.length > 0);
  const [showAdvancedVoice, setShowAdvancedVoice] = useState(false);

  const speakers =
    explainerScript?.tts_provider === "mlx"
      ? explainerMeta?.mlx_speakers || []
      : explainerMeta?.volc_speakers || [];

  useEffect(() => {
    if (!explainerScript) return;
    const defaults = speakers
      .filter((sp) => sp.recommended || sp.id === explainerScript.default_speaker)
      .map((sp) => sp.id);
    setAudSpeakers(defaults.length ? defaults : [explainerScript.default_speaker]);
  }, [explainerScript?.episode_id, explainerScript?.tts_provider]);

  useEffect(() => {
    if (auditions.length > 0) setShowAudition(true);
  }, [auditions.length]);

  if (!explainerScript) return null;

  const glossaryEntries = Object.entries(explainerScript.pronunciation_map || {});
  const headline = explainerScript.cover_headline || explainerScript.title;
  const badge = explainerScript.cover_badge || explainerScript.series_title;

  const handleAudition = async () => {
    if (auditioning) return;
    setAuditioning(true);
    try {
      if (explainerDirty) await saveExplainerScript(false);
      const picked = audSpeakers.length ? audSpeakers : [explainerScript.default_speaker];
      const job = await explainerApi<ExplainerJob>(
        `episodes/${encodeURIComponent(explainerScript.episode_id)}/audition`,
        {
          method: "POST",
          body: {
            speakers: picked,
            provider: explainerScript.tts_provider,
            speech_rate: explainerScript.speech_rate,
            tts_context: explainerScript.tts_context,
            with_bgm: true,
          },
        },
      );
      trackExplainerJob(job);
      notice(`开始合成 ${picked.length} 个音色试听对比`);
    } catch (err) {
      notice(err instanceof Error ? err.message : "启动试听失败");
    } finally {
      setAuditioning(false);
    }
  };

  return (
    <div className="space-y-4">
      {/* Card 1: Visual-First Live Cover & Titles */}
      <Card className="space-y-4 p-4">
        <div className="text-[14.5px] font-bold text-[var(--ink)]">封面设计预览与标题</div>

        <div className="rounded-[14px] border border-black/10 bg-gradient-to-br from-[#faf8f4] to-[#f1ece1] p-4 text-[#1c1b18] shadow-sm">
          <div className="flex items-center justify-between gap-2 text-[11px] font-semibold">
            <div className="flex items-center gap-2">
              <span className="rounded-full border border-black/10 bg-white/80 px-2.5 py-0.5">
                {explainerScript.series_title} · EP{explainerScript.episode_number}
              </span>
              {badge && (
                <span className="rounded-full bg-[#007aff]/12 px-2.5 py-0.5 text-[#007aff]">
                  {badge}
                </span>
              )}
            </div>
            <span className="font-mono text-[10px] text-black/45">16:9</span>
          </div>

          <div className="my-4 text-[20px] font-extrabold leading-tight tracking-tight">
            {renderHighlightedHeadline(headline, explainerScript.cover_highlight)}
          </div>

          <div className="flex items-center justify-between text-[11px] text-black/55">
            <span className="truncate">{explainerScript.title}</span>
            <span className="shrink-0 font-mono tabular-nums">
              {explainerScript.width}×{explainerScript.height}
            </span>
          </div>
        </div>

        <Field label="完整剧集标题">
          <input
            value={explainerScript.title}
            onChange={(e) =>
              updateExplainerScript((prev) => ({ ...prev, title: e.target.value }), false)
            }
            className="apple-input w-full"
          />
        </Field>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="封面主标语">
            <input
              value={explainerScript.cover_headline || ""}
              onChange={(e) =>
                updateExplainerScript(
                  (prev) => ({ ...prev, cover_headline: e.target.value }),
                  false,
                )
              }
              className="apple-input w-full"
            />
          </Field>
          <Field label="高亮关键词">
            <input
              value={explainerScript.cover_highlight || ""}
              onChange={(e) =>
                updateExplainerScript(
                  (prev) => ({ ...prev, cover_highlight: e.target.value }),
                  false,
                )
              }
              className="apple-input w-full"
            />
          </Field>
          <Field label="系列名">
            <input
              value={explainerScript.series_title}
              onChange={(e) =>
                updateExplainerScript(
                  (prev) => ({ ...prev, series_title: e.target.value }),
                  false,
                )
              }
              className="apple-input w-full"
            />
          </Field>
          <div className="grid grid-cols-2 gap-2">
            <Field label="封面角标">
              <input
                value={explainerScript.cover_badge || ""}
                onChange={(e) =>
                  updateExplainerScript(
                    (prev) => ({ ...prev, cover_badge: e.target.value }),
                    false,
                  )
                }
                className="apple-input w-full"
              />
            </Field>
            <Field label="期号">
              <input
                value={explainerScript.episode_number}
                onChange={(e) =>
                  updateExplainerScript(
                    (prev) => ({ ...prev, episode_number: e.target.value }),
                    false,
                  )
                }
                className="apple-input w-full font-mono"
              />
            </Field>
          </div>
        </div>
      </Card>

      {/* Card 2: Speaker Selection & BGM */}
      <Card className="space-y-3.5 p-4">
        <div className="flex items-center justify-between gap-2">
          <div className="text-[14.5px] font-bold text-[var(--ink)]">配音音色与背景音</div>
          <span className="font-mono text-[11.5px] text-[var(--muted)] tabular-nums">
            语速 {explainerScript.speech_rate >= 0 ? `+${explainerScript.speech_rate}` : explainerScript.speech_rate}
          </span>
        </div>

        <div className="grid gap-2.5 sm:grid-cols-2">
          {speakers.map((sp) => {
            const active = explainerScript.default_speaker === sp.id;
            return (
              <button
                key={sp.id}
                type="button"
                onClick={() =>
                  updateExplainerScript(
                    (prev) => ({ ...prev, default_speaker: sp.id }),
                    false,
                  )
                }
                className={cn(
                  "rounded-[11px] border p-2.5 text-left transition",
                  active
                    ? "border-[var(--accent)] bg-[var(--accent-soft)]"
                    : "border-[var(--edge)] bg-[var(--surface-sub)] hover:bg-[var(--surface-hover)]",
                )}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[13px] font-bold text-[var(--ink)]">{sp.name}</span>
                  {(sp.tag || sp.resource) && (
                    <span className="rounded-full bg-[var(--surface)] px-2 py-0.5 font-mono text-[10px] text-[var(--muted)]">
                      {sp.tag || sp.resource}
                    </span>
                  )}
                </div>
                <div className="mt-0.5 text-[11px] text-[var(--muted)]">{sp.note || sp.id}</div>
              </button>
            );
          })}
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field
            label={
              <span className="flex items-center justify-between">
                <span>语速调节</span>
                <span className="font-mono text-[11px] tabular-nums">
                  {explainerScript.speech_rate}
                </span>
              </span>
            }
          >
            <input
              type="range"
              min={-50}
              max={100}
              step={1}
              value={explainerScript.speech_rate}
              onChange={(e) =>
                updateExplainerScript(
                  (prev) => ({ ...prev, speech_rate: Number(e.target.value) }),
                  false,
                )
              }
              className="mt-1 w-full accent-[var(--accent)]"
            />
          </Field>

          <Field
            label={
              <span className="flex items-center justify-between">
                <span>BGM 增益</span>
                <span className="font-mono text-[11px] tabular-nums">
                  {Number(explainerScript.bgm_gain || 0).toFixed(2)}
                </span>
              </span>
            }
          >
            <div className="flex items-center gap-2.5">
              <Switch
                checked={explainerScript.bgm_enabled}
                onChange={(v) =>
                  updateExplainerScript((prev) => ({ ...prev, bgm_enabled: v }), false)
                }
              />
              <input
                type="range"
                min={0}
                max={0.6}
                step={0.01}
                disabled={!explainerScript.bgm_enabled}
                value={explainerScript.bgm_gain}
                onChange={(e) =>
                  updateExplainerScript(
                    (prev) => ({ ...prev, bgm_gain: Number(e.target.value) }),
                    false,
                  )
                }
                className="w-full accent-[var(--accent)]"
              />
            </div>
          </Field>
        </div>
      </Card>

      {/* Collapsible 1: Multi-Speaker Audition */}
      <Card className="overflow-hidden">
        <button
          type="button"
          onClick={() => setShowAudition((v) => !v)}
          className="flex w-full items-center justify-between px-4 py-3 text-left hover:bg-[var(--surface-hover)]"
        >
          <span className="inline-flex items-center gap-2 text-[13.5px] font-bold text-[var(--ink)]">
            <Volume2 className="h-4 w-4 text-[var(--accent-text)]" />
            <span>多音色试听对比{auditions.length ? ` (${auditions.length})` : ""}</span>
          </span>
          <ChevronDown
            className={cn("h-4 w-4 text-[var(--muted)] transition", showAudition && "rotate-180")}
          />
        </button>

        {showAudition && (
          <div className="space-y-3 border-t border-[var(--edge)] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap gap-3">
                {speakers.map((sp) => (
                  <label
                    key={sp.id}
                    className="inline-flex cursor-pointer items-center gap-1.5 text-[12px] font-medium text-[var(--ink)]"
                  >
                    <input
                      type="checkbox"
                      checked={audSpeakers.includes(sp.id)}
                      onChange={() =>
                        setAudSpeakers((prev) =>
                          prev.includes(sp.id)
                            ? prev.filter((x) => x !== sp.id)
                            : [...prev, sp.id],
                        )
                      }
                      className="h-4 w-4 accent-[var(--accent)]"
                    />
                    <span>{sp.name}</span>
                  </label>
                ))}
              </div>
              <Button
                size="sm"
                variant="primary"
                pill
                disabled={auditioning}
                onClick={handleAudition}
              >
                <Volume2 className="h-3.5 w-3.5" />
                {auditioning ? "生成中…" : "生成前 3 句试听"}
              </Button>
            </div>

            {auditions.length > 0 && (
              <div className="space-y-2">
                {auditions.map((a) => (
                  <Subcard key={a.url} className="space-y-1 p-2.5">
                    <div className="text-[11.5px] font-semibold text-[var(--ink-2)]">
                      {a.filename} {a.is_bgm_mix ? "· 含 BGM" : "· 纯人声"}
                    </div>
                    <audio controls preload="none" src={a.url} className="h-8 w-full" />
                  </Subcard>
                ))}
              </div>
            )}
          </div>
        )}
      </Card>

      {/* Collapsible 2: Advanced TTS Engine, Style Prompt & Pronunciation Dictionary */}
      <Card className="overflow-hidden">
        <button
          type="button"
          onClick={() => setShowAdvancedVoice((v) => !v)}
          className="flex w-full items-center justify-between px-4 py-3 text-left hover:bg-[var(--surface-hover)]"
        >
          <span className="inline-flex items-center gap-2 text-[13.5px] font-bold text-[var(--ink)]">
            <SlidersHorizontal className="h-4 w-4 text-[var(--muted)]" />
            <span>高级配音参数与专词注音（可选）</span>
          </span>
          <ChevronDown
            className={cn(
              "h-4 w-4 text-[var(--muted)] transition",
              showAdvancedVoice && "rotate-180",
            )}
          />
        </button>

        {showAdvancedVoice && (
          <div className="space-y-4 border-t border-[var(--edge)] p-4">
            <Field label="配音后端 (tts_provider)">
              <select
                value={explainerScript.tts_provider}
                onChange={(e) => {
                  const nextProv = e.target.value as "volc" | "mlx";
                  const nextList =
                    nextProv === "mlx"
                      ? explainerMeta?.mlx_speakers || []
                      : explainerMeta?.volc_speakers || [];
                  updateExplainerScript((prev) => ({
                    ...prev,
                    tts_provider: nextProv,
                    default_speaker: nextList[0]?.id || prev.default_speaker,
                  }));
                }}
                className="apple-input w-full"
              >
                <option value="volc">火山引擎豆包语音 (volc)</option>
                <option value="mlx">本机 Apple Silicon Qwen3-TTS (mlx)</option>
              </select>
            </Field>

            <Field label="豆包 2.0 语气风格指令 (tts_context)">
              <textarea
                rows={2}
                value={explainerScript.tts_context || ""}
                onChange={(e) =>
                  updateExplainerScript(
                    (prev) => ({ ...prev, tts_context: e.target.value }),
                    false,
                  )
                }
                className="apple-input w-full resize-y"
              />
            </Field>

            <div className="space-y-2 border-t border-[var(--edge)] pt-3">
              <div className="flex items-center justify-between">
                <span className="text-[12.5px] font-semibold text-[var(--ink)]">
                  专词口播注音词典 (pronunciation_map)
                </span>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    updateExplainerScript((prev) => ({
                      ...prev,
                      pronunciation_map: {
                        ...prev.pronunciation_map,
                        [`term_${Object.keys(prev.pronunciation_map || {}).length + 1}`]:
                          "",
                      },
                    }));
                  }}
                >
                  <Plus className="h-3.5 w-3.5" />
                  添加词条
                </Button>
              </div>

              {glossaryEntries.map(([k, v], gIdx) => (
                <div key={`${k}-${gIdx}`} className="flex items-center gap-2">
                  <input
                    value={k}
                    placeholder="原词"
                    onChange={(e) => {
                      const nextKey = e.target.value;
                      updateExplainerScript((prev) => {
                        const entries = Object.entries(prev.pronunciation_map || {});
                        entries[gIdx] = [nextKey, entries[gIdx]?.[1] || ""];
                        return {
                          ...prev,
                          pronunciation_map: Object.fromEntries(entries),
                        };
                      });
                    }}
                    className="apple-input flex-1 text-[12.5px]"
                  />
                  <input
                    value={v}
                    placeholder="口播读音"
                    onChange={(e) => {
                      const nextVal = e.target.value;
                      updateExplainerScript((prev) => ({
                        ...prev,
                        pronunciation_map: {
                          ...prev.pronunciation_map,
                          [k]: nextVal,
                        },
                      }));
                    }}
                    className="apple-input flex-1 text-[12.5px]"
                  />
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      updateExplainerScript((prev) => {
                        const copy = { ...prev.pronunciation_map };
                        delete copy[k];
                        return { ...prev, pronunciation_map: copy };
                      });
                    }}
                  >
                    <Trash2 className="h-3.5 w-3.5 text-[var(--red)]" />
                  </Button>
                </div>
              ))}
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
