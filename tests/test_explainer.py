"""Unit tests for the warm-white editorial explainer pipeline."""

from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path

import numpy as np

from explainer.alignment import check_script, format_bilibili_chapters
from explainer.audio import (
    align_and_assemble,
    align_line_captions,
    build_char_alignment,
    compress_internal_pauses,
    resolve_cue_time,
    synthesize_volc_tts_lines,
)
from explainer.bilibili import (
    BilibiliPublishError,
    build_explainer_bilibili_payload,
    explainer_render_version,
    load_publish_history,
    publish_explainer_to_bilibili,
)
from explainer.planner import (
    estimate_script_duration_sec,
    generate_script_from_prompt,
    revise_script_with_prompt,
)
from explainer.pronunciation import normalize_spoken_text, resolve_spoken_text
from explainer.render import scene_cache_hash
from explainer.schema import ExplainerScript, load_script, validate_scene_props
from explainer.sfx import (
    SUPPORTED_SFX,
    get_sfx,
    mix_audio_track,
    synthesize_notebook_bgm,
    synthesize_notebook_bgm_stereo,
)
from media_utils import write_pcm16_wav

ROOT = Path(__file__).resolve().parent.parent
EP01_SCRIPT = ROOT / "explainer" / "episodes" / "ep01_pilot.json"


class ExplainerSchemaTests(unittest.TestCase):
    def test_ep01_pilot_schema_loads_and_matches_cues(self) -> None:
        script = load_script(EP01_SCRIPT)
        self.assertEqual(script.episode_id, "ep01-pilot")
        self.assertEqual(script.fps, 30)
        self.assertEqual(script.width, 1920)
        self.assertEqual(script.height, 1080)
        self.assertEqual(script.tts_provider, "volc")
        self.assertEqual(len(script.scenes), 3)
        for scene in script.scenes:
            if scene.transition_sfx:
                self.assertIn(scene.transition_sfx, SUPPORTED_SFX)
            for line in scene.lines:
                spoken = line.spoken or line.text
                for cue in line.cues:
                    if cue.sfx:
                        self.assertIn(cue.sfx, SUPPORTED_SFX)
                    self.assertIn(cue.match.replace(" ", "").lower(), spoken.replace(" ", "").lower())

    def test_duplicate_scene_ids_rejected(self) -> None:
        raw = json.loads(EP01_SCRIPT.read_text(encoding="utf-8"))
        raw["scenes"].append(raw["scenes"][0])
        with self.assertRaises(ValueError):
            ExplainerScript.model_validate(raw)


class ExplainerAlignmentTests(unittest.TestCase):
    def test_exact_cue_alignment_and_spoken_captions(self) -> None:
        display = "顺手，它还会一本正经地告诉你：9.11，其实比 9.9 更大。"
        spoken = "顺手，它还会一本正经地告诉你：九点一一，其实比九点九更大。"
        aligned_items = [
            ("顺", 0.05, 0.22),
            ("手", 0.22, 0.42),
            ("它", 0.55, 0.68),
            ("九", 1.80, 1.98),
            ("点", 1.98, 2.12),
            ("一", 2.12, 2.28),
            ("一", 2.28, 2.45),
            ("其", 2.70, 2.85),
            ("实", 2.85, 3.00),
            ("更", 3.55, 3.72),
            ("大", 3.72, 3.95),
        ]
        captions, offsets, spans = align_line_captions(
            display, spoken, aligned_items, duration_sec=4.2, lang="zh"
        )
        self.assertEqual(len(captions), 2)
        self.assertEqual(captions[0][0], 0.0)
        self.assertIn("9.11", captions[0][1])
        self.assertIn("9.9", captions[1][1])
        self.assertAlmostEqual(captions[1][0], 2.70, places=2)

        t_num, cursor = resolve_cue_time("九点一一", spoken, offsets, spans, duration_sec=4.2)
        self.assertAlmostEqual(t_num, 1.80, places=2)
        t_bigger, _ = resolve_cue_time(
            "更大", spoken, offsets, spans, duration_sec=4.2, min_search_char=cursor
        )
        self.assertAlmostEqual(t_bigger, 3.55, places=2)

    def test_proportional_fallback_when_aligner_empty(self) -> None:
        spoken = "同样，九点一一会被切成九、小数点和十一。"
        offsets, spans = build_char_alignment(spoken, [])
        self.assertEqual(offsets, {})
        self.assertEqual(spans, [])
        t1, pos1 = resolve_cue_time("九点一一", spoken, offsets, spans, duration_sec=4.0)
        t2, _ = resolve_cue_time(
            "十一", spoken, offsets, spans, duration_sec=4.0, min_search_char=pos1
        )
        self.assertGreater(t1, 0.0)
        self.assertGreater(t2, t1)
        self.assertLessEqual(t2, 4.0)

    def test_compress_internal_pauses(self) -> None:
        rate = 24000
        t1 = np.linspace(0, 0.4, int(rate * 0.4), endpoint=False, dtype=np.float32)
        speech1 = (0.25 * np.sin(2.0 * np.pi * 240.0 * t1)).astype(np.float32)
        silence = np.zeros(int(rate * 0.5), dtype=np.float32)
        speech2 = (0.25 * np.sin(2.0 * np.pi * 300.0 * t1)).astype(np.float32)
        raw = np.concatenate([speech1, silence, speech2])
        tight = compress_internal_pauses(raw, rate, max_pause_sec=0.22, target_pause_sec=0.14)
        self.assertLess(len(tight), len(raw) - int(rate * 0.25))
        self.assertGreater(len(tight), int(rate * 0.85))
        self.assertLessEqual(float(np.max(np.abs(tight))), 0.30)

    def test_align_and_assemble_end_to_end_without_model(self) -> None:
        raw = {
            "episode_id": "test-ep",
            "title": "测试集",
            "fps": 30,
            "scenes": [
                {
                    "id": "s1",
                    "component": "ChatBugScene",
                    "chapter": "01 · 测试",
                    "transition_sfx": "page_turn",
                    "lead_in": 0.1,
                    "tail_out": 0.2,
                    "lines": [
                        {
                            "id": "l1",
                            "text": "这是一句测试脚本，包含关键词测试。",
                            "hold": 0.2,
                            "cues": [{"id": "kw", "match": "关键词", "sfx": "wood_tick"}],
                        }
                    ],
                }
            ],
        }
        script = ExplainerScript.model_validate(raw)
        rate = 24000
        t = np.linspace(0, 1.5, int(rate * 1.5), endpoint=False, dtype=np.float32)
        tone = 0.2 * np.sin(2.0 * np.pi * 220.0 * t).astype(np.float32)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            wav = tmp_dir / "l1.wav"
            write_pcm16_wav(wav, tone, rate)
            with mock.patch("explainer.alignment._load_forced_aligner", return_value=None):
                timeline, tl_path, master_wav = align_and_assemble(
                    script, [wav], tmp_dir / "out", speaker="zh_female_xiaohe_uranus_bigtts"
                )
            self.assertTrue(tl_path.is_file())
            self.assertTrue(master_wav.is_file())
            self.assertTrue((tmp_dir / "out" / "captions.srt").is_file())
            self.assertEqual(len(timeline["scenes"]), 1)
            scene = timeline["scenes"][0]
            self.assertIn("kw", scene["cues"])
            self.assertGreater(scene["cues"]["kw"], 0)
            self.assertEqual(timeline["total_frames"], scene["end_frame"])


class ExplainerVolcTtsTests(unittest.TestCase):
    def test_synthesize_volc_tts_lines_streams_caches_and_selects_resource(self) -> None:
        rate = 24000
        t = np.linspace(0, 0.8, int(rate * 0.8), endpoint=False, dtype=np.float32)
        pcm = (np.rint(0.3 * np.sin(2.0 * np.pi * 240.0 * t) * 32767.0)).astype("<i2").tobytes()
        half = len(pcm) // 2
        lines_payload = [
            json.dumps({"code": 0, "data": base64.b64encode(pcm[:half]).decode("ascii")}),
            json.dumps({"code": 0, "data": base64.b64encode(pcm[half:]).decode("ascii")}),
            json.dumps({"code": 20000000, "message": "OK"}),
        ]

        captured_headers: list[dict[str, str]] = []
        captured_payloads: list[dict[str, object]] = []

        class _FakeResponse:
            status_code = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def iter_lines(self):
                return iter(lines_payload)

        class _FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def stream(self, method, url, headers=None, json=None):
                captured_headers.append(dict(headers or {}))
                captured_payloads.append(dict(json or {}))
                return _FakeResponse()

        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp) / "cache"
            env_patch = {
                "VOLC_TTS_API_KEY": "fake-secret-key",
                "VOLC_TTS_RESOURCE_ID": "seed-tts-2.0",
            }
            with (
                mock.patch.dict(os.environ, env_patch, clear=False),
                mock.patch("explainer.providers.volc.httpx.Client", _FakeClient),
            ):
                wavs1 = synthesize_volc_tts_lines(
                    [("测试一句豆包合成", "")],
                    "zh_female_liuchangnv_uranus_bigtts",
                    cache_dir=cache_dir,
                    speech_rate=12,
                    tts_context="标准大陆普通话科普解说",
                )
                # Second identical call hits disk cache (no additional HTTP call)
                wavs2 = synthesize_volc_tts_lines(
                    [("测试一句豆包合成", "")],
                    "zh_female_liuchangnv_uranus_bigtts",
                    cache_dir=cache_dir,
                    speech_rate=12,
                    tts_context="标准大陆普通话科普解说",
                )
                # Moon/Mars speaker auto-selects seed-tts-1.0 and omits context_texts
                synthesize_volc_tts_lines(
                    [("测试旧版音色自动匹配", "")],
                    "zh_female_zhixingnvsheng_mars_bigtts",
                    cache_dir=cache_dir,
                    speech_rate=12,
                    tts_context="标准大陆普通话科普解说",
                )

            self.assertEqual(wavs1, wavs2)
            self.assertTrue(wavs1[0].is_file())
            self.assertEqual(len(captured_headers), 2)
            self.assertEqual(captured_headers[0]["x-api-key"], "fake-secret-key")
            self.assertEqual(captured_headers[0]["X-Api-Resource-Id"], "seed-tts-2.0")
            self.assertEqual(captured_headers[1]["X-Api-Resource-Id"], "seed-tts-1.0")
            req0 = captured_payloads[0]["req_params"]
            req1 = captured_payloads[1]["req_params"]
            self.assertIn("additions", req0)
            self.assertIn("标准大陆普通话科普解说", req0["additions"])
            self.assertNotIn("additions", req1)


class ExplainerSfxTests(unittest.TestCase):
    def test_all_sfx_deterministic_and_bounded(self) -> None:
        rate = 24000
        for name in SUPPORTED_SFX:
            a = get_sfx(name, rate)
            b = get_sfx(name, rate)
            self.assertEqual(a.dtype, np.float32)
            self.assertGreater(len(a), 100)
            self.assertGreater(float(np.max(np.abs(a))), 0.05)
            self.assertLessEqual(float(np.max(np.abs(a))), 0.30)
            np.testing.assert_array_equal(a, b)

    def test_mix_audio_track_mono_and_stereo_width(self) -> None:
        rate = 24000
        total = rate * 4
        t = np.arange(total, dtype=np.float32) / rate
        voice = (0.135 * np.sin(2.0 * np.pi * 180.0 * t)).astype(np.float32)
        events = [
            (0, "page_turn", 0.6),
            (rate, "snip", 0.55),
            (2 * rate, "whoosh", 0.55),
            (3 * rate, "chime", 0.5),
        ]
        mono = mix_audio_track(
            voice, rate, events, bgm_enabled=True, bgm_gain=0.22, stereo=False
        )
        self.assertEqual(mono.shape, (total,))
        self.assertLessEqual(float(np.max(np.abs(mono))), 0.95)

        st1 = mix_audio_track(
            voice, rate, events, bgm_enabled=True, bgm_gain=0.22, stereo=True
        )
        st2 = mix_audio_track(
            voice, rate, events, bgm_enabled=True, bgm_gain=0.22, stereo=True
        )
        self.assertEqual(st1.shape, (total, 2))
        self.assertTrue(np.isfinite(st1).all())
        self.assertLessEqual(float(np.max(np.abs(st1))), 0.95)
        np.testing.assert_allclose(st1, st2)

        mid = 0.5 * (st1[:, 0] + st1[:, 1])
        side = 0.5 * (st1[:, 0] - st1[:, 1])
        ratio = float(np.sqrt(np.mean(side**2))) / float(np.sqrt(np.mean(mid**2)))
        self.assertGreater(ratio, 0.05)

    def test_notebook_bgm_shapes(self) -> None:
        bgm_mono = synthesize_notebook_bgm(24000 * 5, 24000)
        self.assertEqual(bgm_mono.shape, (24000 * 5,))
        self.assertGreater(float(np.sqrt(np.mean(bgm_mono**2))), 0.01)

        bgm_stereo = synthesize_notebook_bgm_stereo(24000 * 5, 24000)
        self.assertEqual(bgm_stereo.shape, (24000 * 5, 2))
        self.assertGreater(float(np.sqrt(np.mean(bgm_stereo**2))), 0.05)


class ExplainerPronunciationTests(unittest.TestCase):
    def test_decimal_percent_version_and_glossary(self) -> None:
        self.assertEqual(
            normalize_spoken_text("顺手，它还会一本正经地告诉你：9.11，其实比 9.9 更大。"),
            "顺手，它还会一本正经地告诉你：九点一一，其实比九点九更大。",
        )
        self.assertEqual(
            normalize_spoken_text("准确率达到 98.5%，版本是 v2.0.1，0.25 秒完成。"),
            "准确率达到百分之九十八点五，版本是 v2.0.1，零点二五秒完成。",
        )
        spoken_map, src_map = resolve_spoken_text(
            "底层靠 BPE 合并高频子词。", None, {"BPE": "B P E"}
        )
        self.assertEqual(src_map, "auto")
        self.assertEqual(spoken_map, "底层靠 B P E 合并高频子词。")

        explicit, src_exp = resolve_spoken_text(
            "9.11 比 9.9 大", "手动定制：九点一一大", {"9.11": "忽略词典"}
        )
        self.assertEqual(src_exp, "explicit")
        self.assertEqual(explicit, "手动定制：九点一一大")


class ExplainerPreflightAndCacheTests(unittest.TestCase):
    def test_ep01_passes_check_script_and_formats_chapters(self) -> None:
        script = load_script(EP01_SCRIPT)
        report = check_script(script)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["scenes_checked"], 3)
        self.assertEqual(report["lines_checked"], 7)

        chapters = format_bilibili_chapters(
            {
                "fps": 30,
                "duration_sec": 37.5,
                "chapters": [
                    {"index": 0, "title": "01 · 翻车现场", "start_frame": 0},
                    {"index": 1, "title": "02 · 看不见的字母", "start_frame": 310},
                    {"index": 2, "title": "03 · 分词器透视", "start_frame": 650},
                ],
            }
        )
        self.assertEqual(
            chapters,
            "00:00 01 · 翻车现场\n00:10 02 · 看不见的字母\n00:21 03 · 分词器透视",
        )

    def test_check_script_catches_bad_component_props_sfx_and_missing_cue(self) -> None:
        self.assertTrue(any("未知视觉组件" in e for e in validate_scene_props("NoSuchScene", {})))
        self.assertTrue(
            any("steps" in e for e in validate_scene_props("AlgoStepBoardScene", {}))
        )
        self.assertTrue(
            any("bars" in e for e in validate_scene_props("BarDistributionScene", {"bars": []}))
        )
        self.assertTrue(
            any("cards" in e for e in validate_scene_props("TakeawaySheetScene", {}))
        )

        raw = {
            "episode_id": "bad-ep",
            "title": "校验测试",
            "scenes": [
                {
                    "id": "s1",
                    "component": "UnknownWidget",
                    "chapter": "01 · 错",
                    "transition_sfx": "bad_sfx",
                    "props": {},
                    "lines": [
                        {
                            "id": "l1",
                            "text": "这句没有匹配关键词",
                            "cues": [{"id": "c1", "match": "不存在", "sfx": "no_sfx"}],
                        }
                    ],
                }
            ],
        }
        report = check_script(ExplainerScript.model_validate(raw))
        self.assertFalse(report["ok"])
        joined = "\n".join(report["errors"])
        self.assertIn("UnknownWidget", joined)
        self.assertIn("bad_sfx", joined)
        self.assertIn("no_sfx", joined)
        self.assertIn("不存在", joined)

    def test_scene_cache_hash_is_invariant_to_sibling_durations(self) -> None:
        base_tl = {
            "episode_id": "cache-ep",
            "series_title": "AI 黑盒手记",
            "episode_number": "01",
            "title": "缓存隔离测试",
            "fps": 30,
            "width": 1920,
            "height": 1080,
            "total_frames": 300,
            "duration_sec": 10.0,
            "speaker": "zh_female_tianmeixiaoyuan_uranus_bigtts",
            "chapters": [
                {"index": 0, "title": "01", "start_frame": 0},
                {"index": 1, "title": "02", "start_frame": 100},
                {"index": 2, "title": "03", "start_frame": 200},
            ],
            "scenes": [
                {
                    "id": "s1",
                    "component": "ChatBugScene",
                    "chapter": "01",
                    "chapter_index": 0,
                    "title": "场景一",
                    "subtitle": "",
                    "props": {"codeBadge": "OK"},
                    "start_frame": 0,
                    "end_frame": 100,
                    "duration_frames": 100,
                    "cues": {"k1": 20},
                    "cues_abs": {"k1": 20},
                    "lines": [
                        {
                            "id": "l1",
                            "text": "第一句",
                            "start_frame": 4,
                            "end_frame": 90,
                            "audio_start_frame": 4,
                            "audio_end_frame": 80,
                            "captions": [{"text": "第一句", "start_frame": 4, "end_frame": 80}],
                            "cues": {"k1": 20},
                            "cues_abs": {"k1": 20},
                        }
                    ],
                },
                {
                    "id": "s2",
                    "component": "TitleRevealScene",
                    "chapter": "02",
                    "chapter_index": 1,
                    "title": "场景二",
                    "subtitle": "",
                    "props": {"word": "alpha"},
                    "start_frame": 100,
                    "end_frame": 200,
                    "duration_frames": 100,
                    "cues": {"k2": 15},
                    "cues_abs": {"k2": 115},
                    "lines": [
                        {
                            "id": "l2",
                            "text": "第二句",
                            "start_frame": 104,
                            "end_frame": 190,
                            "audio_start_frame": 104,
                            "audio_end_frame": 180,
                            "captions": [{"text": "第二句", "start_frame": 104, "end_frame": 180}],
                            "cues": {"k2": 15},
                            "cues_abs": {"k2": 115},
                        }
                    ],
                },
                {
                    "id": "s3",
                    "component": "AlgoStepBoardScene",
                    "chapter": "03",
                    "chapter_index": 2,
                    "title": "场景三",
                    "subtitle": "",
                    "props": {"steps": [{"title": "第一步"}]},
                    "start_frame": 200,
                    "end_frame": 300,
                    "duration_frames": 100,
                    "cues": {"k3": 10},
                    "cues_abs": {"k3": 210},
                    "lines": [
                        {
                            "id": "l3",
                            "text": "第三句",
                            "start_frame": 204,
                            "end_frame": 290,
                            "audio_start_frame": 204,
                            "audio_end_frame": 280,
                            "captions": [{"text": "第三句", "start_frame": 204, "end_frame": 280}],
                            "cues": {"k3": 10},
                            "cues_abs": {"k3": 210},
                        }
                    ],
                },
            ],
        }
        h1_a = scene_cache_hash(base_tl, 0, studio_digest="std123")
        h2_a = scene_cache_hash(base_tl, 1, studio_digest="std123")
        h3_a = scene_cache_hash(base_tl, 2, studio_digest="std123")

        # Edit scene 2 duration (+45 frames) and shift scene 3's absolute start/end frames
        edited_tl = json.loads(json.dumps(base_tl))
        edited_tl["total_frames"] = 345
        edited_tl["duration_sec"] = 11.5
        edited_tl["scenes"][1]["duration_frames"] = 145
        edited_tl["scenes"][1]["end_frame"] = 245
        edited_tl["scenes"][1]["props"]["word"] = "beta"
        edited_tl["scenes"][2]["start_frame"] = 245
        edited_tl["scenes"][2]["end_frame"] = 345
        edited_tl["scenes"][2]["cues_abs"] = {"k3": 255}
        edited_tl["scenes"][2]["lines"][0]["start_frame"] = 249
        edited_tl["scenes"][2]["lines"][0]["end_frame"] = 335
        edited_tl["scenes"][2]["lines"][0]["audio_start_frame"] = 249
        edited_tl["scenes"][2]["lines"][0]["audio_end_frame"] = 325
        edited_tl["scenes"][2]["lines"][0]["captions"][0]["start_frame"] = 249
        edited_tl["scenes"][2]["lines"][0]["captions"][0]["end_frame"] = 325

        h1_b = scene_cache_hash(edited_tl, 0, studio_digest="std123")
        h2_b = scene_cache_hash(edited_tl, 1, studio_digest="std123")
        h3_b = scene_cache_hash(edited_tl, 2, studio_digest="std123")

        self.assertEqual(h1_a, h1_b)
        self.assertNotEqual(h2_a, h2_b)
        self.assertEqual(h3_a, h3_b)
        self.assertNotEqual(
            h1_a, scene_cache_hash(edited_tl, 0, studio_digest="std999")
        )


class ExplainerWebApiTests(unittest.TestCase):
    def test_crud_check_security_and_media_jail(self) -> None:
        from fastapi.testclient import TestClient

        from local_editor import create_app

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            news_root = tmp_root / "news"
            ep_dir = tmp_root / "episodes"
            out_dir = tmp_root / "explainer_out"
            ep_dir.mkdir(parents=True)
            out_dir.mkdir(parents=True)

            # Seed ep01 and an asset + secret outside jail
            (ep_dir / "ep01_pilot.json").write_text(
                EP01_SCRIPT.read_text(encoding="utf-8"), encoding="utf-8"
            )
            ep_out = out_dir / "ep01-pilot"
            ep_out.mkdir(parents=True)
            (ep_out / "cover.jpg").write_bytes(b"fake-jpeg-bytes")
            (ep_out / ".scene_cache").mkdir()
            (ep_out / ".scene_cache" / "s1.mp4").write_bytes(b"hidden")
            (tmp_root / "secret.txt").write_text("TOP_SECRET", encoding="utf-8")

            app = create_app(
                news_root,
                explainer_episodes_dir=ep_dir,
                explainer_output_dir=out_dir,
            )
            client = TestClient(app)

            meta = client.get("/api/explainer/meta")
            self.assertEqual(meta.status_code, 200)
            self.assertIn("AlgoStepBoardScene", meta.json()["components"])

            listing = client.get("/api/explainer/episodes")
            self.assertEqual(listing.status_code, 200)
            self.assertEqual(listing.json()["episodes"][0]["episode_id"], "ep01-pilot")

            # Missing X-Editor header must be rejected by local_writes middleware
            no_hdr = client.post(
                "/api/explainer/episodes",
                json={"episode_id": "ep02-demo", "title": "测试创建"},
            )
            self.assertEqual(no_hdr.status_code, 403)

            # Valid create with X-Editor: studio
            hdr = {"X-Editor": "studio"}
            created = client.post(
                "/api/explainer/episodes",
                headers=hdr,
                json={"episode_id": "ep02-demo", "episode_number": "02", "title": "测试第二集"},
            )
            self.assertEqual(created.status_code, 201)
            self.assertTrue(created.json()["check"]["ok"])

            detail = client.get("/api/explainer/episodes/ep02-demo")
            self.assertEqual(detail.status_code, 200)
            script = detail.json()["script"]
            script["title"] = "更新后的第二集标题"
            updated = client.put(
                "/api/explainer/episodes/ep02-demo", headers=hdr, json=script
            )
            self.assertEqual(updated.status_code, 200)
            self.assertEqual(updated.json()["script"]["title"], "更新后的第二集标题")

            chk = client.post(
                "/api/explainer/episodes/ep02-demo/check",
                headers=hdr,
                json={"script": script},
            )
            self.assertEqual(chk.status_code, 200)
            self.assertTrue(chk.json()["ok"])

            # Valid media asset vs traversal & hidden dotfile jail
            ok_media = client.get("/media/explainer/ep01-pilot/cover.jpg")
            self.assertEqual(ok_media.status_code, 200)
            self.assertEqual(ok_media.content, b"fake-jpeg-bytes")

            bad_dot = client.get("/media/explainer/ep01-pilot/.scene_cache/s1.mp4")
            self.assertEqual(bad_dot.status_code, 403)

            bad_trav = client.get("/media/explainer/ep01-pilot/%2e%2e/%2e%2e/secret.txt")
            self.assertIn(bad_trav.status_code, (403, 404))

            # HTML shell & Vite asset cache-control header verification
            html_resp = client.get("/")
            self.assertEqual(html_resp.status_code, 200)
            self.assertEqual(html_resp.headers.get("cache-control"), "no-cache")
            html = html_resp.text
            self.assertIn("CueStudio", html)
            self.assertIn("/assets/", html)
            js_part = html.split('/assets/', 1)[1].split('"', 1)[0]
            js_resp = client.get(f"/assets/{js_part}")
            self.assertEqual(js_resp.status_code, 200)
            self.assertIn("immutable", js_resp.headers.get("cache-control", ""))

            # Workspace hierarchy UI in React Sidebar source & global environment optional explainer checks
            sidebar_src = (
                ROOT / "web" / "src" / "components" / "layout" / "Sidebar.tsx"
            ).read_text(encoding="utf-8")
            self.assertIn('id="ws-news-btn"', sidebar_src)
            self.assertIn('id="ws-explainer-btn"', sidebar_src)
            self.assertIn('id="sidebar-news-pane"', sidebar_src)
            self.assertIn('id="sidebar-explainer-pane"', sidebar_src)
            self.assertIn("CueStudio", sidebar_src)
            self.assertNotIn('id="explainer-tab"', sidebar_src)

            env_cards = client.get("/api/environment").json()
            labels = {c["label"]: c for c in env_cards}
            self.assertIn("火山豆包语音 (Seed-TTS)", labels)
            self.assertTrue(labels["火山豆包语音 (Seed-TTS)"]["optional"])
            self.assertIn("YouTube 自动上传 (OAuth)", labels)
            self.assertTrue(labels["YouTube 自动上传 (OAuth)"]["optional"])
            self.assertIn("科普动画渲染 (Remotion)", labels)
            self.assertTrue(labels["科普动画渲染 (Remotion)"]["optional"])


class ExplainerBilibiliTests(unittest.TestCase):
    def test_payload_dry_run_and_mocked_upload_with_duplicate_guard(self) -> None:
        script = load_script(EP01_SCRIPT)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            out_dir = tmp_dir / "out"
            ep_out = out_dir / "ep01-pilot"
            ep_out.mkdir(parents=True)

            # Before MP4 exists, payload raises friendly error
            with self.assertRaises(BilibiliPublishError):
                build_explainer_bilibili_payload(script, ep_out, out_dir)

            mp4 = ep_out / "ep01-pilot.mp4"
            mp4.write_bytes(b"mp4-header-" + b"x" * 1024)
            cover = ep_out / "cover.jpg"
            cover.write_bytes(b"jpg-bytes")
            (ep_out / "timeline.json").write_text(
                json.dumps(
                    {
                        "fps": 30,
                        "duration_sec": 37.5,
                        "chapters": [
                            {"index": 0, "title": "01 · 翻车现场", "start_frame": 0},
                            {"index": 1, "title": "02 · 看不见的字母", "start_frame": 270},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            fake_bin = tmp_dir / "biliup"
            fake_bin.write_text("#!/bin/sh\n", encoding="utf-8")
            fake_bin.chmod(0o755)
            fake_cookies = tmp_dir / "cookies.json"
            fake_cookies.write_text('{"cookie_info":{"cookies":[]}}', encoding="utf-8")

            dry = publish_explainer_to_bilibili(
                script,
                ep_out,
                out_dir,
                req={"dry_run": True},
                binary=fake_bin,
                cookies_path=fake_cookies,
            )
            self.assertTrue(dry["dry_run"])
            cmd = dry["command"]
            self.assertIn("--tid", cmd)
            self.assertEqual(cmd[cmd.index("--tid") + 1], "231")
            self.assertIn("--is-only-self", cmd)
            self.assertIn(str(cover.resolve()), cmd)
            self.assertEqual(cmd[-1], str(mp4.resolve()))
            self.assertIn("00:00 01 · 翻车现场", dry["payload"]["desc"])

            class _FakeProc:
                def __init__(self):
                    self.stdout = iter(["100% done\n", '{"aid": 8899, "bvid": "BV1ok4y1c7EX"}\n'])

                def wait(self):
                    return 0

            with (
                mock.patch("explainer.bilibili.subprocess.Popen", return_value=_FakeProc()),
                mock.patch("bilibili_publish.probe_upload_flags", return_value={"--tid", "--title", "--desc", "--cover", "--tag", "--is-only-self", "--copyright", "--no-reprint", "--submit", "--limit"}),
            ):
                res = publish_explainer_to_bilibili(
                    script,
                    ep_out,
                    out_dir,
                    binary=fake_bin,
                    cookies_path=fake_cookies,
                )
            self.assertEqual(res["bvid"], "BV1ok4y1c7EX")
            self.assertEqual(res["url"], "https://www.bilibili.com/video/BV1ok4y1c7EX")
            hist = load_publish_history(ep_out)
            self.assertEqual(len(hist), 1)

            # Second identical upload blocked by duplicate guard unless force=True
            with self.assertRaises(BilibiliPublishError):
                publish_explainer_to_bilibili(
                    script,
                    ep_out,
                    out_dir,
                    binary=fake_bin,
                    cookies_path=fake_cookies,
                )

            # Updating MP4 changes render_version, clearing duplicate guard
            v_before = explainer_render_version(mp4)
            mp4.write_bytes(b"mp4-v2-bytes-" + b"y" * 2048)
            v_after = explainer_render_version(mp4)
            self.assertNotEqual(v_before, v_after)

    def test_explainer_bilibili_web_routes(self) -> None:
        from fastapi.testclient import TestClient

        from local_editor import create_app

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            news_root = tmp_root / "news"
            ep_dir = tmp_root / "episodes"
            out_dir = tmp_root / "explainer_out"
            ep_dir.mkdir(parents=True)
            (ep_dir / "ep01_pilot.json").write_text(
                EP01_SCRIPT.read_text(encoding="utf-8"), encoding="utf-8"
            )
            ep_out = out_dir / "ep01-pilot"
            ep_out.mkdir(parents=True)
            (ep_out / "ep01-pilot.mp4").write_bytes(b"fake-mp4-video-content")
            (ep_out / "cover.jpg").write_bytes(b"fake-jpg")
            (ep_out / "timeline.json").write_text(
                json.dumps(
                    {
                        "fps": 30,
                        "duration_sec": 12.0,
                        "chapters": [{"index": 0, "title": "01 · Hook", "start_frame": 0}],
                    }
                ),
                encoding="utf-8",
            )

            app = create_app(
                news_root,
                explainer_episodes_dir=ep_dir,
                explainer_output_dir=out_dir,
            )
            client = TestClient(app)

            prev = client.get("/api/explainer/episodes/ep01-pilot/bilibili/preview")
            self.assertEqual(prev.status_code, 200)
            self.assertIn("chapters_text", prev.json()["preview"])

            no_hdr = client.put("/api/explainer/bilibili/config", json={"tid": 201})
            self.assertEqual(no_hdr.status_code, 403)

            hdr = {"X-Editor": "studio"}
            cfg_res = client.put(
                "/api/explainer/bilibili/config", headers=hdr, json={"tid": 201}
            )
            self.assertEqual(cfg_res.status_code, 200)
            self.assertEqual(cfg_res.json()["config"]["tid"], 201)

            dry_res = client.post(
                "/api/explainer/episodes/ep01-pilot/bilibili/publish",
                headers=hdr,
                json={"dry_run": True},
            )
            self.assertEqual(dry_res.status_code, 200)
            self.assertTrue(dry_res.json()["dry_run"])
            cmd = dry_res.json()["command"]
            self.assertEqual(cmd[cmd.index("--tid") + 1], "201")


class ExplainerPlannerTests(unittest.TestCase):
    def test_generate_and_revise_from_prompt_sanitizes_and_passes_check(self) -> None:
        raw_reply = {
            "title": "为什么 KV Cache 能让大模型提速 10 倍？",
            "cover_headline": "KV Cache 凭什么快 10 倍",
            "cover_highlight": "快 10 倍",
            "cover_badge": "推理加速核心",
            "scenes": [
                {
                    "id": "s01_hook",
                    "component": "UnknownFancyScene",  # Invalid -> auto-sanitized to TitleRevealScene
                    "chapter": "01 · 痛点直击",
                    "title": "重复计算的浪费",
                    "transition_sfx": "bad_sound",  # Invalid -> None
                    "lines": [
                        {
                            "id": "l1",
                            "text": "每生成一个新词，普通自回归模型都会把前面所有向量重算一遍。",
                            "hold": 0.2,
                            "cues": [
                                {"id": "c1", "match": "所有向量", "sfx": "wood_tick"},
                                {"id": "ghost", "match": "完全不存在的词", "sfx": "chime"},
                            ],
                        }
                    ],
                },
                {
                    "id": "s02_steps",
                    "component": "AlgoStepBoardScene",
                    "chapter": "02 · 缓存机制",
                    "title": "KV Cache 三步走",
                    "props": {},  # Missing steps -> backfilled from default template
                    "lines": [
                        {
                            "id": "l2",
                            "text": "把历史 Key 和 Value 存进显存缓存，新词到来直接拼接复用。",
                            "cues": [{"id": "step_1", "match": "历史", "sfx": "chime"}],
                        }
                    ],
                },
            ],
        }

        def fake_llm(messages, *, max_tokens=4096):
            del messages, max_tokens
            return json.dumps(raw_reply, ensure_ascii=False), "mock-gpt"

        script, report = generate_script_from_prompt(
            "KV Cache inference speedup",
            episode_number="02",
            target_duration_sec=45,
            llm_fn=fake_llm,
        )
        self.assertTrue(report["ok"], report["errors"])
        self.assertTrue(script.episode_id.startswith("ep02-"))
        self.assertEqual(script.scenes[0].component, "TitleRevealScene")
        self.assertIsNone(script.scenes[0].transition_sfx)
        self.assertEqual([c.id for c in script.scenes[0].lines[0].cues], ["c1"])
        self.assertTrue(script.scenes[1].props.get("steps"))

        # Revise keeps episode_id & speaker while applying changes
        revised_raw = dict(raw_reply)
        revised_raw["title"] = "改写版：KV Cache 显存加速"
        updated, rep2 = revise_script_with_prompt(
            script,
            "把标题改得更精炼",
            llm_fn=lambda m, **kw: (json.dumps(revised_raw, ensure_ascii=False), "mock-gpt"),
        )
        self.assertTrue(rep2["ok"])
        self.assertEqual(updated.episode_id, script.episode_id)
        self.assertEqual(updated.default_speaker, script.default_speaker)
        self.assertEqual(updated.title, "改写版：KV Cache 显存加速")

    def test_generate_web_route_validation_and_background_save(self) -> None:
        import time

        from fastapi.testclient import TestClient

        from local_editor import create_app

        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            news_root = tmp_root / "news"
            ep_dir = tmp_root / "episodes"
            out_dir = tmp_root / "explainer_out"
            ep_dir.mkdir(parents=True)
            out_dir.mkdir(parents=True)
            (ep_dir / "ep01_pilot.json").write_text(
                EP01_SCRIPT.read_text(encoding="utf-8"), encoding="utf-8"
            )

            app = create_app(
                news_root,
                explainer_episodes_dir=ep_dir,
                explainer_output_dir=out_dir,
            )
            client = TestClient(app)

            # 403 without X-Editor
            self.assertEqual(
                client.post(
                    "/api/explainer/generate",
                    json={"prompt": "讲一讲 Attention"},
                ).status_code,
                403,
            )

            # 422 when LLM not configured
            hdr = {"X-Editor": "studio"}
            with mock.patch(
                "explainer.web_api.llm_status",
                return_value={"ready": False, "provider": "openai", "model": "gpt-4.1-mini", "is_local": False},
            ):
                unconf = client.post(
                    "/api/explainer/generate",
                    headers=hdr,
                    json={"prompt": "讲一讲 Attention"},
                )
                self.assertEqual(unconf.status_code, 422)

            # Ready LLM + auto_build=False creates and validates ep02 JSON
            sample_json = json.dumps(
                {
                    "title": "什么是 Attention 注意力机制？",
                    "cover_headline": "看懂 Attention",
                    "cover_highlight": "Attention",
                    "scenes": [
                        {
                            "id": "s01",
                            "component": "TakeawaySheetScene",
                            "chapter": "01 · 注意力",
                            "title": "核心公式",
                            "props": {"cards": [{"title": "Query", "body": "提问向量"}]},
                            "lines": [
                                {
                                    "id": "l1",
                                    "text": "注意力机制本质是在动态分配权重。",
                                    "cues": [{"id": "takeaway_1", "match": "分配权重", "sfx": "chime"}],
                                }
                            ],
                        }
                    ],
                },
                ensure_ascii=False,
            )
            with (
                mock.patch(
                    "explainer.web_api.llm_status",
                    return_value={"ready": True, "provider": "openai", "model": "gpt-4.1-mini", "is_local": False},
                ),
                mock.patch(
                    "explainer.planner.llm_client.complete_json",
                    return_value=(sample_json, "gpt-4.1-mini"),
                ),
            ):
                resp = client.post(
                    "/api/explainer/generate",
                    headers=hdr,
                    json={
                        "prompt": "Explain Attention Mechanism",
                        "mode": "new",
                        "auto_build": False,
                    },
                )
                self.assertEqual(resp.status_code, 200)
                job_id = resp.json()["job_id"]
                final_job = None
                for _ in range(30):
                    jr = client.get(f"/api/explainer/jobs/{job_id}").json()
                    if jr["state"] in ("done", "failed"):
                        final_job = jr
                        break
                    time.sleep(0.05)

            self.assertIsNotNone(final_job)
            self.assertEqual(final_job["state"], "done", final_job.get("error"))
            created_id = final_job["episode_id"]
            self.assertTrue(created_id.startswith("ep02-"))
            ep_resp = client.get(f"/api/explainer/episodes/{created_id}")
            self.assertEqual(ep_resp.status_code, 200)
            self.assertEqual(ep_resp.json()["script"]["title"], "什么是 Attention 注意力机制？")

    def test_estimate_duration_and_ipa_sanitization(self) -> None:
        raw_reply = {
            "title": "Vibe Coding 读音与时长测试",
            "cover_headline": "读音过滤测试",
            "cover_highlight": "读音过滤",
            "pronunciation_map": {
                "Vibe Coding": "vaɪb ˈkoʊdɪŋ",
                "Copilot": "ˈkoʊˌpaɪlət",
                "BPE": "B P E",
            },
            "scenes": [
                {
                    "id": "s01",
                    "component": "TakeawaySheetScene",
                    "chapter": "01 · 核心测试",
                    "title": "校验 IPA 过滤",
                    "props": {"cards": [{"title": "测试卡片", "body": "保留正常映射"}]},
                    "lines": [
                        {
                            "id": "l1",
                            "text": "Vibe Coding 靠自然语言驱动模型生成代码，底层仍依赖 BPE 切分输入序列。",
                            "spoken": "vaɪb ˈkoʊdɪŋ 靠自然语言",
                            "hold": 0.25,
                            "cues": [],
                        },
                        {
                            "id": "l2",
                            "text": "当上下文长度不断增加时，大模型甚至能够直接读取整座代码仓库完成工程级重构。",
                            "hold": 0.25,
                            "cues": [],
                        },
                    ],
                }
            ],
        }
        script, report = generate_script_from_prompt(
            "Vibe Coding test",
            target_duration_sec=20,
            llm_fn=lambda m, **kw: (json.dumps(raw_reply, ensure_ascii=False), "mock-gpt"),
        )
        self.assertTrue(report["ok"], report["errors"])
        self.assertNotIn("Vibe Coding", script.pronunciation_map)
        self.assertNotIn("Copilot", script.pronunciation_map)
        self.assertEqual(script.pronunciation_map.get("BPE"), "B P E")
        self.assertIsNone(script.scenes[0].lines[0].spoken)
        est = estimate_script_duration_sec(script)
        self.assertGreater(est, 10.0)

    def test_generate_expands_underlength_script_and_validates_extended_duration(self) -> None:
        from explainer.web_api import GenerateEpisodeRequest

        req = GenerateEpisodeRequest(prompt="test extended duration", target_duration_sec=420)
        self.assertEqual(req.target_duration_sec, 420)

        short_draft = {
            "title": "短稿触发扩写",
            "cover_headline": "短稿测试",
            "cover_highlight": "短稿",
            "scenes": [
                {
                    "id": "s01",
                    "component": "TakeawaySheetScene",
                    "chapter": "01 · 简述",
                    "title": "一句话概览",
                    "props": {"cards": [{"title": "总结", "body": "太短了"}]},
                    "lines": [
                        {"id": "l1", "text": "这是一句明显偏短的开场测试台词。", "cues": []}
                    ],
                }
            ],
        }
        expanded_draft = {
            "title": "扩写后长稿",
            "cover_headline": "扩写成功测试",
            "cover_highlight": "扩写成功",
            "scenes": [
                {
                    "id": f"s0{idx}",
                    "component": "TakeawaySheetScene",
                    "chapter": f"0{idx} · 章节 {idx}",
                    "title": f"深入解析第 {idx} 幕",
                    "props": {"cards": [{"title": f"要点 {idx}", "body": "详细展开背景机制"}]},
                    "lines": [
                        {
                            "id": f"l{idx}_{j}",
                            "text": (
                                f"在第 {idx} 幕第 {j} 句中，我们详细拆解了 AI 编程代理如何在真实工程仓库里"
                                "完成文件检索、上下文构建、多步修改计划生成以及自动化回归测试的完整流程闭环。"
                            ),
                            "hold": 0.25,
                            "cues": [],
                        }
                        for j in range(1, 5)
                    ],
                }
                for idx in range(1, 6)
            ],
        }

        calls: list[list[dict[str, str]]] = []

        def progressive_llm(messages, *, max_tokens=4096):
            del max_tokens
            calls.append(list(messages))
            reply = short_draft if len(calls) == 1 else expanded_draft
            return json.dumps(reply, ensure_ascii=False), "mock-gpt"

        script, report = generate_script_from_prompt(
            "Vibe Coding 深度发展史",
            target_duration_sec=180,
            llm_fn=progressive_llm,
        )
        self.assertTrue(report["ok"], report["errors"])
        self.assertGreaterEqual(len(calls), 2)
        self.assertIn("低于目标时长", calls[1][-1]["content"])
        self.assertEqual(script.title, "扩写后长稿")
        self.assertEqual(len(script.scenes), 5)


if __name__ == "__main__":
    unittest.main()
