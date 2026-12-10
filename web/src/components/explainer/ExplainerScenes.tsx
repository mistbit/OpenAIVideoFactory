import React, { useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ChevronDown,
  Plus,
  RotateCcw,
  Trash2,
} from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { cn, formatPadTwo } from "../../lib/format";
import type { ExplainerCue, ExplainerLine, ExplainerScene } from "../../lib/types";
import { Button, Card, Field, Subcard } from "../ui/Primitives";

export function ExplainerScenes({
  expandedScenes,
  setExpandedScenes,
}: {
  expandedScenes: Set<string>;
  setExpandedScenes: React.Dispatch<React.SetStateAction<Set<string>>>;
}) {
  const { explainerMeta, explainerScript, updateExplainerScript, notice } =
    useStudio();

  const [propsErrors, setPropsErrors] = useState<Record<string, string>>({});
  const [propsDrafts, setPropsDrafts] = useState<Record<string, string>>({});
  const [expandedSpoken, setExpandedSpoken] = useState<Set<string>>(new Set());

  if (!explainerScript) return null;
  const comps = explainerMeta?.components || {};
  const sfxList = explainerMeta?.sfx_list || [];
  const compEntries = Object.entries(comps);

  const updateScene = (
    sIdx: number,
    updater: (sc: ExplainerScene) => ExplainerScene,
    runCheck = true,
  ) => {
    updateExplainerScript((prev) => {
      const nextScenes = [...prev.scenes];
      nextScenes[sIdx] = updater(nextScenes[sIdx]);
      return { ...prev, scenes: nextScenes };
    }, runCheck);
  };

  const toggleScene = (sid: string) => {
    setExpandedScenes((prev) => {
      const next = new Set(prev);
      if (next.has(sid)) next.delete(sid);
      else next.add(sid);
      return next;
    });
  };

  const handleAddScene = () => {
    const firstComp = compEntries[0]?.[0] || "TitleRevealScene";
    const defProps = comps[firstComp]?.default_props
      ? structuredClone(comps[firstComp].default_props)
      : {};
    const sid = `s${explainerScript.scenes.length + 1}_${Date.now() % 1000}`;
    const newScene: ExplainerScene = {
      id: sid,
      component: firstComp,
      chapter: `第 ${explainerScript.scenes.length + 1} 章`,
      title: "新分镜标题",
      subtitle: "",
      props: defProps,
      transition_sfx: null,
      lead_in: 0.15,
      tail_out: 0.25,
      lines: [
        {
          id: `l1_${Date.now() % 1000}`,
          text: "这里填写开场核心解说台词。",
          spoken: null,
          direction: "",
          hold: 0.2,
          sfx_at_start: null,
          cues: [],
        },
      ],
    };
    updateExplainerScript((prev) => ({
      ...prev,
      scenes: [...prev.scenes, newScene],
    }));
    setExpandedScenes((prev) => new Set(prev).add(sid));
  };

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <span className="text-[12.5px] font-semibold text-[var(--muted)]">
          共 {explainerScript.scenes.length} 个分镜，可展开编辑组件 Props、台词语气、停顿与视觉 Cue
        </span>
        <Button size="sm" variant="secondary" pill onClick={handleAddScene}>
          <Plus className="h-3.5 w-3.5" />
          新增分镜
        </Button>
      </div>

      {explainerScript.scenes.map((sc, sIdx) => {
        const open = expandedScenes.has(sc.id);
        const compLabel = comps[sc.component]?.label || sc.component;
        const propsText =
          propsDrafts[sc.id] ?? JSON.stringify(sc.props || {}, null, 2);

        return (
          <Card key={sc.id} id={`exp-scene-card-${sc.id}`} className="overflow-hidden">
            {/* Accordion Header */}
            <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
              <button
                type="button"
                onClick={() => toggleScene(sc.id)}
                className="flex min-w-0 flex-1 items-center gap-2.5 text-left"
              >
                <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-[8px] bg-[var(--accent-soft)] font-mono text-[12px] font-bold text-[var(--accent-text)] tabular-nums">
                  {formatPadTwo(sIdx + 1)}
                </span>
                <div className="min-w-0">
                  <div className="truncate text-[14px] font-bold text-[var(--ink)]">
                    {sc.title || sc.chapter || sc.id}
                  </div>
                  <div className="text-[11.5px] text-[var(--muted)]">
                    {sc.id} · {compLabel} · {sc.lines.length} 句台词
                  </div>
                </div>
                <ChevronDown
                  className={cn(
                    "ml-1 h-4 w-4 shrink-0 text-[var(--muted)] transition",
                    open && "rotate-180",
                  )}
                />
              </button>

              <div className="flex items-center gap-1">
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={sIdx === 0}
                  onClick={() => {
                    updateExplainerScript((prev) => {
                      const next = [...prev.scenes];
                      [next[sIdx - 1], next[sIdx]] = [next[sIdx], next[sIdx - 1]];
                      return { ...prev, scenes: next };
                    });
                  }}
                  title="上移分镜"
                >
                  <ArrowUp className="h-3.5 w-3.5" />
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={sIdx >= explainerScript.scenes.length - 1}
                  onClick={() => {
                    updateExplainerScript((prev) => {
                      const next = [...prev.scenes];
                      [next[sIdx], next[sIdx + 1]] = [next[sIdx + 1], next[sIdx]];
                      return { ...prev, scenes: next };
                    });
                  }}
                  title="下移分镜"
                >
                  <ArrowDown className="h-3.5 w-3.5" />
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={explainerScript.scenes.length <= 1}
                  onClick={() => {
                    updateExplainerScript((prev) => ({
                      ...prev,
                      scenes: prev.scenes.filter((_, idx) => idx !== sIdx),
                    }));
                  }}
                  title="删除分镜"
                >
                  <Trash2 className="h-3.5 w-3.5 text-[var(--red)]" />
                </Button>
              </div>
            </div>

            {/* Accordion Body */}
            {open && (
              <div className="space-y-4 border-t border-[var(--edge)] bg-[var(--surface-sub)]/50 p-4">
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  <Field label="画面组件 (component)">
                    <select
                      value={sc.component}
                      onChange={(e) => {
                        const nextComp = e.target.value;
                        updateScene(sIdx, (cur) => ({ ...cur, component: nextComp }));
                      }}
                      className="apple-input w-full"
                    >
                      {compEntries.map(([id, meta]) => (
                        <option key={id} value={id}>
                          {meta.label} ({id})
                        </option>
                      ))}
                    </select>
                  </Field>
                  <Field label="章节名称">
                    <input
                      value={sc.chapter}
                      onChange={(e) =>
                        updateScene(sIdx, (cur) => ({ ...cur, chapter: e.target.value }))
                      }
                      className="apple-input w-full"
                    />
                  </Field>
                  <Field label="分镜主标题">
                    <input
                      value={sc.title}
                      onChange={(e) =>
                        updateScene(sIdx, (cur) => ({ ...cur, title: e.target.value }))
                      }
                      className="apple-input w-full"
                    />
                  </Field>
                  <Field label="副标题">
                    <input
                      value={sc.subtitle}
                      onChange={(e) =>
                        updateScene(sIdx, (cur) => ({ ...cur, subtitle: e.target.value }))
                      }
                      className="apple-input w-full"
                    />
                  </Field>
                  <Field label="转场音效">
                    <select
                      value={sc.transition_sfx || ""}
                      onChange={(e) =>
                        updateScene(sIdx, (cur) => ({
                          ...cur,
                          transition_sfx: e.target.value || null,
                        }))
                      }
                      className="apple-input w-full"
                    >
                      <option value="">无转场音效</option>
                      {sfxList.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.label} ({s.id})
                        </option>
                      ))}
                    </select>
                  </Field>
                  <div className="grid grid-cols-2 gap-2">
                    <Field label="前留白 (s)">
                      <input
                        type="number"
                        step={0.05}
                        min={0}
                        max={3}
                        value={sc.lead_in}
                        onChange={(e) =>
                          updateScene(sIdx, (cur) => ({
                            ...cur,
                            lead_in: Number(e.target.value) || 0,
                          }))
                        }
                        className="apple-input w-full font-mono tabular-nums"
                      />
                    </Field>
                    <Field label="尾留白 (s)">
                      <input
                        type="number"
                        step={0.05}
                        min={0}
                        max={3}
                        value={sc.tail_out}
                        onChange={(e) =>
                          updateScene(sIdx, (cur) => ({
                            ...cur,
                            tail_out: Number(e.target.value) || 0,
                          }))
                        }
                        className="apple-input w-full font-mono tabular-nums"
                      />
                    </Field>
                  </div>
                </div>

                {/* Component Props JSON Editor */}
                <Subcard className="space-y-2 p-3">
                  <div className="flex items-center justify-between">
                    <span className="text-[12px] font-semibold text-[var(--ink)]">
                      组件视觉参数 (props JSON)
                    </span>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => {
                        const defProps = comps[sc.component]?.default_props;
                        if (defProps) {
                          const cloned = structuredClone(defProps);
                          updateScene(sIdx, (cur) => ({ ...cur, props: cloned }));
                          setPropsDrafts((prev) => {
                            const next = { ...prev };
                            delete next[sc.id];
                            return next;
                          });
                          setPropsErrors((prev) => {
                            const next = { ...prev };
                            delete next[sc.id];
                            return next;
                          });
                          notice("已重置为组件默认参数");
                        }
                      }}
                    >
                      <RotateCcw className="h-3 w-3" />
                      重置默认参数
                    </Button>
                  </div>
                  <textarea
                    rows={5}
                    value={propsText}
                    onChange={(e) => {
                      const raw = e.target.value;
                      setPropsDrafts((prev) => ({ ...prev, [sc.id]: raw }));
                      try {
                        const parsed = JSON.parse(raw) as Record<string, unknown>;
                        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
                          setPropsErrors((prev) => {
                            const next = { ...prev };
                            delete next[sc.id];
                            return next;
                          });
                          updateScene(sIdx, (cur) => ({ ...cur, props: parsed }), false);
                        } else {
                          setPropsErrors((prev) => ({ ...prev, [sc.id]: "Props 必须是 JSON 对象" }));
                        }
                      } catch (err) {
                        setPropsErrors((prev) => ({
                          ...prev,
                          [sc.id]: err instanceof Error ? err.message : "JSON 语法错误",
                        }));
                      }
                    }}
                    className="apple-input w-full resize-y font-mono text-[11.5px] leading-relaxed"
                  />
                  {propsErrors[sc.id] && (
                    <p className="text-[11.5px] text-[var(--red)]">{propsErrors[sc.id]}</p>
                  )}
                </Subcard>

                {/* Lines Editor */}
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[12.5px] font-bold text-[var(--ink)]">
                      台词与触发 Cue（{sc.lines.length}）
                    </span>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => {
                        updateScene(sIdx, (cur) => ({
                          ...cur,
                          lines: [
                            ...cur.lines,
                            {
                              id: `l${cur.lines.length + 1}_${Date.now() % 1000}`,
                              text: "这里填写新一句核心解说词。",
                              spoken: null,
                              direction: "",
                              hold: 0.2,
                              sfx_at_start: null,
                              cues: [],
                            },
                          ],
                        }));
                      }}
                    >
                      <Plus className="h-3.5 w-3.5" />
                      添加台词
                    </Button>
                  </div>

                  {sc.lines.map((line: ExplainerLine, lIdx: number) => {
                    const lineKey = `${sc.id}/${line.id}`;
                    const showSpoken =
                      Boolean((line.spoken || "").trim()) || expandedSpoken.has(lineKey);
                    return (
                      <Subcard key={line.id} className="space-y-2.5 p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono text-[12px] font-bold text-[var(--ink)]">
                              台词 {line.id}
                            </span>
                            <label className="text-[11.5px] text-[var(--muted)]">停顿(s)</label>
                            <input
                              type="number"
                              step={0.02}
                              min={0}
                              max={5}
                              value={line.hold ?? 0.2}
                              onChange={(e) =>
                                updateScene(sIdx, (cur) => {
                                  const lines = [...cur.lines];
                                  lines[lIdx] = {
                                    ...lines[lIdx],
                                    hold: Number(e.target.value) || 0,
                                  };
                                  return { ...cur, lines };
                                })
                              }
                              className="apple-input w-20 py-1 font-mono text-[12px] tabular-nums"
                            />
                            <select
                              value={line.sfx_at_start || ""}
                              onChange={(e) =>
                                updateScene(sIdx, (cur) => {
                                  const lines = [...cur.lines];
                                  lines[lIdx] = {
                                    ...lines[lIdx],
                                    sfx_at_start: e.target.value || null,
                                  };
                                  return { ...cur, lines };
                                })
                              }
                              className="apple-input py-1 text-[12px]"
                            >
                              <option value="">句首无音效</option>
                              {sfxList.map((s) => (
                                <option key={s.id} value={s.id}>
                                  {s.label}
                                </option>
                              ))}
                            </select>
                          </div>

                          <div className="flex items-center gap-1">
                            {!showSpoken && (
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() =>
                                  setExpandedSpoken((prev) => new Set(prev).add(lineKey))
                                }
                              >
                                + 自定义读音
                              </Button>
                            )}
                            <Button
                              size="sm"
                              variant="ghost"
                              disabled={sc.lines.length <= 1}
                              onClick={() =>
                                updateScene(sIdx, (cur) => ({
                                  ...cur,
                                  lines: cur.lines.filter((_, i) => i !== lIdx),
                                }))
                              }
                            >
                              删除台词
                            </Button>
                          </div>
                        </div>

                        <textarea
                          rows={2}
                          value={line.text}
                          onChange={(e) =>
                            updateScene(sIdx, (cur) => {
                              const lines = [...cur.lines];
                              lines[lIdx] = { ...lines[lIdx], text: e.target.value };
                              return { ...cur, lines };
                            })
                          }
                          placeholder="画面字幕与口播文稿"
                          className="apple-input w-full resize-y text-[13px]"
                        />

                        {showSpoken && (
                          <input
                            value={line.spoken || ""}
                            onChange={(e) =>
                              updateScene(sIdx, (cur) => {
                                const lines = [...cur.lines];
                                lines[lIdx] = {
                                  ...lines[lIdx],
                                  spoken: e.target.value || null,
                                };
                                return { ...cur, lines };
                              })
                            }
                            placeholder="自定义口播读音（spoken，仅语音读取，不改变画面文字）"
                            className="apple-input w-full text-[12px]"
                          />
                        )}

                        <input
                          value={line.direction || ""}
                          onChange={(e) =>
                            updateScene(sIdx, (cur) => {
                              const lines = [...cur.lines];
                              lines[lIdx] = { ...lines[lIdx], direction: e.target.value };
                              return { ...cur, lines };
                            }, false)
                          }
                          placeholder="可选导演语气指令（direction，如：重读转折词）"
                          className="apple-input w-full text-[12px]"
                        />

                        {/* Cues */}
                        <div className="space-y-1.5 border-t border-[var(--edge)] pt-2">
                          <div className="flex items-center justify-between">
                            <span className="text-[11px] font-semibold text-[var(--muted)]">
                              动画/音效触发节点 ({(line.cues || []).length})
                            </span>
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() =>
                                updateScene(sIdx, (cur) => {
                                  const lines = [...cur.lines];
                                  const cues = [...(lines[lIdx].cues || [])];
                                  cues.push({
                                    id: `cue_${Date.now() % 10000}`,
                                    match: lines[lIdx].text.slice(0, 4) || "核心",
                                    sfx: "wood_tick",
                                  });
                                  lines[lIdx] = { ...lines[lIdx], cues };
                                  return { ...cur, lines };
                                })
                              }
                            >
                              + Cue 节点
                            </Button>
                          </div>

                          {(line.cues || []).map((cue: ExplainerCue, cIdx: number) => (
                            <div
                              key={`${cue.id}-${cIdx}`}
                              className="grid gap-2 sm:grid-cols-[120px_1fr_140px_auto]"
                            >
                              <input
                                value={cue.id}
                                onChange={(e) =>
                                  updateScene(sIdx, (cur) => {
                                    const lines = [...cur.lines];
                                    const cues = [...lines[lIdx].cues];
                                    cues[cIdx] = { ...cues[cIdx], id: e.target.value };
                                    lines[lIdx] = { ...lines[lIdx], cues };
                                    return { ...cur, lines };
                                  })
                                }
                                placeholder="节点 ID"
                                className="apple-input py-1 font-mono text-[12px]"
                              />
                              <input
                                value={cue.match}
                                onChange={(e) =>
                                  updateScene(sIdx, (cur) => {
                                    const lines = [...cur.lines];
                                    const cues = [...lines[lIdx].cues];
                                    cues[cIdx] = { ...cues[cIdx], match: e.target.value };
                                    lines[lIdx] = { ...lines[lIdx], cues };
                                    return { ...cur, lines };
                                  })
                                }
                                placeholder="台词触发词"
                                className="apple-input py-1 text-[12px]"
                              />
                              <select
                                value={cue.sfx || ""}
                                onChange={(e) =>
                                  updateScene(sIdx, (cur) => {
                                    const lines = [...cur.lines];
                                    const cues = [...lines[lIdx].cues];
                                    cues[cIdx] = {
                                      ...cues[cIdx],
                                      sfx: e.target.value || null,
                                    };
                                    lines[lIdx] = { ...lines[lIdx], cues };
                                    return { ...cur, lines };
                                  })
                                }
                                className="apple-input py-1 text-[12px]"
                              >
                                <option value="">无音效</option>
                                {sfxList.map((s) => (
                                  <option key={s.id} value={s.id}>
                                    {s.label} ({s.id})
                                  </option>
                                ))}
                              </select>
                              <Button
                                size="sm"
                                variant="ghost"
                                onClick={() =>
                                  updateScene(sIdx, (cur) => {
                                    const lines = [...cur.lines];
                                    lines[lIdx] = {
                                      ...lines[lIdx],
                                      cues: lines[lIdx].cues.filter((_, i) => i !== cIdx),
                                    };
                                    return { ...cur, lines };
                                  })
                                }
                              >
                                删除
                              </Button>
                            </div>
                          ))}
                        </div>
                      </Subcard>
                    );
                  })}
                </div>
              </div>
            )}
          </Card>
        );
      })}
    </div>
  );
}
