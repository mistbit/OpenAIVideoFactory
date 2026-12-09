import React from "react";
import { Audio, Sequence, staticFile, useRemotionEnvironment } from "remotion";
import { PaperCanvas } from "./components/PaperCanvas";
import { ChatBugScene } from "./scenes/ChatBugScene";
import { TitleRevealScene } from "./scenes/TitleRevealScene";
import { TokenSplitScene } from "./scenes/TokenSplitScene";
import { AlgoStepBoardScene } from "./templates/AlgoStepBoardScene";
import { BarDistributionScene } from "./templates/BarDistributionScene";
import { TakeawaySheetScene } from "./templates/TakeawaySheetScene";
import type {
  ExplainerSceneInputProps,
  ExplainerTimelineProps,
  TimelineScene,
} from "./types";

const SceneRenderer: React.FC<{ scene: TimelineScene }> = ({ scene }) => {
  switch (scene.component) {
    case "ChatBugScene":
      return <ChatBugScene scene={scene} />;
    case "TitleRevealScene":
      return <TitleRevealScene scene={scene} />;
    case "TokenSplitScene":
      return <TokenSplitScene scene={scene} />;
    case "AlgoStepBoardScene":
      return <AlgoStepBoardScene scene={scene} />;
    case "BarDistributionScene":
      return <BarDistributionScene scene={scene} />;
    case "TakeawaySheetScene":
      return <TakeawaySheetScene scene={scene} />;
    default:
      return (
        <div style={{ fontSize: 32, padding: 48 }}>
          Unknown scene component: {scene.component}
        </div>
      );
  }
};

export const ExplainerScene: React.FC<ExplainerSceneInputProps> = (props) => {
  const { isStudio } = useRemotionEnvironment();
  return (
    <PaperCanvas sceneProps={props}>
      {isStudio && props.preview_audio_file ? (
        <Audio src={staticFile(props.preview_audio_file)} />
      ) : null}
      <SceneRenderer scene={props.scene} />
    </PaperCanvas>
  );
};

export const ExplainerVideo: React.FC<ExplainerTimelineProps> = (props) => {
  const { isStudio } = useRemotionEnvironment();
  return (
    <PaperCanvas timeline={props}>
      {isStudio && props.preview_audio_file ? (
        <Audio src={staticFile(props.preview_audio_file)} />
      ) : null}
      {props.scenes.map((scene) => (
        <Sequence
          key={scene.id}
          from={scene.start_frame}
          durationInFrames={Math.max(1, scene.duration_frames)}
        >
          <SceneRenderer scene={scene} />
        </Sequence>
      ))}
    </PaperCanvas>
  );
};
