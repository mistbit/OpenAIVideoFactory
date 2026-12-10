import React, { useState } from "react";
import { Check, Save } from "lucide-react";
import { useStudio } from "../../context/StudioContext";
import { Button, SlideDrawer } from "../ui/Primitives";
import { ExplainerScenes } from "./ExplainerScenes";

export function ExplainerAdvancedDrawer({
  expandedScenes,
  setExpandedScenes,
}: {
  expandedScenes: Set<string>;
  setExpandedScenes: React.Dispatch<React.SetStateAction<Set<string>>>;
}) {
  const {
    explainerAdvancedOpen,
    setExplainerAdvancedOpen,
    explainerDirty,
    saveExplainerScript,
  } = useStudio();

  const [saving, setSaving] = useState(false);

  return (
    <SlideDrawer
      open={explainerAdvancedOpen}
      onClose={() => setExplainerAdvancedOpen(false)}
      title="高级分镜与底层参数（开发者）"
      subtitle="直接编辑 Remotion 组件类型、Props JSON、前后留白、转场音效与 Cue 触发词 — 平时使用 AI 导演即可"
      width="xl"
      footer={
        <>
          <div className="text-[12px] text-[var(--muted)]">
            {explainerDirty ? "存在尚未保存的底层参数修改" : "所有修改已同步磁盘"}
          </div>
          <div className="flex items-center gap-2">
            {explainerDirty && (
              <Button
                size="sm"
                variant="primary"
                pill
                disabled={saving}
                onClick={() => {
                  setSaving(true);
                  void saveExplainerScript(true).finally(() => setSaving(false));
                }}
              >
                <Save className="h-3.5 w-3.5" />
                {saving ? "保存中…" : "保存修改"}
              </Button>
            )}
            <Button
              size="sm"
              variant={explainerDirty ? "secondary" : "primary"}
              pill
              onClick={() => setExplainerAdvancedOpen(false)}
            >
              <Check className="h-3.5 w-3.5" />
              完成
            </Button>
          </div>
        </>
      }
    >
      <ExplainerScenes
        expandedScenes={expandedScenes}
        setExpandedScenes={setExpandedScenes}
      />
    </SlideDrawer>
  );
}
