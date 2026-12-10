import React, { useEffect, useState } from "react";
import { useStudio } from "../../context/StudioContext";
import { explainerApi } from "../../lib/api";
import { formatPadTwo } from "../../lib/format";
import type { ExplainerDetail } from "../../lib/types";
import { Button, Field, Modal } from "../ui/Primitives";

export function ExplainerCreateModal() {
  const {
    explainerCreateOpen,
    setExplainerCreateOpen,
    explainerEpisodes,
    loadExplainerOverview,
    notice,
  } = useStudio();

  const [episodeId, setEpisodeId] = useState("");
  const [episodeNumber, setEpisodeNumber] = useState("02");
  const [seriesTitle, setSeriesTitle] = useState("AI 黑盒手记");
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!explainerCreateOpen) return;
    setEpisodeNumber(formatPadTwo(explainerEpisodes.length + 1));
    setEpisodeId(`ep${formatPadTwo(explainerEpisodes.length + 1)}-topic`);
    setSeriesTitle("AI 黑盒手记");
    setTitle("");
  }, [explainerCreateOpen, explainerEpisodes.length]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!episodeId.trim() || !title.trim() || busy) return;
    setBusy(true);
    try {
      const created = await explainerApi<ExplainerDetail>("episodes", {
        method: "POST",
        body: {
          episode_id: episodeId.trim(),
          episode_number: episodeNumber.trim() || "02",
          series_title: seriesTitle.trim() || "AI 黑盒手记",
          title: title.trim(),
        },
      });
      setExplainerCreateOpen(false);
      await loadExplainerOverview(created.episode.episode_id);
      notice(`已创建空白剧集 ${created.episode.episode_id}`);
    } catch (err) {
      notice(err instanceof Error ? err.message : "创建剧集失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={explainerCreateOpen}
      onClose={() => setExplainerCreateOpen(false)}
      title="新建空白科普剧集"
      maxWidth="max-w-[480px]"
    >
      <form onSubmit={handleSubmit} className="space-y-4 p-5">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="剧集 ID（英文 / 数字）">
            <input
              required
              pattern="[A-Za-z0-9][A-Za-z0-9._-]*"
              value={episodeId}
              onChange={(e) => setEpisodeId(e.target.value)}
              placeholder="ep02-attention"
              className="apple-input w-full font-mono"
            />
          </Field>
          <Field label="期号">
            <input
              required
              value={episodeNumber}
              onChange={(e) => setEpisodeNumber(e.target.value)}
              className="apple-input w-full font-mono"
            />
          </Field>
        </div>

        <Field label="系列名称">
          <input
            required
            value={seriesTitle}
            onChange={(e) => setSeriesTitle(e.target.value)}
            className="apple-input w-full"
          />
        </Field>

        <Field label="剧集主标题">
          <input
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="例如：1 分钟看懂 Self-Attention 是怎么对齐词与词的？"
            className="apple-input w-full"
          />
        </Field>

        <div className="flex justify-end gap-2 pt-2">
          <Button
            variant="secondary"
            pill
            onClick={() => setExplainerCreateOpen(false)}
          >
            取消
          </Button>
          <Button type="submit" variant="primary" pill disabled={busy}>
            {busy ? "创建中…" : "创建并载入"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
