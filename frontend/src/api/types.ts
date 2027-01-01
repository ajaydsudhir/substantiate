// Shapes from docs/openapi.json (13 paths). Hand-written for Stage 3; Stage 9 generates
// them and validates every response with Zod, with a test that fails on drift.

type InvestigationStatus =
  "running" | "awaiting_review" | "answered" | "failed" | "cancelled";

export interface ProviderKeysIn {
  anthropic_api_key?: string;
  gemini_api_key?: string;
  openai_api_key?: string;
  tavily_api_key?: string;
}

export interface AskIn {
  query: string;
  keys?: ProviderKeysIn | null;
  low_cost?: boolean;
  mode?: AskMode;
  review?: boolean;
  review_before_answer?: boolean;
  source?: string;
}

interface AnswerSentence {
  claim_id: string;
  text: string;
}

export interface CitedEvidence {
  evidence_id: string;
  display: string;
  origin: string;
  source_type: string;
  credibility_tier: string | null;
  credibility_rationale: string | null;
  published_on: string | null;
  relationship_type: string;
  verification_status: string;
  excerpt: string;
  explanation: string;
}

export interface AnswerClaim {
  id: string;
  text: string;
  verification_status: string;
  /** A person confirmed the claim. The verification status is still the system's. */
  human_confirmed: boolean;
  evidence: CitedEvidence[];
}

/** Normal: no time limit. Fast: the answer within five minutes (see the server's time_gate_seconds). */
export type AskMode = "normal" | "fast";

/** One live-activity event: a node started or finished, with the agent that works in it. */
export interface ActivityEvent {
  event: "start" | "end" | string;
  node: string;
  agent: string | null;
  claim: string | null;
  at: string;
}

/** Money stays a decimal string. It is never parsed as a float (frontend plan 7.4). */
export interface InvestigationDetail {
  id: string;
  session_id: string;
  query: string;
  status: InvestigationStatus | string;
  stage: string | null;
  answer: string | null;
  answer_status: string | null;
  answer_confidence: string | null;
  sentences: AnswerSentence[];
  claims: AnswerClaim[];
  gaps: string[];
  steps: number;
  spent_usd: string | null;
  cost_cap_usd: string | null;
  failure: string | null;
  created_at: string;
  /** What the person chose: scope, review, low-cost and time gate. */
  options: Record<string, boolean | string>;
  /** Set when the run ends. Null while it runs. */
  finished_at: string | null;
  /** Claims whose verification status is supported, out of all claims. */
  supported_claims: number;
  total_claims: number;
  /** Live activity, oldest first. Capped on the server. */
  activity: ActivityEvent[];
}

export interface BoundingBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface SourceOut {
  id: string;
  origin: string;
  source_type: string;
  publisher: string | null;
  published_on: string | null;
  credibility_tier: string | null;
  credibility_rationale: string | null;
  /** The stored copy of the fetched page, or null when none is kept. */
  snapshot_url: string | null;
  /** The session's own PDF upload, or null for a global source. */
  document_url: string | null;
}

/** One stored passage. `bbox` is in PDF points; `image.box_px` is in image pixels (may be null). */
export interface EvidenceOut {
  id: string;
  content: string;
  modality: string;
  extraction_method: string;
  location: { page: number | null; section: string | null };
  bbox: BoundingBox | null;
  span: Span | null;
  source: SourceOut;
  image: { url: string; box_px: BoundingBox | null } | null;
}

/** Where a passage sits in its source; `kind` tells the variant apart. */
export type Span =
  | { kind: "char"; start: number; end: number }
  | { kind: "cells"; ref: string }
  | { kind: "json_pointer"; pointer: string }
  | { kind: "xpath"; path: string }
  | { kind: "lines"; start: number; end: number }
  | { kind: "page_bbox"; page: number; bbox: BoundingBox }
  | { kind: "time"; start: number; end: number };

/** One trace step. `decision` keys are not fixed: the view shows the keys that are present. */
export interface TraceEvent {
  sequence: number;
  stage: string;
  decision: Record<string, unknown>;
  cost_usd: string;
  /** The agent that made the step; null for steps recorded before agents were named. */
  agent: string | null;
}

export interface CandidateOut {
  evidence_id: string;
  relationship_type: string;
  verification_status: string;
  explanation: string;
  origin: string | null;
  excerpt: string;
}

interface ReviewClaimOut {
  id: string;
  text: string;
  verification_status: string;
}

/** The decision a waiting run asks for. `reason` is the API's own value, shown as it comes. */
export interface ReviewOut {
  key: string;
  reason: string;
  claim_id: string | null;
  claim_text: string | null;
  candidates: CandidateOut[];
  claims: ReviewClaimOut[];
}

export type DecisionAction =
  | { type: "select"; claim_id: string; evidence_id: string }
  | { type: "drop"; claim_id: string; evidence_id: string }
  | { type: "confirm"; claim_id: string }
  | { type: "search"; claim_id: string; hint?: string | null };

export interface DecisionIn {
  actions: DecisionAction[];
  keys?: ProviderKeysIn | null;
}
