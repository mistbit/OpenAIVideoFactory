"""Offline unit tests for leaderboards ingestion, diffing, insights, storage, and CLI."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

import httpx
import pyarrow as pa
import pyarrow.parquet as pq

import leaderboards as lb

ROOT = Path(__file__).resolve().parent.parent


def _wrap_next_f(payload_text: str) -> str:
    encoded = json.dumps(payload_text)
    return (
        "<!doctype html><html><head></head><body>"
        f"<script>self.__next_f.push([1,{encoded}])</script>"
        "</body></html>"
    )


def _parquet_bytes(rows: list[dict]) -> bytes:
    table = pa.Table.from_pylist(rows)
    buf = io.BytesIO()
    pq.write_table(table, buf)
    return buf.getvalue()


class LeaderboardIngestionTests(unittest.TestCase):
    def test_openrouter_rsc_catalog_precedence_and_shares(self) -> None:
        models_catalog = {
            "data": [
                {
                    "id": "deepseek/deepseek-v4.1-flash:tee",
                    "canonical_slug": "deepseek/deepseek-v4.1-flash-20261017",
                    "name": "DeepSeek V4.1 Flash (TEE)",
                    "is_open_weight": True,
                    "pricing": {"prompt": "0.000001", "completion": "0.000004"},
                },
                {
                    "id": "deepseek/deepseek-v4.1-flash",
                    "canonical_slug": "deepseek/deepseek-v4.1-flash-20261017",
                    "name": "DeepSeek V4.1 Flash",
                    "is_open_weight": True,
                    "pricing": {"prompt": "0.0000003", "completion": "0.0000012"},
                },
                {
                    "id": "anthropic/claude-opus-5.5",
                    "canonical_slug": "anthropic/claude-opus-5.5-20260921",
                    "name": "Claude Opus 5.5",
                    "is_open_weight": False,
                    "pricing": {"prompt": "0.000002", "completion": "0.000010"},
                },
            ]
        }
        queries = [
            {
                "dehydratedAt": 1796784157580,
                "queryKey": ["rankings", "models", {"view": "week"}],
                "state": {
                    "data": [
                        {
                            "date": "2026-12-08 00:00:00",
                            "model_permaslug": "anthropic/claude-opus-5.5-20260921",
                            "total_prompt_tokens": 2_000_000_000_000,
                            "total_completion_tokens": 500_000_000_000,
                            "total_native_tokens_reasoning": 500_000_000_000,
                            "count": 80_000_000,
                            "change": 0.43,
                        },
                        {
                            "date": "2026-12-08 00:00:00",
                            "model_permaslug": "deepseek/deepseek-v4.1-flash-20261017",
                            "total_prompt_tokens": 6_000_000_000_000,
                            "total_completion_tokens": 1_000_000_000_000,
                            "total_native_tokens_reasoning": 0,
                            "count": 500_000_000,
                            "change": -0.15,
                        },
                    ]
                },
            },
            {
                "dehydratedAt": 1796784157580,
                "queryKey": ["rankings", "performance"],
                "state": {
                    "data": [
                        {
                            "slug": "deepseek/deepseek-v4.1-flash-20261017",
                            "name": "DeepSeek: DeepSeek V4.1 Flash",
                            "author": "deepseek",
                            "p50_throughput": 580,
                            "p50_latency": 270,
                        }
                    ]
                },
            },
            {
                "dehydratedAt": 1796784157580,
                "queryKey": ["rankings", "apps"],
                "state": {
                    "data": {
                        "week": [
                            {
                                "app_id": 101,
                                "rank": 1,
                                "total_tokens": "15000000000000",
                                "total_requests": 300000,
                                "app": {"title": "Claude Code", "categories": ["cli-agent"]},
                            }
                        ]
                    }
                },
            },
            {
                "dehydratedAt": 1796784157580,
                "queryKey": ["rankings", "taskSpend"],
                "state": {"data": {"spend": {"windowDays": 30, "macroCategories": []}}},
            },
        ]
        rsc_html = _wrap_next_f("prefix" + "".join(json.dumps(q) for q in queries) + "suffix")

        def handler(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/api/v1/models":
                return httpx.Response(200, json=models_catalog)
            if req.url.path == "/rankings":
                return httpx.Response(200, text=rsc_html)
            return httpx.Response(404)

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            usage, apps = lb.fetch_openrouter(client)

        self.assertEqual(usage.status, "ok")
        self.assertEqual(usage.data_as_of, "2026-12-08")
        self.assertEqual(len(usage.entries), 2)
        first = usage.entries[0]
        self.assertEqual(first.model_id, "deepseek/deepseek-v4.1-flash-20261017")
        self.assertEqual(first.rank, 1)
        # Standard catalog entry (0.30 / 1.20) must NOT be overwritten by :tee (1.00 / 4.00)
        self.assertAlmostEqual(first.price_input_1m or 0.0, 0.30, places=3)
        self.assertAlmostEqual(first.price_output_1m or 0.0, 1.20, places=3)
        self.assertAlmostEqual(first.price_blended_1m or 0.0, 0.525, places=3)
        self.assertEqual(first.throughput_tps, 580)
        self.assertAlmostEqual(usage.meta["open_weight_token_share"], 0.7, places=3)
        self.assertAlmostEqual(usage.meta["chinese_lab_token_share"], 0.7, places=3)
        self.assertIn("task_spend", usage.meta)

        self.assertEqual(apps.status, "ok")
        self.assertEqual(apps.entries[0].name, "Claude Code")

    def test_openrouter_daily_api_fallback(self) -> None:
        def handler(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/api/v1/models":
                return httpx.Response(200, json={"data": []})
            if req.url.path == "/rankings":
                return httpx.Response(503, text="down")
            if req.url.path == "/api/v1/datasets/rankings-daily":
                self.assertEqual(req.headers.get("Authorization"), "Bearer sk-or-test")
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            {
                                "date": "2026-12-07",
                                "model_permaslug": "deepseek/deepseek-v4.1-flash",
                                "total_prompt_tokens": 1000,
                                "total_completion_tokens": 500,
                                "total_native_tokens_reasoning": 0,
                                "count": 10,
                            },
                            {
                                "date": "2026-12-08",
                                "model_permaslug": "deepseek/deepseek-v4.1-flash",
                                "total_prompt_tokens": 2000,
                                "total_completion_tokens": 500,
                                "total_native_tokens_reasoning": 0,
                                "count": 20,
                            },
                            {
                                "date": "2026-12-08",
                                "model_permaslug": "other",
                                "total_prompt_tokens": 999999,
                                "total_completion_tokens": 0,
                                "count": 999,
                            },
                        ]
                    },
                )
            return httpx.Response(404)

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            usage, apps = lb.fetch_openrouter(client, api_key="sk-or-test")

        self.assertEqual(usage.status, "ok")
        self.assertEqual(len(usage.entries), 1)
        self.assertEqual(usage.entries[0].score, 4000.0)
        self.assertEqual(usage.entries[0].extra["requests"], 30)
        self.assertEqual(apps.status, "failed")

    def test_artificial_analysis_rsc_dedup_and_pareto_and_v2_api(self) -> None:
        aa_models = [
            {
                "id": "1",
                "release": {"slug": "claude-fable-5-2", "name": "Claude Fable 5.2"},
                "name": "Claude Fable 5.2 (Max)",
                "shortName": "Claude Fable 5.2 (Max)",
                "deprecated": False,
                "isOpenWeights": False,
                "isReasoning": True,
                "modelCreatorName": "Anthropic",
                "price1mInputTokens": 8,
                "price1mOutputTokens": 40,
                "intelligenceIndex": 64.77,
                "outputSpeed": 105.0,
                "timeToFirstToken": 2.5,
            },
            {
                "id": "2",
                "release": {"slug": "claude-fable-5-2", "name": "Claude Fable 5.2"},
                "name": "Claude Fable 5.2 (Medium)",
                "shortName": "Claude Fable 5.2 (medium)",
                "deprecated": False,
                "isOpenWeights": False,
                "isReasoning": True,
                "modelCreatorName": "Anthropic",
                "price1mInputTokens": 8,
                "price1mOutputTokens": 40,
                "intelligenceIndex": 56.3,
            },
            {
                "id": "3",
                "release": {"slug": "deepseek-v4-1-flash", "name": "DeepSeek V4.1 Flash"},
                "name": "DeepSeek V4.1 Flash",
                "shortName": "DeepSeek V4.1 Flash",
                "deprecated": False,
                "isOpenWeights": True,
                "modelCreatorName": "DeepSeek",
                "price1mInputTokens": 0.30,
                "price1mOutputTokens": 1.20,
                "intelligenceIndex": 55.0,
                "outputSpeed": 220.0,
                "timeToFirstToken": 0.4,
            },
            {
                "id": "4",
                "release": {"slug": "legacy-deprecated", "name": "Legacy"},
                "name": "Legacy",
                "deprecated": True,
                "modelCreatorName": "OldLab",
                "intelligenceIndex": 99.0,
            },
        ]
        rsc_html = _wrap_next_f('prefix,"models":' + json.dumps(aa_models) + ",suffix")

        def rsc_handler(req: httpx.Request) -> httpx.Response:
            self.assertEqual(req.url.path, "/leaderboards/models")
            return httpx.Response(200, text=rsc_html)

        with httpx.Client(transport=httpx.MockTransport(rsc_handler)) as client:
            board = lb.fetch_artificial_analysis(client)

        self.assertEqual(board.status, "ok")
        self.assertEqual(len(board.entries), 2)
        self.assertEqual(board.entries[0].name, "Claude Fable 5.2 (Max)")
        self.assertAlmostEqual(board.entries[0].price_blended_1m or 0.0, 16.0, places=3)
        self.assertEqual(board.entries[0].latency_ms, 2500.0)
        self.assertEqual(len(board.meta["pareto_value_models"]), 2)

        def v2_handler(req: httpx.Request) -> httpx.Response:
            self.assertEqual(req.url.path, "/api/v2/language/models")
            self.assertEqual(req.headers.get("x-api-key"), "aa-key-123")
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "m1",
                            "slug": "gemini-4-neon",
                            "name": "Gemini 4 Neon",
                            "model_creator": {"name": "Google"},
                            "intelligence_index": 61.2,
                            "pricing": {"price_1m_input_tokens": 2.0, "price_1m_output_tokens": 12.0},
                            "median_output_tokens_per_second": 140.0,
                        }
                    ]
                },
            )

        with httpx.Client(transport=httpx.MockTransport(v2_handler)) as client:
            v2_board = lb.fetch_artificial_analysis(client, api_key="aa-key-123")

        self.assertEqual(v2_board.status, "ok")
        self.assertEqual(v2_board.meta["source_mode"], "v2_api")
        self.assertEqual(v2_board.entries[0].creator, "Google")
        self.assertAlmostEqual(v2_board.entries[0].price_blended_1m or 0.0, 4.5, places=3)

    def test_lmarena_parquet_parsing_and_subcategories(self) -> None:
        text_pq = _parquet_bytes(
            [
                {
                    "model_name": "Gemini 4 Carbon (High)",
                    "organization": "google",
                    "license": "Proprietary",
                    "rating": 1538.9,
                    "rating_lower": 1530.0,
                    "rating_upper": 1546.0,
                    "vote_count": 3284.0,
                    "rank": 1.0,
                    "category": "overall",
                    "leaderboard_publish_date": "2026-11-22",
                },
                {
                    "model_name": "DeepSeek V4.1",
                    "organization": "deepseek",
                    "license": "DeepSeek License",
                    "rating": 1495.2,
                    "rating_lower": 1485.0,
                    "rating_upper": 1505.0,
                    "vote_count": 2100.0,
                    "rank": 2.0,
                    "category": "overall",
                    "leaderboard_publish_date": "2026-11-22",
                },
                {
                    "model_name": "Gemini 4 Hydrogen (High)",
                    "organization": "google",
                    "license": "Proprietary",
                    "rating": 1630.6,
                    "rating_lower": 1610.0,
                    "rating_upper": 1650.0,
                    "vote_count": 345.0,
                    "rank": 1.0,
                    "category": "chinese",
                    "leaderboard_publish_date": "2026-11-22",
                },
            ]
        )
        webdev_pq = _parquet_bytes(
            [
                {
                    "model_name": "Claude Opus 5.5 (Max)",
                    "organization": "anthropic",
                    "license": "Proprietary",
                    "rating": 1817.9,
                    "rating_lower": 1800.0,
                    "rating_upper": 1835.0,
                    "vote_count": 5737,
                    "rank": 1,
                    "category": "overall",
                    "leaderboard_publish_date": "2026-12-04",
                }
            ]
        )
        agent_pq = _parquet_bytes(
            [
                {
                    "model_name": "Claude Fable 5.2 (Max)",
                    "organization": "anthropic",
                    "license": "Proprietary",
                    "score": 0.3341,
                    "score_ci_lower": 0.31,
                    "score_ci_upper": 0.36,
                    "session_count": 9146.0,
                    "rank": 1,
                    "category": "overall",
                    "leaderboard_publish_date": "2026-12-04",
                    "cost_per_task_p50": 0.42,
                    "output_tokens_per_task_p50": 5100.0,
                }
            ]
        )

        def handler(req: httpx.Request) -> httpx.Response:
            path = req.url.path
            if "/text/" in path:
                return httpx.Response(200, content=text_pq)
            if "/webdev/" in path:
                return httpx.Response(200, content=webdev_pq)
            if "/agent/" in path:
                return httpx.Response(200, content=agent_pq)
            return httpx.Response(404)

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            text_b, web_b, agent_b = lb.fetch_lmarena(client, hf_endpoint="https://hf.example")

        self.assertEqual(text_b.status, "ok")
        self.assertEqual(text_b.data_as_of, "2026-11-22")
        self.assertEqual(text_b.entries[0].name, "Gemini 4 Carbon (High)")
        self.assertFalse(text_b.entries[0].is_open_weights)
        self.assertTrue(text_b.entries[1].is_open_weights)
        self.assertEqual(
            text_b.meta["subcategories"]["chinese"][0]["name"],
            "Gemini 4 Hydrogen (High)",
        )
        self.assertEqual(web_b.entries[0].name, "Claude Opus 5.5 (Max)")
        self.assertAlmostEqual(agent_b.entries[0].score, 0.3341, places=4)

    def test_livebench_swebench_hf_and_partial_failure_isolation(self) -> None:
        livebench_csv = (
            "model,long_agentic,coding,reasoning\n"
            "claude-fable-5.2,80.0,80.0,90.0\n"
            "fast-model,60.0,,90.0\n"
        )
        livebench_cats = {
            "Long Agentic": ["long_agentic"],
            "Coding": ["coding"],
            "Reasoning": ["reasoning"],
            "_overall_weights": {"Long Agentic": 2.0, "Coding": 1.5, "Reasoning": 1.0},
        }
        swebench_json = {
            "leaderboards": [
                {
                    "name": "Verified",
                    "results": [
                        {
                            "name": "Sonar + Claude 4.5",
                            "resolved": 79.2,
                            "date": "2025-12-05",
                            "agent": "Sonar",
                            "checked": True,
                        },
                        {
                            "name": "mini-swe-agent + Gemini 3",
                            "resolved": 74.0,
                            "date": "2026-02-13",
                            "agent": "mini-SWE-agent",
                        },
                    ],
                },
                {
                    "name": "Multilingual",
                    "results": [
                        {
                            "name": "Gemini 3 Flash",
                            "resolved": 72.7,
                            "date": "2026-02-13",
                            "agent": "mini-SWE-agent",
                            "instance_cost": 0.35,
                        }
                    ],
                },
            ]
        }
        hf_models = [
            {
                "id": "Qwen/Qwen3-4B-Instruct",
                "trendingScore": 1234.5,
                "downloads": 500000,
                "likes": 900,
                "library_name": "transformers",
            }
        ]

        def handler(req: httpx.Request) -> httpx.Response:
            host = req.url.host
            path = req.url.path
            if host == "livebench.ai":
                if path == "/":
                    return httpx.Response(
                        200,
                        text='<html><script src="./static/js/main.abc.js"></script></html>',
                    )
                if path == "/static/js/main.abc.js":
                    return httpx.Response(200, text='var Yt=["20261014","20261115"];')
                if path == "/data/20261115/categories.json":
                    return httpx.Response(200, json=livebench_cats)
                if path == "/data/20261115/table.csv":
                    return httpx.Response(200, text=livebench_csv)
            if host == "raw.githubusercontent.com":
                return httpx.Response(200, json=swebench_json)
            if host == "mirror.invalid":
                return httpx.Response(502, text="bad gateway")
            if host == "huggingface.co":
                return httpx.Response(200, json=hf_models)
            # Fail openrouter intentionally to verify partial-failure isolation
            return httpx.Response(500, text="server error")

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            snap = lb.fetch_weekly_snapshot(
                sources=["openrouter", "livebench", "swebench", "hf"],
                week="2026-W50",
                snapshot_date=date(2026, 12, 9),
                client=client,
                hf_endpoint="https://mirror.invalid",
            )

        self.assertEqual(snap.boards["openrouter_usage"].status, "failed")
        self.assertEqual(snap.boards["livebench"].status, "ok")
        self.assertEqual(snap.boards["livebench"].data_as_of, "2026-11-15")
        # claude-fable-5.2: (80*2 + 80*1.5 + 90*1) / 4.5 = 370 / 4.5 = 82.22
        self.assertAlmostEqual(snap.boards["livebench"].entries[0].score, 82.22, places=2)
        # fast-model skips missing coding: (60*2 + 90*1) / 3 = 70.0
        self.assertAlmostEqual(snap.boards["livebench"].entries[1].score, 70.0, places=2)

        swe_v = snap.boards["swebench_verified"]
        self.assertEqual(swe_v.status, "ok")
        self.assertFalse(swe_v.entries[0].extra["bash_only"])
        self.assertTrue(swe_v.entries[1].extra["bash_only"])

        hf_b = snap.boards["huggingface_trending"]
        self.assertEqual(hf_b.status, "ok")
        self.assertEqual(hf_b.entries[0].creator, "Qwen")
        self.assertEqual(hf_b.entries[0].score, 1234.5)

    def test_persistence_diff_insights_and_cli_show_history(self) -> None:
        prev = lb.WeeklyLeaderboardSnapshot(
            week="2026-W49",
            snapshot_date="2026-12-02",
            fetched_at="2026-12-02T02:00:00Z",
            boards={
                "openrouter_usage": lb.BoardSnapshot(
                    id="openrouter_usage",
                    title_zh="OpenRouter 周榜",
                    title_en="OpenRouter Usage",
                    category="usage",
                    source_name="OpenRouter",
                    source_url="https://openrouter.ai/rankings",
                    attribution="Source: OpenRouter",
                    fetched_at="2026-12-02T02:00:00Z",
                    status="ok",
                    unit="tokens",
                    entries=[
                        lb.LeaderboardEntry(
                            rank=1,
                            model_id="anthropic/claude-fable-5.2",
                            name="Claude Fable 5.2",
                            creator="anthropic",
                            score=10e12,
                            metric_label="tokens",
                            is_open_weights=False,
                            price_blended_1m=16.0,
                        ),
                        lb.LeaderboardEntry(
                            rank=2,
                            model_id="deepseek/deepseek-v4.1-flash-20261017",
                            name="DeepSeek V4.1 Flash",
                            creator="deepseek",
                            score=9e12,
                            metric_label="tokens",
                            is_open_weights=True,
                            price_blended_1m=0.525,
                        ),
                    ],
                ),
            },
        )

        curr = lb.WeeklyLeaderboardSnapshot(
            week="2026-W50",
            snapshot_date="2026-12-09",
            fetched_at="2026-12-09T02:00:00Z",
            boards={
                "openrouter_usage": lb.BoardSnapshot(
                    id="openrouter_usage",
                    title_zh="OpenRouter 周榜",
                    title_en="OpenRouter Usage",
                    category="usage",
                    source_name="OpenRouter",
                    source_url="https://openrouter.ai/rankings",
                    attribution="Source: OpenRouter",
                    fetched_at="2026-12-09T02:00:00Z",
                    status="ok",
                    unit="tokens",
                    entries=[
                        lb.LeaderboardEntry(
                            rank=1,
                            model_id="deepseek/deepseek-v4.1-flash-20261017",
                            name="DeepSeek V4.1 Flash",
                            creator="deepseek",
                            score=72e12,
                            metric_label="tokens",
                            is_open_weights=True,
                            price_blended_1m=0.525,
                            wow_change=0.85,
                        ),
                        lb.LeaderboardEntry(
                            rank=2,
                            model_id="amazon/ergo-1.0-20261201",
                            name="Amazon Ergo 1.0",
                            creator="amazon",
                            score=5e12,
                            metric_label="tokens",
                            is_open_weights=True,
                            price_blended_1m=1.18,
                            wow_change=1.2,
                        ),
                        lb.LeaderboardEntry(
                            rank=3,
                            model_id="anthropic/claude-fable-5.2",
                            name="Claude Fable 5.2",
                            creator="anthropic",
                            score=4e12,
                            metric_label="tokens",
                            is_open_weights=False,
                            price_blended_1m=16.0,
                        ),
                    ],
                    meta={
                        "open_weight_token_share": 0.95,
                        "chinese_lab_token_share": 0.89,
                    },
                ),
                "artificial_analysis": lb.BoardSnapshot(
                    id="artificial_analysis",
                    title_zh="AA 智力榜",
                    title_en="AA Intelligence",
                    category="economics",
                    source_name="Artificial Analysis",
                    source_url="https://artificialanalysis.ai/leaderboards/models",
                    attribution="Source: AA",
                    fetched_at="2026-12-09T02:00:00Z",
                    status="ok",
                    unit="intelligence_index",
                    entries=[
                        lb.LeaderboardEntry(
                            rank=1,
                            model_id="claude-fable-5-2",
                            name="Claude Fable 5.2",
                            creator="Anthropic",
                            score=65.0,
                            metric_label="intelligence_index",
                            price_blended_1m=16.0,
                        ),
                        lb.LeaderboardEntry(
                            rank=2,
                            model_id="deepseek-v4-1-flash",
                            name="DeepSeek V4.1 Flash",
                            creator="DeepSeek",
                            score=55.0,
                            metric_label="intelligence_index",
                            price_blended_1m=0.525,
                            throughput_tps=210.0,
                        ),
                    ],
                ),
            },
        )

        with tempfile.TemporaryDirectory() as tmp:
            store_dir = Path(tmp) / "leaderboards"
            lb.save_weekly_snapshot(prev, store_dir)
            # Saving W50 first should still let before_week="2026-W50" find W49
            lb.save_weekly_snapshot(curr, store_dir)
            baseline = lb.load_latest_snapshot(store_dir, before_week="2026-W50")
            self.assertIsNotNone(baseline)
            self.assertEqual(baseline.week, "2026-W49")

            lb.compute_snapshot_diff(curr, baseline)
            lb.save_weekly_snapshot(curr, store_dir)

            usage_entries = curr.boards["openrouter_usage"].entries
            self.assertEqual(usage_entries[0].rank_delta, 1)  # 2 -> 1
            self.assertFalse(usage_entries[0].is_new)
            self.assertTrue(usage_entries[1].is_new)  # Amazon Ergo new entrant
            self.assertEqual(usage_entries[2].rank_delta, -2)  # 1 -> 3

            kinds = {ins.kind for ins in curr.insights}
            self.assertEqual(
                kinds,
                {"divergence", "mover", "ecosystem_share", "value_pick", "new_entrant"},
            )

            # Verify CLI commands against this isolated store_dir
            show_proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "studio_cli.py"),
                    "leaderboards",
                    "show",
                    "--output-dir",
                    str(store_dir),
                    "--top",
                    "3",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(show_proc.returncode, 0, show_proc.stderr)
            self.assertIn("2026-W50", show_proc.stdout)
            self.assertIn("DeepSeek V4.1 Flash", show_proc.stdout)
            self.assertIn("[NEW]", show_proc.stdout)

            hist_proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "studio_cli.py"),
                    "leaderboards",
                    "history",
                    "--output-dir",
                    str(store_dir),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(hist_proc.returncode, 0, hist_proc.stderr)
            self.assertIn("2026-W49", hist_proc.stdout)
            self.assertIn("2026-W50", hist_proc.stdout)

            help_proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "studio_cli.py"),
                    "leaderboards",
                    "fetch",
                    "--help",
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(help_proc.returncode, 0, help_proc.stderr)
            self.assertIn("--sources", help_proc.stdout)
            self.assertIn("--no-diff", help_proc.stdout)


if __name__ == "__main__":
    unittest.main()
