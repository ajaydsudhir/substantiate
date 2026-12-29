import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch, apiFetchBlob } from "./client";
import type {
  AskIn,
  AskOut,
  DecisionIn,
  DecisionOut,
  EvidenceOut,
  InvestigationDetail,
  ReviewOut,
  SessionOut,
  TraceEvent,
} from "./types";

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: () => apiFetch<{ status: string }>("/v1/health", { anonymous: true }),
    refetchInterval: 30_000,
    retry: false,
  });
}

/** Polls while a run is active. Stops at answered or failed. */
export function useInvestigation(id: string | null, sessionId: string | null) {
  return useQuery({
    queryKey: ["investigation", id],
    queryFn: () =>
      apiFetch<InvestigationDetail>(`/v1/investigations/${id}`, {
        sessionId: sessionId ?? undefined,
      }),
    enabled: id !== null && sessionId !== null,
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      if (status === "running") return 1_000;
      if (status === "awaiting_review") return 3_000;
      return false;
    },
    retry: false,
  });
}

export function useCreateSession() {
  return useMutation({
    mutationFn: () => apiFetch<SessionOut>("/v1/sessions", { method: "POST" }),
  });
}

export function useAsk() {
  return useMutation({
    mutationFn: ({ sessionId, body }: { sessionId: string; body: AskIn }) =>
      apiFetch<AskOut>(`/v1/sessions/${sessionId}/ask`, { method: "POST", body }),
  });
}

/** One stored passage with its source and, when stored, its page location. Key header only. */
export function useEvidence(id: string | null) {
  return useQuery({
    queryKey: ["evidence", id],
    queryFn: () => apiFetch<EvidenceOut>(`/v1/evidence/${id}`),
    enabled: id !== null,
    retry: false,
  });
}

/**
 * A page image as a blob URL. The URL is revoked when the view closes, so the image
 * never outlives the view (frontend plan 6.5).
 */
export function useEvidenceImageUrl(evidenceId: string | null): {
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
    apiFetchBlob(`/v1/evidence/${evidenceId}/image`)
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
  }, [evidenceId]);
  return evidenceId === null ? { url: null, error: false } : state;
}

/** Trace of one run. Loads only when enabled; `live` polls while the run is active. */
export function useTrace(
  id: string | null,
  sessionId: string | null,
  { enabled, live }: { enabled: boolean; live: boolean },
) {
  return useQuery({
    queryKey: ["trace", id],
    queryFn: () =>
      apiFetch<TraceEvent[]>(`/v1/investigations/${id}/trace`, {
        sessionId: sessionId ?? undefined,
      }),
    enabled: enabled && id !== null && sessionId !== null,
    refetchInterval: live ? 2_000 : false,
    retry: false,
  });
}

/** The decision a waiting run asks for. Loads only while the run is waiting. */
export function useReview(id: string | null, sessionId: string | null, enabled: boolean) {
  return useQuery({
    queryKey: ["review", id],
    queryFn: () =>
      apiFetch<ReviewOut>(`/v1/investigations/${id}/review`, {
        sessionId: sessionId ?? undefined,
      }),
    enabled: enabled && id !== null && sessionId !== null,
    retry: false,
  });
}

/** Sends the person's decisions. The run resumes; its detail and review are refreshed. */
export function useDecide() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      investigationId,
      sessionId,
      body,
    }: {
      investigationId: string;
      sessionId: string;
      body: DecisionIn;
    }) =>
      apiFetch<DecisionOut>(`/v1/investigations/${investigationId}/decisions`, {
        method: "POST",
        body,
        sessionId,
      }),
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
