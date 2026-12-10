import React, { useEffect, useState } from "react";
import {
  ChevronDown,
  Copy,
  Download,
  ExternalLink,
  Film,
  Maximize2,
} from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { rootApi } from "../../lib/api";
import { cn, copyToClipboard, formatPadTwo } from "../../lib/format";
import type { BilibiliStatus } from "../../lib/types";
import { Button, Card, StatusPill } from "../ui/Primitives";

const STAGE_NAMES: Record<string, string> = {
  queued: "任务排队中",
  llm: "大模型编排脚本",
  check: "脚本预检",
  tts: "合成配音与时间轴",
  align: "强制对齐校准词级时间轴",
  mix: "立体声母带与 BGM 混音",
  remotion_bundle: "打包 Remotion 工程",
  remotion_render: "渲染分镜动画帧",
  verify_frames: "校验导出视频帧",
  cover: "生成 16:9 封面静帧",
  bili_upload: "上传视频到 B 站",
  bili_submit: "提交稿件信息",
  done: "已完成",
  failed: "执行失败",
};

function cleanChapterLabel(chapter: string): string {
  return String(chapter || "")
    .replace(/^\s*0?\d+\s*[·.\-、:：]\s*/, "")
    .trim();
}

export function ExplainerStage({
  videoRef,
}: {
  videoRef: React.RefObject<HTMLVideoElement | null>;
}) {
  const {
    explainerDetail,
    explainerScript,
    explainerActiveJob,
    setLightbox,
    notice,
  } = useStudio();

  const [mediaMode, setMediaMode] = useState<string>("final");
  const [biliStatus, setBiliStatus] = useState<BilibiliStatus | null>(null);
  const [showMetaText, setShowMetaText] = useState(false);
  const [showJobLogs, setShowJobLogs] = useState(true);

  const summary = explainerDetail?.episode;
  const assets = summary?.assets;
  const chapters = explainerDetail?.chapters_text || "";
  const srt = explainerDetail?.srt_text || "";
  const previews = assets?.previews || [];
  const frames = assets?.preview_frames || [];
  const latestBili = assets?.latest_bilibili || null;
  const timeline = explainerDetail?.timeline;
  const fps = Number(timeline?.fps || explainerScript?.fps || 30);
  const tlMap = new Map((timeline?.scenes || []).map((s) => [s.id, s]));

  useEffect(() => {
    setMediaMode("final");
  }, [summary?.episode_id]);

  useEffect(() => {
    void rootApi<BilibiliStatus>("bilibili/status")
      .then(setBiliStatus)
      .catch(() => {});
  }, [summary?.episode_id]);

  let activeMode = mediaMode;
  if (activeMode === "cover" && !assets?.cover_url) activeMode = "final";
  if (activeMode === "frames" && !frames.length) activeMode = "final";

  let activeVideoUrl = assets?.video_url || "";
  if (activeMode.startsWith("preview:")) {
    const sid = activeMode.slice("preview:".length);
    const hit = previews.find((p) => p.scene_id === sid);
    if (hit) activeVideoUrl = hit.url;
  } else if (!activeVideoUrl && previews.length && activeMode === "final") {
    activeVideoUrl = previews[0].url;
  }

  const showLiveJobCard =
    explainerActiveJob &&
    (explainerActiveJob.state === "running" ||
      explainerActiveJob.state === "queued" ||
      explainerActiveJob.state === "failed");

  return (
    <aside className="min-w-0 space-y-3 lg:sticky lg:top-5">
      {/* Active or Failed Job Strip */}
      {showLiveJobCard && explainerActiveJob && (
        <Card className="space-y-2 p-3.5">
          <div className="flex items-center justify-between gap-2">
            <div>
              <div className="text-[13px] font-bold text-[var(--ink)]">
                {STAGE_NAMES[explainerActiveJob.progress?.stage || explainerActiveJob.state] ||
                  "后台执行中"}
              </div>
              {explainerActiveJob.progress?.total && explainerActiveJob.progress.total > 1 ? (
                <div className="font-mono text-[11px] text-[var(--muted)] tabular-nums">
                  进度 {explainerActiveJob.progress.current || 0} /{" "}
                  {explainerActiveJob.progress.total}
                </div>
              ) : null}
            </div>
            <div className="flex items-center gap-1.5">
              <StatusPill
                tone={explainerActiveJob.state === "failed" ? "error" : "working"}
              >
                {explainerActiveJob.state === "failed" ? "失败" : "运行中"}
              </StatusPill>
              <Button size="sm" variant="ghost" onClick={() => setShowJobLogs((v) => !v)}>
                日志
                <ChevronDown className={cn("h-3.5 w-3.5", showJobLogs && "rotate-180")} />
              </Button>
            </div>
          </div>
          {explainerActiveJob.error && (
            <p className="text-[12px] text-[var(--red)]">{explainerActiveJob.error}</p>
          )}
          {showJobLogs && explainerActiveJob.logs && explainerActiveJob.logs.length > 0 && (
            <pre className="max-h-36 overflow-auto whitespace-pre-wrap rounded-[10px] bg-[var(--log-bg)] p-2.5 font-mono text-[11px] leading-relaxed text-[var(--log-ink)]">
              {explainerActiveJob.logs.slice(-24).join("\n")}
            </pre>
          )}
        </Card>
      )}

      {/* Hero Stage Preview Card */}
      <Card className="space-y-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1">
            <button
              type="button"
              onClick={() => setMediaMode("final")}
              className={cn(
                "rounded-full px-2.5 py-0.5 text-[11.5px] font-semibold transition",
                activeMode === "final"
                  ? "bg-[var(--accent)] text-white"
                  : "bg-[var(--surface-sub)] text-[var(--muted)] hover:text-[var(--ink)]",
              )}
            >
              成片
            </button>
            {assets?.cover_url && (
              <button
                type="button"
                onClick={() => setMediaMode("cover")}
                className={cn(
                  "rounded-full px-2.5 py-0.5 text-[11.5px] font-semibold transition",
                  activeMode === "cover"
                    ? "bg-[var(--accent)] text-white"
                    : "bg-[var(--surface-sub)] text-[var(--muted)] hover:text-[var(--ink)]",
                )}
              >
                封面
              </button>
            )}
            {frames.length > 0 && (
              <button
                type="button"
                onClick={() => setMediaMode("frames")}
                className={cn(
                  "rounded-full px-2.5 py-0.5 text-[11.5px] font-semibold transition",
                  activeMode === "frames"
                    ? "bg-[var(--accent)] text-white"
                    : "bg-[var(--surface-sub)] text-[var(--muted)] hover:text-[var(--ink)]",
                )}
              >
                关键帧 ({frames.length})
              </button>
            )}
          </div>

          <span className="font-mono text-[11px] text-[var(--muted)] tabular-nums">
            {[
              "1080p",
              summary?.duration_sec ? `${summary.duration_sec}s` : "",
              assets?.video_size_mb ? `${assets.video_size_mb} MB` : "",
            ]
              .filter(Boolean)
              .join(" · ")}
          </span>
        </div>

        {/* Individual scene preview pills when present */}
        {previews.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {previews.map((p) => {
              const key = `preview:${p.scene_id}`;
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => setMediaMode(key)}
                  className={cn(
                    "rounded-full px-2 py-0.5 text-[10.5px] font-medium transition",
                    activeMode === key
                      ? "bg-[var(--accent)] text-white"
                      : "bg-[var(--surface-sub)] text-[var(--muted)] hover:text-[var(--ink)]",
                  )}
                >
                  预览 {p.scene_id}
                </button>
              );
            })}
          </div>
        )}

        {/* 16:9 Stage Surface */}
        {activeMode === "cover" && assets?.cover_url ? (
          <button
            type="button"
            onClick={() =>
              setLightbox({
                url: assets.cover_url!,
                title: `EP${summary?.episode_number || ""} 科普封面`,
              })
            }
            className="group relative block aspect-video w-full overflow-hidden rounded-[12px] border border-[var(--edge)] bg-black"
          >
            <img
              src={assets.cover_url}
              alt="科普动画封面"
              className="h-full w-full object-cover"
            />
            <span className="absolute right-2 bottom-2 inline-flex items-center gap-1 rounded-full bg-black/60 px-2.5 py-1 text-[11px] font-semibold text-white opacity-0 transition group-hover:opacity-100">
              <Maximize2 className="h-3 w-3" />
              放大
            </span>
          </button>
        ) : activeMode === "frames" && frames.length > 0 ? (
          <div className="grid grid-cols-3 gap-2">
            {frames.map((f) => (
              <button
                key={f.filename}
                type="button"
                onClick={() =>
                  setLightbox({ url: f.url, title: `关键帧 · ${f.filename}` })
                }
                className="overflow-hidden rounded-[8px] border border-[var(--edge)] bg-black hover:ring-2 hover:ring-[var(--accent)]"
              >
                <img
                  src={f.url}
                  alt={f.filename}
                  className="aspect-video w-full object-cover"
                />
              </button>
            ))}
          </div>
        ) : activeVideoUrl ? (
          <div className="aspect-video overflow-hidden rounded-[12px] bg-black">
            <video
              ref={videoRef}
              key={activeVideoUrl}
              src={activeVideoUrl}
              controls
              playsInline
              className="h-full w-full object-contain"
            />
          </div>
        ) : (
          <div className="flex aspect-video flex-col items-center justify-center rounded-[12px] border border-dashed border-[var(--edge-strong)] bg-[var(--surface-sub)] text-center">
            <Film className="mb-2 h-8 w-8 text-[var(--muted)] opacity-60" />
            <span className="text-[12.5px] font-medium text-[var(--muted)]">
              尚无成片，可在下方输入主题一键生成
            </span>
          </div>
        )}

        {/* Integrated Interactive Chapter Scrubber directly below video */}
        {explainerScript && explainerScript.scenes.length > 0 && (
          <div className="flex w-full min-w-0 gap-1" aria-label="分镜时间轴">
            {explainerScript.scenes.map((sc, idx) => {
              const tls = tlMap.get(sc.id);
              const weight = tls ? Math.max(1, tls.duration_frames) : 1;
              const durSec = tls ? `${(tls.duration_frames / fps).toFixed(1)}s` : "";
              const seekSec = tls ? tls.start_frame / fps : null;
              const label = cleanChapterLabel(sc.chapter) || sc.title || sc.id;
              return (
                <button
                  key={sc.id}
                  type="button"
                  style={{ flex: weight }}
                  onClick={() => {
                    if (seekSec !== null && videoRef.current) {
                      setMediaMode("final");
                      videoRef.current.currentTime = seekSec;
                      void videoRef.current.play().catch(() => {});
                    }
                    document
                      .getElementById(`exp-outline-scene-${sc.id}`)
                      ?.scrollIntoView({ behavior: "smooth", block: "nearest" });
                  }}
                  title={`${formatPadTwo(idx + 1)} · ${label}${durSec ? ` (${durSec})` : ""}`}
                  className="min-w-0 rounded-[8px] border border-[var(--edge)] bg-[var(--surface-sub)] px-2 py-1.5 text-left transition hover:border-[var(--accent)] hover:bg-[var(--accent-soft)]"
                >
                  <div className="flex items-center justify-between gap-1 font-mono text-[10.5px] font-semibold text-[var(--muted)] tabular-nums">
                    <span>{formatPadTwo(idx + 1)}</span>
                    {durSec && <span>{durSec}</span>}
                  </div>
                  <div className="truncate text-[11px] font-medium text-[var(--ink-2)]">
                    {label}
                  </div>
                </button>
              );
            })}
          </div>
        )}

        {/* Compact Export Actions */}
        {(assets?.video_url ||
          assets?.cover_url ||
          assets?.master_audio_url ||
          assets?.srt_url) && (
          <div className="flex flex-wrap items-center gap-1.5">
            {assets.video_url && (
              <a
                href={assets.video_url}
                download
                className="inline-flex h-7 items-center gap-1 rounded-full bg-[var(--surface-sub)] px-3 text-[11.5px] font-semibold text-[var(--ink)] ring-1 ring-[var(--edge-strong)] hover:bg-[var(--surface-hover)]"
              >
                <Download className="h-3 w-3" />
                下载 MP4
              </a>
            )}
            {assets.cover_url && (
              <a
                href={assets.cover_url}
                download
                className="rounded-full px-2 py-1 text-[11.5px] font-medium text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]"
              >
                封面 JPG
              </a>
            )}
            {assets.srt_url && (
              <a
                href={assets.srt_url}
                download
                className="rounded-full px-2 py-1 text-[11.5px] font-medium text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]"
              >
                字幕 SRT
              </a>
            )}
            {assets.master_audio_url && (
              <a
                href={assets.master_audio_url}
                download
                className="rounded-full px-2 py-1 text-[11.5px] font-medium text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]"
              >
                音轨 WAV
              </a>
            )}
            {chapters && (
              <button
                type="button"
                onClick={async () => {
                  await copyToClipboard(chapters);
                  notice("已复制 B 站章节时间戳");
                }}
                className="ml-auto inline-flex items-center gap-1 rounded-full px-2 py-1 text-[11.5px] font-medium text-[var(--muted)] hover:bg-[var(--surface-hover)] hover:text-[var(--ink)]"
              >
                <Copy className="h-3 w-3" />
                复制章节
              </button>
            )}
          </div>
        )}

        {/* Quiet Single-Line Bilibili Status & Collapsible Transcript/Chapters */}
        <div className="space-y-2 border-t border-[var(--edge)] pt-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11.5px]">
            <div className="flex min-w-0 items-center gap-2 text-[var(--muted)]">
              <span
                className={cn(
                  "h-1.5 w-1.5 shrink-0 rounded-full",
                  biliStatus?.ready ? "bg-[var(--green-dot)]" : "bg-[var(--amber-dot)]",
                )}
              />
              <span className="truncate">
                {biliStatus
                  ? biliStatus.ready
                    ? `B 站已登录${biliStatus.cookies?.mid_masked ? ` (${biliStatus.cookies.mid_masked})` : ""}`
                    : !biliStatus.binary?.runnable
                      ? "未安装 biliup"
                      : "B 站需扫码登录"
                  : "检测投稿环境…"}
              </span>
              {latestBili && (
                <>
                  <span>·</span>
                  {latestBili.url ? (
                    <a
                      href={latestBili.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-0.5 font-mono font-semibold text-[var(--accent-text)] hover:underline"
                    >
                      {latestBili.bvid || latestBili.aid || "已投稿"}
                      <ExternalLink className="h-3 w-3" />
                    </a>
                  ) : (
                    <span className="font-mono">{latestBili.bvid}</span>
                  )}
                </>
              )}
            </div>

            {(chapters || srt) && (
              <button
                type="button"
                onClick={() => setShowMetaText((v) => !v)}
                className="inline-flex items-center gap-1 font-medium text-[var(--muted)] hover:text-[var(--ink)]"
              >
                <span>{showMetaText ? "收起章节与字幕" : "章节与字幕"}</span>
                <ChevronDown
                  className={cn("h-3 w-3 transition", showMetaText && "rotate-180")}
                />
              </button>
            )}
          </div>

          {showMetaText && (chapters || srt) && (
            <div className="space-y-2">
              {chapters && (
                <textarea
                  readOnly
                  rows={3}
                  value={chapters}
                  className="apple-input w-full font-mono text-[11px]"
                />
              )}
              {srt && (
                <textarea
                  readOnly
                  rows={4}
                  value={srt}
                  className="apple-input w-full font-mono text-[11px]"
                />
              )}
            </div>
          )}
        </div>
      </Card>
    </aside>
  );
}
