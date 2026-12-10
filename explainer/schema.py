"""Pydantic schemas for Audio-First explainer scripts and synchronized timelines."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

REGISTERED_COMPONENTS: dict[str, dict[str, Any]] = {
    "ChatBugScene": {
        "label": "对比翻车现场",
        "description": "左代码卡片 + 右对话气泡双栏布局，适合开篇展现 AI 能力或工作流对比。",
        "default_cues": ["code_done", "bug_r", "show_num", "bug_num"],
        "default_props": {
            "codeTitle": "quicksort.py",
            "codeLines": [
                "def solve(items):",
                "    return sorted(items)",
            ],
            "codeBadge": "3.1s · 全部通过",
            "codeFooterLeft": "run solve.py",
            "codeFooterRight": "✓ ready",
            "chatTitle": "LLM 对话现场",
            "chatBadge": "现场对比",
            "q1Prompt": "输入一个看似简单的问题",
            "q1AnswerPrefix": "模型回答",
            "q1AnswerWrong": "核心结论",
            "q1Tag": "",
            "q2Prompt": "再问一个边界问题",
            "q2Answer": "对比答案",
            "q2Tag": "",
            "q2Strike": False,
        },
    },
    "TitleRevealScene": {
        "label": "标题揭秘 + 字母高亮",
        "description": "先拆解词汇/字母高亮，再切出全屏手记封面大标题。",
        "default_cues": ["highlight_letters", "never_seen", "open_cover"],
        "default_props": {
            "word": "strawberry",
            "targetLetter": "r",
            "tokens": ["str", "aw", "berry"],
            "tokenIds": [496, 675, 15717],
            "marginNote": "核心机制提示",
            "coverEyebrow": "AI 黑盒手记",
            "coverTitle": "本集核心问题？",
            "coverHighlight": "核心",
            "coverSubtitle": "直觉与底层原理的对照",
        },
    },
    "TokenSplitScene": {
        "label": "切块编码透视",
        "description": "展示文本如何被切成积木块与整数 ID，并对比数字切块错觉。",
        "default_cues": [
            "slice_word",
            "show_chunks",
            "flip_ids",
            "enter_nn",
            "show_decimal",
            "compare_eleven",
            "stamp_tokenizer",
        ],
        "default_props": {
            "word": "strawberry",
            "encoding": "cl100k_base",
            "tokens": ["str", "aw", "berry"],
            "tokenIds": [496, 675, 15717],
            "leftDecimal": {"text": "9.11", "parts": ["9", ".", "11"]},
            "rightDecimal": {"text": "9.9", "parts": ["9", ".", "9"]},
            "decimalNote": "切块差异示例",
            "stampText": "TOKENIZER · 分词器",
        },
    },
    "AlgoStepBoardScene": {
        "label": "算法分步流程图",
        "description": "按语音节拍依次激活 2-5 个处理步骤，带输入/输出状态卡与底部原理批注。",
        "default_cues": ["step_1", "step_2", "step_3"],
        "default_props": {
            "badge": "PIPELINE · 推导流程",
            "inputSample": "原始输入",
            "outputSample": "结构化输出",
            "note": "每一步按语音关键词高亮聚焦。",
            "steps": [
                {"cue": "step_1", "tag": "STEP 01", "title": "步骤一：输入预处理", "detail": "清洗与切分原始文本"},
                {"cue": "step_2", "tag": "STEP 02", "title": "步骤二：查表与映射", "detail": "将离散符号转换为索引"},
                {"cue": "step_3", "tag": "STEP 03", "title": "步骤三：神经网络输出", "detail": "基于向量预测下一分布"},
            ],
        },
    },
    "BarDistributionScene": {
        "label": "概率柱状分布图",
        "description": "对比候选 Token 概率、频率或消融实验指标柱状图，支持峰值荧光标注。",
        "default_cues": ["dist_show", "dist_peak"],
        "default_props": {
            "badge": "DISTRIBUTION · 权重分布",
            "prompt": "模型在当前上下文最可能输出哪个候选？",
            "callout": "头部候选集中了绝大多数概率质量",
            "formula": "P(y | x) = softmax(logits / T)",
            "bars": [
                {"label": "候选 A", "value": 64, "tag": "TOP-1", "tone": "blue", "highlight": True},
                {"label": "候选 B", "value": 23, "tag": "次优", "tone": "green"},
                {"label": "候选 C", "value": 9, "tag": "长尾", "tone": "amber"},
                {"label": "其他", "value": 4, "tag": "噪声", "tone": "ink"},
            ],
        },
    },
    "TakeawaySheetScene": {
        "label": "片尾工程师总结卡",
        "description": "2-4 张工程结论卡片逐张点亮，用于收束全集重点与下集预告。",
        "default_cues": ["takeaway_1", "takeaway_2", "takeaway_outro"],
        "default_props": {
            "headline": "带走这三条工程直觉",
            "stampText": "FIELD NOTES · 完",
            "nextEpisode": "下集预告：Attention 是怎么“对齐”词与词的？",
            "cards": [
                {"cue": "takeaway_1", "badge": "01", "title": "看到问题现象", "body": "先观察输入表示是否已经丢失了底层结构。", "highlight": True},
                {"cue": "takeaway_2", "badge": "02", "title": "定位真实瓶颈", "body": "区分到底是算法推理失败，还是编码表切分偏差。"},
                {"cue": "takeaway_outro", "badge": "03", "title": "建立工程应对", "body": "遇到计数与精度敏感任务时，显式拆解或调用外部工具。"},
            ],
        },
    },
}


def validate_scene_props(component: str, props: dict[str, Any]) -> list[str]:
    """Validate visual component registration and per-component props structure."""
    errors: list[str] = []
    if component not in REGISTERED_COMPONENTS:
        errors.append(
            f"未知视觉组件 '{component}'，已注册组件：{', '.join(REGISTERED_COMPONENTS)}"
        )
        return errors
    if not isinstance(props, dict):
        return [f"组件 '{component}' 的 props 必须是 JSON 对象。"]

    if component == "ChatBugScene":
        code_lines = props.get("codeLines")
        if code_lines is not None and (
            not isinstance(code_lines, list)
            or not all(isinstance(line, str) for line in code_lines)
        ):
            errors.append("ChatBugScene.props.codeLines 必须是字符串数组。")
    elif component in ("TitleRevealScene", "TokenSplitScene"):
        tokens = props.get("tokens")
        token_ids = props.get("tokenIds")
        if tokens is not None and (
            not isinstance(tokens, list) or not all(isinstance(t, str) for t in tokens)
        ):
            errors.append(f"{component}.props.tokens 必须是字符串数组。")
        if token_ids is not None and (
            not isinstance(token_ids, list)
            or not all(isinstance(i, (int, float)) for i in token_ids)
        ):
            errors.append(f"{component}.props.tokenIds 必须是数字数组。")
        if (
            isinstance(tokens, list)
            and isinstance(token_ids, list)
            and len(tokens) != len(token_ids)
        ):
            errors.append(
                f"{component}.props.tokens ({len(tokens)}) 与 tokenIds ({len(token_ids)}) 长度不一致。"
            )
        if component == "TokenSplitScene":
            for side in ("leftDecimal", "rightDecimal"):
                dec = props.get(side)
                if dec is not None and (
                    not isinstance(dec, dict)
                    or not isinstance(dec.get("text"), str)
                    or not isinstance(dec.get("parts"), list)
                ):
                    errors.append(
                        f"TokenSplitScene.props.{side} 必须包含 text 字符串与 parts 数组。"
                    )
    elif component == "AlgoStepBoardScene":
        steps = props.get("steps")
        if not isinstance(steps, list) or not steps:
            errors.append("AlgoStepBoardScene.props.steps 必须是非空对象数组。")
        else:
            for idx, step in enumerate(steps):
                if not isinstance(step, dict) or not str(step.get("title") or "").strip():
                    errors.append(
                        f"AlgoStepBoardScene.props.steps[{idx}] 缺少非空 title 字段。"
                    )
    elif component == "BarDistributionScene":
        bars = props.get("bars")
        if not isinstance(bars, list) or not bars:
            errors.append("BarDistributionScene.props.bars 必须是非空对象数组。")
        else:
            for idx, bar in enumerate(bars):
                if not isinstance(bar, dict) or not str(bar.get("label") or "").strip():
                    errors.append(
                        f"BarDistributionScene.props.bars[{idx}] 缺少非空 label 字段。"
                    )
                    continue
                val = bar.get("value", bar.get("pct"))
                if not isinstance(val, (int, float)) or isinstance(val, bool):
                    errors.append(
                        f"BarDistributionScene.props.bars[{idx}] 需要数值型的 value 或 pct。"
                    )
    elif component == "TakeawaySheetScene":
        cards = props.get("cards")
        if not isinstance(cards, list) or not cards:
            errors.append("TakeawaySheetScene.props.cards 必须是非空对象数组。")
        else:
            for idx, card in enumerate(cards):
                if not isinstance(card, dict) or not str(card.get("title") or "").strip():
                    errors.append(
                        f"TakeawaySheetScene.props.cards[{idx}] 缺少非空 title 字段。"
                    )
    return errors


class CueSpec(BaseModel):
    """A visual/audio cue triggered when a keyword or phrase is spoken."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(min_length=1)
    match: str = Field(min_length=1)
    sfx: str | None = None


class LineSpec(BaseModel):
    """Single narrated sentence with optional spoken pronunciation override and cues."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    spoken: str | None = None
    direction: str = ""
    hold: float = Field(default=0.20, ge=0.0, le=5.0)
    sfx_at_start: str | None = None
    cues: list[CueSpec] = Field(default_factory=list)


class SceneSpec(BaseModel):
    """One visual scene driven sequentially by its narration lines."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(min_length=1)
    component: str = Field(min_length=1)
    chapter: str = Field(min_length=1)
    title: str = ""
    subtitle: str = ""
    props: dict[str, Any] = Field(default_factory=dict)
    lines: list[LineSpec] = Field(default_factory=list)
    transition_sfx: str | None = None
    lead_in: float = Field(default=0.12, ge=0.0, le=3.0)
    tail_out: float = Field(default=0.28, ge=0.0, le=5.0)

    @model_validator(mode="after")
    def _validate_lines(self) -> SceneSpec:
        if not self.lines:
            raise ValueError(f"Scene '{self.id}' must contain at least one line.")
        line_ids = [line.id for line in self.lines]
        if len(set(line_ids)) != len(line_ids):
            raise ValueError(f"Scene '{self.id}' contains duplicate line IDs.")
        cue_ids = [cue.id for line in self.lines for cue in line.cues]
        if len(set(cue_ids)) != len(cue_ids):
            raise ValueError(f"Scene '{self.id}' contains duplicate cue IDs.")
        return self


class ExplainerScript(BaseModel):
    """Root episode specification for the warm-white editorial explainer pipeline."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    episode_id: str = Field(min_length=1)
    series_title: str = Field(default="AI 黑盒手记", min_length=1)
    episode_number: str = Field(default="01", min_length=1)
    title: str = Field(min_length=1)
    cover_headline: str = ""
    cover_highlight: str = ""
    cover_badge: str = ""
    fps: int = Field(default=30, ge=15, le=60)
    width: int = Field(default=1920, ge=640, le=3840)
    height: int = Field(default=1080, ge=480, le=2160)
    tts_provider: Literal["volc", "mlx"] = "volc"
    default_speaker: str = Field(default="zh_female_tianmeixiaoyuan_uranus_bigtts", min_length=1)
    speech_rate: int = Field(default=12, ge=-50, le=100)
    tts_context: str = ""
    bgm_enabled: bool = True
    bgm_gain: float = Field(default=0.22, ge=0.0, le=0.60)
    bgm_path: str | None = None
    pronunciation_map: dict[str, str] = Field(default_factory=dict)
    scenes: list[SceneSpec] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_scenes(self) -> ExplainerScript:
        scene_ids = [scene.id for scene in self.scenes]
        if len(set(scene_ids)) != len(scene_ids):
            raise ValueError("ExplainerScript contains duplicate scene IDs.")
        return self


def load_script(path: Path | str) -> ExplainerScript:
    """Load and validate an explainer script JSON file."""
    src = Path(path)
    return ExplainerScript.model_validate_json(src.read_text(encoding="utf-8"))
