import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { apiFetch, apiFetchBlob } from "./client";
import {
  AskSchema,
  checked,
  DecisionSchema,
  EvidenceSchema,
  HealthSchema,
  InvestigationDetailSchema,
  ReviewSchema,
  SessionSchema,
  SourceStatusSchema,
  TraceEventSchema,
} from "./contract";
import type { AskIn, DecisionIn } from "./types";

/** Health polls every 30 s. It is the only poll; runs are followed by the event stream. */
export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: async () =>
      checked(
        HealthSchema,
        await apiFetch<unknown>("/v1/health", { anonymous: true }),
        "health",
      ),
    refetchInterval: 30_000,
    retry: false,
  });
}

/** Which keys the server has (names and booleans). Checked when Settings opens. */
export function useSourceStatus() {
  return useQuery({
    queryKey: ["sources-status"],
    queryFn: async () =>
      checked(
        SourceStatusSchema,
        await apiFetch<unknown>("/v1/sources/status"),
        "sources-status",
      ),
    retry: false,
  });
}

/** One investigation. Live changes arrive through the event stream, which refetches this. */
export function useInvestigation(id: string | null, sessionId: string | null) {
  return useQuery({
    queryKey: ["investigation", id],
    queryFn: async () =>
      checked(
        InvestigationDetailSchema,
        await apiFetch<unknown>(`/v1/investigations/${id}`, {
          sessionId: sessionId ?? undefined,
        }),
        "investigation",
      ),
    enabled: id !== null && sessionId !== null,
    retry: false,
  });
}

export function useCreateSession() {
  return useMutation({
    mutationFn: async () =>
      checked(
        SessionSchema,
        await apiFetch<unknown>("/v1/sessions", { method: "POST" }),
        "session",
      ),
  });
}

export function useAsk() {
  return useMutation({
    mutationFn: async ({ sessionId, body }: { sessionId: string; body: AskIn }) =>
      checked(
        AskSchema,
        await apiFetch<unknown>(`/v1/sessions/${sessionId}/ask`, { method: "POST", body }),
        "ask",
      ),
  });
}

/**
 * One stored passage with its source and, when stored, its page location. An upload is
 * readable only with its own session, so the session id is sent with the request.
 */
export function useEvidence(id: string | null, sessionId: string | null = null) {
  return useQuery({
    queryKey: ["evidence", id, sessionId],
    queryFn: async () =>
      checked(
        EvidenceSchema,
        await apiFetch<unknown>(`/v1/evidence/${id}`, {
          sessionId: sessionId ?? undefined,
        }),
        "evidence",
      ),
    enabled: id !== null,
    retry: false,
  });
}

/**
 * A page image as a blob URL. The URL is revoked when the view closes, so the image
 * never outlives the view (frontend plan 6.5).
 */
export function useEvidenceImageUrl(
  evidenceId: string | null,
  sessionId: string | null = null,
): {
  url: string | null;
  error: boolean;
} {
  const [state, setState] = useState<{ url: string | null; error: boolean }>({
    url: null,
    error: false,
  });
  useEffect(() => {
    if (evidenceId === null) return;
    let objectUrl: string | null = null;
    let cancelled = false;
    apiFetchBlob(`/v1/evidence/${evidenceId}/image`, sessionId ?? undefined)
      .then((blob) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setState({ url: objectUrl, error: false });
      })
      .catch(() => {
        if (!cancelled) setState({ url: null, error: true });
      });
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      setState({ url: null, error: false });
    };
  }, [evidenceId, sessionId]);
  return evidenceId === null ? { url: null, error: false } : state;
}

/** Trace of one run. Loads only when enabled. The event stream refetches it on each step. */
export function useTrace(id: string | null, sessionId: string | null, enabled: boolean) {
  return useQuery({
    queryKey: ["trace", id],
    queryFn: async () =>
      checked(
        z.array(TraceEventSchema),
        await apiFetch<unknown>(`/v1/investigations/${id}/trace`, {
          sessionId: sessionId ?? undefined,
        }),
        "trace",
      ),
    enabled: enabled && id !== null && sessionId !== null,
    retry: false,
  });
}

/** The decision a waiting run asks for. Loads only while the run is waiting. */
export function useReview(id: string | null, sessionId: string | null, enabled: boolean) {
  return useQuery({
    queryKey: ["review", id],
    queryFn: async () =>
      checked(
        ReviewSchema,
        await apiFetch<unknown>(`/v1/investigations/${id}/review`, {
          sessionId: sessionId ?? undefined,
        }),
        "review",
      ),
    enabled: enabled && id !== null && sessionId !== null,
    retry: false,
  });
}

/** Sends the person's decisions. The run resumes; its detail and review are refreshed. */
export function useDecide() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({
      investigationId,
      sessionId,
      body,
    }: {
      investigationId: string;
      sessionId: string;
      body: DecisionIn;
    }) =>
      checked(
        DecisionSchema,
        await apiFetch<unknown>(`/v1/investigations/${investigationId}/decisions`, {
          method: "POST",
          body,
          sessionId,
        }),
        "decision",
      ),
    onSuccess: (_, variables) => {
      void queryClient.invalidateQueries({
        queryKey: ["investigation", variables.investigationId],
      });
      void queryClient.invalidateQueries({
        queryKey: ["review", variables.investigationId],
      });
    },
  });
}
