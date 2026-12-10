import React, { useState } from "react";
import { Sparkles, Volume2, Wifi } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { rootApi } from "../../lib/api";
import { cn } from "../../lib/format";
import type { LlmPreset, RuntimeSettings } from "../../lib/types";
import { Button, Card, Field, SegmentedControl, StatusPill, Subcard } from "../ui/Primitives";
import type { RuntimeDraft } from "./types";

interface ProbeModelItem {
  id: string;
  label?: string;
}

export function EnvLlmTab({
  rt,
  draft,
  setDraft,
}: {
  rt: RuntimeSettings;
  draft: RuntimeDraft;
  setDraft: React.Dispatch<React.SetStateAction<RuntimeDraft | null>>;
}) {
  const { notice } = useStudio();

  const [probingLlm, setProbingLlm] = useState(false);
  const [llmStatusMsg, setLlmStatusMsg] = useState("");
  const [llmStatusTone, setLlmStatusTone] = useState<"neutral" | "ready" | "dirty" | "error">(
    rt.llm_ready ? "ready" : "neutral",
  );
  const [probedModels, setProbedModels] = useState<ProbeModelItem[]>([]);

  const [probingTts, setProbingTts] = useState(false);
  const [ttsTestMsg, setTtsTestMsg] = useState(rt.tts_status_hint || "");
  const [ttsTestTone, setTtsTestTone] = useState<"neutral" | "ready" | "error">("neutral");

  const update = <K extends keyof RuntimeDraft>(key: K, value: RuntimeDraft[K]) => {
    setDraft((prev) => (prev ? { ...prev, [key]: value } : prev));
  };

  const applyPreset = (p: LlmPreset) => {
    setDraft((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        llm_provider: p.provider || "openai",
        llm_base_url: p.base_url || prev.llm_base_url,
        llm_model: p.default_model || prev.llm_model,
        clear_llm_api_key: false,
      };
    });
  };

  const isLocalUrl = (url: string) =>
    /^https?:\/\/(127\.0\.0\.1|localhost|\[::1\]|0\.0\.0\.0)(:\d+)?(\/|$)/i.test(url.trim());

  const handleTestLlm = async () => {
    setProbingLlm(true);
    setLlmStatusTone("neutral");
    setLlmStatusMsg("正在测试连通并拉取模型列表…");
    try {
      const base = draft.llm_base_url.trim().replace(/\/+$/, "");
      const key = draft.llm_api_key.trim();
      const model = draft.llm_model.trim();
      const res = await rootApi<{
        ok: boolean;
        error?: string;
        provider: string;
        checked_model: string;
        model_available?: boolean;
        models: ProbeModelItem[];
      }>("settings/llm/test", {
        method: "POST",
        body: {
          provider: draft.llm_provider,
          ...(base ? { base_url: base } : {}),
          ...(key ? { api_key: key } : {}),
          ...(model ? { model } : {}),
        },
      });

      if (!res.ok) {
        setLlmStatusTone("error");
        setLlmStatusMsg("连接失败：" + (res.error || "不可达"));
        return;
      }

      setProbedModels(res.models || []);
      if (res.model_available === false) {
        setLlmStatusTone("dirty");
        setLlmStatusMsg(
          `连通正常（${res.provider} · 共 ${res.models.length} 个模型），但「${res.checked_model}」不在返回列表中，请从下方选择`,
        );
      } else {
        setLlmStatusTone("ready");
        setLlmStatusMsg(
          `连通正常（${res.provider}），模型「${res.checked_model}」可用（共 ${res.models.length} 个模型）`,
        );
      }
    } catch (err) {
      setLlmStatusTone("error");
      setLlmStatusMsg(`连接失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setProbingLlm(false);
    }
  };

  const handleTestTts = async () => {
    setProbingTts(true);
    setTtsTestTone("neutral");
    setTtsTestMsg("正在检测语音合成引擎…");
    try {
      const res = await rootApi<{ ok?: boolean; ready?: boolean; message?: string; hint?: string }>(
        "settings/tts/test",
        {
          method: "POST",
          body: {
            provider: draft.tts_provider,
            base_url: draft.tts_base_url.trim(),
            ...(draft.tts_api_key.trim() ? { api_key: draft.tts_api_key.trim() } : {}),
            model: draft.tts_model.trim(),
            zh_voice: draft.tts_zh_voice.trim(),
            edge_zh_voice: draft.tts_edge_zh_voice.trim(),
          },
        },
      );
      const ok = res.ok ?? res.ready ?? true;
      setTtsTestTone(ok ? "ready" : "error");
      setTtsTestMsg(res.message || res.hint || (ok ? "TTS 引擎连通正常" : "检测未通过"));
      notice(ok ? "TTS 检测通过" : res.message || "TTS 检测异常");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "TTS 检测失败";
      setTtsTestTone("error");
      setTtsTestMsg(msg);
      notice(msg);
    } finally {
      setProbingTts(false);
    }
  };

  const llmKeyPlaceholder = draft.clear_llm_api_key
    ? "保存后将清除已存储 API Key"
    : rt.llm_key_configured
      ? "已配置（留空保持不变）"
      : isLocalUrl(draft.llm_base_url)
        ? "本地端点可留空"
        : "输入 sk- 或供应商 API Key";

  return (
    <div className="space-y-4">
      {/* LLM Gateway & Model */}
      <Card className="space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-[var(--accent-text)]" />
            <h3 className="text-[15.5px] font-bold text-[var(--ink)]">
              写稿与脚本编排大模型 (LLM)
            </h3>
          </div>
          <Button
            size="sm"
            variant="secondary"
            pill
            disabled={probingLlm}
            onClick={handleTestLlm}
          >
            <Wifi className="h-3.5 w-3.5" />
            {probingLlm ? "测试中…" : "测试连通并拉取模型"}
          </Button>
        </div>

        {/* Presets */}
        {rt.llm_presets?.length > 0 && (
          <div>
            <div className="mb-1.5 text-[11.5px] font-semibold text-[var(--muted)]">
              常用模型网关预设
            </div>
            <div className="flex flex-wrap gap-1.5">
              {rt.llm_presets.map((p) => {
                const active =
                  draft.llm_provider === p.provider &&
                  draft.llm_base_url.trim().replace(/\/+$/, "") ===
                    (p.base_url || "").trim().replace(/\/+$/, "");
                return (
                  <button
                    key={p.id}
                    type="button"
                    onClick={() => applyPreset(p)}
                    className={cn(
                      "rounded-full border px-3 py-1 text-[12px] font-semibold transition",
                      active
                        ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent-text)]"
                        : "border-[var(--edge)] bg-[var(--surface-sub)] text-[var(--ink-2)] hover:bg-[var(--surface-hover)]",
                    )}
                  >
                    {p.label}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="接口协议">
            <SegmentedControl<"openai" | "anthropic" | "gemini">
              value={draft.llm_provider}
              onChange={(v) => update("llm_provider", v)}
              options={[
                { value: "openai", label: "OpenAI 兼容" },
                { value: "anthropic", label: "Anthropic" },
                { value: "gemini", label: "Gemini" },
              ]}
            />
          </Field>

          <Field
            label={
              <span className="flex items-center justify-between">
                <span>API Key</span>
                {rt.llm_key_configured && !draft.clear_llm_api_key && (
                  <button
                    type="button"
                    onClick={() => update("clear_llm_api_key", true)}
                    className="text-[11px] font-semibold text-[var(--red)] hover:underline"
                  >
                    清除保存的密钥
                  </button>
                )}
                {draft.clear_llm_api_key && (
                  <button
                    type="button"
                    onClick={() => update("clear_llm_api_key", false)}
                    className="text-[11px] font-semibold text-[var(--accent-text)] hover:underline"
                  >
                    撤销清除
                  </button>
                )}
              </span>
            }
          >
            <input
              type="password"
              value={draft.llm_api_key}
              disabled={draft.clear_llm_api_key}
              onChange={(e) => update("llm_api_key", e.target.value)}
              placeholder={llmKeyPlaceholder}
              className="apple-input w-full"
            />
          </Field>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="网关地址 (Base URL)">
            <input
              type="url"
              value={draft.llm_base_url}
              onChange={(e) => update("llm_base_url", e.target.value)}
              className="apple-input w-full font-mono text-[12.5px]"
            />
          </Field>

          <Field label="写稿模型名称 (Model)">
            <div className="space-y-1.5">
              <input
                list="cue-llm-model-list"
                value={draft.llm_model}
                onChange={(e) => update("llm_model", e.target.value)}
                className="apple-input w-full font-mono text-[12.5px]"
              />
              <datalist id="cue-llm-model-list">
                {probedModels.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label || m.id}
                  </option>
                ))}
              </datalist>
              {probedModels.length > 0 && (
                <select
                  value={probedModels.some((m) => m.id === draft.llm_model) ? draft.llm_model : ""}
                  onChange={(e) => {
                    if (e.target.value) update("llm_model", e.target.value);
                  }}
                  className="apple-input w-full text-[12px]"
                >
                  <option value="">从 {probedModels.length} 个已拉取模型中选择…</option>
                  {probedModels.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label && m.label !== m.id ? `${m.label} (${m.id})` : m.id}
                    </option>
                  ))}
                </select>
              )}
            </div>
          </Field>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="推理深度 (Reasoning Effort)">
            <select
              value={draft.llm_reasoning_effort}
              onChange={(e) =>
                update(
                  "llm_reasoning_effort",
                  e.target.value as "off" | "low" | "medium" | "high",
                )
              }
              className="apple-input w-full"
            >
              <option value="off">off（关闭推理，更快出稿）</option>
              <option value="low">low</option>
              <option value="medium">medium</option>
              <option value="high">high</option>
            </select>
          </Field>

          <Field label="单次输出上限 (Max Tokens)">
            <input
              type="number"
              min={1024}
              max={32768}
              value={draft.llm_max_tokens}
              onChange={(e) => update("llm_max_tokens", Number(e.target.value) || 4096)}
              className="apple-input w-full font-mono tabular-nums"
            />
          </Field>
        </div>

        {llmStatusMsg && (
          <Subcard className="flex items-center justify-between gap-2 px-3.5 py-2.5 text-[12px]">
            <span className="text-[var(--ink-2)]">{llmStatusMsg}</span>
            <StatusPill tone={llmStatusTone}>
              {llmStatusTone === "ready"
                ? "连通正常"
                : llmStatusTone === "error"
                  ? "连接异常"
                  : llmStatusTone === "dirty"
                    ? "需核对模型"
                    : "提示"}
            </StatusPill>
          </Subcard>
        )}
      </Card>

      {/* TTS Engine Settings */}
      <Card className="space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Volume2 className="h-4 w-4 text-[var(--accent-text)]" />
            <h3 className="text-[15.5px] font-bold text-[var(--ink)]">
              资讯配音引擎 (TTS Backend)
            </h3>
          </div>
          <Button
            size="sm"
            variant="secondary"
            pill
            disabled={probingTts}
            onClick={handleTestTts}
          >
            {probingTts ? "检测中…" : "测试语音合成"}
          </Button>
        </div>

        <Field label="TTS 服务后端 (tts_provider)">
          <SegmentedControl<"mlx" | "openai" | "edge" | "http">
            value={draft.tts_provider}
            onChange={(v) => update("tts_provider", v)}
            options={[
              { value: "mlx", label: "Apple Silicon MLX（本地）" },
              { value: "openai", label: "OpenAI 兼容接口" },
              { value: "edge", label: "Edge TTS（免费云端）" },
              { value: "http", label: "自定义 HTTP 服务" },
            ]}
          />
        </Field>

        {(draft.tts_provider === "openai" || draft.tts_provider === "http") && (
          <Subcard className="grid gap-3 p-4 sm:grid-cols-2">
            <Field label="TTS 接口 Base URL">
              <input
                type="url"
                value={draft.tts_base_url}
                onChange={(e) => update("tts_base_url", e.target.value)}
                placeholder="https://api.openai.com/v1"
                className="apple-input w-full font-mono text-[12.5px]"
              />
            </Field>
            <Field
              label={
                <span className="flex items-center justify-between">
                  <span>TTS API Key</span>
                  {rt.tts_key_configured && !draft.clear_tts_api_key && (
                    <button
                      type="button"
                      onClick={() => update("clear_tts_api_key", true)}
                      className="text-[11px] font-semibold text-[var(--red)] hover:underline"
                    >
                      清除密钥
                    </button>
                  )}
                </span>
              }
            >
              <input
                type="password"
                value={draft.tts_api_key}
                disabled={draft.clear_tts_api_key}
                onChange={(e) => update("tts_api_key", e.target.value)}
                placeholder={
                  draft.clear_tts_api_key
                    ? "保存后将清除 TTS Key"
                    : rt.tts_key_configured
                      ? "已配置，留空保持不变"
                      : "留空复用 OpenAI Key 或免 Key"
                }
                className="apple-input w-full"
              />
            </Field>
            <Field label="TTS 模型 (Model)">
              <input
                value={draft.tts_model}
                onChange={(e) => update("tts_model", e.target.value)}
                className="apple-input w-full font-mono text-[12.5px]"
              />
            </Field>
            <div className="grid grid-cols-2 gap-2">
              <Field label="中文音色">
                <input
                  value={draft.tts_zh_voice}
                  onChange={(e) => update("tts_zh_voice", e.target.value)}
                  className="apple-input w-full font-mono text-[12.5px]"
                />
              </Field>
              <Field label="英文音色">
                <input
                  value={draft.tts_en_voice}
                  onChange={(e) => update("tts_en_voice", e.target.value)}
                  className="apple-input w-full font-mono text-[12.5px]"
                />
              </Field>
            </div>
          </Subcard>
        )}

        {draft.tts_provider === "edge" && (
          <Subcard className="grid gap-3 p-4 sm:grid-cols-2">
            <Field label="Edge 中文发音人">
              <input
                value={draft.tts_edge_zh_voice}
                onChange={(e) => update("tts_edge_zh_voice", e.target.value)}
                className="apple-input w-full font-mono text-[12.5px]"
              />
            </Field>
            <Field label="Edge 英文发音人">
              <input
                value={draft.tts_edge_en_voice}
                onChange={(e) => update("tts_edge_en_voice", e.target.value)}
                className="apple-input w-full font-mono text-[12.5px]"
              />
            </Field>
          </Subcard>
        )}

        {ttsTestMsg && (
          <div className="flex items-center justify-between rounded-[10px] border border-[var(--edge)] bg-[var(--surface-sub)] px-3.5 py-2 text-[12px]">
            <span className="text-[var(--ink-2)]">{ttsTestMsg}</span>
            {ttsTestTone !== "neutral" && (
              <StatusPill tone={ttsTestTone === "ready" ? "ready" : "error"}>
                {ttsTestTone === "ready" ? "可用" : "失败"}
              </StatusPill>
            )}
          </div>
        )}
      </Card>
    </div>
  );
}
