import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { apiFetch, apiFetchBlob } from "./client";
import type { AskIn, AskOut, EvidenceOut, InvestigationDetail, SessionOut } from "./types";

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
