import { useQueries } from "@tanstack/react-query";
import { useState } from "react";
import {
  BookOpen,
  Plus,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings,
} from "lucide-react";
import { apiFetch } from "../../api/client";
import type { InvestigationDetail } from "../../api/types";
import { Button } from "../../components/ui/Button";
import { IconButton } from "../../components/ui/IconButton";
import { Input } from "../../components/ui/Input";
import { KEYS_NOTE } from "../../copy/strings";
import { setQueryParams, useQueryParams } from "../../lib/query-params";
import { runStateOf, type RunState } from "../../lib/run-state";
import { useCredentials } from "../../state/credentials";
import { useLayout } from "../../state/layout";
import { useWorkspace } from "../../state/workspace";
import { cx } from "../../components/ui/cx";

const DOT: Record<RunState, { className: string; label: string }> = {
  idle: { className: "bg-neutral", label: "Idle" },
  submitting: { className: "bg-neutral", label: "Sending" },
  running: { className: "bg-accent", label: "Running" },
  paused: { className: "bg-warning", label: "Waiting for a decision" },
  answered: { className: "bg-success", label: "Answered" },
  failed: { className: "bg-danger", label: "Failed" },
  cancelled: { className: "bg-neutral", label: "Cancelled" },
};

/** Run-state dot per session, from the session's latest investigation (no polling here). */
function useSessionStates(
  targets: Array<{ sessionId: string; investigationId: string | null }>,
): RunState[] {
  const results = useQueries({
    queries: targets.map(({ sessionId, investigationId }) => ({
      queryKey: ["investigation", investigationId],
      queryFn: () =>
        apiFetch<InvestigationDetail>(`/v1/investigations/${investigationId}`, {
          sessionId,
        }),
      enabled: investigationId !== null,
      retry: false,
    })),
  });
  return results.map((result) => runStateOf(result.data));
}

export interface SidebarProps {
  /** Shown on desktop. Collapses to the rail. Omitted in drawers. */
  onCollapse?: () => void;
  /** Called after an action in a drawer, so the drawer closes. */
  onAction?: () => void;
}

export function Sidebar({ onCollapse, onAction }: SidebarProps) {
  const params = useQueryParams();
  const activeSession = params.get("s");
  const sessions = useWorkspace((state) => state.sessions);
  const providerKeys = useCredentials((state) => state.providerKeys);
  // The search box is local to the tab. It is not part of the route (frontend plan 5.3).
  const [search, setSearch] = useState("");

  const filtered = sessions.filter((session) =>
    session.title.toLowerCase().includes(search.trim().toLowerCase()),
  );
  const states = useSessionStates(
    filtered.map((session) => ({
      sessionId: session.id,
      investigationId: session.investigationIds.at(-1) ?? null,
    })),
  );
  const hasKeys = Object.values(providerKeys).some(
    (value) => typeof value === "string" && value !== "",
  );

  function newChat() {
    setQueryParams({ s: null, i: null, c: null, panel: null });
    onAction?.();
  }

  function openSettings() {
    setQueryParams({ view: "settings" });
    onAction?.();
  }

  // Opens this session's knowledge view in the right panel, on every width.
  function openKnowledge() {
    setQueryParams({ panel: "knowledge", e: null });
    const layout = useLayout.getState();
    layout.setPanelOpen(true);
    layout.setDrawerPanelOpen(true);
    onAction?.();
  }

  function openSession(id: string) {
    setQueryParams({ s: id, i: null, c: null });
    onAction?.();
  }

  return (
    <nav aria-label="Sessions" className="flex h-full flex-col gap-3 p-3">
      <div className="flex items-center justify-between">
        <span className="px-1 text-ui font-medium">Substantiate</span>
        {onCollapse ? (
          <IconButton
            label="Collapse sidebar"
            icon={<PanelLeftClose className="size-4" />}
            onClick={onCollapse}
          />
        ) : null}
      </div>
      <Button variant="secondary" onClick={newChat} className="justify-start">
        <Plus className="size-4" aria-hidden="true" />
        New chat
      </Button>
      <label htmlFor="session-search" className="relative block">
        <span className="sr-only">Search this tab's sessions</span>
        <Search
          aria-hidden="true"
          className="pointer-events-none absolute top-1/2 left-2 size-4 -translate-y-1/2 text-fg-subtle"
        />
        <Input
          id="session-search"
          type="search"
          placeholder="Search sessions"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          className="pl-8"
        />
      </label>
      <ul
        className="flex min-h-0 flex-1 flex-col gap-1 overflow-y-auto"
        aria-label="This tab's sessions"
      >
        {filtered.map((session, index) => {
          const state = states[index] ?? "idle";
          const dot = DOT[state];
          return (
            <li key={session.id}>
              <button
                type="button"
                aria-current={activeSession === session.id ? "true" : undefined}
                onClick={() => openSession(session.id)}
                className={cx(
                  "flex min-h-9 w-full items-center gap-2 rounded-control px-2 text-left text-dense hover:bg-hover",
                  activeSession === session.id && "bg-hover font-medium",
                )}
              >
                <span
                  aria-hidden="true"
                  className={cx("size-2 shrink-0 rounded-full", dot.className)}
                />
                <span className="sr-only">{dot.label}: </span>
                <span className="truncate">{session.title}</span>
              </button>
            </li>
          );
        })}
      </ul>
      {activeSession ? (
        <Button variant="ghost" onClick={openKnowledge} className="justify-start">
          <BookOpen className="size-4" aria-hidden="true" />
          Knowledge
        </Button>
      ) : null}
      <Button variant="ghost" onClick={openSettings} className="justify-start">
        <Settings className="size-4" aria-hidden="true" />
        Settings
      </Button>
      {hasKeys ? <p className="text-meta text-fg-subtle">{KEYS_NOTE}</p> : null}
    </nav>
  );
}

/** Rail shown on desktop when the sidebar is collapsed. */
export function SidebarRail({ onExpand }: { onExpand: () => void }) {
  return (
    <div className="flex h-full flex-col items-center gap-2 p-2">
      <IconButton
        label="Expand sidebar"
        icon={<PanelLeftOpen className="size-4" />}
        onClick={onExpand}
      />
      <IconButton
        label="New chat"
        icon={<Plus className="size-4" />}
        onClick={() => setQueryParams({ s: null, i: null, c: null, panel: null })}
      />
    </div>
  );
}
