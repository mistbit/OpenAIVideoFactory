import React, { useCallback, useEffect, useState } from "react";
import { Globe, Pencil, Plus, RefreshCw, RotateCcw, Save, Trash2, Trophy } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { rootApi } from "../../lib/api";
import { cn } from "../../lib/format";
import type {
  ChannelInfo,
  ChannelSourcesData,
  FeedItem,
  LeaderboardsStatus,
  RuntimeSettings,
} from "../../lib/types";
import { Button, Card, Field, StatusPill, Subcard, Switch } from "../ui/Primitives";
import type { RuntimeDraft } from "./types";

function buildSourcesPayload(st: ChannelSourcesData) {
  return {
    source_kind: st.source_kind || "multi_source",
    digest_url_template: String(st.digest_url_template || "").trim(),
    target_count: Math.max(3, Math.min(30, Number(st.target_count) || 12)),
    disabled_urls: (st.feeds || []).filter((f) => !f.custom && !f.enabled).map((f) => f.url),
    custom_feeds: (st.feeds || [])
      .filter((f) => f.custom)
      .map((f) => ({
        url: String(f.url || "").trim(),
        name: String(f.name || "").trim(),
        section: String(f.section || "").trim(),
        kind: f.kind || "rss",
        tier: f.tier || "media",
        require_topic: Boolean(f.require_topic),
        exclude_deals: Boolean(f.exclude_deals),
        enabled: Boolean(f.enabled),
        custom: true,
      })),
  };
}

export function EnvSourcesTab({
  rt,
  draft,
  setDraft,
  onSourcesDirtyChange,
}: {
  rt: RuntimeSettings;
  draft: RuntimeDraft;
  setDraft: React.Dispatch<React.SetStateAction<RuntimeDraft | null>>;
  onSourcesDirtyChange: (dirty: boolean) => void;
}) {
  const {
    channels,
    setChannels,
    currentChannel,
    switchChannel,
    confirm,
    notice,
  } = useStudio();

  const [selectedCh, setSelectedCh] = useState(currentChannel || "ai");
  const [srcState, setSrcState] = useState<ChannelSourcesData | null>(null);
  const [srcBaseline, setSrcBaseline] = useState("");
  const [savingSrc, setSavingSrc] = useState(false);

  const [feedTests, setFeedTests] = useState<
    Record<string, { busy?: boolean; ok?: boolean; text?: string }>
  >({});

  // Custom feed builder
  const [addName, setAddName] = useState("");
  const [addUrl, setAddUrl] = useState("");
  const [addSection, setAddSection] = useState("");
  const [addKind, setAddKind] = useState<FeedItem["kind"]>("rss");
  const [addTier, setAddTier] = useState<FeedItem["tier"]>("media");
  const [addReqTopic, setAddReqTopic] = useState(false);

  // Custom channel creator/editor
  const [chFormOpen, setChFormOpen] = useState(false);
  const [editingChId, setEditingChId] = useState("");
  const [chIdInput, setChIdInput] = useState("");
  const [chLabelInput, setChLabelInput] = useState("");
  const [chAccentInput, setChAccentInput] = useState("#0f766e");
  const [chSectionsInput, setChSectionsInput] = useState("");
  const [chScopeInput, setChScopeInput] = useState("");
  const [savingCh, setSavingCh] = useState(false);

  // Leaderboards
  const [lbStatus, setLbStatus] = useState<LeaderboardsStatus | null>(null);
  const [fetchingLb, setFetchingLb] = useState(false);

  const loadSources = useCallback(async (chId: string) => {
    setSelectedCh(chId);
    setFeedTests({});
    const data = await rootApi<ChannelSourcesData>(`sources/${encodeURIComponent(chId)}`);
    setSrcState(data);
    setSrcBaseline(JSON.stringify(buildSourcesPayload(data)));
    if (chId === "leaderboards") {
      try {
        const lb = await rootApi<LeaderboardsStatus>("leaderboards/status");
        setLbStatus(lb);
      } catch {
        // optional
      }
    }
  }, []);

  useEffect(() => {
    void loadSources(currentChannel || "ai").catch((e) => {
      if (e instanceof Error) notice(e.message);
    });
  }, [loadSources, notice]);

  const sourcesDirty = Boolean(
    srcState &&
      srcState.channel !== "leaderboards" &&
      srcBaseline &&
      JSON.stringify(buildSourcesPayload(srcState)) !== srcBaseline,
  );

  useEffect(() => {
    onSourcesDirtyChange(sourcesDirty);
  }, [onSourcesDirtyChange, sourcesDirty]);

  const handleSaveSources = async () => {
    if (!srcState || savingSrc) return;
    const payload = buildSourcesPayload(srcState);
    if (payload.source_kind === "hex2077" && !payload.digest_url_template) {
      notice("请填写聚合日报 URL 模板");
      return;
    }
    setSavingSrc(true);
    try {
      const saved = await rootApi<ChannelSourcesData>(
        `sources/${encodeURIComponent(srcState.channel)}`,
        { method: "PUT", body: payload },
      );
      setSrcState(saved);
      setSrcBaseline(JSON.stringify(buildSourcesPayload(saved)));
      const refreshed = await rootApi<ChannelInfo[]>("channels").catch(() => null);
      if (Array.isArray(refreshed) && refreshed.length) setChannels(refreshed);
      notice(`已保存「${saved.label}」新闻信源配置`);
    } catch (err) {
      notice(err instanceof Error ? err.message : "保存信源失败");
    } finally {
      setSavingSrc(false);
    }
  };

  const handleResetSources = async () => {
    if (!srcState) return;
    const ok = await confirm({
      title: `恢复「${srcState.label}」默认信源？`,
      description: "将清除该频道的自定义 RSS/API 订阅及开关覆盖，还原为项目内置默认数据源。",
      confirmLabel: "恢复默认",
      destructive: true,
    });
    if (!ok) return;
    try {
      const reset = await rootApi<ChannelSourcesData>(
        `sources/${encodeURIComponent(srcState.channel)}/reset`,
        { method: "POST" },
      );
      setSrcState(reset);
      setSrcBaseline(JSON.stringify(buildSourcesPayload(reset)));
      setFeedTests({});
      notice(`已恢复「${reset.label}」默认新闻信源`);
    } catch (err) {
      notice(err instanceof Error ? err.message : "恢复默认信源失败");
    }
  };

  const handleTestFeed = async (feed: FeedItem) => {
    if (!srcState) return;
    setFeedTests((prev) => ({ ...prev, [feed.url]: { busy: true } }));
    try {
      const res = await rootApi<{
        ok: boolean;
        received?: number;
        elapsed_ms?: number;
        sample_title?: string;
        error?: string;
      }>("sources/test", {
        method: "POST",
        body: { channel: srcState.channel, feed },
      });
      setFeedTests((prev) => ({
        ...prev,
        [feed.url]: {
          ok: Boolean(res.ok),
          text: res.ok
            ? `正常 · ${res.received} 条 (${res.elapsed_ms}ms)${res.sample_title ? " · " + res.sample_title : ""}`
            : `失败：${res.error || "不可达"}`,
        },
      }));
    } catch (err) {
      setFeedTests((prev) => ({
        ...prev,
        [feed.url]: {
          ok: false,
          text: err instanceof Error ? err.message : "测试失败",
        },
      }));
    }
  };

  const handleAddFeed = () => {
    if (!srcState) return;
    const name = addName.trim();
    const url = addUrl.trim();
    const section = addSection.trim() || srcState.sections?.[0] || "精选";
    if (!name) {
      notice("请填写订阅源名称");
      return;
    }
    if (!/^https?:\/\/\S+$/i.test(url)) {
      notice("订阅源地址必须以 http:// 或 https:// 开头");
      return;
    }
    if (srcState.feeds.some((f) => f.url === url)) {
      notice("列表中已存在相同 URL 的订阅源");
      return;
    }
    setSrcState({
      ...srcState,
      feeds: [
        ...srcState.feeds,
        {
          url,
          name,
          section,
          kind: addKind,
          tier: addTier,
          require_topic: addReqTopic,
          exclude_deals: false,
          enabled: true,
          custom: true,
        },
      ],
    });
    setAddName("");
    setAddUrl("");
    setAddReqTopic(false);
    notice("已添加到列表，请点击「保存信源配置」使其生效");
  };

  const handleCreateOrUpdateChannel = async () => {
    const cid = (editingChId || chIdInput).trim().toLowerCase();
    const label_zh = chLabelInput.trim();
    const accent = chAccentInput.trim() || "#0f766e";
    const sections = chSectionsInput
      .split(/[,，/、]+/)
      .map((s) => s.trim())
      .filter(Boolean);
    const scope_zh = chScopeInput.trim();

    if (!editingChId && !/^[a-z][a-z0-9_-]{1,23}$/.test(cid)) {
      notice("频道 ID 须为 2–24 位小写字母/数字/-/_，且以字母开头");
      return;
    }
    if (!label_zh || !sections.length) {
      notice("请填写频道名称及至少一个栏目");
      return;
    }
    setSavingCh(true);
    try {
      const res = editingChId
        ? await rootApi<{ channel: ChannelInfo; channels: ChannelInfo[] }>(
            `channels/${encodeURIComponent(editingChId)}`,
            {
              method: "PUT",
              body: { label_zh, accent, sections, scope_zh },
            },
          )
        : await rootApi<{ channel: ChannelInfo; channels: ChannelInfo[] }>("channels", {
            method: "POST",
            body: { id: cid, label_zh, accent, sections, scope_zh },
          });
      setChannels(res.channels || channels);
      setChFormOpen(false);
      setEditingChId("");
      await loadSources(res.channel.id);
      notice(
        editingChId
          ? `已更新自定义频道「${label_zh}」`
          : `已创建自定义频道「${label_zh}」，可在下方添加 RSS / API 订阅源`,
      );
    } catch (err) {
      notice(err instanceof Error ? err.message : "保存频道失败");
    } finally {
      setSavingCh(false);
    }
  };

  const handleDeleteChannel = async () => {
    if (!srcState) return;
    const targetId = srcState.channel;
    const ok = await confirm({
      title: `删除自定义频道「${srcState.label}」？`,
      description:
        "将从配置移除该频道及其自定义信源映射（已生成的历史视频目录保留在磁盘上）。",
      confirmLabel: "删除频道",
      destructive: true,
    });
    if (!ok) return;
    try {
      const res = await rootApi<{ channels: ChannelInfo[] }>(
        `channels/${encodeURIComponent(targetId)}`,
        { method: "DELETE" },
      );
      setChannels(res.channels || channels);
      if (currentChannel === targetId) {
        await switchChannel("ai");
      }
      await loadSources("ai");
      notice(`已删除自定义频道「${targetId}」`);
    } catch (err) {
      notice(err instanceof Error ? err.message : "删除频道失败");
    }
  };

  const curMeta = channels.find((c) => c.id === selectedCh);
  const isCustomCh = Boolean(curMeta && curMeta.builtin === false);
  const updateDraft = <K extends keyof RuntimeDraft>(key: K, value: RuntimeDraft[K]) => {
    setDraft((prev) => (prev ? { ...prev, [key]: value } : prev));
  };

  return (
    <div className="space-y-4">
      <Card className="space-y-4 p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Globe className="h-4 w-4 text-[var(--accent-text)]" />
            <h3 className="text-[15.5px] font-bold text-[var(--ink)]">
              资讯频道与订阅源配置
            </h3>
            {sourcesDirty && <StatusPill tone="dirty">信源未保存</StatusPill>}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={selectedCh}
              onChange={(e) => void loadSources(e.target.value)}
              aria-label="选择配置频道"
              className="apple-input py-1.5 text-[12.5px] font-semibold"
            >
              {channels.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label} ({c.id})
                </option>
              ))}
            </select>

            <Button
              size="sm"
              variant="secondary"
              onClick={() => {
                setEditingChId("");
                setChIdInput("");
                setChLabelInput("");
                setChAccentInput("#0f766e");
                setChSectionsInput("");
                setChScopeInput("");
                setChFormOpen((v) => !v || Boolean(editingChId));
              }}
            >
              <Plus className="h-3.5 w-3.5" />
              新建频道
            </Button>

            {isCustomCh && curMeta && srcState && (
              <>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    setEditingChId(curMeta.id);
                    setChIdInput(curMeta.id);
                    setChLabelInput(curMeta.label || "");
                    setChAccentInput(curMeta.accent || "#0f766e");
                    setChSectionsInput((srcState.sections || curMeta.sections || []).join(", "));
                    setChScopeInput(curMeta.scope || "");
                    setChFormOpen(true);
                  }}
                >
                  <Pencil className="h-3.5 w-3.5" />
                  编辑
                </Button>
                <Button size="sm" variant="danger" onClick={handleDeleteChannel}>
                  <Trash2 className="h-3.5 w-3.5" />
                  删除
                </Button>
              </>
            )}
          </div>
        </div>

        {/* Create/Edit Custom Channel Form */}
        {chFormOpen && (
          <Subcard className="space-y-3 border-[var(--accent)]/35 bg-[var(--accent-soft)] p-4">
            <div className="text-[13.5px] font-bold text-[var(--ink)]">
              {editingChId ? `编辑频道 · ${editingChId}` : "新建自定义频道"}
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="频道 ID (小写英文)">
                <input
                  value={chIdInput}
                  disabled={Boolean(editingChId)}
                  onChange={(e) => setChIdInput(e.target.value)}
                  placeholder="robotics"
                  className="apple-input w-full font-mono text-[12.5px]"
                />
              </Field>
              <Field label="频道名称">
                <input
                  value={chLabelInput}
                  onChange={(e) => setChLabelInput(e.target.value)}
                  placeholder="具身智能快讯"
                  className="apple-input w-full"
                />
              </Field>
              <Field label="主题强调色">
                <input
                  type="color"
                  value={/^#[0-9a-f]{6}$/i.test(chAccentInput) ? chAccentInput : "#0f766e"}
                  onChange={(e) => setChAccentInput(e.target.value)}
                  className="h-9 w-full cursor-pointer rounded-[10px] border border-[var(--edge)] bg-[var(--surface)] p-1"
                />
              </Field>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="栏目版块（逗号分隔）">
                <input
                  value={chSectionsInput}
                  onChange={(e) => setChSectionsInput(e.target.value)}
                  placeholder="核心发布, 科研前沿, 产业链"
                  className="apple-input w-full"
                />
              </Field>
              <Field label="内容领域描述（用于引导写稿 Prompt）">
                <input
                  value={chScopeInput}
                  onChange={(e) => setChScopeInput(e.target.value)}
                  placeholder="聚焦人形机器人与具身大模型产业新闻"
                  className="apple-input w-full"
                />
              </Field>
            </div>
            <div className="flex justify-end gap-2">
              <Button size="sm" variant="secondary" onClick={() => setChFormOpen(false)}>
                取消
              </Button>
              <Button
                size="sm"
                variant="primary"
                disabled={savingCh}
                onClick={handleCreateOrUpdateChannel}
              >
                {editingChId ? "保存频道" : "创建频道"}
              </Button>
            </div>
          </Subcard>
        )}

        {/* Leaderboard Special Panel */}
        {selectedCh === "leaderboards" && (
          <Subcard className="space-y-3 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Trophy className="h-4 w-4 text-[var(--amber)]" />
                <span className="text-[13.5px] font-bold text-[var(--ink)]">
                  AI 大模型周榜公开快照（LMSYS / SWE-bench / OpenCompass 等）
                </span>
              </div>
              <Button
                size="sm"
                variant="primary"
                pill
                disabled={fetchingLb}
                onClick={async () => {
                  setFetchingLb(true);
                  try {
                    const data = await rootApi<LeaderboardsStatus>("leaderboards/fetch", {
                      method: "POST",
                      body: {},
                    });
                    setLbStatus(data);
                    notice(`已抓取 ${data.week} 大模型周榜（成功 ${data.ok_count} 榜）`);
                  } catch (err) {
                    notice(err instanceof Error ? err.message : "抓取周榜失败");
                  } finally {
                    setFetchingLb(false);
                  }
                }}
              >
                <RefreshCw className={cn("h-3.5 w-3.5", fetchingLb && "animate-spin")} />
                {fetchingLb ? "抓取中…" : "立即抓取本周榜单"}
              </Button>
            </div>
            {lbStatus?.has_snapshot ? (
              <div className="grid gap-2 sm:grid-cols-3">
                {lbStatus.boards.map((b) => (
                  <div
                    key={b.id}
                    className="rounded-[10px] border border-[var(--edge)] bg-[var(--surface)] p-2.5 text-[12px]"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-[var(--ink)]">{b.title_zh}</span>
                      <StatusPill tone={b.status === "ok" ? "ready" : "error"}>
                        {b.status === "ok" ? `${b.count} 项` : "失败"}
                      </StatusPill>
                    </div>
                    <div className="mt-1 truncate text-[11px] text-[var(--muted)]">
                      Top 1: {b.top_model || "-"}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-[12px] text-[var(--muted)]">
                暂无历史榜单快照，点击右上角可立即采集并缓存。
              </p>
            )}
          </Subcard>
        )}

        {/* Source Config Form */}
        {srcState && selectedCh !== "leaderboards" && (
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="信源工作模式">
                <select
                  value={srcState.source_kind}
                  disabled={!isCustomCh && srcState.source_kind !== "hex2077"}
                  onChange={(e) => setSrcState({ ...srcState, source_kind: e.target.value })}
                  className="apple-input w-full"
                >
                  <option value="multi_source">multi_source · 多源 RSS / API 订阅精选</option>
                  <option value="hex2077">hex2077 · 何夕日报聚合页面</option>
                </select>
              </Field>
              <Field label="每期入选新闻数量上限 (3-30)">
                <input
                  type="number"
                  min={3}
                  max={30}
                  value={srcState.target_count}
                  onChange={(e) =>
                    setSrcState({
                      ...srcState,
                      target_count: Number(e.target.value) || 12,
                    })
                  }
                  className="apple-input w-full font-mono tabular-nums"
                />
              </Field>
              {srcState.source_kind === "hex2077" && (
                <Field label="聚合日报 URL 模板">
                  <input
                    value={srcState.digest_url_template}
                    onChange={(e) =>
                      setSrcState({ ...srcState, digest_url_template: e.target.value })
                    }
                    className="apple-input w-full font-mono text-[12px]"
                  />
                </Field>
              )}
            </div>

            {srcState.source_kind !== "hex2077" && (
              <>
                <div className="space-y-2">
                  {srcState.feeds.map((feed, idx) => {
                    const testInfo = feedTests[feed.url];
                    return (
                      <Subcard
                        key={feed.url}
                        className="flex flex-col gap-2 p-3 sm:flex-row sm:items-center sm:justify-between"
                      >
                        <div className="flex min-w-0 flex-1 items-start gap-2.5">
                          <Switch
                            checked={feed.enabled}
                            onChange={(v) => {
                              const nextFeeds = [...srcState.feeds];
                              nextFeeds[idx] = { ...feed, enabled: v };
                              setSrcState({ ...srcState, feeds: nextFeeds });
                            }}
                          />
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="text-[13px] font-bold text-[var(--ink)]">
                                {feed.name}
                              </span>
                              <span className="rounded bg-[var(--surface)] px-1.5 py-0.5 text-[10.5px] font-medium text-[var(--muted)]">
                                {feed.section}
                              </span>
                              {feed.custom && <StatusPill tone="indigo">自定义</StatusPill>}
                            </div>
                            <div className="truncate font-mono text-[11px] text-[var(--muted)]">
                              {feed.url}
                            </div>
                            {testInfo?.text && (
                              <div
                                className={cn(
                                  "mt-1 text-[11.5px]",
                                  testInfo.ok ? "text-[var(--green)]" : "text-[var(--red)]",
                                )}
                              >
                                {testInfo.text}
                              </div>
                            )}
                          </div>
                        </div>

                        <div className="flex shrink-0 items-center gap-1.5">
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={testInfo?.busy}
                            onClick={() => void handleTestFeed(feed)}
                          >
                            {testInfo?.busy ? "测试中…" : "测试连通"}
                          </Button>
                          {feed.custom && (
                            <Button
                              size="sm"
                              variant="ghost"
                              onClick={() =>
                                setSrcState({
                                  ...srcState,
                                  feeds: srcState.feeds.filter((f) => f !== feed),
                                })
                              }
                            >
                              删除
                            </Button>
                          )}
                        </div>
                      </Subcard>
                    );
                  })}
                </div>

                {/* Add custom feed row */}
                <Subcard className="space-y-3 p-3.5">
                  <div className="text-[12.5px] font-bold text-[var(--ink)]">
                    + 添加自定义订阅源
                  </div>
                  <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-5">
                    <input
                      value={addName}
                      onChange={(e) => setAddName(e.target.value)}
                      placeholder="名称（如 OpenAI Blog）"
                      className="apple-input text-[12px]"
                    />
                    <input
                      value={addUrl}
                      onChange={(e) => setAddUrl(e.target.value)}
                      placeholder="https://.../rss.xml"
                      className="apple-input font-mono text-[12px] lg:col-span-2"
                    />
                    <input
                      value={addSection}
                      onChange={(e) => setAddSection(e.target.value)}
                      placeholder={`归属板块（默认 ${srcState.sections?.[0] || "精选"}）`}
                      className="apple-input text-[12px]"
                    />
                    <div className="flex gap-2">
                      <select
                        value={addKind}
                        onChange={(e) => setAddKind(e.target.value as FeedItem["kind"])}
                        className="apple-input flex-1 text-[12px]"
                      >
                        <option value="rss">RSS / Atom</option>
                        <option value="hn_api">HN API</option>
                        <option value="github_repos_api">GitHub Repos</option>
                        <option value="spaceflight_api">Spaceflight</option>
                      </select>
                      <select
                        value={addTier}
                        onChange={(e) => setAddTier(e.target.value as FeedItem["tier"])}
                        className="apple-input flex-1 text-[12px]"
                      >
                        <option value="media">媒体</option>
                        <option value="official">官方</option>
                      </select>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <label className="inline-flex cursor-pointer items-center gap-2 text-[12px] text-[var(--muted)]">
                      <input
                        type="checkbox"
                        checked={addReqTopic}
                        onChange={(e) => setAddReqTopic(e.target.checked)}
                        className="h-4 w-4 accent-[var(--accent)]"
                      />
                      <span>仅收录命中频道主题关键词的文章</span>
                    </label>
                    <Button size="sm" variant="secondary" onClick={handleAddFeed}>
                      添加到列表
                    </Button>
                  </div>
                </Subcard>
              </>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--edge)] pt-3">
              <Button size="sm" variant="ghost" onClick={handleResetSources}>
                <RotateCcw className="h-3.5 w-3.5" />
                恢复默认信源
              </Button>
              <Button
                size="sm"
                variant="primary"
                pill
                disabled={!sourcesDirty || savingSrc}
                onClick={handleSaveSources}
              >
                <Save className="h-3.5 w-3.5" />
                {savingSrc ? "保存中…" : "保存信源配置"}
              </Button>
            </div>
          </div>
        )}
      </Card>

      {/* X / Twitter API Settings */}
      <Card className="space-y-4 p-5">
        <div>
          <h3 className="text-[15px] font-bold text-[var(--ink)]">
            X / Twitter 前沿一手动态接入（可选）
          </h3>
          <p className="text-[12px] text-[var(--muted)]">
            填写官方 Bearer Token 或第三方 twitterapi.io 密钥后，抓取器可一并追踪重点 AI 研究者与实验室动态。
          </p>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="X 数据源提供方">
            <select
              value={draft.x_provider}
              onChange={(e) =>
                updateDraft(
                  "x_provider",
                  e.target.value as "auto" | "official" | "twitterapi-io",
                )
              }
              className="apple-input w-full"
            >
              <option value="auto">auto（自动优先可用凭据）</option>
              <option value="official">official（X API v2）</option>
              <option value="twitterapi-io">twitterapi.io</option>
            </select>
          </Field>
          <Field label="跟踪账号列表（逗号分隔 Handle）">
            <input
              value={draft.x_accounts}
              onChange={(e) => updateDraft("x_accounts", e.target.value)}
              placeholder="OpenAI, AnthropicAI, karpathy"
              className="apple-input w-full font-mono text-[12px]"
            />
          </Field>
          <Field
            label={
              <span className="flex justify-between">
                <span>X Bearer Token</span>
                {rt.x_bearer_configured && !draft.clear_x_bearer_token && (
                  <button
                    type="button"
                    onClick={() => updateDraft("clear_x_bearer_token", true)}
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
              value={draft.x_bearer_token}
              disabled={draft.clear_x_bearer_token}
              onChange={(e) => updateDraft("x_bearer_token", e.target.value)}
              placeholder={
                draft.clear_x_bearer_token
                  ? "保存后清除"
                  : rt.x_bearer_configured
                    ? "已配置，留空保持不变"
                    : "未配置"
              }
              className="apple-input w-full"
            />
          </Field>
          <Field
            label={
              <span className="flex justify-between">
                <span>twitterapi.io Key</span>
                {rt.twitterapi_io_key_configured && !draft.clear_twitterapi_io_key && (
                  <button
                    type="button"
                    onClick={() => updateDraft("clear_twitterapi_io_key", true)}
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
              value={draft.twitterapi_io_key}
              disabled={draft.clear_twitterapi_io_key}
              onChange={(e) => updateDraft("twitterapi_io_key", e.target.value)}
              placeholder={
                draft.clear_twitterapi_io_key
                  ? "保存后清除"
                  : rt.twitterapi_io_key_configured
                    ? "已配置，留空保持不变"
                    : "未配置"
              }
              className="apple-input w-full"
            />
          </Field>
        </div>
      </Card>

      {/* GitHub & Leaderboard Optional API Credentials */}
      <Card className="space-y-4 p-5">
        <div>
          <h3 className="text-[15px] font-bold text-[var(--ink)]">
            开源榜与大模型周榜 API 凭据（可选）
          </h3>
          <p className="text-[12px] text-[var(--muted)]">
            不填也可零 Key 抓取公开榜单与开源项目；配置对应密钥可大幅提升 GitHub 配额或启用 OpenRouter / Artificial Analysis 官方接口回退。
          </p>
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field
            label={
              <span className="flex justify-between">
                <span>GITHUB_TOKEN</span>
                {rt.github_token_configured && !draft.clear_github_token && (
                  <button
                    type="button"
                    onClick={() => updateDraft("clear_github_token", true)}
                    className="text-[11px] font-semibold text-[var(--red)] hover:underline"
                  >
                    清除密钥
                  </button>
                )}
                {draft.clear_github_token && (
                  <button
                    type="button"
                    onClick={() => updateDraft("clear_github_token", false)}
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
              value={draft.github_token}
              disabled={draft.clear_github_token}
              onChange={(e) => updateDraft("github_token", e.target.value)}
              placeholder={
                draft.clear_github_token
                  ? "保存后清除"
                  : rt.github_token_configured
                    ? "已配置，留空不变"
                    : "ghp_...（提升 GitHub 配额）"
              }
              className="apple-input w-full"
            />
          </Field>

          <Field
            label={
              <span className="flex justify-between">
                <span>OPENROUTER_API_KEY</span>
                {rt.openrouter_api_key_configured && !draft.clear_openrouter_api_key && (
                  <button
                    type="button"
                    onClick={() => updateDraft("clear_openrouter_api_key", true)}
                    className="text-[11px] font-semibold text-[var(--red)] hover:underline"
                  >
                    清除密钥
                  </button>
                )}
                {draft.clear_openrouter_api_key && (
                  <button
                    type="button"
                    onClick={() => updateDraft("clear_openrouter_api_key", false)}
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
              value={draft.openrouter_api_key}
              disabled={draft.clear_openrouter_api_key}
              onChange={(e) => updateDraft("openrouter_api_key", e.target.value)}
              placeholder={
                draft.clear_openrouter_api_key
                  ? "保存后清除"
                  : rt.openrouter_api_key_configured
                    ? "已配置，留空不变"
                    : "可选（周榜接口密钥）"
              }
              className="apple-input w-full"
            />
          </Field>

          <Field
            label={
              <span className="flex justify-between">
                <span>ARTIFICIAL_ANALYSIS_KEY</span>
                {rt.artificial_analysis_api_key_configured &&
                  !draft.clear_artificial_analysis_api_key && (
                    <button
                      type="button"
                      onClick={() => updateDraft("clear_artificial_analysis_api_key", true)}
                      className="text-[11px] font-semibold text-[var(--red)] hover:underline"
                    >
                      清除密钥
                    </button>
                  )}
                {draft.clear_artificial_analysis_api_key && (
                  <button
                    type="button"
                    onClick={() => updateDraft("clear_artificial_analysis_api_key", false)}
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
              value={draft.artificial_analysis_api_key}
              disabled={draft.clear_artificial_analysis_api_key}
              onChange={(e) => updateDraft("artificial_analysis_api_key", e.target.value)}
              placeholder={
                draft.clear_artificial_analysis_api_key
                  ? "保存后清除"
                  : rt.artificial_analysis_api_key_configured
                    ? "已配置，留空不变"
                    : "可选（AA 排行榜密钥）"
              }
              className="apple-input w-full"
            />
          </Field>
        </div>
      </Card>
    </div>
  );
}
