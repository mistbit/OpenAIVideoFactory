"""Fixed delivery presets for the daily edition. Language is not a render destination."""

from dataclasses import dataclass
from typing import Literal

TargetId = Literal["bilibili", "youtube", "douyin"]


@dataclass(frozen=True)
class VideoTarget:
    id: TargetId
    label: str
    lang: Literal["zh", "en"]
    aspect: Literal["16:9", "9:16"]
    pointer: str
    story_limit: int | None = None

    @property
    def dimensions(self):
        return (1080, 1920) if self.aspect == "9:16" else (1920, 1080)

    def render_inputs(self, brief, script, program, plan_key=""):
        settings = {"language": self.lang, "aspect": self.aspect}
        if self.story_limit is not None:
            # Take whole, already ordered and approved stories. Do not rewrite or cut audio.
            brief = brief.model_copy(
                update={
                    "stories": brief.stories[: self.story_limit],
                    "edition_style": "briefing",
                }
            )
            script = script.model_copy(
                update={"stories": script.stories[: self.story_limit]}
            )
            # Speak the same Chinese bookends over the first/last story; no separate cards.
            settings.update(
                dynamic_opening=False,
                section_cards=False,
                page_turn=False,
                volume=0,
            )
            # Unselected stories and long-form section/transition settings are not short-film inputs.
            plan_key = "douyin-edition-v1"
        program = program.model_copy(update=settings)
        return (
            brief,
            script,
            program,
            program.render_key(
                script,
                extra_key=plan_key,
                lang=self.lang,
                issue_date=brief.date,
                channel=brief.channel,
            ),
        )


TARGETS = {
    p.id: p
    for p in (
        VideoTarget("bilibili", "B 站", "zh", "16:9", "latest.json"),
        VideoTarget("youtube", "YouTube", "en", "16:9", "latest.en.json"),
        VideoTarget(
            "douyin", "抖音", "zh", "9:16", "latest.douyin.json", story_limit=3
        ),
    )
}


def full_target(lang: str):
    return "youtube" if lang == "en" else "bilibili"


def daily_targets(task):
    # Existing queued jobs used a language flag. Preserve their original scope.
    ids = task.get("targets") or {
        "zh": ["bilibili"],
        "en": ["youtube"],
        "both": ["bilibili", "youtube"],
    }.get(task.get("lang"), TARGETS)
    # Render Chinese formats together so the worker needn't reload the voice model.
    return [key for key in ("bilibili", "douyin", "youtube") if key in ids]
