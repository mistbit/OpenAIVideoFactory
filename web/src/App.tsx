import { useEffect, useRef } from "react";
import { useStudio } from "./context/StudioContext";
import { EnvironmentView } from "./components/environment/EnvironmentView";
import { ExplainerBilibiliDrawer } from "./components/explainer/ExplainerBilibiliDrawer";
import { ExplainerCreateModal } from "./components/explainer/ExplainerCreateModal";
import { ExplainerView } from "./components/explainer/ExplainerView";
import { CommandPalette } from "./components/layout/CommandPalette";
import { GlobalTasksDrawer } from "./components/layout/GlobalTasksDrawer";
import { LightboxModal } from "./components/layout/LightboxModal";
import { LogsDrawer } from "./components/layout/LogsDrawer";
import { ShortcutsModal } from "./components/layout/ShortcutsModal";
import { Sidebar } from "./components/layout/Sidebar";
import { Topbar } from "./components/layout/Topbar";
import { BilibiliDrawer } from "./components/news/BilibiliDrawer";
import { CoverageDrawer } from "./components/news/CoverageDrawer";
import { EditionDrawer } from "./components/news/EditionDrawer";
import { NewsEditView } from "./components/news/NewsEditView";
import { NewsFilmView } from "./components/news/NewsFilmView";
import { NewsTasksView } from "./components/news/NewsTasksView";
import { ProduceDrawer } from "./components/news/ProduceDrawer";
import { ProgramView } from "./components/news/ProgramView";
import { YouTubeDrawer } from "./components/news/YouTubeDrawer";
import { ConfirmDialog, ToastHost } from "./components/ui/Primitives";

export function App() {
  const {
    booting,
    view,
    toastMessage,
    confirmState,
    resolveConfirm,
  } = useStudio();

  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: 0 });
  }, [view]);

  return (
    <div className="flex h-full w-full overflow-hidden bg-[var(--canvas)] text-[var(--ink)] antialiased">
      <Sidebar />

      <div className="flex h-full min-w-0 flex-1 flex-col overflow-hidden">
        <Topbar />

        <div
          ref={scrollRef}
          id="app-scroll-container"
          className="min-w-0 flex-1 overflow-x-hidden overflow-y-auto"
        >
          <main className="mx-auto w-full max-w-[1440px] px-4 py-5 sm:px-6">
          {booting && view !== "explainer" && view !== "environment" ? (
            <div className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-3">
                <div className="apple-card h-20 animate-pulse bg-[var(--surface-sub)]" />
                <div className="apple-card h-20 animate-pulse bg-[var(--surface-sub)]" />
                <div className="apple-card h-20 animate-pulse bg-[var(--surface-sub)]" />
              </div>
              <div className="apple-card h-[440px] animate-pulse bg-[var(--surface-sub)]" />
            </div>
          ) : (
            <>
              {view === "film" && <NewsFilmView />}
              {view === "edit" && <NewsEditView />}
              {view === "tasks" && <NewsTasksView />}
              {view === "program" && <ProgramView />}
              {view === "explainer" && <ExplainerView />}
              {view === "environment" && <EnvironmentView />}
            </>
          )}
          </main>
        </div>
      </div>

      {/* Global Shell Overlays */}
      <GlobalTasksDrawer />
      <LogsDrawer />
      <CommandPalette />
      <ShortcutsModal />
      <LightboxModal />

      {/* News Drawers */}
      <EditionDrawer />
      <ProduceDrawer />
      <CoverageDrawer />
      <BilibiliDrawer />
      <YouTubeDrawer />

      {/* Explainer Overlays */}
      <ExplainerCreateModal />
      <ExplainerBilibiliDrawer />

      {/* Confirm & Toast */}
      <ConfirmDialog state={confirmState} onResolve={resolveConfirm} />
      <ToastHost message={toastMessage} />
    </div>
  );
}
export default App;
