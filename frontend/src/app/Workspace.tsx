import { useEffect, useMemo, useRef } from "react";
import { Menu, PanelRightClose, PanelRightOpen } from "lucide-react";
import { usePanelRef } from "react-resizable-panels";
import { useHealth, useInvestigation } from "../api/queries";
import { closedSessionIds } from "../api/reconcile";
import { useLiveRun } from "../api/live";
import { ErrorBoundary } from "./ErrorBoundary";
import { Conversation } from "../features/conversation/Conversation";
import { ReportView } from "../features/report/ReportView";
import { SettingsView } from "../features/settings/SettingsView";
import { Composer } from "../features/composer/Composer";
import { RightPanel } from "../features/panel/RightPanel";
import { Sidebar, SidebarRail } from "../features/sidebar/Sidebar";
import { Button } from "../components/ui/Button";
import { DialogRoot, DrawerContent } from "../components/ui/Dialog";
import { IconButton } from "../components/ui/IconButton";
import {
  ResizableGroup,
  ResizeHandle,
  ResizablePanel,
} from "../components/ui/ResizablePanels";
import { cx } from "../components/ui/cx";
import { CONNECTION_LABEL } from "../copy/strings";
import { setQueryParams, useQueryParams } from "../lib/query-params";
import { DESKTOP_QUERY, TABLET_QUERY, useMediaQuery } from "../lib/media";
import { isActive, runStateOf } from "../lib/run-state";
import { useConnection } from "../state/connection";
import { useLayout } from "../state/layout";
import { useWorkspace } from "../state/workspace";
import { useShortcuts } from "./shortcuts";

/** The three-panel workspace (frontend plan 7.1). Sidebar, conversation and evidence. */
export function Workspace() {
  const params = useQueryParams();
  const desktop = useMediaQuery(DESKTOP_QUERY);
  const tablet = useMediaQuery(TABLET_QUERY);
  const layout = useLayout();
  const panelRef = usePanelRef();
  const composerRef = useRef<HTMLDivElement>(null);

  // After a reload, forget this tab's sessions the server has closed or expired (11.3).
  const dropSessions = useWorkspace((state) => state.dropSessions);
  useEffect(() => {
    const ids = useWorkspace.getState().sessions.map((item) => item.id);
    if (ids.length === 0) return;
    let cancelled = false;
    void closedSessionIds(ids).then((closed) => {
      if (!cancelled && closed.length > 0) dropSessions(closed);
    });
    return () => {
      cancelled = true;
    };
  }, [dropSessions]);

  const sessionId = params.get("s");
  const session = useWorkspace(
    (state) => state.sessions.find((item) => item.id === sessionId) ?? null,
  );
  const investigationIds = session?.investigationIds ?? [];
  const lastId = investigationIds.at(-1) ?? null;
  const activeId = params.get("i") ?? lastId;

  const health = useHealth();
  const latest = useInvestigation(lastId, sessionId);
  // The session that owns the panel's investigation. Investigation routes need it.
  const panelSessionId = useWorkspace(
    (state) =>
      state.sessions.find((item) => item.investigationIds.includes(activeId ?? ""))?.id ??
      null,
  );
  const latestState = runStateOf(latest.data);
  // The latest run is followed through the event stream while it runs (frontend plan 6.5).
  useLiveRun(lastId, sessionId, latest.data?.status === "running");
  const streamState = useConnection((state) => state.state);
  // Replay mode is read from health when the API says so. Recorded answers are then labelled.
  const replay = health.data?.mode === "replay";
  const settingsOpen = params.get("view") === "settings";
  const connection = health.isPending
    ? "connecting"
    : health.isError
      ? "offline"
      : streamState;
  const disabledReason =
    connection === "offline"
      ? "Offline: the question cannot be sent until the connection returns."
      : isActive(latestState)
        ? "Wait for the current answer before asking again."
        : null;

  // A run that pauses for review moves the panel to Review (frontend plan 7.3).
  const pausedStatus = latest.data?.status === "awaiting_review";
  useEffect(() => {
    if (!pausedStatus) return;
    layout.setPanelOpen(true);
    layout.setDrawerPanelOpen(true);
    setQueryParams({ panel: "review" });
    // Runs only when the pause starts, so the user can change tabs while it waits.
  }, [pausedStatus]);

  // Keep the desktop panel in step with the stored preference.
  useEffect(() => {
    const panel = panelRef.current;
    if (!panel || !desktop) return;
    if (layout.panelOpen) panel.expand();
    else panel.collapse();
  }, [layout.panelOpen, desktop, panelRef]);

  const shortcuts = useMemo(
    () => ({
      focusComposer: () => document.getElementById("composer")?.focus(),
      toggleSidebar: () => {
        if (desktop) layout.setSidebarOpen(!layout.sidebarOpen);
        else layout.setDrawerSidebarOpen(!layout.drawerSidebarOpen);
      },
      togglePanel: () => {
        if (desktop) layout.setPanelOpen(!layout.panelOpen);
        else layout.setDrawerPanelOpen(!layout.drawerPanelOpen);
      },
      focusSearch: () => {
        if (!desktop) layout.setDrawerSidebarOpen(true);
        window.setTimeout(() => document.getElementById("session-search")?.focus(), 0);
      },
    }),
    [desktop, layout],
  );
  useShortcuts(shortcuts);

  const empty = investigationIds.length === 0;
  const title = session?.title ?? "New chat";

  const header = (
    <header className="flex items-center gap-2 border-b border-border px-4 py-2">
      {!desktop ? (
        <IconButton
          label="Open sessions"
          icon={<Menu className="size-4" />}
          onClick={() => layout.setDrawerSidebarOpen(true)}
        />
      ) : null}
      <h1 className="min-w-0 flex-1 truncate text-ui font-medium">{title}</h1>
      <span role="status" className="text-meta text-fg-muted">
        {CONNECTION_LABEL[connection]}
      </span>
      {desktop ? (
        <IconButton
          label={layout.panelOpen ? "Hide evidence panel" : "Show evidence panel"}
          icon={
            layout.panelOpen ? (
              <PanelRightClose className="size-4" />
            ) : (
              <PanelRightOpen className="size-4" />
            )
          }
          onClick={() => layout.setPanelOpen(!layout.panelOpen)}
          aria-expanded={layout.panelOpen}
        />
      ) : (
        <Button onClick={() => layout.setDrawerPanelOpen(true)}>Evidence</Button>
      )}
    </header>
  );

  const center = (
    <main id="main" className="mx-auto flex h-dvh w-full max-w-[800px] min-w-0 flex-col">
      {header}
      <div
        className={cx(
          "min-h-0 flex-1 overflow-y-auto px-4 pt-6",
          empty && !settingsOpen && "flex flex-col justify-center",
        )}
      >
        {replay ? (
          <p role="note" className="mb-4 text-dense text-warning-text">
            Recorded replay: answers come from recordings. No model is called.
          </p>
        ) : null}
        {settingsOpen ? (
          <SettingsView onBack={() => setQueryParams({ view: null })} />
        ) : empty ? null : params.get("view") === "report" && activeId && sessionId ? (
          <ReportView
            investigationId={activeId}
            sessionId={sessionId}
            sessionTitle={title}
            onBack={() => setQueryParams({ view: null })}
          />
        ) : (
          <Conversation sessionId={sessionId ?? ""} investigationIds={investigationIds} />
        )}
        {empty && !settingsOpen ? (
          <div className="w-full pb-16" ref={composerRef}>
            <Composer
              sessionId={sessionId}
              disabledReason={disabledReason}
              costCapUsd={null}
            />
          </div>
        ) : null}
      </div>
      {empty || settingsOpen ? null : (
        <div className="flex-none border-t border-border px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
          <Composer
            sessionId={sessionId}
            disabledReason={disabledReason}
            costCapUsd={latest.data?.cost_cap_usd ?? null}
          />
        </div>
      )}
    </main>
  );

  const sidebarDrawer = (
    <DialogRoot open={layout.drawerSidebarOpen} onOpenChange={layout.setDrawerSidebarOpen}>
      <DrawerContent side="left" title="Sessions">
        <Sidebar onAction={() => layout.setDrawerSidebarOpen(false)} />
      </DrawerContent>
    </DialogRoot>
  );

  const panelDrawer = (
    <DialogRoot open={layout.drawerPanelOpen} onOpenChange={layout.setDrawerPanelOpen}>
      <DrawerContent side={tablet ? "right" : "bottom"} title="Evidence">
        <ErrorBoundary>
          <RightPanel investigationId={activeId} sessionId={panelSessionId} />
        </ErrorBoundary>
      </DrawerContent>
    </DialogRoot>
  );

  if (!desktop) {
    return (
      <div className="flex h-dvh overflow-hidden bg-canvas">
        <div className="flex min-w-0 flex-1">
          <ErrorBoundary>{center}</ErrorBoundary>
        </div>
        {sidebarDrawer}
        {panelDrawer}
      </div>
    );
  }

  return (
    <div className="flex h-dvh overflow-hidden bg-canvas">
      <aside
        aria-label="Sidebar"
        className={cx(
          "shrink-0 border-r border-border bg-sidebar",
          layout.sidebarOpen ? "w-64" : "w-14",
        )}
      >
        {layout.sidebarOpen ? (
          <Sidebar onCollapse={() => layout.setSidebarOpen(false)} />
        ) : (
          <SidebarRail onExpand={() => layout.setSidebarOpen(true)} />
        )}
      </aside>
      <ResizableGroup orientation="horizontal" className="min-w-0 flex-1">
        <ResizablePanel id="conversation" minSize="400px">
          <ErrorBoundary>{center}</ErrorBoundary>
        </ResizablePanel>
        <ResizeHandle label="Resize evidence panel" />
        <ResizablePanel
          id="evidence"
          panelRef={panelRef}
          defaultSize="360px"
          minSize="320px"
          maxSize="480px"
          collapsible
          collapsedSize="0px"
          onResize={() => layout.setPanelOpen(!(panelRef.current?.isCollapsed() ?? false))}
        >
          <aside
            aria-label="Evidence panel"
            className="h-dvh border-l border-border bg-surface"
          >
            <ErrorBoundary>
              <RightPanel investigationId={activeId} sessionId={panelSessionId} />
            </ErrorBoundary>
          </aside>
        </ResizablePanel>
      </ResizableGroup>
    </div>
  );
}
