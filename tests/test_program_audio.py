import unittest
from datetime import date

import numpy as np

from broadcast import chapter_groups
from editorial import Brief, Script
from hexmedia import tts_spoken_text, voice_cache_name
from program_audio import ProgramSettings


class ProgramAudioTests(unittest.TestCase):
    def test_bookends_are_separate_chapters_and_do_not_split_multiline_news(self):
        brief = Brief.model_validate(
            {
                "date": "2026-12-03",
                "stories": [
                    {
                        "id": "a",
                        "topic": "研究",
                        "source": "论文",
                        "url": "https://example.org",
                        "facts": ["研究结果"],
                    }
                ],
            }
        )
        lines = ["研究团队公布了结果。", "论文介绍了方法。"]
        script = Script.model_validate(
            {
                "stories": [
                    {
                        "id": "a",
                        "headline": "研究进展",
                        "deck": "论文摘要",
                        "highlights": ["结果"],
                        "narration": lines,
                    }
                ]
            }
        )
        for setting in [
            ProgramSettings(),
            ProgramSettings(opening=""),
            ProgramSettings(closing=""),
            ProgramSettings(opening="", closing=""),
        ]:
            with self.subTest(setting=setting):
                groups = list(chapter_groups(brief, script, setting))
                self.assertEqual(
                    [g[0] for g in groups],
                    (["opening"] if setting.opening else [])
                    + ["story"]
                    + (["closing"] if setting.closing else []),
                )
                self.assertEqual(
                    [line for *_, pairs in groups for line, _ in pairs],
                    setting.narration(lines, issue_date=brief.date),
                )
                self.assertEqual(
                    [source.id for _, _, _, source, _ in groups if source], ["a"]
                )
        self.assertNotEqual(
            ProgramSettings().render_key(script, issue_date=brief.date),
            ProgramSettings(page_turn=False).render_key(script, issue_date=brief.date),
        )

    def test_dated_bookends_use_the_issue_year_month_day_not_the_render_clock(self):
        program = ProgramSettings()
        for day, spoken in [
            (date(2026, 12, 6), "二零二六年十二月六日"),
            (date(2024, 2, 29), "二零二四年二月二十九日"),
            (date(2030, 10, 10), "二零三零年十月十日"),
            (date(2027, 1, 31), "二零二七年一月三十一日"),
        ]:
            actual = program.opening_text(issue_date=day)
            self.assertEqual(actual, f"今天是{day.year}年{day.month}月{day.day}日。" + program.opening)
            self.assertEqual(tts_spoken_text(actual), f"今天是{spoken}。" + program.opening)
        day = date(2026, 12, 6)
        custom = ProgramSettings(opening="先看新闻。", closing="回头见。")
        self.assertEqual(custom.narration(["正文。"], issue_date=day),
                         ["今天是2026年12月6日。先看新闻。", "正文。", "回头见。"])
        muted = ProgramSettings(opening="", closing="", dynamic_opening=True)
        self.assertEqual(muted.narration(["正文。"], issue_date=day), ["正文。"])
        script = Script(stories=[])
        tomorrow = date(2026, 12, 7)
        self.assertNotEqual(custom.render_key(script, issue_date=day), custom.render_key(script, issue_date=tomorrow))
        self.assertNotEqual(voice_cache_name(custom.opening_text(issue_date=day)),
                            voice_cache_name(custom.opening_text(issue_date=tomorrow)))

    def test_volume_scales_real_samples_and_muting_leaves_no_extra_pause(self):
        normal = ProgramSettings().turn_samples(24000)
        loud = ProgramSettings(volume=100).turn_samples(24000)
        self.assertGreater(float(np.max(np.abs(normal))), 0.05)
        np.testing.assert_allclose(loud, normal * 2)
        self.assertAlmostEqual(
            len(normal) / 24000,
            len(ProgramSettings().turn_samples(44100)) / 44100,
            places=4,
        )
        for muted in (ProgramSettings(page_turn=False), ProgramSettings(volume=0)):
            self.assertEqual(len(muted.turn_samples(24000)), 0)
