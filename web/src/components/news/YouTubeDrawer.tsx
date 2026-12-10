import React, { useCallback, useEffect, useState } from "react";
import { ExternalLink, RefreshCw, Unlink, Upload } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { newsApi } from "../../lib/api";
import type { YouTubePreview, YouTubeStatus } from "../../lib/types";
import { Button, SlideDrawer, StatusPill, Subcard } from "../ui/Primitives";

export function YouTubeDrawer() {
  const {
    youtubeDrawerOpen,
    setYoutubeDrawerOpen,
    currentChannel,
    activeChannel,
    edition,
    launchNewsJob,
    confirm,
    notice,
  } = useStudio();

  const [auth, setAuth] = useState<YouTubeStatus | null>(null);
  const [preview, setPreview] = useState<YouTubePreview | null>(null);
  const [authUrl, setAuthUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const film = edition?.deliveries?.youtube?.film || null;

  const refreshAuth = useCallback(async () => {
    const st = await newsApi<YouTubeStatus>("youtube/status", currentChannel);
    setAuth(st);
    return st;
  }, [currentChannel]);

  useEffect(() => {
    if (!youtubeDrawerOpen || !edition || !film) return;
    setError("");
    setAuthUrl("");
    let cancelled = false;
    (async () => {
      try {
        const [st, pv] = await Promise.all([
          newsApi<YouTubeStatus>("youtube/status", currentChannel),
          newsApi<YouTubePreview>(
            `youtube/preview/${edition.id}?version=${encodeURIComponent(film.version || "")}`,
            currentChannel,
          ),
        ]);
        if (cancelled) return;
        setAuth(st);
        setPreview(pv);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "加载 YouTube 发布信息失败");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [currentChannel, edition, film, youtubeDrawerOpen]);

  useEffect(() => {
    if (!youtubeDrawerOpen || !authUrl) return;
    const onFocus = () => {
      void refreshAuth().catch(() => {});
    };
    window.addEventListener("focus", onFocus);
    return () => window.removeEventListener("focus", onFocus);
  }, [authUrl, refreshAuth, youtubeDrawerOpen]);

  const handleConnect = async () => {
    if (busy) return;
    const tab = window.open("about:blank", "_blank");
    if (tab) tab.opener = null;
    setBusy(true);
    setError("");
    try {
      const res = await newsApi<{ url: string }>("youtube/oauth/start", currentChannel, {
        method: "POST",
      });
      setAuthUrl(res.url);
      if (tab && !tab.closed) tab.location.replace(res.url);
    } catch (err) {
      if (tab && !tab.closed) tab.close();
      setError(err instanceof Error ? err.message : "启动 OAuth 授权失败");
    } finally {
      setBusy(false);
    }
  };

  const handleDisconnect = async () => {
    const ok = await confirm({
      title: "断开 YouTube 连接？",
      description: "已上传的视频不会被删除。下次上传时，需要重新授权 Google 账号。",
      confirmLabel: "断开连接",
      destructive: true,
    });
    if (!ok) return;
    setBusy(true);
    try {
      const st = await newsApi<YouTubeStatus>("youtube/oauth/disconnect", currentChannel, {
        method: "POST",
      });
      setAuth(st);
      setAuthUrl("");
      notice("已断开 YouTube 授权");
    } catch (err) {
      setError(err instanceof Error ? err.message : "断开授权失败");
    } finally {
      setBusy(false);
    }
  };

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!edition || !film || !preview || !auth?.connected || busy) return;
    setBusy(true);
    setError("");
    try {
      await launchNewsJob({
        kind: "publish_youtube",
        edition: edition.id,
        version: film.version,
        publish: { preview_key: preview.preview_key },
      });
      setYoutubeDrawerOpen(false);
      notice("已提交 YouTube 私享上传任务");
    } catch (err) {
      setError(err instanceof Error ? err.message : "上传失败");
    } finally {
      setBusy(false);
    }
  };

  const connected = Boolean(auth?.connected);

  return (
    <SlideDrawer
      open={youtubeDrawerOpen}
      onClose={() => setYoutubeDrawerOpen(false)}
      title="上传到 YouTube"
      subtitle={`${activeChannel.label}${edition ? ` · ${edition.date}` : ""} · 以私享模式上传`}
      badge={
        <StatusPill tone={connected ? "ready" : "dirty"}>
          {auth ? (connected ? "已授权" : auth.configured ? "未连接" : "未配置密钥") : "检测中…"}
        </StatusPill>
      }
      headerActions={
        <Button
          size="sm"
          variant="secondary"
          onClick={() => refreshAuth().catch((e) => setError(e.message))}
        >
          <RefreshCw className="h-3.5 w-3.5" />
          刷新状态
        </Button>
      }
      width="md"
      footer={
        <>
          <Button variant="secondary" pill onClick={() => setYoutubeDrawerOpen(false)}>
            取消
          </Button>
          <Button
            variant="primary"
            pill
            disabled={!connected || !preview || busy}
            onClick={handleUpload}
          >
            <Upload className="h-3.5 w-3.5" />
            {busy ? "提交中…" : "以私享模式上传 YouTube"}
          </Button>
        </>
      }
    >
      <form onSubmit={handleUpload} className="space-y-4">
        {error && (
          <div className="rounded-[12px] border border-[var(--red)]/30 bg-[var(--red-soft)] px-3.5 py-2.5 text-[12.5px] font-medium text-[var(--red)]">
            {error}
          </div>
        )}

        <Subcard className="space-y-3 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-[13px] font-bold text-[var(--ink)]">Google 账号授权</div>
              <p className="text-[12px] text-[var(--muted)]">
                {auth?.message ||
                  (connected
                    ? "已完成 YouTube Data API v3 授权，可直接提交上传。"
                    : "点击授权后将在新标签页打开 Google 登录授权。")}
              </p>
            </div>
            <div className="flex items-center gap-2">
              {!connected ? (
                <Button size="sm" variant="primary" disabled={busy} onClick={handleConnect}>
                  授权连接 YouTube
                </Button>
              ) : (
                <Button size="sm" variant="ghost" disabled={busy} onClick={handleDisconnect}>
                  <Unlink className="h-3.5 w-3.5" />
                  断开连接
                </Button>
              )}
            </div>
          </div>

          {authUrl && !connected && (
            <div className="flex items-center justify-between rounded-[10px] border border-[var(--edge)] bg-[var(--surface)] px-3 py-2 text-[12px]">
              <span className="text-[var(--muted)]">如未自动跳转，可手动打开授权页：</span>
              <a
                href={authUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-semibold text-[var(--accent-text)] hover:underline"
              >
                打开授权页
                <ExternalLink className="h-3 w-3" />
              </a>
            </div>
          )}
        </Subcard>

        {preview && (
          <Subcard className="space-y-3 p-4">
            <div className="flex items-center justify-between">
              <span className="text-[13px] font-bold text-[var(--ink)]">上传元数据预览</span>
              <StatusPill tone={preview.has_cover ? "ready" : "neutral"}>
                {preview.has_cover ? "含定制封面" : "无独立封面"}
              </StatusPill>
            </div>
            <div>
              <div className="text-[11.5px] font-semibold text-[var(--muted)]">标题</div>
              <div className="mt-0.5 text-[13.5px] font-semibold text-[var(--ink)]">
                {preview.snippet.title}
              </div>
            </div>
            <div>
              <div className="text-[11.5px] font-semibold text-[var(--muted)]">简介正文</div>
              <pre className="mt-1 max-h-48 overflow-y-auto whitespace-pre-wrap rounded-[10px] border border-[var(--edge)] bg-[var(--surface)] p-3 font-sans text-[12px] leading-relaxed text-[var(--ink-2)]">
                {preview.snippet.description}
              </pre>
            </div>
            {preview.snippet.tags && preview.snippet.tags.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {preview.snippet.tags.map((tag) => (
                  <span
                    key={tag}
                    className="rounded-full border border-[var(--edge)] bg-[var(--surface)] px-2.5 py-0.5 text-[11px] text-[var(--muted)]"
                  >
                    #{tag}
                  </span>
                ))}
              </div>
            )}
          </Subcard>
        )}
      </form>
    </SlideDrawer>
  );
}
