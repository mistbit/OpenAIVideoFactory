import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  Download,
  ExternalLink,
  QrCode,
  RefreshCw,
  Terminal,
  Upload,
} from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { explainerApi, rootApi } from "../../lib/api";
import { cn, defaultBiliDatetimeValue } from "../../lib/format";
import type {
  BilibiliPublishReceipt,
  BilibiliSeasonItem,
  BilibiliStatus,
  ExplainerBilibiliPreviewPayload,
  ExplainerBilibiliPreviewResponse,
  ExplainerJob,
} from "../../lib/types";
import {
  Button,
  Field,
  SegmentedControl,
  SlideDrawer,
  StatusPill,
  Subcard,
  Switch,
} from "../ui/Primitives";

const BILI_LINE_LABELS: Record<string, string> = {
  auto: "自动测速（推荐）",
  bda2: "百度 bda2",
  bldsa: "B 站自建 bldsa",
  tx: "腾讯 tx",
  txa: "腾讯 txa",
  alia: "阿里 alia",
  akbd: "akbd",
  estx: "estx",
};

export function ExplainerBilibiliDrawer() {
  const {
    explainerBiliOpen,
    setExplainerBiliOpen,
    explainerCurrentId,
    explainerDetail,
    trackExplainerJob,
    refreshEnvCards,
    notice,
  } = useStudio();

  const [status, setStatus] = useState<BilibiliStatus | null>(null);
  const [preview, setPreview] = useState<ExplainerBilibiliPreviewPayload | null>(null);
  const [history, setHistory] = useState<BilibiliPublishReceipt[]>([]);
  const [seasons, setSeasons] = useState<BilibiliSeasonItem[]>([]);
  const [loadingSeasons, setLoadingSeasons] = useState(false);
  const [error, setError] = useState("");
  const [dryRunOut, setDryRunOut] = useState("");
  const [busy, setBusy] = useState(false);
  const [advOpen, setAdvOpen] = useState(false);

  // QR Login
  const [qrOpen, setQrOpen] = useState(false);
  const [qrUrl, setQrUrl] = useState("");
  const [qrMsg, setQrMsg] = useState("");
  const qrTimerRef = useRef<number | null>(null);

  // Form
  const [title, setTitle] = useState("");
  const [desc, setDesc] = useState("");
  const [tags, setTags] = useState("");
  const [tid, setTid] = useState("231");
  const [includeChapters, setIncludeChapters] = useState(true);
  const [publishMode, setPublishMode] = useState<"only_self" | "scheduled" | "public">(
    "only_self",
  );
  const [dtime, setDtime] = useState(defaultBiliDatetimeValue());
  const [dynamicText, setDynamicText] = useState("");
  const [copyright, setCopyright] = useState<1 | 2>(1);
  const [source, setSource] = useState("");
  const [submitMode, setSubmitMode] = useState<"web" | "app" | "b-cut-android">("web");
  const [line, setLine] = useState("auto");
  const [noReprint, setNoReprint] = useState(true);
  const [sectionId, setSectionId] = useState("");
  const [forceDup, setForceDup] = useState(false);

  const stopQrPoll = useCallback(() => {
    if (qrTimerRef.current !== null) {
      window.clearTimeout(qrTimerRef.current);
      qrTimerRef.current = null;
    }
  }, []);

  const loadPreview = useCallback(async () => {
    if (!explainerCurrentId) return;
    setError("");
    setDryRunOut("");
    setForceDup(false);
    const data = await explainerApi<ExplainerBilibiliPreviewResponse>(
      `episodes/${encodeURIComponent(explainerCurrentId)}/bilibili/preview`,
    );
    setStatus(data.status);
    setPreview(data.preview);
    setHistory(data.history || []);
    const p = data.preview;
    const cfg = data.status?.config;
    if (p) {
      setTitle(p.title || "");
      setDesc(p.base_desc || p.desc || "");
      setTags((p.tags || []).join(", "));
      setTid(String(p.tid || cfg?.tid || 231));
      setIncludeChapters(p.include_chapters !== false);
      setPublishMode(p.publish_mode || "only_self");
      setDtime(defaultBiliDatetimeValue());
      setDynamicText(p.dynamic || "");
      setCopyright(p.copyright === 2 ? 2 : 1);
      setSource(p.source || "");
      setSubmitMode(p.submit || "web");
      setLine(p.line || "auto");
      setNoReprint(p.no_reprint !== false);
      setSectionId(p.section_id ? String(p.section_id) : "");
    }
    if (data.status?.ready && seasons.length === 0) {
      try {
        const res = await rootApi<{ items: BilibiliSeasonItem[] }>("bilibili/seasons");
        setSeasons(res.items || []);
      } catch {
        // optional
      }
    }
  }, [explainerCurrentId, seasons.length]);

  useEffect(() => {
    if (!explainerBiliOpen) {
      stopQrPoll();
      setQrOpen(false);
      return;
    }
    void loadPreview().catch((err) => {
      setError(err instanceof Error ? err.message : "加载科普 B 站预览失败");
    });
    return () => stopQrPoll();
  }, [explainerBiliOpen, loadPreview, stopQrPoll]);

  const handleLoadSeasons = async () => {
    setLoadingSeasons(true);
    try {
      const res = await rootApi<{ items: BilibiliSeasonItem[] }>("bilibili/seasons");
      setSeasons(res.items || []);
      notice(
        res.items?.length
          ? `已读取 ${res.items.length} 个合集/小节`
          : "当前账号下暂无合集小节",
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "读取合集失败");
    } finally {
      setLoadingSeasons(false);
    }
  };

  const handleInstall = async () => {
    setBusy(true);
    setError("");
    try {
      const res = await rootApi<{ status: BilibiliStatus }>("bilibili/install", {
        method: "POST",
      });
      setStatus(res.status);
      await refreshEnvCards();
      notice("biliup 安装完成");
    } catch (err) {
      setError(err instanceof Error ? err.message : "安装 biliup 失败");
    } finally {
      setBusy(false);
    }
  };

  const handleStartQr = async () => {
    stopQrPoll();
    setQrOpen(true);
    setQrUrl("");
    setQrMsg("正在请求登录二维码…");
    try {
      const started = await rootApi<{ qr_data_url: string; message?: string }>(
        "bilibili/login/start",
        { method: "POST" },
      );
      setQrUrl(started.qr_data_url);
      setQrMsg(started.message || "请使用手机 B 站 App 扫码登录");
      const poll = async () => {
        try {
          const st = await rootApi<{
            state: string;
            status?: BilibiliStatus;
            message?: string;
          }>("bilibili/login/status");
          if (st.state === "waiting") {
            qrTimerRef.current = window.setTimeout(poll, 1500);
            return;
          }
          stopQrPoll();
          if (st.status) setStatus(st.status);
          if (st.state === "done") {
            setQrOpen(false);
            await refreshEnvCards();
            await loadPreview();
            notice("B 站扫码登录成功");
          } else {
            setQrUrl("");
            setQrMsg(st.message || "扫码未完成，请重试");
          }
        } catch (err) {
          stopQrPoll();
          setQrMsg(err instanceof Error ? err.message : "检测扫码失败");
        }
      };
      qrTimerRef.current = window.setTimeout(poll, 1500);
    } catch (err) {
      setQrOpen(false);
      setError(err instanceof Error ? err.message : "启动扫码失败");
    }
  };

  const handleCancelQr = async () => {
    stopQrPoll();
    setQrOpen(false);
    try {
      await rootApi("bilibili/login/cancel", { method: "POST" });
      await loadPreview();
    } catch {
      // ignore
    }
  };

  const buildRequestPayload = () => {
    const req: Record<string, unknown> = {
      title: title.trim(),
      desc: desc.trim(),
      tags: tags.trim(),
      tid: Number(tid || 231),
      publish_mode: publishMode,
      include_chapters: includeChapters,
      dynamic: dynamicText.trim(),
      copyright,
      no_reprint: noReprint,
      source: source.trim(),
      submit: submitMode,
      line: line || "auto",
      force: forceDup,
    };
    if (sectionId.trim()) req.section_id = Number(sectionId.trim());
    if (publishMode === "scheduled") req.dtime = dtime.trim();
    return req;
  };

  const handleSaveDefaultConfig = async () => {
    setError("");
    setBusy(true);
    try {
      await explainerApi("bilibili/config", {
        method: "PUT",
        body: {
          tid: Number(tid || 231),
          copyright,
          source: source.trim(),
          submit: submitMode,
          line: line || "auto",
          publish_mode: publishMode,
          no_reprint: noReprint,
          include_chapters: includeChapters,
          dynamic_template: dynamicText.trim(),
          section_id: sectionId.trim() ? Number(sectionId.trim()) : null,
        },
      });
      notice("已保存为科普动画默认 B 站投稿参数");
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存默认配置失败");
    } finally {
      setBusy(false);
    }
  };

  const handleDryRun = async () => {
    setError("");
    setBusy(true);
    try {
      const res = await explainerApi<{ command?: string[] }>(
        `episodes/${encodeURIComponent(explainerCurrentId)}/bilibili/publish`,
        {
          method: "POST",
          body: { ...buildRequestPayload(), dry_run: true },
        },
      );
      setDryRunOut((res.command || []).join(" "));
    } catch (err) {
      setError(err instanceof Error ? err.message : "预演失败");
    } finally {
      setBusy(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!explainerCurrentId || busy) return;
    setError("");
    setBusy(true);
    try {
      const job = await explainerApi<ExplainerJob>(
        `episodes/${encodeURIComponent(explainerCurrentId)}/bilibili/publish`,
        {
          method: "POST",
          body: buildRequestPayload(),
        },
      );
      trackExplainerJob(job);
      setExplainerBiliOpen(false);
      notice(`已开始上传 ${explainerCurrentId}.mp4 到 B 站`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "投稿失败");
    } finally {
      setBusy(false);
    }
  };

  const dup = preview?.existing_receipt;
  const partitions = status?.partitions || [];
  const chaptersText = explainerDetail?.chapters_text || "";

  return (
    <SlideDrawer
      open={explainerBiliOpen}
      onClose={() => setExplainerBiliOpen(false)}
      title="投稿科普动画到 B 站"
      subtitle={`剧集 ${explainerCurrentId} · 自动附带 MP4、cover.jpg 与章节时间轴`}
      badge={
        <StatusPill
          tone={
            status?.ready
              ? "ready"
              : !status?.binary?.runnable
                ? "error"
                : "dirty"
          }
        >
          {status
            ? status.ready
              ? `已登录 B 站${status.cookies?.mid_masked ? ` ${status.cookies.mid_masked}` : ""}`
              : !status.binary?.runnable
                ? "未安装 biliup"
                : "需扫码登录"
            : "检测中…"}
        </StatusPill>
      }
      headerActions={
        <Button size="sm" variant="secondary" onClick={() => void loadPreview()}>
          <RefreshCw className="h-3.5 w-3.5" />
          重新检测
        </Button>
      }
      width="lg"
      footer={
        <>
          <Button
            size="sm"
            variant="secondary"
            disabled={!preview || busy}
            onClick={handleDryRun}
          >
            <Terminal className="h-3.5 w-3.5" />
            预演命令 (Dry Run)
          </Button>
          <div className="flex items-center gap-2">
            <Button variant="secondary" pill onClick={() => setExplainerBiliOpen(false)}>
              取消
            </Button>
            <Button
              variant="bili"
              pill
              disabled={!status?.ready || !preview || busy}
              onClick={handleSubmit}
            >
              <Upload className="h-3.5 w-3.5" />
              {busy ? "提交中…" : "确认投稿到 B 站"}
            </Button>
          </div>
        </>
      }
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {error && (
          <div className="rounded-[12px] border border-[var(--red)]/30 bg-[var(--red-soft)] px-3.5 py-2.5 text-[12.5px] text-[var(--red)]">
            {error}
          </div>
        )}

        {status && !status.ready && (
          <Subcard className="space-y-3 border-[var(--amber)]/35 bg-[var(--amber-soft)] p-4">
            <div className="text-[12.5px] text-[var(--ink)]">
              尚未检测到可用的 B 站投稿环境，可直接在下方安装或扫码登录：
            </div>
            <div className="flex flex-wrap gap-2">
              {!status.binary?.runnable && (
                <Button size="sm" variant="primary" disabled={busy} onClick={handleInstall}>
                  <Download className="h-3.5 w-3.5" />
                  一键安装 biliup
                </Button>
              )}
              {status.binary?.runnable && (
                <Button size="sm" variant="bili" onClick={handleStartQr}>
                  <QrCode className="h-3.5 w-3.5" />
                  浏览器内扫码登录
                </Button>
              )}
            </div>
            {qrOpen && (
              <div className="flex flex-col items-center gap-2 rounded-[12px] border border-[var(--edge)] bg-[var(--surface)] p-4 text-center">
                {qrUrl && (
                  <img
                    src={qrUrl}
                    alt="B 站登录二维码"
                    className="h-44 w-44 rounded-[10px] border border-[var(--edge)] bg-white p-1.5"
                  />
                )}
                <p className="text-[12px] text-[var(--ink)]">{qrMsg}</p>
                <Button size="sm" variant="secondary" onClick={handleCancelQr}>
                  取消扫码
                </Button>
              </div>
            )}
          </Subcard>
        )}

        {dup && (
          <Subcard className="border-[var(--amber)]/40 bg-[var(--amber-soft)] p-3.5">
            <div className="flex items-start gap-2 text-[12.5px]">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--amber)]" />
              <div className="space-y-1.5">
                <div>
                  当前成片版本已投稿至 B 站（{dup.bvid || dup.aid || "已有回执"} ·{" "}
                  {dup.published_at || ""}）。重新渲染视频后会自动解除拦截。
                </div>
                <label className="inline-flex cursor-pointer items-center gap-2 font-semibold">
                  <input
                    type="checkbox"
                    checked={forceDup}
                    onChange={(e) => setForceDup(e.target.checked)}
                    className="h-4 w-4 accent-[var(--bili)]"
                  />
                  <span>确认重复投稿此成片</span>
                </label>
              </div>
            </div>
          </Subcard>
        )}

        <Field
          label={
            <span className="flex justify-between">
              <span>视频标题</span>
              <span className="font-mono tabular-nums">{Array.from(title).length} / 80</span>
            </span>
          }
        >
          <input
            required
            maxLength={80}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            className="apple-input w-full"
          />
        </Field>

        <Field
          label={
            <span className="flex justify-between">
              <span>视频简介正文</span>
              <span className="font-mono tabular-nums">{Array.from(desc).length} / 2000</span>
            </span>
          }
        >
          <textarea
            rows={4}
            maxLength={2000}
            value={desc}
            onChange={(e) => setDesc(e.target.value)}
            className="apple-input w-full resize-y"
          />
        </Field>

        <div className="flex items-center justify-between rounded-[12px] border border-[var(--edge)] bg-[var(--surface-sub)] px-3.5 py-2.5">
          <div>
            <div className="text-[13px] font-semibold text-[var(--ink)]">
              自动附带 B 站章节时间轴
            </div>
            <div className="text-[11.5px] text-[var(--muted)]">
              {chaptersText ? "将在投稿简介末尾自动追加 00:00 章节看点" : "暂无时间轴章节"}
            </div>
          </div>
          <Switch checked={includeChapters} onChange={setIncludeChapters} />
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="话题标签（逗号分隔，最多 10 个）">
            <input
              value={tags}
              onChange={(e) => setTags(e.target.value)}
              className="apple-input w-full"
            />
          </Field>

          <Field label="投稿分区（推荐 231 计算机 / 201 科普）">
            <div className="flex gap-2">
              <select
                value={
                  partitions.some((p) => String(p.tid) === tid) ? tid : "custom"
                }
                onChange={(e) => {
                  if (e.target.value !== "custom") setTid(e.target.value);
                }}
                className="apple-input flex-1"
              >
                {partitions.map((p) => (
                  <option key={p.tid} value={String(p.tid)}>
                    {p.label} ({p.tid})
                  </option>
                ))}
                <option value="custom">自定义分区 ID…</option>
              </select>
              <input
                type="number"
                min={1}
                value={tid}
                onChange={(e) => setTid(e.target.value)}
                className="apple-input w-20 font-mono tabular-nums"
              />
            </div>
          </Field>
        </div>

        <Field label="发布可见性">
          <SegmentedControl
            value={publishMode}
            onChange={setPublishMode}
            options={[
              { value: "only_self", label: "仅自己可见" },
              { value: "scheduled", label: "定时发布" },
              { value: "public", label: "立即公开" },
            ]}
          />
        </Field>

        {publishMode === "scheduled" && (
          <Field label="定时发布时间（须晚于当前 ≥ 4 小时）">
            <input
              type="datetime-local"
              value={dtime}
              onChange={(e) => setDtime(e.target.value)}
              className="apple-input w-full sm:w-72"
            />
          </Field>
        )}

        <Field label="空间动态文案（可选）">
          <input
            maxLength={233}
            value={dynamicText}
            onChange={(e) => setDynamicText(e.target.value)}
            placeholder="留空则不自定义动态正文"
            className="apple-input w-full"
          />
        </Field>

        <div className="rounded-[12px] border border-[var(--edge)]">
          <button
            type="button"
            onClick={() => setAdvOpen((v) => !v)}
            className="flex w-full items-center justify-between px-3.5 py-2.5 text-[12.5px] font-semibold text-[var(--ink)] hover:bg-[var(--surface-hover)]"
          >
            <span>高级参数（版权、线路、合集归档、保存为默认）</span>
            <ChevronDown
              className={cn("h-4 w-4 text-[var(--muted)] transition", advOpen && "rotate-180")}
            />
          </button>

          {advOpen && (
            <div className="space-y-3 border-t border-[var(--edge)] p-3.5">
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="稿件类型">
                  <select
                    value={String(copyright)}
                    onChange={(e) => setCopyright(Number(e.target.value) === 2 ? 2 : 1)}
                    className="apple-input w-full"
                  >
                    <option value="1">1 · 自制原创</option>
                    <option value="2">2 · 转载</option>
                  </select>
                </Field>

                {copyright === 2 && (
                  <Field label="转载来源">
                    <input
                      value={source}
                      onChange={(e) => setSource(e.target.value)}
                      className="apple-input w-full"
                    />
                  </Field>
                )}

                <Field label="上传线路">
                  <select
                    value={line}
                    onChange={(e) => setLine(e.target.value)}
                    className="apple-input w-full"
                  >
                    {(status?.lines || ["auto", "bda2", "bldsa", "tx"]).map((l) => (
                      <option key={l} value={l}>
                        {BILI_LINE_LABELS[l] || l}
                      </option>
                    ))}
                  </select>
                </Field>

                <Field label="投稿接口">
                  <select
                    value={submitMode}
                    onChange={(e) =>
                      setSubmitMode(e.target.value as "web" | "app" | "b-cut-android")
                    }
                    className="apple-input w-full"
                  >
                    <option value="web">web</option>
                    <option value="app">app</option>
                    <option value="b-cut-android">b-cut-android</option>
                  </select>
                </Field>
              </div>

              <Field label="加入 B 站合集">
                <div className="flex flex-wrap gap-2">
                  <select
                    value={sectionId}
                    onChange={(e) => setSectionId(e.target.value)}
                    className="apple-input flex-1"
                  >
                    <option value="">不加入合集</option>
                    {seasons.map((s) => (
                      <option key={s.section_id} value={String(s.section_id)}>
                        {s.label || `${s.season_name} / ${s.section_name} (${s.section_id})`}
                      </option>
                    ))}
                  </select>
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={loadingSeasons || !status?.ready}
                    onClick={handleLoadSeasons}
                  >
                    {loadingSeasons ? "读取中…" : "读取合集"}
                  </Button>
                </div>
              </Field>

              <div className="flex items-center justify-between">
                <span className="text-[12.5px] font-medium text-[var(--ink)]">
                  声明未经授权禁止转载
                </span>
                <Switch checked={noReprint} onChange={setNoReprint} />
              </div>

              <div className="flex justify-end">
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={busy}
                  onClick={handleSaveDefaultConfig}
                >
                  保存为默认参数
                </Button>
              </div>
            </div>
          )}
        </div>

        {history.length > 0 && (
          <Subcard className="space-y-1.5 p-3">
            <div className="text-[11.5px] font-semibold text-[var(--muted)]">
              本剧集历史投稿记录（{history.length}）
            </div>
            {history.map((h, i) => (
              <div key={i} className="flex items-center justify-between gap-2 text-[12px]">
                <span className="truncate">
                  {h.url ? (
                    <a
                      href={h.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 font-mono text-[var(--accent-text)] hover:underline"
                    >
                      {h.bvid || h.aid}
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  ) : (
                    h.bvid || "已提交"
                  )}{" "}
                  · {h.title || ""}
                </span>
                <span className="shrink-0 text-[11px] text-[var(--muted)] tabular-nums">
                  {h.published_at || ""}
                </span>
              </div>
            ))}
          </Subcard>
        )}

        {dryRunOut && (
          <pre className="max-h-40 overflow-auto whitespace-pre-wrap rounded-[10px] bg-[var(--log-bg)] p-3 font-mono text-[11px] text-[var(--log-ink)]">
            {dryRunOut}
          </pre>
        )}
      </form>
    </SlideDrawer>
  );
}
