import React from "react";
import { Composition, Still } from "remotion";
import { ExplainerScene, ExplainerVideo } from "./ExplainerVideo";
import { CoverStill } from "./scenes/CoverStill";
import type { ExplainerSceneInputProps, ExplainerTimelineProps } from "./types";

const FALLBACK_TIMELINE: ExplainerTimelineProps = {
  episode_id: "ep01-pilot",
  series_title: "AI 黑盒手记",
  episode_number: "01",
  title: "为什么能写代码的 AI，却数不清 strawberry 有几个 r？",
  cover_headline: "为什么 AI 数不清 strawberry？",
  cover_highlight: "数不清",
  cover_badge: "动画拆解 Tokenizer",
  fps: 30,
  width: 1920,
  height: 1080,
  total_frames: 600,
  duration_sec: 20,
  speaker: "zh_female_tianmeixiaoyuan_uranus_bigtts",
  chapters: [
    { index: 0, title: "01 · 翻车现场", start_frame: 0 },
    { index: 1, title: "02 · 看不见的字母", start_frame: 200 },
    { index: 2, title: "03 · 分词器透视", start_frame: 400 },
  ],
  scenes: [
    {
      id: "s01_bug",
      component: "ChatBugScene",
      chapter: "01 · 翻车现场",
      chapter_index: 0,
      title: "能写算法，却数不对字母？",
      subtitle: "大语言模型的认知反差",
      props: {},
      start_frame: 0,
      end_frame: 200,
      duration_frames: 200,
      cues: { code_done: 45, bug_r: 85, show_num: 120, bug_num: 160 },
      cues_abs: { code_done: 45, bug_r: 85, show_num: 120, bug_num: 160 },
      lines: [],
    },
    {
      id: "s02_reveal",
      component: "TitleRevealScene",
      chapter: "02 · 看不见的字母",
      chapter_index: 1,
      title: "AI 从没见过你的字母",
      subtitle: "文字如何变成数字积木",
      props: {},
      start_frame: 200,
      end_frame: 400,
      duration_frames: 200,
      cues: { highlight_letters: 20, never_seen: 65, open_cover: 130 },
      cues_abs: { highlight_letters: 220, never_seen: 265, open_cover: 330 },
      lines: [],
    },
    {
      id: "s03_tokenizer",
      component: "TokenSplitScene",
      chapter: "03 · 分词器透视",
      chapter_index: 2,
      title: "实测切词：cl100k_base",
      subtitle: "从字符串到整数序列",
      props: {},
      start_frame: 400,
      end_frame: 600,
      duration_frames: 200,
      cues: {
        slice_word: 20,
        show_chunks: 50,
        flip_ids: 80,
        enter_nn: 105,
        show_decimal: 130,
        compare_eleven: 155,
        stamp_tokenizer: 175,
      },
      cues_abs: {
        slice_word: 420,
        show_chunks: 450,
        flip_ids: 480,
        enter_nn: 505,
        show_decimal: 530,
        compare_eleven: 555,
        stamp_tokenizer: 575,
      },
      lines: [],
    },
  ],
};

const FALLBACK_SCENE: ExplainerSceneInputProps = {
  episode_id: FALLBACK_TIMELINE.episode_id,
  series_title: FALLBACK_TIMELINE.series_title,
  episode_number: FALLBACK_TIMELINE.episode_number,
  title: "",
  fps: FALLBACK_TIMELINE.fps,
  width: FALLBACK_TIMELINE.width,
  height: FALLBACK_TIMELINE.height,
  scene_index: 0,
  total_scenes: FALLBACK_TIMELINE.scenes.length,
  total_chapters: FALLBACK_TIMELINE.chapters.length,
  scene: FALLBACK_TIMELINE.scenes[0],
};

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="ExplainerVideo"
        component={ExplainerVideo}
        durationInFrames={FALLBACK_TIMELINE.total_frames}
        fps={FALLBACK_TIMELINE.fps}
        width={FALLBACK_TIMELINE.width}
        height={FALLBACK_TIMELINE.height}
        defaultProps={FALLBACK_TIMELINE}
        calculateMetadata={({ props }) => ({
          durationInFrames: Math.max(
            1,
            Number(props.total_frames) || FALLBACK_TIMELINE.total_frames
          ),
          fps: Number(props.fps) || FALLBACK_TIMELINE.fps,
          width: Number(props.width) || FALLBACK_TIMELINE.width,
          height: Number(props.height) || FALLBACK_TIMELINE.height,
        })}
      />
      <Composition
        id="ExplainerScene"
        component={ExplainerScene}
        durationInFrames={FALLBACK_SCENE.scene.duration_frames}
        fps={FALLBACK_SCENE.fps}
        width={FALLBACK_SCENE.width}
        height={FALLBACK_SCENE.height}
        defaultProps={FALLBACK_SCENE}
        calculateMetadata={({ props }) => ({
          durationInFrames: Math.max(
            1,
            Number(props.scene?.duration_frames) || FALLBACK_SCENE.scene.duration_frames
          ),
          fps: Number(props.fps) || FALLBACK_SCENE.fps,
          width: Number(props.width) || FALLBACK_SCENE.width,
          height: Number(props.height) || FALLBACK_SCENE.height,
        })}
      />
      <Still
        id="ExplainerCover"
        component={CoverStill}
        width={1920}
        height={1080}
        defaultProps={FALLBACK_TIMELINE}
      />
    </>
  );
};
