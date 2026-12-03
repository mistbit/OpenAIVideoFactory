import unittest

import numpy as np

from broadcast import chapter_groups
from editorial import Brief, Script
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
                    setting.narration(lines),
                )
                self.assertEqual(
                    [source.id for _, _, _, source, _ in groups if source], ["a"]
                )
        self.assertNotEqual(
            ProgramSettings().render_key(script),
            ProgramSettings(page_turn=False).render_key(script),
        )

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
