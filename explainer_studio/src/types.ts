export interface CaptionItem {
  text: string;
  start_frame: number;
  end_frame: number;
}

export interface TimelineLine {
  id: string;
  text: string;
  spoken?: string;
  start_frame: number;
  end_frame: number;
  audio_start_frame: number;
  audio_end_frame: number;
  captions: CaptionItem[];
  cues: Record<string, number>;
  cues_abs: Record<string, number>;
}

export interface TimelineScene {
  id: string;
  component: string;
  chapter: string;
  chapter_index: number;
  title: string;
  subtitle: string;
  props: Record<string, unknown>;
  start_frame: number;
  end_frame: number;
  duration_frames: number;
  cues: Record<string, number>;
  cues_abs: Record<string, number>;
  lines: TimelineLine[];
}

export interface TimelineChapter {
  index: number;
  title: string;
  start_frame: number;
}

export interface ExplainerTimelineProps extends Record<string, unknown> {
  episode_id: string;
  series_title: string;
  episode_number: string;
  title: string;
  cover_headline: string;
  cover_highlight: string;
  cover_badge: string;
  fps: number;
  width: number;
  height: number;
  total_frames: number;
  duration_sec: number;
  speaker: string;
  chapters: TimelineChapter[];
  scenes: TimelineScene[];
  preview_audio_file?: string;
}

export interface ExplainerSceneInputProps extends Record<string, unknown> {
  episode_id: string;
  series_title: string;
  episode_number: string;
  title: string;
  fps: number;
  width: number;
  height: number;
  scene_index: number;
  total_scenes: number;
  total_chapters: number;
  scene: TimelineScene;
  preview_audio_file?: string;
}
