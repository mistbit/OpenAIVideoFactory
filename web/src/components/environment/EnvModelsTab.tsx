import React, { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Cpu, Download, Mic, RotateCcw, StopCircle, Upload } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { rootApi } from "../../lib/api";
import type { ModelDownloadStatus, ModelsStatus } from "../../lib/types";
import { Button, Card, Field, StatusPill, Subcard } from "../ui/Primitives";
import type { RuntimeDraft } from "./types";

export function EnvModelsTab({
  draft,
  setDraft,
}: {
  draft: RuntimeDraft;
  setDraft: React.Dispatch<React.SetStateAction<RuntimeDraft | null>>;
}) {
  const { refreshEnvCards, notice } = useStudio();
  const [modelsStatus, setModelsStatus] = useState<ModelsStatus | null>(null);
  const [download, setDownload] = useState<ModelDownloadStatus | null>(null);
  const [refAudioVer, setRefAudioVer] = useState(Date.now());
  const [uploadingRef, setUploadingRef] = useState(false);
  const pollTimerRef = useRef<number | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const stopPolling = useCallback(() => {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }, []);

  const loadModels = useCallback(async () => {
    const data = await rootApi<ModelsStatus>("models/status");
    setModelsStatus(data);
    setDownload(data.download);
    return data;
  }, []);

  const startPolling = useCallback(() => {
    stopPolling();
    pollTimerRef.current = window.setInterval(async () => {
      try {
        const st = await rootApi<ModelDownloadStatus & { models?: ModelsStatus["models"] }>(
          "models/download/status",
        );
        setDownload(st);
        if (st.models) {
          setModelsStatus((prev) => (prev ? { ...prev, models: st.models!, download: st } : prev));
        }
        if (st.state !== "downloading") {
          stopPolling();
          await loadModels();
          await refreshEnvCards();
          notice(st.state === "done" ? "本地模型下载完成" : st.message || "模型下载结束");
        }
      } catch {
        // ignore transient poll failures
      }
    }, 1500);
  }, [loadModels, notice, refreshEnvCards, stopPolling]);

  useEffect(() => {
    void loadModels()
      .then((data) => {
        if (data.download?.state === "downloading") startPolling();
      })
      .catch((e) => {
        if (e instanceof Error) notice(e.message);
      });
    return () => stopPolling();
  }, [loadModels, notice, startPolling, stopPolling]);

  const handleStartDownload = async (targetId: string) => {
    try {
      const st = await rootApi<ModelDownloadStatus>("models/download", {
        method: "POST",
        body: { target_id: targetId },
      });
      setDownload(st);
      if (st.state === "downloading") {
        startPolling();
      }
    } catch (err) {
      notice(err instanceof Error ? err.message : "启动模型下载失败");
    }
  };

  const handleCancelDownload = async () => {
    try {
      const res = await rootApi<ModelDownloadStatus>("models/download/cancel", {
        method: "POST",
      });
      setDownload(res);
      notice("已请求取消模型下载");
    } catch (err) {
      notice(err instanceof Error ? err.message : "取消下载失败");
    }
  };

  const handleUploadRefAudio = async (file: File) => {
    setUploadingRef(true);
    try {
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(new Error("读取本地音频文件失败"));
        reader.readAsDataURL(file);
      });
      const res = await rootApi<{ path: string; duration_sec: number; sample_rate: number }>(
        "models/ref-audio/upload",
        {
          method: "POST",
          body: { filename: file.name, data_base64: dataUrl },
        },
      );
      setDraft((prev) => (prev ? { ...prev, zh_ref_audio: res.path } : prev));
      setRefAudioVer(Date.now());
      await loadModels();
      notice(`已上传参考音色（${res.duration_sec}s · ${res.sample_rate}Hz）`);
    } catch (err) {
      notice(err instanceof Error ? err.message : "上传参考音频失败");
    } finally {
      setUploadingRef(false);
    }
  };

  const isDownloading = download?.state === "downloading";
  const update = <K extends keyof RuntimeDraft>(key: K, value: RuntimeDraft[K]) => {
    setDraft((prev) => (prev ? { ...prev, [key]: value } : prev));
  };
  const showRefTextWarn = Boolean(
    modelsStatus?.zh_ref_text_warning ||
      (draft.zh_ref_audio.trim() && !draft.zh_ref_text.trim()),
  );

  return (
    <div className="space-y-4">
      {/* Local MLX Models Card */}
      <Card className="space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <Cpu className="h-4 w-4 text-[var(--accent-text)]" />
              <h3 className="text-[15.5px] font-bold text-[var(--ink)]">
                本地语音合成与对齐模型 (MLX / HuggingFace)
              </h3>
            </div>
            <p className="mt-0.5 text-[12px] text-[var(--muted)]">
              缓存目录：{modelsStatus?.hf_cache_dir || "默认"} ·{" "}
              {modelsStatus?.hf_endpoint
                ? `镜像 ${modelsStatus.hf_endpoint}`
                : "官方源 huggingface.co"}
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              variant="secondary"
              disabled={isDownloading}
              onClick={() => void handleStartDownload("required")}
            >
              <Download className="h-3.5 w-3.5" />
              下载必需模型
            </Button>
            <Button
              size="sm"
              variant="primary"
              pill
              disabled={isDownloading}
              onClick={() => void handleStartDownload("all")}
            >
              <Download className="h-3.5 w-3.5" />
              下载全部
            </Button>
          </div>
        </div>

        {download && download.state !== "idle" && (
          <Subcard className="flex flex-wrap items-center justify-between gap-3 border-[var(--accent)]/30 bg-[var(--accent-soft)] px-4 py-3">
            <div className="space-y-1 text-[12.5px]">
              <div className="font-semibold text-[var(--ink)]">
                {download.message || download.state}
                {download.state === "downloading" && download.bytes_total > 0
                  ? ` (${download.progress_pct || 0}% · ${download.bytes_downloaded_human || "0 B"} / ${download.bytes_total_human})`
                  : download.state === "downloading" && download.total
                    ? ` (${download.completed || 0}/${download.total})`
                    : ""}
              </div>
              {isDownloading && (
                <div className="h-1.5 w-64 overflow-hidden rounded-full bg-white/50 dark:bg-black/30">
                  <div
                    className="h-full rounded-full bg-[var(--accent)] transition-all"
                    style={{ width: `${download.progress_pct || 10}%` }}
                  />
                </div>
              )}
            </div>
            {isDownloading && (
              <Button size="sm" variant="danger" onClick={handleCancelDownload}>
                <StopCircle className="h-3.5 w-3.5" />
                取消下载
              </Button>
            )}
          </Subcard>
        )}

        <div className="space-y-2">
          {(modelsStatus?.models || []).map((m) => (
            <Subcard
              key={m.id}
              className="flex flex-col gap-2 p-3.5 sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-[13.5px] font-bold text-[var(--ink)]">{m.label}</span>
                  <StatusPill tone={m.cached ? "ready" : m.optional ? "neutral" : "dirty"}>
                    {m.cached
                      ? `已缓存 · ${m.size_human}`
                      : m.optional
                        ? "可选 · 未下载"
                        : "必需 · 未下载"}
                  </StatusPill>
                </div>
                {m.description && (
                  <p className="text-[12px] text-[var(--muted)]">{m.description}</p>
                )}
                <div className="font-mono text-[11px] text-[var(--muted)]">
                  {m.repo_id}
                  {m.revision ? ` @ ${m.revision.slice(0, 10)}` : ""}
                </div>
              </div>
              <Button
                size="sm"
                variant="secondary"
                disabled={isDownloading}
                onClick={() => void handleStartDownload(m.id)}
              >
                {m.cached ? "校验 / 更新" : "下载"}
              </Button>
            </Subcard>
          ))}
        </div>
      </Card>

      {/* Chinese Voice Clone Reference Audio */}
      <Card className="space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Mic className="h-4 w-4 text-[var(--accent-text)]" />
            <div>
              <h3 className="text-[15.5px] font-bold text-[var(--ink)]">
                中文克隆音色参考音频 (Voice Clone)
              </h3>
              <p className="text-[12px] text-[var(--muted)]">
                用于本地 Qwen3-TTS 零样本克隆中文新闻主播声线（要求 1-60 秒清晰人声）。
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <StatusPill tone={modelsStatus?.zh_ref_audio_info?.valid ? "ready" : "dirty"}>
              {modelsStatus?.zh_ref_audio_info?.valid
                ? `WAV 有效 · ${modelsStatus.zh_ref_audio_info.duration_sec}s · ${modelsStatus.zh_ref_audio_info.sample_rate}Hz`
                : modelsStatus?.zh_ref_audio_info?.error || "音频不可用"}
            </StatusPill>
            <input
              ref={fileInputRef}
              type="file"
              accept="audio/*"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (file) void handleUploadRefAudio(file);
              }}
            />
            <Button
              size="sm"
              variant="secondary"
              disabled={uploadingRef}
              onClick={() => fileInputRef.current?.click()}
            >
              <Upload className="h-3.5 w-3.5" />
              {uploadingRef ? "处理中…" : "上传新参考音"}
            </Button>
            {draft.zh_ref_audio && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  update("zh_ref_audio", "");
                  update("zh_ref_text", "");
                }}
              >
                <RotateCcw className="h-3.5 w-3.5" />
                恢复默认
              </Button>
            )}
          </div>
        </div>

        {modelsStatus?.zh_ref_audio_info?.valid && (
          <audio
            controls
            preload="none"
            src={`/api/models/ref-audio?v=${refAudioVer}`}
            className="h-9 w-full"
          />
        )}

        {showRefTextWarn && (
          <Subcard className="flex items-start gap-2.5 border-[var(--amber)]/35 bg-[var(--amber-soft)] p-3 text-[12px]">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[var(--amber)]" />
            <span>
              已指定自定义中文参考音频，请同时填写与音频完全一致的「参考台词文本」，否则音色克隆效果可能失真。
            </span>
          </Subcard>
        )}

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="自定义参考音频路径 (zh_ref_audio)">
            <input
              value={draft.zh_ref_audio}
              onChange={(e) => update("zh_ref_audio", e.target.value)}
              placeholder="留空使用项目默认主播样本"
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>
          <Field label="参考台词文本 (zh_ref_text)">
            <input
              value={draft.zh_ref_text}
              onChange={(e) => update("zh_ref_text", e.target.value)}
              placeholder="与参考音频逐字一致的转写文本"
              className="apple-input w-full"
            />
          </Field>
        </div>
      </Card>

      {/* HF Mirror & Model Repo Overrides */}
      <Card className="space-y-4 p-5">
        <h3 className="text-[15px] font-bold text-[var(--ink)]">
          HuggingFace 镜像与本地模型仓库覆盖
        </h3>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="HF 镜像地址 (hf_endpoint)">
            <input
              type="url"
              value={draft.hf_endpoint}
              onChange={(e) => update("hf_endpoint", e.target.value)}
              placeholder="https://hf-mirror.com"
              className="apple-input w-full font-mono text-[12.5px]"
            />
          </Field>
          <Field label="HF 缓存目录 (hf_home)">
            <input
              value={draft.hf_home}
              onChange={(e) => update("hf_home", e.target.value)}
              placeholder="默认 .cache/hf"
              className="apple-input w-full font-mono text-[12.5px]"
            />
          </Field>
          <Field label="中文 TTS 模型 ID">
            <input
              value={draft.zh_tts_model}
              onChange={(e) => update("zh_tts_model", e.target.value)}
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>
          <Field label="中文 TTS Revision">
            <input
              value={draft.zh_tts_revision}
              onChange={(e) => update("zh_tts_revision", e.target.value)}
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>
          <Field label="英文 TTS 模型 ID">
            <input
              value={draft.en_tts_model}
              onChange={(e) => update("en_tts_model", e.target.value)}
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>
          <Field label="英文 TTS Revision">
            <input
              value={draft.en_tts_revision}
              onChange={(e) => update("en_tts_revision", e.target.value)}
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>
          <Field label="Forced Aligner 对齐模型">
            <input
              value={draft.aligner_model}
              onChange={(e) => update("aligner_model", e.target.value)}
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>
        </div>
      </Card>
    </div>
  );
}
