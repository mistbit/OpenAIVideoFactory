"""Offline unit tests for leaderboard charts, edition compilation, and Bilibili 16:9 rendering."""

from __future__ import annotations

import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

import bilibili_publish
import channels
import hexmedia
import leaderboard_edition as le
import leaderboards as lb
import local_editor
from leaderboard_charts import PANEL_H, PANEL_W, LeaderboardPanelRenderer


def _write_tone_wav(path: Path, seconds: float = 0.7, rate: int = 24000, freq: float = 340.0) -> Path:
    t = np.arange(int(seconds * rate), dtype=np.float32) / rate
    env = 0.5 + 0.5 * np.sin(2 * np.pi * 3.0 * t)
    samples = (0.22 * env * np.sin(2 * np.pi * freq * t) * 32767).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(samples.tobytes())
    return path


def _sample_snapshot() -> lb.WeeklyLeaderboardSnapshot:
    return lb.WeeklyLeaderboardSnapshot(
        week="2026-W50",
        snapshot_date="2026-12-09",
        fetched_at="2026-12-09T03:00:00Z",
        boards={
            "openrouter_usage": lb.BoardSnapshot(
                id="openrouter_usage",
                title_zh="OpenRouter 全球 API 周调用量榜",
                title_en="OpenRouter Weekly Token Usage",
                category="usage",
                source_name="OpenRouter",
                source_url="https://openrouter.ai/rankings",
                attribution="Source: OpenRouter",
                data_as_of="2026-12-08",
                fetched_at="2026-12-09T03:00:00Z",
                status="ok",
                unit="tokens",
                entries=[
                    lb.LeaderboardEntry(
                        rank=1,
                        model_id="deepseek/deepseek-v4.1-flash-20261017",
                        name="DeepSeek: DeepSeek V4.1 Flash 1017",
                        creator="deepseek",
                        score=72.16e12,
                        metric_label="tokens",
                        is_open_weights=True,
                        price_blended_1m=0.065,
                        throughput_tps=568.0,
                        wow_change=-0.35,
                    ),
                    lb.LeaderboardEntry(
                        rank=2,
                        model_id="z-ai/glm-5.3-flash-20260826",
                        name="Z.ai: GLM 5.3 Flash",
                        creator="z-ai",
                        score=13.46e12,
                        metric_label="tokens",
                        is_open_weights=True,
                        price_blended_1m=0.0775,
                        throughput_tps=209.0,
                        wow_change=0.213,
                    ),
                    lb.LeaderboardEntry(
                        rank=3,
                        model_id="anthropic/claude-opus-5.5-20260921",
                        name="Anthropic: Claude Opus 5.5",
                        creator="anthropic",
                        score=10.21e12,
                        metric_label="tokens",
                        is_open_weights=False,
                        price_blended_1m=8.0,
                        throughput_tps=193.0,
                        wow_change=0.439,
                    ),
                    lb.LeaderboardEntry(
                        rank=4,
                        model_id="amazon/ergo-1.0-20261201",
                        name="Amazon Ergo",
                        creator="amazon",
                        score=3.16e12,
                        metric_label="tokens",
                        is_open_weights=True,
                        price_blended_1m=1.18,
                        wow_change=117.16,
                    ),
                ],
                meta={
                    "open_weight_token_share": 0.797,
                    "chinese_lab_token_share": 0.708,
                },
            ),
            "artificial_analysis": lb.BoardSnapshot(
                id="artificial_analysis",
                title_zh="Artificial Analysis 智力·价格·速度综合榜",
                title_en="Artificial Analysis",
                category="economics",
                source_name="Artificial Analysis",
                source_url="https://artificialanalysis.ai/leaderboards/models",
                attribution="Source: Artificial Analysis",
                data_as_of="2026-12-09",
                fetched_at="2026-12-09T03:00:00Z",
                status="ok",
                unit="intelligence_index",
                entries=[
                    lb.LeaderboardEntry(
                        rank=1,
                        model_id="claude-fable-5-2",
                        name="Claude Fable 5.2 (max)",
                        creator="Anthropic",
                        score=64.77,
                        metric_label="intelligence_index",
                        is_open_weights=False,
                        price_blended_1m=16.0,
                        throughput_tps=111.0,
                    ),
                    lb.LeaderboardEntry(
                        rank=2,
                        model_id="gpt-6-2-astra",
                        name="GPT-6.2 Astra (max)",
                        creator="OpenAI",
                        score=62.19,
                        metric_label="intelligence_index",
                        is_open_weights=False,
                        price_blended_1m=16.0,
                        throughput_tps=38.0,
                    ),
                    lb.LeaderboardEntry(
                        rank=3,
                        model_id="claude-opus-5-5",
                        name="Claude Opus 5.5 (max)",
                        creator="Anthropic",
                        score=59.12,
                        metric_label="intelligence_index",
                        is_open_weights=False,
                        price_blended_1m=8.0,
                        throughput_tps=119.0,
                    ),
                    lb.LeaderboardEntry(
                        rank=4,
                        model_id="gemini-4-hydrogen",
                        name="Gemini 4 Hydrogen (xhigh)",
                        creator="Google",
                        score=54.1,
                        metric_label="intelligence_index",
                        is_open_weights=False,
                        price_blended_1m=3.0,
                        throughput_tps=183.0,
                    ),
                    lb.LeaderboardEntry(
                        rank=5,
                        model_id="deepseek-v4-1-flash",
                        name="DeepSeek V4.1 Flash",
                        creator="DeepSeek",
                        score=46.5,
                        metric_label="intelligence_index",
                        is_open_weights=True,
                        price_blended_1m=0.45,
                        throughput_tps=260.0,
                    ),
                ],
            ),
            "lmarena_webdev": lb.BoardSnapshot(
                id="lmarena_webdev",
                title_zh="LMArena 网页编程竞技场 (WebDev)",
                title_en="LMArena WebDev Arena",
                category="coding",
                source_name="LMArena",
                source_url="https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset",
                attribution="Source: LMArena",
                data_as_of="2026-12-04",
                fetched_at="2026-12-09T03:00:00Z",
                status="ok",
                unit="elo",
                entries=[
                    lb.LeaderboardEntry(rank=1, model_id="claude-opus-5-5", name="Claude Opus 5.5 (Max)", creator="anthropic", score=1818, metric_label="elo"),
                    lb.LeaderboardEntry(rank=2, model_id="claude-fable-5-2", name="Claude Fable 5.2 (xHigh)", creator="anthropic", score=1818, metric_label="elo"),
                    lb.LeaderboardEntry(rank=3, model_id="gpt-6-2-astra", name="GPT-6.2 Astra (Max)", creator="openai", score=1771, metric_label="elo"),
                ],
            ),
            "lmarena_agent": lb.BoardSnapshot(
                id="lmarena_agent",
                title_zh="LMArena 智能体竞技场 (Agent)",
                title_en="LMArena Agent Arena",
                category="arena",
                source_name="LMArena",
                source_url="https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset",
                attribution="Source: LMArena",
                data_as_of="2026-12-04",
                fetched_at="2026-12-09T03:00:00Z",
                status="ok",
                unit="agent_score",
                entries=[
                    lb.LeaderboardEntry(rank=1, model_id="claude-fable-5-2", name="Claude Fable 5.2 (Max)", creator="anthropic", score=0.3341, metric_label="agent_score"),
                    lb.LeaderboardEntry(rank=2, model_id="claude-opus-5-5", name="Claude Opus 5.5 (Max)", creator="anthropic", score=0.2471, metric_label="agent_score"),
                    lb.LeaderboardEntry(rank=3, model_id="gemini-4-neon", name="Gemini 4 Neon (xHigh)", creator="google", score=0.2131, metric_label="agent_score"),
                ],
            ),
            "livebench": lb.BoardSnapshot(
                id="livebench",
                title_zh="LiveBench 2.0 硬核防刷榜",
                title_en="LiveBench 2.0",
                category="reasoning",
                source_name="LiveBench",
                source_url="https://livebench.ai/",
                attribution="Source: LiveBench",
                data_as_of="2026-11-06",
                fetched_at="2026-12-09T03:00:00Z",
                status="ok",
                unit="overall_score",
                entries=[
                    lb.LeaderboardEntry(rank=1, model_id="gemini-4-neon", name="gemini-4-neon", score=87.44, metric_label="overall_score"),
                    lb.LeaderboardEntry(rank=2, model_id="claude-fable-5-2", name="claude-fable-5.2", score=84.88, metric_label="overall_score"),
                ],
            ),
            "huggingface_trending": lb.BoardSnapshot(
                id="huggingface_trending",
                title_zh="Hugging Face 开源模型热榜",
                title_en="Hugging Face Trending",
                category="opensource",
                source_name="Hugging Face",
                source_url="https://huggingface.co/models",
                attribution="Source: Hugging Face",
                data_as_of="2026-12-09",
                fetched_at="2026-12-09T03:00:00Z",
                status="ok",
                unit="trending_score",
                entries=[
                    lb.LeaderboardEntry(rank=1, model_id="amazon/Ergo", name="Ergo", creator="amazon", score=1421.0, metric_label="trending_score", is_open_weights=True),
                ],
            ),
        },
    )


class LeaderboardVideoTests(unittest.TestCase):
    def test_channel_and_bilibili_partition_registered(self) -> None:
        ch = channels.get_channel("leaderboards")
        self.assertEqual(ch.storage_subdir, "leaderboards")
        self.assertEqual(len(ch.sections), 5)
        self.assertEqual(bilibili_publish.DEFAULT_CHANNEL_TID["leaderboards"], 231)

    def test_chart_renderers_all_kinds_and_stages(self) -> None:
        snap = _sample_snapshot()
        chart_data = le.build_chart_data(snap)
        kind_map = {
            "lb-usage": "rank_bars",
            "lb-divergence": "split_pk",
            "lb-coding": "rank_bars",
            "lb-value": "scatter_quad",
            "lb-picks": "takeaway_grid",
        }
        self.assertEqual(set(chart_data.keys()), set(kind_map.keys()))

        for sid, kind in kind_map.items():
            for stage in (0, 1, 2):
                renderer = LeaderboardPanelRenderer(
                    kind,
                    chart_data[sid],
                    "#38bdf8",
                    3.5,
                    reveal=f"step:{stage}",
                )
                for ts in (0.0, 0.6, 2.5):
                    img = renderer.frame(ts)
                    self.assertEqual(img.size, (PANEL_W, PANEL_H))
                    arr = np.asarray(img)
                    self.assertGreater(int(arr[..., 3].max()), 0)
                if kind in {"rank_bars", "takeaway_grid"} and stage > 0:
                    self.assertTrue(renderer.is_settled(2.5))

    def test_brief_script_and_offline_bilibili_e2e_render(self) -> None:
        snap = _sample_snapshot()
        brief, script, chart_data = le.build_leaderboard_brief_and_script(snap, use_llm=False)
        self.assertEqual(brief.channel, "leaderboards")
        self.assertEqual(len(brief.stories), 5)
        self.assertEqual(len(script.stories), 5)
        script.check_sources(brief)
        for st in script.stories:
            for line in st.narration:
                self.assertNotIn("$", line)

        with tempfile.TemporaryDirectory() as tmp:
            store_dir = Path(tmp) / "leaderboards"
            folder = le.prepare_leaderboard_edition(snap, output_dir=store_dir, use_llm=False)
            self.assertTrue((folder / "chart_data.json").is_file())
            self.assertTrue((folder / "coverage.json").is_file())
            saved_brief = json.loads((folder / "brief.json").read_text(encoding="utf-8"))
            for src in saved_brief["stories"]:
                rel = src.get("evidence_image")
                self.assertTrue(rel and (folder / rel).is_file())
                with Image.open(folder / rel) as p_img:
                    self.assertEqual(p_img.size, (PANEL_W, PANEL_H))
            cov_json = json.loads((folder / "coverage.json").read_text(encoding="utf-8"))
            self.assertEqual(len(cov_json["sources"]), len(snap.boards))
            self.assertEqual(local_editor.editions(store_dir), [folder])

            def fake_anchor_audio(lines, cache_dir, **kwargs):
                return [
                    _write_tone_wav(Path(cache_dir) / f"line-{i:03d}.wav", seconds=0.55)
                    for i, _ in enumerate(lines)
                ]

            with (
                patch.object(local_editor, "anchor_audio", side_effect=fake_anchor_audio),
                patch.object(
                    local_editor,
                    "ensure_publish_titles",
                    return_value={"titles": [], "tags": []},
                ),
            ):
                result = le.render_leaderboard_edition(
                    folder,
                    targets=("bilibili",),
                    output_dir=store_dir,
                )

            self.assertIn("bilibili", result["deliveries"])
            version = result["deliveries"]["bilibili"]["version"]
            rdir = local_editor.render_dir(folder, version)
            self.assertTrue((rdir / "video.mp4").is_file())
            with Image.open(rdir / "cover.jpg") as cover:
                self.assertEqual(cover.size, (1920, 1080))
            self.assertTrue((rdir / "captions.srt").is_file())
            quality = json.loads((rdir / "quality.json").read_text(encoding="utf-8"))
            self.assertEqual(quality["dimensions"], [1920, 1080])
            self.assertEqual(quality["target"], "bilibili")
            chapters = json.loads((rdir / "chapters.json").read_text(encoding="utf-8"))
            # Opening + 5 stories + Closing (+ optional section cards)
            self.assertGreaterEqual(len(chapters), 7)
            hexmedia.verify_film(
                rdir,
                chapters,
                quality["duration_seconds"],
                dimensions=(1920, 1080),
            )

    def test_web_console_leaderboard_routes_and_edition_previews(self) -> None:
        snap = _sample_snapshot()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "output"
            ai_root = root / "hex2077"
            lb_root = root / "leaderboards"
            ai_root.mkdir(parents=True)
            lb_root.mkdir(parents=True)

            client = TestClient(local_editor.create_app(ai_root))

            # Empty state before any snapshot exists
            empty_res = client.get("/api/leaderboards/status")
            self.assertEqual(empty_res.status_code, 200)
            empty_body = empty_res.json()
            self.assertFalse(empty_body["has_snapshot"])
            self.assertEqual(empty_body["boards"], [])

            # POST /api/leaderboards/fetch requires X-Editor header
            unauth = client.post("/api/leaderboards/fetch", json={})
            self.assertEqual(unauth.status_code, 403)

            with patch.object(lb, "fetch_weekly_snapshot", return_value=snap):
                fetch_res = client.post(
                    "/api/leaderboards/fetch",
                    headers={"X-Editor": "studio"},
                    json={},
                )
            self.assertEqual(fetch_res.status_code, 200, fetch_res.text)
            fetched = fetch_res.json()
            self.assertTrue(fetched["has_snapshot"])
            self.assertEqual(fetched["week"], "2026-W50")
            self.assertEqual(fetched["ok_count"], len(snap.boards))
            self.assertTrue((lb_root / "weekly" / "2026-W50.json").is_file())

            # Populated status endpoint
            status_res = client.get("/api/leaderboards/status")
            self.assertEqual(status_res.status_code, 200)
            self.assertEqual(status_res.json()["week"], "2026-W50")
            self.assertEqual(status_res.json()["history_count"], 1)

            # Prepare edition and verify /api/edition exposes chart preview & coverage
            folder = le.prepare_leaderboard_edition(snap, output_dir=lb_root, use_llm=False)
            eid = f"{folder.parent.name}_{folder.name}"
            ed_res = client.get(f"/api/edition/{eid}?channel=leaderboards")
            self.assertEqual(ed_res.status_code, 200, ed_res.text)
            ed_json = ed_res.json()
            self.assertEqual(ed_json["channel"], "leaderboards")
            self.assertEqual(ed_json["coverage"]["total"], len(snap.boards))
            self.assertEqual(ed_json["coverage"]["ok"], len(snap.boards))
            self.assertTrue(ed_json["stories"][0]["evidence"])
            img_url = ed_json["stories"][0]["evidence"][0]["image"]
            self.assertIn("?channel=leaderboards", img_url)
            img_resp = client.get(img_url)
            self.assertEqual(img_resp.status_code, 200)


if __name__ == "__main__":
    unittest.main()
