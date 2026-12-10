import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Ban,
  Check,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Eye,
  FileText,
  GripVertical,
  Languages,
  Maximize2,
  Mic,
  RotateCcw,
  Save,
  Search,
} from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { ApiError, newsApi } from "../../lib/api";
import { cn, estimateSpeechSeconds, formatPadTwo, spaced } from "../../lib/format";
import type { LangCode, StoryItem } from "../../lib/types";
import {
  Button,
  Card,
  SegmentedControl,
  StatusPill,
  Subcard,
} from "../ui/Primitives";
import { WaveformHandle, WaveformPlayer } from "./WaveformPlayer";

interface ParsedDraft {
  text: string;
  previous: string;
  title?: string;
}

function parseDraftValue(raw: string | undefined, fallback: StoryItem): ParsedDraft | null {
  if (!raw) return null;
  try {
    const obj = JSON.parse(raw) as ParsedDraft;
    if (obj && typeof obj === "object" && typeof obj.text === "string") {
      return {
        text: obj.text,
        previous: typeof obj.previous === "string" ? obj.previous : fallback.text,
        title: typeof obj.title === "string" ? obj.title : fallback.title,
      };
    }
  } catch {
    // plain text fallback
  }
  return { text: raw, previous: fallback.text, title: fallback.title };
}

export function NewsEditView() {
  const {
    currentChannel,
    activeChannel,
    edition,
    currentLang,
    switchLang,
    selectedStoryIdx,
    setSelectedStoryIdx,
    pendingDrafts,
    draftKeyFor,
    getStoryDraft,
    setStoryDraft,
    reloadEdition,
    launchNewsJob,
    speechRate,
    setEditionDrawerOpen,
    setLightbox,
    registerDirtyHandler,
    editionDrawerOpen,
    produceDrawerOpen,
    coverageDrawerOpen,
    biliNewsDrawerOpen,
    youtubeDrawerOpen,
    globalTasksOpen,
    logsOpen,
    commandPaletteOpen,
    shortcutsOpen,
    confirmState,
    notice,
  } = useStudio();

  const [search, setSearch] = useState("");
  const [proofIndex, setProofIndex] = useState(0);
  const [busy, setBusy] = useState(false);
  const [dragStoryId, setDragStoryId] = useState<string | null>(null);
  const [dropTarget, setDropTarget] = useState<{ id: string; pos: "before" | "after" } | null>(
    null,
  );
  const waveformRef = useRef<WaveformHandle | null>(null);

  const stories = useMemo(() => edition?.stories ?? [], [edition?.stories]);
  const currentStory: StoryItem | undefined = stories[selectedStoryIdx];

  const currentDraft = useMemo(
    () => (currentStory ? parseDraftValue(getStoryDraft(currentStory.id), currentStory) : null),
    [currentStory, getStoryDraft],
  );

  const copyVal = currentDraft ? currentDraft.text : currentStory?.text || "";
  const headlineVal = currentDraft?.title ?? currentStory?.title ?? "";
  const isDirty = Boolean(currentDraft);
  const isConflict = Boolean(
    currentStory && currentDraft && currentDraft.previous !== currentStory.text,
  );

  const maxCopyLen = currentLang === "en" ? 900 : 320;
  const maxTitleLen = currentLang === "en" ? 120 : 48;
  const estSeconds = estimateSpeechSeconds(copyVal, currentLang, speechRate);

  useEffect(() => {
    setProofIndex(0);
    waveformRef.current?.pause();
  }, [selectedStoryIdx, currentLang, edition?.id]);

  // Register dirty handler on active draft
  useEffect(() => {
    if (!edition) {
      registerDirtyHandler(null);
      return;
    }
    const prefix = `${currentChannel || "ai"}/${edition.id}/${currentLang}/`;
    const hasAnyDraft = Object.keys(pendingDrafts).some((k) => k.startsWith(prefix));
    registerDirtyHandler({
      isDirty: () => hasAnyDraft,
      title: "审阅台有未保存草稿",
      description: "切换界面不影响已保存在浏览器的草稿缓存，您可以随时回来保存。",
    });
    return () => registerDirtyHandler(null);
  }, [currentChannel, currentLang, edition, pendingDrafts, registerDirtyHandler]);

  const updateInputsDraft = (nextText: string, nextTitle: string) => {
    if (!currentStory) return;
    if (nextText === currentStory.text && nextTitle === currentStory.title) {
      setStoryDraft(currentStory.id, undefined);
      return;
    }
    const payload: ParsedDraft = {
      previous: currentDraft?.previous ?? currentStory.text,
      text: nextText,
      title: nextTitle,
    };
    setStoryDraft(currentStory.id, JSON.stringify(payload));
  };

  const persistStory = useCallback(
    async (s: StoryItem) => {
      const draft = parseDraftValue(getStoryDraft(s.id), s);
      if (!draft) return;
      if (!draft.text.trim()) throw new Error("口播稿不能为空");
      if (draft.title !== undefined && !draft.title.trim()) {
        throw new Error("标题不能为空");
      }
      try {
        await newsApi(`edition/${edition!.id}/${s.id}`, currentChannel, {
          method: "PUT",
          body: {
            text: draft.text,
            previous: draft.previous,
            title: draft.title,
            lang: currentLang,
          },
        });
        setStoryDraft(s.id, undefined);
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          await reloadEdition(edition!.id, true);
        }
        throw err;
      }
    },
    [currentChannel, currentLang, edition, getStoryDraft, reloadEdition, setStoryDraft],
  );

  const handleSaveCurrent = useCallback(async () => {
    if (!currentStory || !currentDraft || busy) return;
    setBusy(true);
    try {
      await persistStory(currentStory);
      await reloadEdition(edition!.id, true);
      notice("稿件已保存");
    } catch (err) {
      notice(err instanceof Error ? err.message : "保存失败");
    } finally {
      setBusy(false);
    }
  }, [busy, currentDraft, currentStory, edition, notice, persistStory, reloadEdition]);

  // Global Cmd+S support when inside Edit view
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void handleSaveCurrent();
        return;
      }
      const anyOverlay =
        editionDrawerOpen ||
        produceDrawerOpen ||
        coverageDrawerOpen ||
        biliNewsDrawerOpen ||
        youtubeDrawerOpen ||
        globalTasksOpen ||
        logsOpen ||
        commandPaletteOpen ||
        shortcutsOpen ||
        confirmState.open;
      if (anyOverlay) return;

      const activeTag = document.activeElement?.tagName;
      const inEditable =
        activeTag === "INPUT" ||
        activeTag === "TEXTAREA" ||
        activeTag === "SELECT" ||
        (document.activeElement as HTMLElement | null)?.isContentEditable;
      if (inEditable) return;

      if (e.key === "[") {
        e.preventDefault();
        if (selectedStoryIdx > 0) setSelectedStoryIdx(selectedStoryIdx - 1);
      } else if (e.key === "]") {
        e.preventDefault();
        if (selectedStoryIdx < stories.length - 1) setSelectedStoryIdx(selectedStoryIdx + 1);
      } else if (e.code === "Space") {
        e.preventDefault();
        waveformRef.current?.togglePlay();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [
    biliNewsDrawerOpen,
    commandPaletteOpen,
    confirmState.open,
    coverageDrawerOpen,
    editionDrawerOpen,
    globalTasksOpen,
    handleSaveCurrent,
    logsOpen,
    produceDrawerOpen,
    selectedStoryIdx,
    setSelectedStoryIdx,
    shortcutsOpen,
    stories.length,
    youtubeDrawerOpen,
  ]);

  const handlePlanChange = async (patch: { order?: string[]; excluded?: string[] }) => {
    if (!edition || busy) return;
    const focusId = currentStory?.id;
    setBusy(true);
    try {
      await newsApi(`edition/${edition.id}/plan`, currentChannel, {
        method: "PUT",
        body: { ...patch, lang: currentLang },
      });
      await reloadEdition(edition.id, true);
      if (focusId && patch.order) {
        const nextIdx = patch.order.indexOf(focusId);
        if (nextIdx >= 0) setSelectedStoryIdx(nextIdx);
      }
    } catch (err) {
      notice(err instanceof Error ? err.message : "更新编排计划失败");
    } finally {
      setBusy(false);
    }
  };

  const handleVoiceSingle = async () => {
    if (!edition || !currentStory || busy) return;
    setBusy(true);
    try {
      if (currentDraft) {
        await persistStory(currentStory);
        await reloadEdition(edition.id, true);
      }
      await launchNewsJob({
        kind: "voice",
        edition: edition.id,
        story: currentStory.id,
        lang: currentLang,
        version: edition.version,
      });
      notice("已提交单条重新配音任务");
    } catch (err) {
      notice(err instanceof Error ? err.message : "提交配音任务失败");
    } finally {
      setBusy(false);
    }
  };

  const handleVoiceAll = async () => {
    if (!edition || busy) return;
    setBusy(true);
    try {
      await launchNewsJob({
        kind: "voice_all",
        edition: edition.id,
        lang: currentLang,
        version: edition.version,
      });
      notice("已提交全期批量配音任务");
    } catch (err) {
      notice(err instanceof Error ? err.message : "提交全期配音失败");
    } finally {
      setBusy(false);
    }
  };

  const handleGenerateMissingScript = async () => {
    if (!edition || busy) return;
    setBusy(true);
    try {
      await launchNewsJob({
        kind: "translate",
        edition: edition.id,
        lang: currentLang,
      });
      notice(`已提交生成 ${currentLang === "en" ? "英文" : "中文"} 稿件任务`);
    } catch (err) {
      notice(err instanceof Error ? err.message : "启动生成稿件失败");
    } finally {
      setBusy(false);
    }
  };

  if (!edition) {
    return (
      <Card className="mx-auto max-w-[760px] p-10 text-center">
        <FileText className="mx-auto mb-3 h-10 w-10 text-[var(--muted)] opacity-60" />
        <h2 className="text-[18px] font-bold text-[var(--ink)]">尚未选定新闻期号</h2>
        <p className="mt-1.5 text-[13px] text-[var(--muted)]">
          请先打开右上角期号库选择历史期号，或抓取新一日的「{activeChannel.label}」。
        </p>
        <div className="mt-5">
          <Button variant="primary" pill onClick={() => setEditionDrawerOpen(true)}>
            打开期号库
          </Button>
        </div>
      </Card>
    );
  }

  const query = search.trim().toLowerCase();
  const canDrag = !query && !busy && edition.has_script !== false;
  const totalActive = stories.filter((s) => !s.excluded).length;
  let lastSection = "";
  let activeCounter = 0;
  let cutoffInserted = false;

  const currentProof = currentStory?.evidence?.[proofIndex];
  const copyLen = Array.from(copyVal).length;
  const headlineLen = Array.from(headlineVal).length;

  return (
    <div className="grid gap-4 lg:grid-cols-[290px_minmax(0,1fr)] lg:items-start">
      {/* Left Sticky Story Queue */}
      <Card className="flex flex-col overflow-hidden lg:sticky lg:top-5 lg:max-h-[calc(100vh-96px)]">
        <div className="space-y-2.5 border-b border-[var(--edge)] p-3">
          <div className="flex items-center justify-between gap-2">
            <SegmentedControl<LangCode>
              value={currentLang}
              onChange={(l) => void switchLang(l)}
              options={[
                { value: "zh", label: "中文稿" },
                { value: "en", label: "英文稿" },
              ]}
            />
            <Button
              size="sm"
              variant="secondary"
              disabled={busy || edition.has_script === false}
              onClick={handleVoiceAll}
            >
              <Mic className="h-3.5 w-3.5" />
              全期配音
            </Button>
          </div>

          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-[var(--muted)]" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="搜索选题或版块…"
              className="apple-input w-full py-1.5 pl-9 pr-3 text-[12.5px]"
            />
          </div>
        </div>

        <div className="flex-1 space-y-0.5 overflow-y-auto p-2">
          {stories.map((s, idx) => {
            if (
              query &&
              ![s.title, s.topic, s.section].join(" ").toLowerCase().includes(query)
            ) {
              return null;
            }
            const showSection = s.section !== lastSection;
            lastSection = s.section;

            const hasDraft = Boolean(pendingDrafts[draftKeyFor(s.id)]);
            const selected = idx === selectedStoryIdx;
            const isDropBefore = dropTarget?.id === s.id && dropTarget.pos === "before";
            const isDropAfter = dropTarget?.id === s.id && dropTarget.pos === "after";

            let showCutoff = false;
            if (!s.excluded) {
              activeCounter += 1;
              if (currentLang === "zh" && !query && !cutoffInserted && activeCounter === 3 && totalActive > 3) {
                cutoffInserted = true;
                showCutoff = true;
              }
            }

            return (
              <React.Fragment key={s.id}>
                {showSection && (
                  <div className="px-2 pt-2 pb-1 text-[10.5px] font-bold tracking-[0.04em] text-[var(--muted)] uppercase">
                    {s.section}
                  </div>
                )}

                <button
                  type="button"
                  draggable={canDrag}
                  onDragStart={(e) => {
                    setDragStoryId(s.id);
                    e.dataTransfer.effectAllowed = "move";
                    e.dataTransfer.setData("text/plain", s.id);
                  }}
                  onDragEnd={() => {
                    setDragStoryId(null);
                    setDropTarget(null);
                  }}
                  onDragOver={(e) => {
                    if (!dragStoryId || dragStoryId === s.id) return;
                    e.preventDefault();
                    const rect = e.currentTarget.getBoundingClientRect();
                    const pos = e.clientY - rect.top < rect.height / 2 ? "before" : "after";
                    setDropTarget({ id: s.id, pos });
                  }}
                  onDrop={(e) => {
                    e.preventDefault();
                    const fromId = dragStoryId;
                    const rect = e.currentTarget.getBoundingClientRect();
                    const before = e.clientY - rect.top < rect.height / 2;
                    setDragStoryId(null);
                    setDropTarget(null);
                    if (!fromId || fromId === s.id) return;
                    const order = stories.map((row) => row.id).filter((id) => id !== fromId);
                    let insertAt = order.indexOf(s.id);
                    if (insertAt < 0) return;
                    if (!before) insertAt += 1;
                    order.splice(insertAt, 0, fromId);
                    void handlePlanChange({ order }).then(() => notice("已调整播报顺序"));
                  }}
                  onClick={() => setSelectedStoryIdx(idx)}
                  aria-current={selected ? "true" : undefined}
                  className={cn(
                    "group flex w-full items-center gap-2 rounded-[9px] px-2 py-2 text-left transition",
                    selected
                      ? "bg-[var(--accent-soft)] text-[var(--accent-text)]"
                      : "text-[var(--ink-2)] hover:bg-[var(--surface-hover)]",
                    s.excluded && "opacity-55",
                    isDropBefore && "border-t-2 border-[var(--accent)]",
                    isDropAfter && "border-b-2 border-[var(--accent)]",
                  )}
                >
                  {canDrag && (
                    <GripVertical className="h-3.5 w-3.5 shrink-0 cursor-grab text-[var(--muted)] opacity-45 group-hover:opacity-100" />
                  )}
                  <span className="shrink-0 font-mono text-[11px] font-semibold text-[var(--muted)] tabular-nums">
                    {formatPadTwo(idx + 1)}
                  </span>
                  <span
                    className={cn(
                      "min-w-0 flex-1 truncate text-[12.5px] font-medium",
                      s.excluded && "line-through",
                    )}
                    title={spaced(s.title)}
                  >
                    {spaced(s.title)}
                  </span>
                  {s.excluded ? (
                    <span className="shrink-0 rounded bg-[var(--surface-sub)] px-1.5 py-0.5 text-[10px] text-[var(--muted)]">
                      跳过
                    </span>
                  ) : hasDraft ? (
                    <span
                      className="h-2 w-2 shrink-0 rounded-full bg-[var(--amber)]"
                      title="有未保存更改"
                    />
                  ) : s.audio ? (
                    <span
                      className="h-2 w-2 shrink-0 rounded-full bg-[var(--green)]"
                      title="配音就绪"
                    />
                  ) : null}
                </button>

                {showCutoff && (
                  <div className="my-1.5 flex items-center gap-2 px-2 text-[10.5px] font-medium text-[var(--muted)]">
                    <span className="h-px flex-1 bg-[var(--edge)]" />
                    <span>以上 3 条同步抖音竖屏快讯</span>
                    <span className="h-px flex-1 bg-[var(--edge)]" />
                  </div>
                )}
              </React.Fragment>
            );
          })}
        </div>
      </Card>

      {/* Right Workspace */}
      {edition.has_script === false ? (
        <Card className="p-8 text-center sm:p-12">
          <Languages className="mx-auto mb-3 h-10 w-10 text-[var(--accent-text)]" />
          <h2 className="text-[18px] font-bold text-[var(--ink)]">
            本期还没有{currentLang === "en" ? "英文" : "中文"}口播稿
          </h2>
          <p className="mx-auto mt-1.5 max-w-[440px] text-[13px] leading-relaxed text-[var(--muted)]">
            将沿用本期的权威新闻来源与截图，只补写{currentLang === "en" ? "英文" : "中文"}播报稿。生成后可以先在此审阅修改，再制作成片。
          </p>
          <div className="mt-5">
            <Button
              variant="primary"
              pill
              size="lg"
              disabled={busy}
              onClick={handleGenerateMissingScript}
            >
              生成{currentLang === "en" ? "英文" : "中文"}稿件
            </Button>
          </div>
        </Card>
      ) : !currentStory ? (
        <Card className="p-10 text-center text-[13.5px] text-[var(--muted)]">
          请在左侧选择一条选题开始审阅。
        </Card>
      ) : (
        <div className="space-y-4">
          {/* Action Toolbar */}
          <Card className="p-4">
            <div className="flex flex-wrap items-center justify-between gap-2.5 border-b border-[var(--edge)] pb-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded-md bg-[var(--accent-soft)] px-2 py-0.5 font-mono text-[11.5px] font-bold text-[var(--accent-text)] tabular-nums">
                  {formatPadTwo(selectedStoryIdx + 1)} / {formatPadTwo(stories.length)}
                </span>
                <StatusPill tone="neutral">{currentStory.section}</StatusPill>
                {currentStory.source && (
                  <span className="text-[12px] text-[var(--muted)]">{currentStory.source}</span>
                )}
                {isDirty ? (
                  <StatusPill tone="dirty">未保存草稿</StatusPill>
                ) : (
                  <StatusPill tone="ready">
                    <Check className="h-3 w-3" />
                    已保存
                  </StatusPill>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={selectedStoryIdx === 0}
                  onClick={() => setSelectedStoryIdx(selectedStoryIdx - 1)}
                  title="上一条 ([)"
                >
                  <ChevronLeft className="h-4 w-4" />
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={selectedStoryIdx >= stories.length - 1}
                  onClick={() => setSelectedStoryIdx(selectedStoryIdx + 1)}
                  title="下一条 (])"
                >
                  <ChevronRight className="h-4 w-4" />
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={busy || selectedStoryIdx === 0}
                  onClick={() => {
                    const order = stories.map((x) => x.id);
                    [order[selectedStoryIdx - 1], order[selectedStoryIdx]] = [
                      order[selectedStoryIdx],
                      order[selectedStoryIdx - 1],
                    ];
                    void handlePlanChange({ order }).then(() => notice("已上移播报顺序"));
                  }}
                  title="上移播报顺序"
                >
                  <ArrowUp className="h-3.5 w-3.5" />
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={busy || selectedStoryIdx >= stories.length - 1}
                  onClick={() => {
                    const order = stories.map((x) => x.id);
                    [order[selectedStoryIdx], order[selectedStoryIdx + 1]] = [
                      order[selectedStoryIdx + 1],
                      order[selectedStoryIdx],
                    ];
                    void handlePlanChange({ order }).then(() => notice("已下移播报顺序"));
                  }}
                  title="下移播报顺序"
                >
                  <ArrowDown className="h-3.5 w-3.5" />
                </Button>
                <Button
                  size="sm"
                  variant={currentStory.excluded ? "primary" : "secondary"}
                  disabled={busy}
                  onClick={() => {
                    const excluded = stories.filter((x) => x.excluded).map((x) => x.id);
                    const next = currentStory.excluded
                      ? excluded.filter((id) => id !== currentStory.id)
                      : [...excluded, currentStory.id];
                    void handlePlanChange({ excluded: next }).then(() =>
                      notice(currentStory.excluded ? "已恢复此条播报" : "已跳过此条选题"),
                    );
                  }}
                >
                  {currentStory.excluded ? (
                    <>
                      <Eye className="h-3.5 w-3.5" />
                      恢复播报
                    </>
                  ) : (
                    <>
                      <Ban className="h-3.5 w-3.5" />
                      跳过
                    </>
                  )}
                </Button>

                {isDirty && (
                  <Button
                    size="sm"
                    variant="ghost"
                    disabled={busy}
                    onClick={() => {
                      setStoryDraft(currentStory.id, undefined);
                      notice("已还原至已保存稿件");
                    }}
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                    撤回草稿
                  </Button>
                )}

                <Button
                  size="sm"
                  variant="primary"
                  pill
                  disabled={
                    busy ||
                    !isDirty ||
                    isConflict ||
                    !copyVal.trim() ||
                    !headlineVal.trim()
                  }
                  onClick={handleSaveCurrent}
                >
                  <Save className="h-3.5 w-3.5" />
                  保存
                </Button>
                <Button
                  size="sm"
                  variant="mono"
                  pill
                  disabled={busy || !copyVal.trim() || !headlineVal.trim() || isConflict}
                  onClick={handleVoiceSingle}
                >
                  <Mic className="h-3.5 w-3.5" />
                  生成配音
                </Button>
              </div>
            </div>

            {/* Topic line */}
            <div className="mt-3 text-[12px] text-[var(--muted)]">
              原始选题：{spaced(currentStory.topic.replace(/[。.]$/, ""))}
            </div>

            {/* 409 Conflict resolution banner */}
            {isConflict && (
              <Subcard className="mt-3 space-y-2.5 border-[var(--red)]/35 bg-[var(--red-soft)] p-3.5">
                <div className="flex items-center gap-2 text-[13px] font-bold text-[var(--red)]">
                  <AlertTriangle className="h-4 w-4 shrink-0" />
                  <span>检测到文件保存冲突（磁盘内容已被其他操作更新）</span>
                </div>
                <div className="rounded-[9px] border border-[var(--edge)] bg-[var(--surface)] p-2.5 text-[12px] leading-relaxed text-[var(--ink-2)]">
                  <div className="mb-1 text-[11px] font-semibold text-[var(--muted)]">
                    当前磁盘最新版本：
                  </div>
                  {currentStory.text}
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => {
                      setStoryDraft(currentStory.id, undefined);
                      notice("已采用磁盘版本");
                    }}
                  >
                    放弃本地草稿，采用磁盘版
                  </Button>
                  <Button
                    size="sm"
                    variant="danger"
                    onClick={() => {
                      if (!currentDraft) return;
                      setStoryDraft(
                        currentStory.id,
                        JSON.stringify({
                          ...currentDraft,
                          previous: currentStory.text,
                        }),
                      );
                      notice("已确认保留本地版本，请点击保存覆盖磁盘");
                    }}
                  >
                    保留我的改稿并允许覆盖
                  </Button>
                </div>
              </Subcard>
            )}

            {/* Headline & Script Inputs */}
            <div className="mt-3 space-y-3">
              <div>
                <div className="mb-1 flex items-center justify-between text-[11.5px] font-semibold text-[var(--muted)]">
                  <span>画面主标题</span>
                  <span
                    className={cn(
                      "font-mono tabular-nums",
                      headlineLen >= maxTitleLen && "text-[var(--red)]",
                    )}
                  >
                    {headlineLen} / {maxTitleLen}
                  </span>
                </div>
                <input
                  type="text"
                  maxLength={maxTitleLen}
                  value={headlineVal}
                  onChange={(e) => updateInputsDraft(copyVal, e.target.value)}
                  className="apple-input w-full text-[14.5px] font-bold"
                />
              </div>

              <div>
                <div className="mb-1 flex items-center justify-between text-[11.5px] font-semibold text-[var(--muted)]">
                  <span>口播稿正文</span>
                  <div className="flex items-center gap-3 font-mono tabular-nums">
                    <span className="text-[var(--accent-text)]">
                      {estSeconds ? `预计 ${estSeconds}s` : "0s"}
                    </span>
                    <span className={cn(copyLen >= maxCopyLen && "text-[var(--red)]")}>
                      {copyLen} / {maxCopyLen}
                    </span>
                  </div>
                </div>
                <textarea
                  rows={6}
                  maxLength={maxCopyLen}
                  value={copyVal}
                  onChange={(e) => {
                    waveformRef.current?.pause();
                    updateInputsDraft(e.target.value, headlineVal);
                  }}
                  className="apple-input w-full resize-y text-[14px] leading-relaxed"
                />
              </div>

              {/* Waveform Player */}
              <WaveformPlayer
                ref={waveformRef}
                src={currentStory.audio}
                voiceName={currentLang === "en" ? edition.en_voice || "Ryan" : "Serena"}
                engineLabel={currentLang === "en" ? "Qwen3-TTS EN" : "Qwen3-TTS"}
                statusTone={isDirty ? "dirty" : currentStory.audio ? "ready" : "neutral"}
                statusLabel={
                  currentStory.excluded
                    ? "已跳过"
                    : isDirty
                      ? "稿件有修改"
                      : currentStory.audio
                        ? "配音就绪"
                        : "等待配音"
                }
              />
            </div>
          </Card>

          {/* Evidence Viewer */}
          {currentStory.evidence && currentStory.evidence.length > 0 && (
            <Card className="p-4">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  {currentStory.evidence.map((ev, idx) => (
                    <button
                      key={`${ev.label}-${idx}`}
                      type="button"
                      onClick={() => setProofIndex(idx)}
                      className={cn(
                        "rounded-full px-3 py-1 text-[12px] font-semibold transition",
                        idx === proofIndex
                          ? "bg-[var(--accent)] text-white"
                          : "bg-[var(--surface-sub)] text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]",
                      )}
                    >
                      {ev.label}
                    </button>
                  ))}
                </div>
                {currentProof && (
                  <div className="flex items-center gap-2">
                    {currentProof.url && (
                      <a
                        href={currentProof.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-[12px] font-semibold text-[var(--accent-text)] hover:underline"
                      >
                        打开原始网页
                        <ExternalLink className="h-3.5 w-3.5" />
                      </a>
                    )}
                    <Button
                      size="sm"
                      variant="secondary"
                      pill
                      onClick={() =>
                        setLightbox({
                          url: currentProof.image,
                          title: `来源证据截图 · ${currentProof.label}`,
                        })
                      }
                    >
                      <Maximize2 className="h-3.5 w-3.5" />
                      查看大图
                    </Button>
                  </div>
                )}
              </div>

              {currentProof && (
                <button
                  type="button"
                  onClick={() =>
                    setLightbox({
                      url: currentProof.image,
                      title: `来源证据截图 · ${currentProof.label}`,
                    })
                  }
                  className="block w-full overflow-hidden rounded-[12px] border border-[var(--edge)] bg-[var(--surface-sub)]"
                >
                  <img
                    src={currentProof.image}
                    alt={currentProof.label}
                    className="max-h-[420px] w-full object-contain"
                  />
                </button>
              )}
            </Card>
          )}
        </div>
      )}
    </div>
  );
}
