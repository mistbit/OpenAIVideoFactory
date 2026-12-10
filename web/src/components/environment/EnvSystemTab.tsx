import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  CalendarClock,
  Copy,
  Download,
  ExternalLink,
  HardDrive,
  LogOut,
  QrCode,
  RefreshCw,
  Settings,
  Trash2,
  UserCheck,
  Youtube,
} from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { newsApi, rootApi } from "../../lib/api";
import { copyToClipboard } from "../../lib/format";
import type {
  BilibiliStatus,
  DiskSummary,
  RuntimeSettings,
  ScheduleListResponse,
  YouTubeStatus,
} from "../../lib/types";
import { Button, Card, Field, StatusPill, Subcard } from "../ui/Primitives";
import type { RuntimeDraft } from "./types";

export function EnvSystemTab({
  rt,
  draft,
  setDraft,
}: {
  rt: RuntimeSettings;
  draft: RuntimeDraft;
  setDraft: React.Dispatch<React.SetStateAction<RuntimeDraft | null>>;
}) {
  const { currentChannel, activeChannel, refreshEnvCards, confirm, notice } =
    useStudio();

  // Bilibili & YouTube account state
  const [bili, setBili] = useState<BilibiliStatus | null>(null);
  const [ytStatus, setYtStatus] = useState<YouTubeStatus | null>(null);
  const [ytBusy, setYtBusy] = useState(false);
  const [qrOpen, setQrOpen] = useState(false);
  const [qrUrl, setQrUrl] = useState("");
  const [qrMsg, setQrMsg] = useState("");
  const [biliBusy, setBiliBusy] = useState(false);
  const qrTimerRef = useRef<number | null>(null);

  // Schedule state
  const [schedules, setSchedules] = useState<ScheduleListResponse | null>(null);
  const [schedTimes, setSchedTimes] = useState<Record<string, string>>({});
  const [schedModes, setSchedModes] = useState<Record<string, "prepare" | "daily">>({});

  // Disk & Cleanup state
  const [disk, setDisk] = useState<DiskSummary | null>(null);
  const [cleaning, setCleaning] = useState(false);

  const stopQr = useCallback(() => {
    if (qrTimerRef.current !== null) {
      window.clearTimeout(qrTimerRef.current);
      qrTimerRef.current = null;
    }
  }, []);

  const loadSystemWidgets = useCallback(async () => {
    const [bRes, yRes, sRes, dRes] = await Promise.allSettled([
      rootApi<BilibiliStatus>("bilibili/status"),
      rootApi<YouTubeStatus>("youtube/status"),
      rootApi<ScheduleListResponse>("maintenance/schedule"),
      newsApi<DiskSummary>("maintenance/disk", currentChannel),
    ]);
    if (bRes.status === "fulfilled") setBili(bRes.value);
    if (yRes.status === "fulfilled") setYtStatus(yRes.value);
    if (sRes.status === "fulfilled") {
      setSchedules(sRes.value);
      const tMap: Record<string, string> = {};
      const mMap: Record<string, "prepare" | "daily"> = {};
      for (const item of sRes.value.items || []) {
        tMap[item.channel] = item.time || "09:30";
        mMap[item.channel] = item.mode || "prepare";
      }
      setSchedTimes(tMap);
      setSchedModes(mMap);
    }
    if (dRes.status === "fulfilled") setDisk(dRes.value);
  }, [currentChannel]);

  useEffect(() => {
    void loadSystemWidgets();
    return () => stopQr();
  }, [loadSystemWidgets, stopQr]);

  const handleStartQr = async () => {
    stopQr();
    setQrOpen(true);
    setQrUrl("");
    setQrMsg("正在向 B 站请求登录二维码…");
    try {
      const started = await rootApi<{ qr_data_url: string; message?: string }>(
        "bilibili/login/start",
        { method: "POST" },
      );
      setQrUrl(started.qr_data_url);
      setQrMsg(started.message || "请使用手机 B 站 App 扫码确认");
      const poll = async () => {
        try {
          const res = await rootApi<{
            state: string;
            status?: BilibiliStatus;
            message?: string;
          }>("bilibili/login/status");
          if (res.state === "waiting") {
            qrTimerRef.current = window.setTimeout(poll, 1500);
            return;
          }
          stopQr();
          if (res.status) setBili(res.status);
          if (res.state === "done") {
            setQrOpen(false);
            await refreshEnvCards();
            notice("B 站扫码登录成功");
          } else {
            setQrUrl("");
            setQrMsg(res.message || "扫码未完成，请重试");
          }
        } catch (err) {
          stopQr();
          setQrMsg(err instanceof Error ? err.message : "检测扫码失败");
        }
      };
      qrTimerRef.current = window.setTimeout(poll, 1500);
    } catch (err) {
      setQrOpen(false);
      notice(err instanceof Error ? err.message : "获取二维码失败");
    }
  };

  const handleCancelQr = async () => {
    stopQr();
    setQrOpen(false);
    try {
      const res = await rootApi<{ status?: BilibiliStatus }>("bilibili/login/cancel", {
        method: "POST",
      });
      if (res.status) setBili(res.status);
    } catch {
      // ignore
    }
  };

  const handleInstallBiliup = async () => {
    setBiliBusy(true);
    try {
      const res = await rootApi<{ status: BilibiliStatus }>("bilibili/install", {
        method: "POST",
      });
      setBili(res.status);
      await refreshEnvCards();
      notice("biliup 安装完成");
    } catch (err) {
      notice(err instanceof Error ? err.message : "安装 biliup 失败");
    } finally {
      setBiliBusy(false);
    }
  };

  const handleRenewBili = async () => {
    setBiliBusy(true);
    try {
      const res = await rootApi<{ ok: boolean; status: BilibiliStatus; message?: string }>(
        "bilibili/renew",
        { method: "POST" },
      );
      if (res.status) setBili(res.status);
      await refreshEnvCards();
      notice(res.message || (res.ok ? "B 站登录态有效" : "登录态刷新失败"));
    } finally {
      setBiliBusy(false);
    }
  };

  const handleLogoutBili = async () => {
    const ok = await confirm({
      title: "确认退出 B 站登录？",
      description: `将清除保存在本地 ${bili?.cookies?.path || ".cache/bilibili/cookies.json"} 的投稿凭据。`,
      confirmLabel: "退出登录",
      destructive: true,
    });
    if (!ok) return;
    setBiliBusy(true);
    try {
      const res = await rootApi<{ status: BilibiliStatus }>("bilibili/logout", {
        method: "POST",
      });
      setBili(res.status);
      await refreshEnvCards();
      notice("已退出本地 B 站登录态");
    } finally {
      setBiliBusy(false);
    }
  };

  const handleCleanup = async () => {
    const ok = await confirm({
      title: `确认清理「${activeChannel.label}」旧缓存？`,
      description:
        "将为当前频道每期保留最近 2 个成片版本，清理旧成片、过期草稿快照与无引用配音；若全部频道空闲，还会清理临时目录与轮转大日志。",
      confirmLabel: "开始清理",
      destructive: true,
    });
    if (!ok) return;
    setCleaning(true);
    try {
      const res = await newsApi<{
        summary: DiskSummary;
        removed_renders: number;
        removed_audio: number;
        freed_human: string;
      }>("maintenance/cleanup", currentChannel, {
        method: "POST",
        body: { keep_renders: 2, prune_audio: true },
      });
      setDisk(res.summary);
      notice(
        `清理完成：删除 ${res.removed_renders} 个旧成片、${res.removed_audio} 段无引用配音，释放 ${res.freed_human}`,
      );
    } catch (err) {
      notice(err instanceof Error ? err.message : "清理失败");
    } finally {
      setCleaning(false);
    }
  };

  const handleStartYoutubeOAuth = async () => {
    setYtBusy(true);
    try {
      const res = await newsApi<{ url: string }>("youtube/oauth/start", currentChannel, {
        method: "POST",
      });
      window.open(res.url, "_blank", "noopener,noreferrer");
      notice("已打开 Google OAuth 授权页，授权完成后点击「刷新状态」核验");
    } catch (err) {
      notice(err instanceof Error ? err.message : "启动 Google OAuth 失败");
    } finally {
      setYtBusy(false);
    }
  };

  const handleRefreshYoutube = async () => {
    setYtBusy(true);
    try {
      const st = await rootApi<YouTubeStatus>("youtube/status");
      setYtStatus(st);
      await refreshEnvCards();
      notice(st.connected ? "YouTube 账号已连接" : st.message || "尚未完成 YouTube 授权");
    } finally {
      setYtBusy(false);
    }
  };

  const handleDisconnectYoutube = async () => {
    const ok = await confirm({
      title: "确认断开 YouTube 授权？",
      description: "将移除本地缓存的 Google OAuth 刷新令牌，需重新授权后才可上传。",
      confirmLabel: "断开授权",
      destructive: true,
    });
    if (!ok) return;
    setYtBusy(true);
    try {
      const st = await newsApi<YouTubeStatus>("youtube/oauth/disconnect", currentChannel, {
        method: "POST",
      });
      setYtStatus(st);
      await refreshEnvCards();
      notice("已断开 YouTube 账号连接");
    } finally {
      setYtBusy(false);
    }
  };

  const update = <K extends keyof RuntimeDraft>(key: K, value: RuntimeDraft[K]) => {
    setDraft((prev) => (prev ? { ...prev, [key]: value } : prev));
  };
  const isDarwin = schedules?.platform === "darwin";

  return (
    <div className="space-y-4">
      {/* Global Bilibili Account Card */}
      <Card className="space-y-3 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <UserCheck className="h-4 w-4 text-[var(--bili)]" />
            <div>
              <h3 className="text-[15.5px] font-bold text-[var(--ink)]">
                B 站全局投稿账号与 biliup 工具
              </h3>
              <p className="text-[12px] text-[var(--muted)]">
                凭据路径：{bili?.cookies?.path || ".cache/bilibili/cookies.json"}（全局共享）
              </p>
            </div>
          </div>

          <StatusPill
            tone={
              bili?.ready
                ? "ready"
                : bili?.binary?.runnable === false
                  ? "error"
                  : "dirty"
            }
          >
            {bili
              ? bili.ready
                ? bili.cookies?.mid_masked
                  ? `已登录 ${bili.cookies.mid_masked}`
                  : "已就绪"
                : !bili.binary?.installed
                  ? "未安装 biliup"
                  : bili.binary?.runnable === false
                    ? "biliup 异常"
                    : "未登录"
              : "检测中…"}
          </StatusPill>
        </div>

        <div className="flex flex-wrap gap-2">
          {(!bili?.binary?.installed || bili?.binary?.runnable === false) && (
            <Button size="sm" variant="primary" disabled={biliBusy} onClick={handleInstallBiliup}>
              <Download className="h-3.5 w-3.5" />
              {bili?.binary?.installed ? "重新安装 biliup" : "一键安装 biliup"}
            </Button>
          )}
          {bili?.binary?.installed && bili?.binary?.runnable !== false && (
            <Button size="sm" variant="bili" disabled={biliBusy} onClick={handleStartQr}>
              <QrCode className="h-3.5 w-3.5" />
              {bili?.ready ? "重新扫码登录" : "扫码登录 B 站"}
            </Button>
          )}
          {bili?.cookies?.exists && (
            <>
              <Button size="sm" variant="secondary" disabled={biliBusy} onClick={handleRenewBili}>
                <RefreshCw className="h-3.5 w-3.5" />
                验证 / 续期
              </Button>
              <Button size="sm" variant="ghost" disabled={biliBusy} onClick={handleLogoutBili}>
                <LogOut className="h-3.5 w-3.5" />
                退出登录
              </Button>
            </>
          )}
        </div>

        {qrOpen && (
          <Subcard className="flex flex-col items-center gap-2 p-4 text-center">
            {qrUrl && (
              <img
                src={qrUrl}
                alt="B 站登录二维码"
                className="h-44 w-44 rounded-[10px] border border-[var(--edge)] bg-white p-1.5"
              />
            )}
            <p className="text-[12.5px] text-[var(--ink)]">{qrMsg}</p>
            <Button size="sm" variant="secondary" onClick={handleCancelQr}>
              取消扫码
            </Button>
          </Subcard>
        )}
      </Card>

      {/* Global YouTube Account & OAuth Settings */}
      <Card className="space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Youtube className="h-4 w-4 text-[var(--red)]" />
            <div>
              <h3 className="text-[15.5px] font-bold text-[var(--ink)]">
                YouTube 全局上传账号与 Google OAuth 配置
              </h3>
              <p className="text-[12px] text-[var(--muted)]">
                用于英语资讯简报一键私密上传到 YouTube Studio；填写下方客户端 ID 与密钥并保存后即可授权连接。
              </p>
            </div>
          </div>

          <StatusPill
            tone={
              ytStatus?.connected
                ? "ready"
                : ytStatus?.configured
                  ? "dirty"
                  : "neutral"
            }
          >
            {ytStatus
              ? ytStatus.connected
                ? "已授权连接"
                : ytStatus.configured
                  ? "待授权登录"
                  : "未配置 OAuth"
              : "检测中…"}
          </StatusPill>
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Google Client ID (STUDIO_YOUTUBE_CLIENT_ID)">
            <input
              value={draft.youtube_client_id}
              onChange={(e) => update("youtube_client_id", e.target.value)}
              placeholder="123456.apps.googleusercontent.com"
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>

          <Field
            label={
              <span className="flex items-center justify-between">
                <span>Google Client Secret</span>
                {rt.youtube_client_secret_configured && !draft.clear_youtube_client_secret && (
                  <button
                    type="button"
                    onClick={() => update("clear_youtube_client_secret", true)}
                    className="text-[11px] font-semibold text-[var(--red)] hover:underline"
                  >
                    清除密钥
                  </button>
                )}
                {draft.clear_youtube_client_secret && (
                  <button
                    type="button"
                    onClick={() => update("clear_youtube_client_secret", false)}
                    className="text-[11px] font-semibold text-[var(--accent-text)] hover:underline"
                  >
                    撤销
                  </button>
                )}
              </span>
            }
          >
            <input
              type="password"
              value={draft.youtube_client_secret}
              disabled={draft.clear_youtube_client_secret}
              onChange={(e) => update("youtube_client_secret", e.target.value)}
              placeholder={
                draft.clear_youtube_client_secret
                  ? "保存后清除"
                  : rt.youtube_client_secret_configured
                    ? "已配置，留空保持不变"
                    : "GOCSPX-..."
              }
              className="apple-input w-full"
            />
          </Field>

          <Field label="OAuth 回调地址 (STUDIO_YOUTUBE_REDIRECT_URI)">
            <input
              type="url"
              value={draft.youtube_redirect_uri}
              onChange={(e) => update("youtube_redirect_uri", e.target.value)}
              placeholder={rt.youtube_redirect_uri_effective}
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="primary"
            disabled={ytBusy || !rt.youtube_client_id || !rt.youtube_client_secret_configured}
            onClick={handleStartYoutubeOAuth}
          >
            <ExternalLink className="h-3.5 w-3.5" />
            {ytStatus?.connected ? "重新授权 Google 账号" : "授权连接 YouTube"}
          </Button>
          <Button size="sm" variant="secondary" disabled={ytBusy} onClick={handleRefreshYoutube}>
            <RefreshCw className="h-3.5 w-3.5" />
            刷新授权状态
          </Button>
          {ytStatus?.connected && (
            <Button size="sm" variant="ghost" disabled={ytBusy} onClick={handleDisconnectYoutube}>
              <LogOut className="h-3.5 w-3.5" />
              断开授权
            </Button>
          )}
          {(!rt.youtube_client_id || !rt.youtube_client_secret_configured) && (
            <span className="text-[11.5px] text-[var(--muted)]">
              提示：首次填写客户端 ID 与密钥后，请先点击底部「保存配置」再发起 Google 授权。
            </span>
          )}
        </div>
      </Card>

      {/* Automated Schedule Card */}
      <Card className="space-y-3 p-5">
        <div className="flex items-center gap-2">
          <CalendarClock className="h-4 w-4 text-[var(--accent-text)]" />
          <div>
            <h3 className="text-[15.5px] font-bold text-[var(--ink)]">
              每日无人值守定时制片 (Launchd / Cron)
            </h3>
            <p className="text-[12px] text-[var(--muted)]">
              {isDarwin
                ? "在 macOS 上可直接一键安装/更新 LaunchAgent 定时任务；非 macOS 可复制下方 Cron 命令。"
                : "当前系统非 macOS，可复制对应频道 Cron 表达式添加到系统 crontab。"}
            </p>
          </div>
        </div>

        <div className="space-y-2.5">
          {(schedules?.items || []).map((item) => (
            <Subcard key={item.channel} className="space-y-2 p-3.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="text-[13.5px] font-bold text-[var(--ink)]">
                    {item.name || item.channel}
                  </span>
                  <StatusPill
                    tone={item.loaded ? "ready" : item.installed ? "dirty" : "neutral"}
                  >
                    {item.loaded ? "已启用" : item.installed ? "已安装未加载" : "未配置"}
                  </StatusPill>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="time"
                    value={schedTimes[item.channel] || "09:30"}
                    onChange={(e) =>
                      setSchedTimes((prev) => ({ ...prev, [item.channel]: e.target.value }))
                    }
                    className="apple-input py-1 text-[12px]"
                  />
                  <select
                    value={schedModes[item.channel] || "prepare"}
                    onChange={(e) =>
                      setSchedModes((prev) => ({
                        ...prev,
                        [item.channel]: e.target.value as "prepare" | "daily",
                      }))
                    }
                    className="apple-input py-1 text-[12px]"
                  >
                    <option value="prepare">prepare（备稿+截图）</option>
                    <option value="daily">daily（全自动出片）</option>
                  </select>
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={!isDarwin}
                    onClick={async () => {
                      const [hh, mm] = (schedTimes[item.channel] || "09:30")
                        .split(":")
                        .map(Number);
                      const updated = await rootApi<ScheduleListResponse>(
                        "maintenance/schedule/install",
                        {
                          method: "POST",
                          body: {
                            channel: item.channel,
                            hour: Number.isFinite(hh) ? hh : 9,
                            minute: Number.isFinite(mm) ? mm : 30,
                            mode: schedModes[item.channel] || "prepare",
                          },
                        },
                      );
                      setSchedules(updated);
                      notice(`已更新「${item.name || item.channel}」定时任务`);
                    }}
                  >
                    {item.installed ? "更新计划" : "启用定时"}
                  </Button>
                  {item.installed && (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={async () => {
                        const updated = await rootApi<ScheduleListResponse>(
                          "maintenance/schedule/uninstall",
                          { method: "POST", body: { channel: item.channel } },
                        );
                        setSchedules(updated);
                        notice(`已卸载「${item.name || item.channel}」定时任务`);
                      }}
                    >
                      卸载
                    </Button>
                  )}
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={async () => {
                      await copyToClipboard(item.cron_line || item.install_cmd);
                      notice("已复制 Cron / CLI 命令");
                    }}
                  >
                    <Copy className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
            </Subcard>
          ))}
        </div>
      </Card>

      {/* Render, Paths, Binaries & Proxy */}
      <Card className="space-y-4 p-5">
        <div className="flex items-center gap-2">
          <Settings className="h-4 w-4 text-[var(--accent-text)]" />
          <h3 className="text-[15.5px] font-bold text-[var(--ink)]">
            渲染编码、存储路径、外部程序与网络代理
          </h3>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <Field
            label="视频编码器"
            hint={
              rt.videotoolbox_available
                ? "已检测到 Apple VideoToolbox 硬件加速支持"
                : "未检测到 VideoToolbox，自动回退 libx264"
            }
          >
            <select
              value={draft.video_encoder}
              onChange={(e) =>
                update(
                  "video_encoder",
                  e.target.value as "auto" | "videotoolbox" | "libx264",
                )
              }
              className="apple-input w-full"
            >
              <option value="auto">auto（自动优先硬件编码）</option>
              <option value="videotoolbox">videotoolbox（Apple Silicon 硬件加速）</option>
              <option value="libx264">libx264（软件兼容编码）</option>
            </select>
          </Field>

          <Field label="VideoToolbox 画质参数 (30-100)">
            <input
              type="number"
              min={30}
              max={100}
              value={draft.vt_quality}
              onChange={(e) => update("vt_quality", Number(e.target.value) || 76)}
              className="apple-input w-full font-mono tabular-nums"
            />
          </Field>

          <Field label="截图超时毫秒数 (3000-120000)">
            <input
              type="number"
              min={3000}
              max={120000}
              value={draft.capture_timeout_ms}
              onChange={(e) => update("capture_timeout_ms", Number(e.target.value) || 12000)}
              className="apple-input w-full font-mono tabular-nums"
            />
          </Field>

          <Field label="截图跳过域名 (capture_skip_hosts)">
            <input
              value={draft.capture_skip_hosts}
              onChange={(e) => update("capture_skip_hosts", e.target.value)}
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>

          <Field label="后台 Worker 空闲保活秒数 (0-3600)">
            <input
              type="number"
              min={0}
              max={3600}
              value={draft.worker_idle_seconds}
              onChange={(e) => update("worker_idle_seconds", Number(e.target.value) || 240)}
              className="apple-input w-full font-mono tabular-nums"
            />
          </Field>

          <Field label="单任务最大超时秒数 (60-14400)">
            <input
              type="number"
              min={60}
              max={14400}
              value={draft.task_timeout_seconds}
              onChange={(e) => update("task_timeout_seconds", Number(e.target.value) || 1800)}
              className="apple-input w-full font-mono tabular-nums"
            />
          </Field>

          <Field label="HTTP 代理 (http_proxy)">
            <input
              value={draft.http_proxy}
              onChange={(e) => update("http_proxy", e.target.value)}
              placeholder="http://127.0.0.1:7890"
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>

          <Field label="HTTPS 代理 (https_proxy)">
            <input
              value={draft.https_proxy}
              onChange={(e) => update("https_proxy", e.target.value)}
              placeholder="http://127.0.0.1:7890"
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>

          <Field label="免代理列表 (no_proxy)">
            <input
              value={draft.no_proxy}
              onChange={(e) => update("no_proxy", e.target.value)}
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>

          <Field label="输出根目录（修改需重启）">
            <input
              value={draft.output_dir}
              onChange={(e) => update("output_dir", e.target.value)}
              placeholder={rt.effective_output_dir}
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>

          <Field label="缓存目录（修改需重启）">
            <input
              value={draft.cache_dir}
              onChange={(e) => update("cache_dir", e.target.value)}
              placeholder={rt.effective_cache_dir}
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>

          <Field label="FFmpeg 可执行路径">
            <input
              value={draft.ffmpeg_bin}
              onChange={(e) => update("ffmpeg_bin", e.target.value)}
              placeholder={rt.ffmpeg_bin_effective}
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>

          <Field label="biliup 可执行路径">
            <input
              value={draft.biliup_bin}
              onChange={(e) => update("biliup_bin", e.target.value)}
              placeholder={rt.biliup_bin_effective}
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>
        </div>

        <details className="rounded-[12px] border border-[var(--edge)] bg-[var(--surface-sub)]/50 p-3.5">
          <summary className="cursor-pointer select-none text-[12.5px] font-semibold text-[var(--ink-2)]">
            高级路径、外部程序与 Web 监听设置（可选 · 监听设置修改需重启服务）
          </summary>
          <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <Field label="FFprobe 可执行路径 (OVD_FFPROBE_BIN)">
              <input
                value={draft.ffprobe_bin}
                onChange={(e) => update("ffprobe_bin", e.target.value)}
                placeholder={rt.ffprobe_bin_effective}
                className="apple-input w-full font-mono text-[12px]"
              />
            </Field>

            <Field label="B 站 Cookies 路径 (BILIUP_COOKIES)">
              <input
                value={draft.biliup_cookies}
                onChange={(e) => update("biliup_cookies", e.target.value)}
                placeholder={rt.biliup_cookies_effective}
                className="apple-input w-full font-mono text-[12px]"
              />
            </Field>

            <Field label="信源配置文件路径 (STUDIO_SOURCES_CONFIG)">
              <input
                value={draft.sources_config}
                onChange={(e) => update("sources_config", e.target.value)}
                placeholder={rt.effective_sources_config}
                className="apple-input w-full font-mono text-[12px]"
              />
            </Field>

            <Field label="自定义频道配置文件路径 (STUDIO_CHANNELS_CONFIG)">
              <input
                value={draft.channels_config}
                onChange={(e) => update("channels_config", e.target.value)}
                placeholder={rt.effective_channels_config}
                className="apple-input w-full font-mono text-[12px]"
              />
            </Field>

            <Field label="Web 服务绑定地址 (STUDIO_UI_HOST · 需重启)">
              <input
                value={draft.ui_host}
                onChange={(e) => update("ui_host", e.target.value)}
                placeholder={rt.ui_host_effective}
                className="apple-input w-full font-mono text-[12px]"
              />
            </Field>

            <Field label="Web 服务端口 (STUDIO_UI_PORT · 需重启)">
              <input
                type="number"
                min={1024}
                max={65535}
                value={draft.ui_port}
                onChange={(e) => update("ui_port", Number(e.target.value) || 8740)}
                className="apple-input w-full font-mono tabular-nums"
              />
            </Field>

            <Field
              label="允许访问域名 Host 白名单 (STUDIO_ALLOWED_HOSTS · 需重启)"
              className="sm:col-span-2 lg:col-span-3"
            >
              <input
                value={draft.allowed_hosts}
                onChange={(e) => update("allowed_hosts", e.target.value)}
                placeholder="例如：nas.local, 192.168.1.50 或 *（默认仅限本机）"
                className="apple-input w-full font-mono text-[12px]"
              />
            </Field>
          </div>
        </details>
      </Card>

      {/* Disk Usage & Cleanup */}
      <Card className="space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <HardDrive className="h-4 w-4 text-[var(--accent-text)]" />
            <div>
              <h3 className="text-[15.5px] font-bold text-[var(--ink)]">
                磁盘空间占用与旧缓存清理
              </h3>
              <p className="text-[12px] text-[var(--muted)]">
                当前频道「{activeChannel.label}」及全局缓存分布
              </p>
            </div>
          </div>
          <Button
            size="sm"
            variant="danger"
            pill
            disabled={cleaning}
            onClick={handleCleanup}
          >
            <Trash2 className="h-3.5 w-3.5" />
            {cleaning ? "清理中…" : "清理旧缓存"}
          </Button>
        </div>

        {disk && (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            {[
              { label: "磁盘剩余", val: disk.volume_free_human, sub: "当前卷可用" },
              {
                label: "渲染成片",
                val: disk.renders_human,
                sub: `${disk.render_versions} 个版本`,
              },
              {
                label: "配音缓存",
                val: disk.audio_human,
                sub: `${disk.audio_files} 段语音`,
              },
              {
                label: "运行缓存",
                val: disk.cache_human,
                sub: `日志 ${disk.logs_human}`,
              },
              {
                label: "HF 模型权重",
                val: disk.hf_cache_human || "0 B",
                sub: "本地推理权重",
              },
            ].map((m) => (
              <Subcard key={m.label} className="p-3.5">
                <div className="text-[11px] font-medium text-[var(--muted)]">{m.label}</div>
                <div className="mt-1 text-[18px] font-bold text-[var(--ink)] tabular-nums">
                  {m.val}
                </div>
                <div className="mt-0.5 truncate text-[11px] text-[var(--muted)]">{m.sub}</div>
              </Subcard>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
