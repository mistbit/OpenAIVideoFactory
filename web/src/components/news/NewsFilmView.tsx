import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  Clapperboard,
  Copy,
  Download,
  ExternalLink,
  FileEdit,
  Film,
  Image as ImageIcon,
  RefreshCw,
  Sparkles,
  Subtitles,
  Upload,
} from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { newsApi } from "../../lib/api";
import { cn, copyToClipboard, formatSeconds, spaced } from "../../lib/format";
import type {
  BilibiliPublishReceipt,
  PublishPack,
  TargetId,
  TargetProfile,
  YouTubePublishReceipt,
} from "../../lib/types";
import {
  Button,
  Card,
  SegmentedControl,
  StatusPill,
  Subcard,
} from "../ui/Primitives";

const BILI_MODE_LABELS: Record<string, string> = {
  only_self: "仅自己可见",
  scheduled: "定时发布",
  public: "立即公开",
};

function safeFileName(title: string, fallback: string): string {
  const cleaned = (title || "")
    .replace(/[\\/:*?"<>|]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned || fallback || "新闻";
}

export function NewsFilmView() {
  const {
    currentChannel,
    activeChannel,
    targets,
    edition,
    selectedTarget,
    setSelectedTarget,
    tasks,
    hasUnsavedLang,
    setEditionDrawerOpen,
    setProduceDrawerOpen,
    setBiliNewsDrawerOpen,
    setYoutubeDrawerOpen,
    setLightbox,
    navigateToView,
    launchNewsJob,
    reloadEdition,
    notice,
  } = useStudio();

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [activeChapterIdx, setActiveChapterIdx] = useState(0);
  const [descMode, setDescMode] = useState<"long" | "short">("long");
  const [descDraft, setDescDraft] = useState("");
  const [descDirty, setDescDirty] = useState(false);
  const [descSaving, setDescSaving] = useState(false);
  const [descSavedLabel, setDescSavedLabel] = useState("");
  const [styleHint, setStyleHint] = useState("");
  const [genInflight, setGenInflight] = useState(false);
  const [genError, setGenError] = useState("");

  const autoTriedRef = useRef<Set<string>>(new Set());
  const descSaveTimerRef = useRef<number | null>(null);
  const pendingDescSaveRef = useRef<{
    eid: string;
    ch: string;
    targetId: TargetId;
    lang: "zh" | "en";
    mode: "long" | "short";
    val: string;
  } | null>(null);

  const profile: TargetProfile | undefined = useMemo(
    () => targets.find((t) => t.id === selectedTarget) || targets[0],
    [selectedTarget, targets],
  );
  const delivery = profile ? edition?.deliveries?.[profile.id] : undefined;
  const film = delivery?.film || null;
  const pack = delivery?.publish || null;
  const compact = Boolean(profile?.story_limit);

  const targetStatus = useCallback(
    (p: TargetProfile) => {
      const item = edition?.deliveries?.[p.id];
      const matches = (t: (typeof tasks)[number]) => {
        if (["publish_bilibili", "publish_youtube"].includes(t.kind)) return false;
        const id = t.edition || (t.result?.edition as string | undefined);
        const dayMatch = id ? id === edition?.id : t.day === edition?.date;
        return dayMatch && (t.target === p.id || t.targets?.includes(p.id));
      };
      const task =
        tasks.find((t) => (t.state === "queued" || t.state === "running") && matches(t)) ||
        tasks.find(matches);
      const step = task?.steps?.[p.id];
      if (
        task &&
        (task.state === "queued" || task.state === "running") &&
        step?.state !== "done" &&
        step?.state !== "failed"
      ) {
        const running = task.state === "running" && (!step || step.state === "running");
        return { text: running ? "制作中" : "排队中", tone: "working" as const, busy: true };
      }
      if (step?.state === "failed" || (!step && task?.state === "failed")) {
        return { text: "制作失败", tone: "error" as const, busy: false };
      }
      if (item?.film) {
        if (item.film.current && !hasUnsavedLang(p.lang)) {
          if (
            p.id === "bilibili" &&
            item.published &&
            (!item.film.version ||
              (item.published as BilibiliPublishReceipt).render_version === item.film.version)
          ) {
            return { text: "已投 B 站", tone: "ready" as const, busy: false };
          }
          return { text: "可下载", tone: "ready" as const, busy: false };
        }
        return { text: "上次成片", tone: "dirty" as const, busy: false };
      }
      return { text: "待制作", tone: "neutral" as const, busy: false };
    },
    [edition?.date, edition?.deliveries, edition?.id, hasUnsavedLang, tasks],
  );

  const flushDescSave = useCallback(
    async (showToast = false) => {
      if (descSaveTimerRef.current !== null) {
        window.clearTimeout(descSaveTimerRef.current);
        descSaveTimerRef.current = null;
      }
      const patch = pendingDescSaveRef.current;
      if (!patch) return;
      pendingDescSaveRef.current = null;
      setDescSaving(true);
      try {
        await newsApi<PublishPack>(`edition/${patch.eid}/titles`, patch.ch, {
          method: "PUT",
          body:
            patch.mode === "short"
              ? { description_short: patch.val, lang: patch.lang }
              : { description_long: patch.val, lang: patch.lang },
        });
        setDescDirty(false);
        setDescSavedLabel("已自动保存 ✓");
        await reloadEdition(patch.eid, true);
        if (showToast) notice("简介修改已保存");
      } catch (err) {
        setDescDirty(true);
        setDescSavedLabel("保存失败");
        notice(err instanceof Error ? err.message : "简介保存失败");
      } finally {
        setDescSaving(false);
      }
    },
    [notice, reloadEdition],
  );

  // Sync description editor when pack/mode/target/edition changes
  useEffect(() => {
    const raw =
      descMode === "short"
        ? pack?.description_short || pack?.summary || ""
        : pack?.description_long || pack?.summary || pack?.description_short || "";
    setDescDraft(raw);
    setDescDirty(false);
    setDescSavedLabel("");
  }, [
    descMode,
    edition?.id,
    pack?.description_long,
    pack?.description_short,
    pack?.summary,
    selectedTarget,
  ]);

  // Flush any pending save on unmount
  useEffect(() => {
    return () => {
      if (descSaveTimerRef.current !== null) {
        window.clearTimeout(descSaveTimerRef.current);
      }
    };
  }, []);

  const handleGeneratePack = useCallback(
    async ({ auto = false, refresh = false }: { auto?: boolean; refresh?: boolean } = {}) => {
      if (!edition || !profile || compact || !film || genInflight) return;
      const hadTitles = Boolean(pack?.titles?.length);
      const shouldRefresh = !auto && (refresh || hadTitles);
      setGenInflight(true);
      setGenError("");
      try {
        await newsApi<PublishPack>(`edition/${edition.id}/titles`, currentChannel, {
          method: "POST",
          body: {
            refresh: shouldRefresh,
            style_hint: auto ? "" : styleHint.trim(),
            lang: profile.lang,
          },
        });
        await reloadEdition(edition.id, true);
        notice(
          auto
            ? `已自动生成 ${profile.label} 发布标题与简介`
            : shouldRefresh
              ? "已重新生成发布标题和简介"
              : "已生成发布标题和简介",
        );
      } catch (err) {
        const msg = err instanceof Error ? err.message : "标题与简介生成失败";
        setGenError(msg);
        if (!auto) notice(msg);
      } finally {
        setGenInflight(false);
      }
    },
    [
      compact,
      currentChannel,
      edition,
      film,
      genInflight,
      notice,
      pack?.titles?.length,
      profile,
      reloadEdition,
      styleHint,
    ],
  );

  // Auto generate publish pack when film exists but pack missing/stale
  useEffect(() => {
    if (!edition || !profile || compact || !film || genInflight) return;
    const status = targetStatus(profile);
    if (status.busy) return;
    const hasTitles = Boolean(pack?.titles?.length);
    const needsAuto = !hasTitles || Boolean(film.current && delivery?.publish_stale);
    if (!needsAuto) return;
    const key = `${currentChannel}/${edition.id}/${profile.id}/${film.version}`;
    if (autoTriedRef.current.has(key)) return;
    autoTriedRef.current.add(key);
    void handleGeneratePack({ auto: true });
  }, [
    compact,
    currentChannel,
    delivery?.publish_stale,
    edition,
    film,
    genInflight,
    handleGeneratePack,
    pack?.titles?.length,
    profile,
    targetStatus,
  ]);

  const handleSelectTitle = async (candidateTitle: string) => {
    if (!edition || !profile) return;
    try {
      await newsApi<PublishPack>(`edition/${edition.id}/titles`, currentChannel, {
        method: "PUT",
        body: { selected: candidateTitle, lang: profile.lang },
      });
      await reloadEdition(edition.id, true);
      notice("已选用此标题");
    } catch (err) {
      notice(err instanceof Error ? err.message : "选用标题失败");
    }
  };

  const handleDescChange = (val: string) => {
    setDescDraft(val);
    if (!edition || !profile || !pack) return;
    pendingDescSaveRef.current = {
      eid: edition.id,
      ch: currentChannel,
      targetId: profile.id,
      lang: profile.lang,
      mode: descMode,
      val: val.trim(),
    };
    setDescDirty(true);
    setDescSavedLabel("待保存…");
    if (descSaveTimerRef.current !== null) window.clearTimeout(descSaveTimerRef.current);
    descSaveTimerRef.current = window.setTimeout(() => {
      void flushDescSave(false);
    }, 800);
  };

  const handleSwitchTarget = async (nextId: TargetId) => {
    if (nextId === selectedTarget) return;
    await flushDescSave(false);
    setStyleHint("");
    setDescMode("long");
    setGenError("");
    setSelectedTarget(nextId);
  };

  const handleRerenderTarget = async () => {
    if (!edition || !profile) return;
    try {
      await launchNewsJob({
        kind: "render",
        edition: edition.id,
        target: profile.id,
      });
      notice(`已提交重新制作 ${profile.label} 成片`);
    } catch (err) {
      notice(err instanceof Error ? err.message : "启动渲染失败");
    }
  };

  const staleTargets = useMemo(() => {
    if (!edition) return [];
    return targets.filter((t) => {
      const d = edition.deliveries?.[t.id];
      return Boolean(d?.film && (!d.film.current || hasUnsavedLang(t.lang)) && !targetStatus(t).busy);
    });
  }, [edition, hasUnsavedLang, targetStatus, targets]);

  const handleRerenderStale = async () => {
    if (!edition || !staleTargets.length) return;
    try {
      await launchNewsJob({
        kind: "daily",
        day: edition.date,
        edition: edition.id,
        targets: staleTargets.map((t) => t.id),
      });
      notice(`已批量重制 ${staleTargets.length} 个过期版本`);
    } catch (err) {
      notice(err instanceof Error ? err.message : "启动批量重制失败");
    }
  };

  // No edition loaded yet -> empty hero state
  if (!edition) {
    return (
      <div className="mx-auto max-w-[820px] py-10">
        <Card className="p-8 text-center sm:p-12">
          <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-[16px] bg-[var(--accent-soft)] text-[var(--accent-text)]">
            <Film className="h-7 w-7" />
          </div>
          <h2 className="text-[20px] font-bold tracking-tight text-[var(--ink)]">
            载入一期 {activeChannel.label}
          </h2>
          <p className="mx-auto mt-2 max-w-[460px] text-[13.5px] leading-relaxed text-[var(--muted)]">
            基于「{activeChannel.source_label}」自动准备口播稿与证据截图，随后可审阅或制作多平台横竖屏成片。
          </p>
          <div className="mt-6 flex flex-wrap justify-center gap-2.5">
            <Button variant="mono" pill size="lg" onClick={() => setProduceDrawerOpen(true)}>
              <Clapperboard className="h-4 w-4" />
              一键自动制片
            </Button>
            <Button variant="secondary" pill size="lg" onClick={() => setEditionDrawerOpen(true)}>
              准备指定日期稿件
            </Button>
          </div>
        </Card>
      </div>
    );
  }

  const p = profile || targets[0];
  const curStatus = p ? targetStatus(p) : { text: "待制作", tone: "neutral" as const, busy: false };
  const activeTitle = pack?.selected || pack?.titles?.[0]?.title || "";
  const fileBase = `${edition.date}-${p?.id || "film"}${activeTitle ? "-" + safeFileName(activeTitle, activeChannel.label) : ""}`;
  const chapters = film?.chapters || [];

  const biliUploading = Boolean(
    p?.id === "bilibili" &&
      tasks.some(
        (t) =>
          (t.state === "queued" || t.state === "running") &&
          t.kind === "publish_bilibili" &&
          t.edition === edition.id,
      ),
  );
  const ytUploading = Boolean(
    p?.id === "youtube" &&
      tasks.some(
        (t) =>
          (t.state === "queued" || t.state === "running") &&
          t.kind === "publish_youtube" &&
          t.edition === edition.id,
      ),
  );

  const biliReceipt = p?.id === "bilibili" ? (delivery?.published as BilibiliPublishReceipt | null) : null;
  const ytReceipt = p?.id === "youtube" ? (delivery?.published as YouTubePublishReceipt | null) : null;
  const activeCountStories = edition.stories.filter((s) => !s.excluded).length;

  return (
    <div className="space-y-4">
      {/* Platform Selector Strip */}
      <div className="grid gap-3 sm:grid-cols-3">
        {targets.map((t) => {
          const st = targetStatus(t);
          const selected = p?.id === t.id;
          const d = edition.deliveries?.[t.id];
          return (
            <button
              key={t.id}
              type="button"
              onClick={() => handleSwitchTarget(t.id)}
              aria-pressed={selected}
              className={cn(
                "apple-card flex items-center justify-between gap-3 px-4 py-3 text-left transition",
                selected
                  ? "ring-2 ring-[var(--accent)] border-[var(--accent)]"
                  : "hover:bg-[var(--surface-hover)]",
              )}
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="text-[14px] font-bold text-[var(--ink)]">{t.label}</span>
                  <span className="rounded-md bg-[var(--surface-sub)] px-1.5 py-0.5 font-mono text-[10.5px] font-semibold text-[var(--muted)] tabular-nums">
                    {t.aspect}
                  </span>
                </div>
                <div className="mt-0.5 text-[11.5px] text-[var(--muted)] tabular-nums">
                  {t.lang === "en" ? "英文横屏" : t.aspect === "9:16" ? "中文竖屏快讯" : "中文横屏"}
                  {d?.film ? ` · ${formatSeconds(d.film.seconds)}` : ""}
                </div>
              </div>
              <StatusPill tone={st.tone}>{st.text}</StatusPill>
            </button>
          );
        })}
      </div>

      {/* Stale warning banner */}
      {staleTargets.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-[14px] border border-[var(--amber)]/35 bg-[var(--amber-soft)] px-4 py-2.5">
          <div className="flex items-center gap-2 text-[13px] font-medium text-[var(--ink)]">
            <AlertTriangle className="h-4 w-4 shrink-0 text-[var(--amber)]" />
            <span>
              稿件或视听设置已变更，{staleTargets.map((t) => t.label).join("、")} 当前为旧版成片
            </span>
          </div>
          <Button size="sm" variant="primary" pill onClick={handleRerenderStale}>
            <RefreshCw className="h-3.5 w-3.5" />
            重新生成全部过期版本
          </Button>
        </div>
      )}

      {/* Main 2-column Delivery Stage */}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.25fr)_minmax(340px,0.95fr)] lg:items-start">
        {/* Left: Video Stage & Chapters */}
        <Card className="overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--edge)] px-4 py-3">
            <div className="flex items-center gap-2.5">
              <span className="text-[14.5px] font-bold text-[var(--ink)]">
                {p?.label} 成片舞台
              </span>
              {p && (
                <span className="font-mono text-[11.5px] text-[var(--muted)] tabular-nums">
                  {p.dimensions.join("×")}
                  {film ? ` · ${formatSeconds(film.seconds)}` : ""}
                  {compact
                    ? ` · 精选前 ${Math.min(p.story_limit || 3, activeCountStories)} 条`
                    : ""}
                </span>
              )}
            </div>
            <div className="flex items-center gap-2">
              <StatusPill tone={curStatus.tone}>{curStatus.text}</StatusPill>
              <Button
                size="sm"
                variant="secondary"
                pill
                disabled={curStatus.busy}
                onClick={handleRerenderTarget}
              >
                <RefreshCw className="h-3.5 w-3.5" />
                {film ? "重新制作" : "制作此版"}
              </Button>
            </div>
          </div>

          <div className="p-4">
            {film ? (
              <div className="space-y-4">
                <div
                  className={cn(
                    "overflow-hidden rounded-[12px] bg-black shadow-sm",
                    p?.aspect === "9:16"
                      ? "mx-auto aspect-[9/16] max-h-[520px] w-full max-w-[295px]"
                      : "aspect-video w-full",
                  )}
                >
                  <video
                    ref={videoRef}
                    key={film.url}
                    src={film.url}
                    controls
                    playsInline
                    className="h-full w-full bg-black object-contain"
                    onTimeUpdate={() => {
                      const t = videoRef.current?.currentTime ?? 0;
                      const idx = chapters.findIndex(
                        (ch, i) =>
                          t >= ch.start - 0.15 &&
                          (i === chapters.length - 1 || t < chapters[i + 1].start - 0.15),
                      );
                      if (idx >= 0 && idx !== activeChapterIdx) setActiveChapterIdx(idx);
                    }}
                  >
                    {film.srt_url && (
                      <track
                        kind="subtitles"
                        src={film.srt_url}
                        srcLang={p?.lang === "en" ? "en" : "zh"}
                        label="字幕"
                        default
                      />
                    )}
                  </video>
                </div>

                {/* Action download pills */}
                <div className="flex flex-wrap items-center gap-2">
                  <a
                    href={film.url}
                    download={`${fileBase}.mp4`}
                    className="inline-flex h-8 items-center gap-1.5 rounded-full border border-[var(--edge-strong)] bg-[var(--surface-sub)] px-3 text-[12px] font-semibold text-[var(--ink)] hover:bg-[var(--surface-hover)]"
                  >
                    <Download className="h-3.5 w-3.5" />
                    下载 MP4
                  </a>
                  {film.srt_url && (
                    <a
                      href={film.srt_url}
                      download={`${fileBase}.srt`}
                      className="inline-flex h-8 items-center gap-1.5 rounded-full border border-[var(--edge-strong)] bg-[var(--surface-sub)] px-3 text-[12px] font-semibold text-[var(--ink)] hover:bg-[var(--surface-hover)]"
                    >
                      <Subtitles className="h-3.5 w-3.5" />
                      字幕 SRT
                    </a>
                  )}
                  {film.cover_url && (
                    <>
                      <a
                        href={film.cover_url}
                        download={`${fileBase}-cover.jpg`}
                        className="inline-flex h-8 items-center gap-1.5 rounded-full border border-[var(--edge-strong)] bg-[var(--surface-sub)] px-3 text-[12px] font-semibold text-[var(--ink)] hover:bg-[var(--surface-hover)]"
                      >
                        <Download className="h-3.5 w-3.5" />
                        封面 JPG
                      </a>
                      <Button
                        size="sm"
                        variant="secondary"
                        pill
                        onClick={() =>
                          setLightbox({
                            url: film.cover_url!,
                            title: `${p?.label} 成片封面预览`,
                          })
                        }
                      >
                        <ImageIcon className="h-3.5 w-3.5" />
                        放大封面
                      </Button>
                    </>
                  )}
                </div>

                {/* Chapters timeline */}
                {chapters.length > 0 && (
                  <Subcard className="p-3">
                    <div className="mb-2 flex items-center justify-between">
                      <span className="text-[12px] font-semibold text-[var(--muted)]">
                        章节锚点（{chapters.length}）
                      </span>
                      <span className="text-[11px] text-[var(--muted)]">点击跳转播放器进度</span>
                    </div>
                    <div className="grid max-h-[220px] gap-1 overflow-y-auto pr-1 sm:grid-cols-2">
                      {chapters.map((ch, idx) => {
                        const active = idx === activeChapterIdx;
                        return (
                          <button
                            key={`${ch.title}-${ch.start}`}
                            type="button"
                            onClick={() => {
                              if (videoRef.current) {
                                videoRef.current.currentTime = ch.start;
                                void videoRef.current.play().catch(() => {});
                              }
                              setActiveChapterIdx(idx);
                            }}
                            className={cn(
                              "flex items-center gap-2 rounded-[9px] px-2.5 py-1.5 text-left text-[12px] transition",
                              active
                                ? "bg-[var(--accent-soft)] font-semibold text-[var(--accent-text)]"
                                : "text-[var(--ink-2)] hover:bg-[var(--surface-hover)]",
                            )}
                          >
                            <span className="shrink-0 font-mono text-[11px] text-[var(--muted)] tabular-nums">
                              {formatSeconds(ch.start)}
                            </span>
                            <span className="truncate">
                              {p?.lang === "en" ? ch.title : spaced(ch.title)}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  </Subcard>
                )}
              </div>
            ) : (
              <div className="flex flex-col items-center justify-center rounded-[12px] border border-dashed border-[var(--edge-strong)] bg-[var(--surface-sub)] px-6 py-16 text-center">
                <Film className="mb-3 h-10 w-10 text-[var(--muted)] opacity-60" />
                <div className="text-[15px] font-bold text-[var(--ink)]">
                  {curStatus.busy ? "正在制作此版本成片…" : "该平台成片尚未制作"}
                </div>
                <p className="mt-1.5 max-w-[360px] text-[12.5px] leading-relaxed text-[var(--muted)]">
                  可先前往审阅台微调口播稿，或直接点击制作此版本，系统将自动完成配音、证据渲染与合成。
                </p>
                <div className="mt-5 flex flex-wrap justify-center gap-2">
                  <Button
                    variant="primary"
                    pill
                    disabled={curStatus.busy}
                    onClick={handleRerenderTarget}
                  >
                    制作 {p?.label} 成片
                  </Button>
                  <Button variant="secondary" pill onClick={() => navigateToView("edit")}>
                    <FileEdit className="h-3.5 w-3.5" />
                    打开稿件审阅台
                  </Button>
                </div>
              </div>
            )}
          </div>
        </Card>

        {/* Right: Direct Publish & AI Publish Pack */}
        <div className="space-y-4">
          {/* Platform Direct Publish Card */}
          <Card className="p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <h3 className="text-[14.5px] font-bold text-[var(--ink)]">
                  {p?.id === "bilibili"
                    ? "B 站直传发布"
                    : p?.id === "youtube"
                      ? "YouTube 私享上传"
                      : "抖音竖屏快讯发布文案"}
                </h3>
                <p className="mt-0.5 text-[12px] text-[var(--muted)]">
                  {p?.id === "bilibili"
                    ? "自动附带 MP4、封面与分集章节时间戳"
                    : p?.id === "youtube"
                      ? "先以私密视频上传至 YouTube Studio 核验"
                      : "短视频直接复制精选标题与默认领域标签"}
                </p>
              </div>
              {p?.id === "bilibili" && (
                <Button
                  size="sm"
                  variant="bili"
                  pill
                  disabled={!film || curStatus.busy || biliUploading}
                  onClick={() => setBiliNewsDrawerOpen(true)}
                >
                  <Upload className="h-3.5 w-3.5" />
                  {biliUploading ? "投稿中…" : "投稿 B 站"}
                </Button>
              )}
              {p?.id === "youtube" && (
                <Button
                  size="sm"
                  variant="primary"
                  pill
                  disabled={
                    !film ||
                    !film.current ||
                    hasUnsavedLang("en") ||
                    curStatus.busy ||
                    ytUploading
                  }
                  onClick={() => setYoutubeDrawerOpen(true)}
                >
                  <Upload className="h-3.5 w-3.5" />
                  {ytUploading ? "上传中…" : "上传 YouTube"}
                </Button>
              )}
            </div>

            {biliReceipt && (
              <Subcard className="mt-3 space-y-1.5 p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusPill tone="ready">已投稿 B 站</StatusPill>
                  {biliReceipt.url ? (
                    <a
                      href={biliReceipt.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 font-mono text-[12.5px] font-bold text-[var(--accent-text)] hover:underline"
                    >
                      {biliReceipt.bvid || "查看稿件"}
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  ) : (
                    biliReceipt.bvid && (
                      <span className="font-mono text-[12px] font-semibold text-[var(--ink)]">
                        {biliReceipt.bvid}
                      </span>
                    )
                  )}
                  {biliReceipt.publish_mode && (
                    <StatusPill tone="neutral">
                      {BILI_MODE_LABELS[biliReceipt.publish_mode] || biliReceipt.publish_mode}
                    </StatusPill>
                  )}
                  {film?.version &&
                    biliReceipt.render_version &&
                    film.version !== biliReceipt.render_version && (
                      <StatusPill tone="dirty">旧成片版本</StatusPill>
                    )}
                </div>
                <div className="text-[11.5px] text-[var(--muted)]">
                  {[
                    biliReceipt.published_at?.replace("T", " ").slice(0, 16),
                    biliReceipt.season_added && biliReceipt.section_id
                      ? `已入合集 ${biliReceipt.section_id}`
                      : "",
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </div>
              </Subcard>
            )}

            {ytReceipt && (
              <Subcard className="mt-3 space-y-1.5 p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusPill tone="ready">已上传为私密视频</StatusPill>
                  {ytReceipt.url && (
                    <a
                      href={ytReceipt.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 text-[12.5px] font-semibold text-[var(--accent-text)] hover:underline"
                    >
                      打开 YouTube Studio
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  )}
                </div>
                {ytReceipt.thumbnail_warning && (
                  <p className="text-[11.5px] text-[var(--amber)]">{ytReceipt.thumbnail_warning}</p>
                )}
              </Subcard>
            )}

            {p?.id === "youtube" && !ytReceipt && delivery?.publish_error && (
              <p className="mt-2.5 text-[12px] text-[var(--red)]">{delivery.publish_error}</p>
            )}

            {compact && (
              <div className="mt-3 space-y-2.5">
                <div className="rounded-[10px] border border-[var(--edge)] bg-[var(--surface-sub)] p-3 text-[12.5px] leading-relaxed text-[var(--ink-2)]">
                  <div className="font-semibold text-[var(--ink)]">
                    {activeTitle || `${activeChannel.label} · ${edition.date}`}
                  </div>
                  <div className="mt-1 text-[var(--muted)]">
                    {activeChannel.douyin_tags || "#科技资讯"}
                  </div>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  pill
                  onClick={async () => {
                    const text = [
                      activeTitle || `${activeChannel.label} · ${edition.date}`,
                      activeChannel.douyin_tags || "#科技资讯",
                    ]
                      .filter(Boolean)
                      .join("\n");
                    await copyToClipboard(text);
                    notice("已复制抖音发布标题与话题");
                  }}
                >
                  <Copy className="h-3.5 w-3.5" />
                  复制抖音标题与话题
                </Button>
              </div>
            )}
          </Card>

          {/* AI Publish Pack (for long-form Bilibili / YouTube) */}
          {!compact && (
            <Card className="space-y-3.5 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-[14.5px] font-bold text-[var(--ink)]">
                    AI 标题与简介发布包
                  </h3>
                  <p className="text-[11.5px] text-[var(--muted)]">{p?.label} 发布素材</p>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  pill
                  disabled={!film || genInflight}
                  onClick={() => handleGeneratePack({ auto: false, refresh: Boolean(pack?.titles?.length) })}
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  {genInflight
                    ? "构思中…"
                    : pack?.titles?.length
                      ? "重新生成"
                      : genError
                        ? "重试生成"
                        : "生成标题包"}
                </Button>
              </div>

              <div className="flex items-center gap-2">
                <input
                  type="text"
                  value={styleHint}
                  onChange={(e) => setStyleHint(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      void handleGeneratePack({ auto: false, refresh: true });
                    }
                  }}
                  placeholder={
                    p?.lang === "en"
                      ? "风格偏好，如：concise tech briefing"
                      : "可选风格偏好，如：偏技术深度解读"
                  }
                  className="apple-input flex-1"
                />
              </div>

              {!pack?.titles?.length ? (
                <Subcard className="p-4 text-[12.5px] leading-relaxed text-[var(--muted)]">
                  {genInflight
                    ? "正在调用模型构思标题候选、详情简介与话题标签…"
                    : genError
                      ? `生成失败：${genError}。请点击右上角「重试生成」。`
                      : "制作成片后将自动生成 5 组标题候选与长短双版简介，直接选用即可。"}
                </Subcard>
              ) : (
                <div className="space-y-3.5">
                  <div className="space-y-1.5">
                    {pack.titles.map((opt) => {
                      const isSelected = opt.title === activeTitle;
                      return (
                        <div
                          key={`${opt.style}-${opt.title}`}
                          className={cn(
                            "flex items-center gap-2 rounded-[11px] border p-2.5 transition",
                            isSelected
                              ? "border-[var(--accent)] bg-[var(--accent-soft)]"
                              : "border-[var(--edge)] bg-[var(--surface-sub)] hover:bg-[var(--surface-hover)]",
                          )}
                        >
                          <span className="shrink-0 rounded-md bg-[var(--surface)] px-2 py-0.5 text-[10.5px] font-semibold text-[var(--muted)]">
                            {opt.style}
                          </span>
                          <button
                            type="button"
                            onClick={() => handleSelectTitle(opt.title)}
                            className="min-w-0 flex-1 text-left"
                          >
                            <div className="text-[12.5px] font-semibold text-[var(--ink)]">
                              {opt.title}
                            </div>
                            {opt.reason && (
                              <div className="mt-0.5 text-[11px] text-[var(--muted)]">
                                {opt.reason}
                              </div>
                            )}
                          </button>
                          <Button
                            size="sm"
                            variant="ghost"
                            aria-label="复制此标题"
                            onClick={async () => {
                              await copyToClipboard(opt.title);
                              notice("已复制标题");
                            }}
                          >
                            {isSelected ? (
                              <Check className="h-3.5 w-3.5 text-[var(--accent-text)]" />
                            ) : (
                              <Copy className="h-3.5 w-3.5" />
                            )}
                          </Button>
                        </div>
                      );
                    })}
                  </div>

                  <div className="space-y-2 border-t border-[var(--edge)] pt-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <SegmentedControl
                        value={descMode}
                        onChange={async (m) => {
                          await flushDescSave(false);
                          setDescMode(m);
                        }}
                        options={[
                          { value: "long", label: "详细长简介" },
                          { value: "short", label: "精简短简介" },
                        ]}
                      />
                      <div className="flex items-center gap-2 text-[11px] text-[var(--muted)]">
                        <span
                          className={cn(
                            descDirty ? "text-[var(--amber)]" : "text-[var(--green)]",
                          )}
                        >
                          {descSaving ? "保存中…" : descSavedLabel}
                        </span>
                        <span className="font-mono tabular-nums">
                          {Array.from(descDraft).length} 字
                        </span>
                      </div>
                    </div>

                    <textarea
                      rows={5}
                      value={descDraft}
                      onChange={(e) => handleDescChange(e.target.value)}
                      onBlur={() => void flushDescSave(false)}
                      className="apple-input w-full resize-y text-[12.5px] leading-relaxed"
                    />

                    <div className="flex flex-wrap items-center gap-2">
                      <Button
                        size="sm"
                        variant="secondary"
                        pill
                        onClick={async () => {
                          const lines: string[] = [];
                          if (activeTitle) lines.push(activeTitle, "");
                          if (descDraft.trim()) lines.push(descDraft.trim(), "");
                          if (descMode === "long" && chapters.length) {
                            lines.push(p?.lang === "en" ? "Chapters:" : "【章节时间轴】");
                            chapters.forEach((c) => {
                              lines.push(
                                `${formatSeconds(c.start)} ${p?.lang === "en" ? c.title : spaced(c.title)}`,
                              );
                            });
                            lines.push("");
                          }
                          if (pack.tags?.length) {
                            lines.push(pack.tags.map((t) => `#${t}`).join(" "));
                          }
                          await copyToClipboard(lines.join("\n").trim());
                          notice("已复制完整发布文案");
                        }}
                      >
                        <Copy className="h-3.5 w-3.5" />
                        复制全套发布文案
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        pill
                        onClick={async () => {
                          if (!descDraft.trim()) return;
                          await copyToClipboard(descDraft.trim());
                          notice(descMode === "short" ? "已复制精简简介" : "已复制详细简介");
                        }}
                      >
                        仅复制简介
                      </Button>
                    </div>
                  </div>

                  {pack.tags?.length > 0 && (
                    <div className="space-y-2 border-t border-[var(--edge)] pt-3">
                      <div className="flex items-center justify-between">
                        <span className="text-[11.5px] font-semibold text-[var(--muted)]">
                          推荐标签（点击单个复制）
                        </span>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={async () => {
                            await copyToClipboard(pack.tags.map((t) => `#${t}`).join(" "));
                            notice("已复制全部话题标签");
                          }}
                        >
                          复制全部
                        </Button>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {pack.tags.map((tag) => (
                          <button
                            key={tag}
                            type="button"
                            onClick={async () => {
                              await copyToClipboard(`#${tag}`);
                              notice(`已复制 #${tag}`);
                            }}
                            className="rounded-full border border-[var(--edge)] bg-[var(--surface-sub)] px-2.5 py-1 text-[11.5px] font-medium text-[var(--ink-2)] hover:border-[var(--accent)] hover:text-[var(--accent-text)]"
                          >
                            #{tag}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
