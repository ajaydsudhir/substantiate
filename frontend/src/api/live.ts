import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ApiError } from "./client";
import { checked, ContractError, ProgressSchema } from "./contract";
import { streamInvestigation } from "./events";
import { isNewProgress, retryDelayMs, type Progress } from "../lib/progress";
import { useConnection } from "../state/connection";

const MAX_FAILURES = 5;
const STALE_AFTER_MS = 60_000;

/**
 * Follows a running investigation through its event stream. Each new step refetches the
 * snapshot and trace, so the screen never holds a second copy of the progress. A dropped
 * stream refetches the snapshot, then reconnects with backoff. After five failures the
 * connection is offline (frontend plan 6.5).
 */
export function useLiveRun(
  investigationId: string | null,
  sessionId: string | null,
  active: boolean,
) {
  const queryClient = useQueryClient();

  useEffect(() => {
    if (!active || investigationId === null || sessionId === null) return;
    const controller = new AbortController();
    const connection = useConnection.getState();
    let last: Progress | null = null;
    let failures = 0;
    let staleTimer: ReturnType<typeof setTimeout> | undefined;

    const refresh = () => {
      void queryClient.invalidateQueries({ queryKey: ["investigation", investigationId] });
      void queryClient.invalidateQueries({ queryKey: ["trace", investigationId] });
    };

    const armStaleTimer = () => {
      clearTimeout(staleTimer);
      staleTimer = setTimeout(() => connection.set("stale"), STALE_AFTER_MS);
    };

    const onEvent = (event: { event: string; data: string }) => {
      failures = 0;
      connection.set("live");
      armStaleTimer();
      if (event.event === "progress") {
        const progress = checked(ProgressSchema, JSON.parse(event.data), "events");
        if (isNewProgress(last, progress)) {
          last = progress;
          refresh();
        }
      } else if (event.event === "done") {
        refresh();
        clearTimeout(staleTimer);
        connection.set("live");
      }
    };

    async function run() {
      while (!controller.signal.aborted) {
        connection.set(failures === 0 ? "connecting" : "reconnecting");
        let finished = false;
        try {
          await streamInvestigation({
            investigationId: investigationId as string,
            sessionId: sessionId as string,
            signal: controller.signal,
            onEvent: (event) => {
              onEvent(event);
              if (event.event === "done") finished = true;
            },
          });
        } catch (error) {
          if (controller.signal.aborted) return;
          // A client error will not heal by retrying. The snapshot shows the state instead.
          if (error instanceof ContractError) return;
          if (
            error instanceof ApiError &&
            error.status >= 400 &&
            error.status < 500 &&
            error.status !== 429
          ) {
            return;
          }
        }
        if (controller.signal.aborted || finished) return;

        failures += 1;
        refresh();
        if (failures >= MAX_FAILURES) {
          connection.set("offline");
          return;
        }
        connection.set("reconnecting");
        await new Promise<void>((resolve) => {
          const timer = setTimeout(resolve, retryDelayMs(failures));
          controller.signal.addEventListener("abort", () => {
            clearTimeout(timer);
            resolve();
          });
        });
      }
    }

    void run();
    return () => {
      controller.abort();
      clearTimeout(staleTimer);
    };
  }, [queryClient, investigationId, sessionId, active]);
}
