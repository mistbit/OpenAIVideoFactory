import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, RefreshCw, RotateCcw, Save } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { rootApi } from "../../lib/api";
import { cn } from "../../lib/format";
import type { EnvTabId, RuntimeSettings } from "../../lib/types";
import { Button, Card, SegmentedControl, Subcard } from "../ui/Primitives";
import { EnvLlmTab } from "./EnvLlmTab";
import { EnvModelsTab } from "./EnvModelsTab";
import { EnvOverviewTab } from "./EnvOverviewTab";
import { EnvSourcesTab } from "./EnvSourcesTab";
import { EnvSystemTab } from "./EnvSystemTab";
import { runtimeToDraft, type RuntimeDraft } from "./types";

const ENV_TABS: { value: EnvTabId; label: string }[] = [
  { value: "overview", label: "总览与健康" },
  { value: "llm", label: "写稿模型与语音" },
  { value: "models", label: "本地模型与音色" },
  { value: "sources", label: "频道与资讯源" },
  { value: "system", label: "账号定时与系统" },
];

export function EnvironmentView() {
  const { refreshEnvCards, registerDirtyHandler, notice } = useStudio();

  const [tab, setTab] = useState<EnvTabId>("overview");
  const [rt, setRt] = useState<RuntimeSettings | null>(null);
  const [draft, setDraft] = useState<RuntimeDraft | null>(null);
  const [baseline, setBaseline] = useState<RuntimeDraft | null>(null);
  const [sourcesDirty, setSourcesDirty] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [saving, setSaving] = useState(false);

  const loadAll = useCallback(async () => {
    setRefreshing(true);
    try {
      await refreshEnvCards();
      const data = await rootApi<RuntimeSettings>("settings/runtime");
      const snap = runtimeToDraft(data);
      setRt(data);
      setDraft(snap);
      setBaseline(snap);
    } finally {
      setRefreshing(false);
    }
  }, [refreshEnvCards]);

  useEffect(() => {
    void loadAll().catch((e) => {
      if (e instanceof Error) notice(e.message);
    });
  }, [loadAll, notice]);

  const runtimeDirty = useMemo(() => {
    if (!draft || !baseline) return false;
    return JSON.stringify(draft) !== JSON.stringify(baseline);
  }, [baseline, draft]);

  const anyDirty = runtimeDirty || sourcesDirty;

  useEffect(() => {
    registerDirtyHandler({
      isDirty: () => anyDirty,
      title: "放弃未保存的环境与配置？",
      description:
        runtimeDirty && sourcesDirty
          ? "「全局配置」与「频道信源」均有未保存修改，离开后将丢失这些改动。"
          : runtimeDirty
            ? "「全局配置 (.env)」存在尚未保存的修改，离开后将丢失。"
            : "「频道新闻数据源」存在尚未保存的修改，离开后将丢失。",
    });
    return () => registerDirtyHandler(null);
  }, [anyDirty, registerDirtyHandler, runtimeDirty, sourcesDirty]);

  const handleSaveRuntime = async () => {
    if (!draft || !baseline || saving) return;

    const reqBody: Record<string, unknown> = {};
    for (const key of Object.keys(draft) as (keyof RuntimeDraft)[]) {
      const val = draft[key];
      const baseVal = baseline[key];
      if (val !== baseVal) {
        reqBody[key] = typeof val === "string" ? val.trim() : val;
      }
    }
    if ("llm_provider" in reqBody) {
      reqBody.llm_base_url = draft.llm_base_url.trim();
      reqBody.llm_model = draft.llm_model.trim();
    }
    for (const secKey of [
      "llm_api_key",
      "tts_api_key",
      "volc_tts_api_key",
      "youtube_client_secret",
      "x_bearer_token",
      "twitterapi_io_key",
      "github_token",
      "openrouter_api_key",
      "artificial_analysis_api_key",
    ]) {
      if (!reqBody[secKey]) delete reqBody[secKey];
    }
    for (const clrKey of [
      "clear_llm_api_key",
      "clear_tts_api_key",
      "clear_volc_tts_api_key",
      "clear_youtube_client_secret",
      "clear_x_bearer_token",
      "clear_twitterapi_io_key",
      "clear_github_token",
      "clear_openrouter_api_key",
      "clear_artificial_analysis_api_key",
    ]) {
      if (!reqBody[clrKey]) delete reqBody[clrKey];
    }

    if ("llm_base_url" in reqBody && !/^https?:\/\/\S+$/i.test(String(reqBody.llm_base_url))) {
      setTab("llm");
      notice("请填写有效的 HTTP/HTTPS 大模型网关地址");
      return;
    }
    if ("llm_model" in reqBody && !String(reqBody.llm_model)) {
      setTab("llm");
      notice("写稿模型名称不能为空");
      return;
    }

    if (Object.keys(reqBody).length === 0) {
      setBaseline(draft);
      notice("当前没有需要保存的全局配置更改");
      return;
    }

    setSaving(true);
    try {
      const updated = await rootApi<RuntimeSettings>("settings/runtime", {
        method: "PUT",
        body: reqBody,
      });
      const snap = runtimeToDraft(updated);
      setRt(updated);
      setDraft(snap);
      setBaseline(snap);
      await refreshEnvCards();
      notice(
        updated.restart_required
          ? "配置已写入 .env（更改目录或 Web 监听设置需重启 ./studio-ui.sh restart 生效）"
          : "全局配置已保存并热生效",
      );
    } catch (err) {
      notice(err instanceof Error ? err.message : "保存全局配置失败");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mx-auto max-w-[1060px] space-y-4 pb-20">
      {/* Header & Subtabs */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SegmentedControl<EnvTabId>
          value={tab}
          onChange={setTab}
          ariaLabel="全局环境与系统分区"
          className="flex-wrap max-w-full"
          options={ENV_TABS}
        />

        <Button
          size="sm"
          variant="secondary"
          pill
          disabled={refreshing}
          onClick={() => void loadAll().then(() => notice("已刷新环境与配置状态"))}
        >
          <RefreshCw className={cn("h-3.5 w-3.5", refreshing && "animate-spin")} />
          刷新检测
        </Button>
      </div>

      {/* Restart Required Banner */}
      {rt?.restart_required && (
        <Subcard className="flex items-center gap-2.5 border-[var(--amber)]/35 bg-[var(--amber-soft)] px-4 py-3 text-[12.5px]">
          <AlertTriangle className="h-4 w-4 shrink-0 text-[var(--amber)]" />
          <span>
            检测到输出/缓存目录或 Web 服务监听设置（Host / 端口 / 允许域名）已修改，请在终端执行{" "}
            <code className="rounded bg-black/10 px-1.5 py-0.5 font-mono dark:bg-white/10">
              ./studio-ui.sh restart
            </code>{" "}
            重启后台服务使新配置完全生效。
          </span>
        </Subcard>
      )}

      {/* Active Tab Content */}
      {tab === "overview" && <EnvOverviewTab onJumpTab={setTab} />}

      {tab === "llm" &&
        (rt && draft ? (
          <EnvLlmTab rt={rt} draft={draft} setDraft={setDraft} />
        ) : (
          <Card className="p-8 text-center text-[13px] text-[var(--muted)]">
            正在读取大模型与语音引擎配置…
          </Card>
        ))}

      {tab === "models" &&
        (draft ? (
          <EnvModelsTab draft={draft} setDraft={setDraft} />
        ) : (
          <Card className="p-8 text-center text-[13px] text-[var(--muted)]">
            正在读取本地模型状态…
          </Card>
        ))}

      {tab === "sources" &&
        (rt && draft ? (
          <EnvSourcesTab
            rt={rt}
            draft={draft}
            setDraft={setDraft}
            onSourcesDirtyChange={setSourcesDirty}
          />
        ) : (
          <Card className="p-8 text-center text-[13px] text-[var(--muted)]">
            正在读取资讯源与频道设置…
          </Card>
        ))}

      {tab === "system" &&
        (rt && draft ? (
          <EnvSystemTab rt={rt} draft={draft} setDraft={setDraft} />
        ) : (
          <Card className="p-8 text-center text-[13px] text-[var(--muted)]">
            正在读取账号与系统配置…
          </Card>
        ))}

      {/* Sticky Dirty Bar */}
      {runtimeDirty && (
        <div className="apple-fade fixed bottom-5 left-1/2 z-40 flex -translate-x-1/2 items-center gap-3 rounded-full border border-[var(--edge-strong)] bg-[var(--surface-elevated)] px-5 py-2.5 shadow-[var(--shadow-lg)]">
          <span className="text-[12.5px] font-semibold text-[var(--ink)]">
            「全局配置 (.env)」有未保存的更改
          </span>
          <Button
            size="sm"
            variant="ghost"
            pill
            onClick={() => {
              if (baseline) setDraft(baseline);
              notice("已还原未保存配置");
            }}
          >
            <RotateCcw className="h-3.5 w-3.5" />
            放弃
          </Button>
          <Button
            size="sm"
            variant="primary"
            pill
            disabled={saving}
            onClick={handleSaveRuntime}
          >
            <Save className="h-3.5 w-3.5" />
            {saving ? "保存中…" : "保存配置"}
          </Button>
        </div>
      )}
    </div>
  );
}
