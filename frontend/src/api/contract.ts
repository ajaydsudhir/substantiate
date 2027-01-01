import { z } from "zod";

/**
 * Zod schemas for the responses the UI reads. Each mirrors the properties of its model in
 * docs/openapi.json; tests/api/contract.test.ts fails when the two drift (frontend plan 6.5).
 */

const id = z.uuid();
const text = z.string();
const nullableText = z.string().nullable();

export const SessionSchema = z.object({
  id,
  status: text,
  created_at: text,
  last_seen_at: text,
  closed_at: nullableText,
});

export const AskSchema = z.object({
  investigation_id: id,
  session_id: id,
  status: text,
});

export const DecisionSchema = z.object({
  investigation_id: id,
  status: text,
});

export const SourceSchema = z.object({
  id,
  origin: text,
  source_type: text,
  publisher: nullableText,
  published_on: nullableText,
  credibility_tier: nullableText,
  credibility_rationale: nullableText,
  snapshot_url: nullableText,
  document_url: nullableText,
});

export const CitedEvidenceSchema = z.object({
  evidence_id: id,
  display: text,
  origin: text,
  source_type: text,
  credibility_tier: nullableText,
  credibility_rationale: nullableText,
  published_on: nullableText,
  relationship_type: text,
  verification_status: text,
  excerpt: text,
  explanation: text,
});

export const AnswerClaimSchema = z.object({
  human_confirmed: z.boolean(),
  id,
  text,
  verification_status: text,
  evidence: z.array(CitedEvidenceSchema),
});

export const AnswerSentenceSchema = z.object({
  claim_id: id,
  text,
});

export const ActivityEventSchema = z.object({
  event: text,
  node: text,
  agent: nullableText,
  claim: nullableText,
  at: text,
});

export const InvestigationDetailSchema = z.object({
  id,
  session_id: id,
  query: text,
  status: text,
  stage: nullableText,
  steps: z.number().int(),
  answer: nullableText,
  answer_status: nullableText,
  answer_confidence: nullableText,
  cost_cap_usd: nullableText,
  spent_usd: nullableText,
  created_at: text,
  failure: nullableText,
  gaps: z.array(text),
  claims: z.array(AnswerClaimSchema),
  sentences: z.array(AnswerSentenceSchema),
  options: z.record(z.string(), z.union([z.boolean(), z.string()])),
  activity: z.array(ActivityEventSchema),
  finished_at: nullableText,
  supported_claims: z.number().int(),
  total_claims: z.number().int(),
});

/** The progress event payload, and the snapshot it describes. */
export const ProgressSchema = z.object({
  status: text,
  stage: nullableText,
  steps: z.number().int(),
  activity_count: z.number().int(),
});

export const TraceEventSchema = z.object({
  sequence: z.number().int(),
  stage: text,
  decision: z.record(z.string(), z.unknown()),
  cost_usd: text,
  agent: nullableText,
});

export const BoundingBoxSchema = z.object({
  x0: z.number(),
  x1: z.number(),
  y0: z.number(),
  y1: z.number(),
});

/** Where a passage sits in its source. One variant per span kind the API can send. */
export const SpanSchema = z.discriminatedUnion("kind", [
  z.object({ kind: z.literal("char"), start: z.number().int(), end: z.number().int() }),
  z.object({ kind: z.literal("cells"), ref: text }),
  z.object({ kind: z.literal("json_pointer"), pointer: text }),
  z.object({ kind: z.literal("xpath"), path: text }),
  z.object({ kind: z.literal("lines"), start: z.number().int(), end: z.number().int() }),
  z.object({
    kind: z.literal("page_bbox"),
    page: z.number().int(),
    bbox: BoundingBoxSchema,
  }),
  z.object({ kind: z.literal("time"), start: z.number(), end: z.number() }),
]);

export const EvidenceSchema = z.object({
  id,
  content: text,
  modality: text,
  extraction_method: text,
  location: z.object({ page: z.number().int().nullable(), section: nullableText }),
  bbox: BoundingBoxSchema.nullable(),
  span: SpanSchema.nullable(),
  source: SourceSchema,
  image: z.object({ url: text, box_px: BoundingBoxSchema.nullable() }).nullable(),
});

export const CandidateSchema = z.object({
  evidence_id: id,
  relationship_type: text,
  verification_status: text,
  explanation: text,
  origin: nullableText,
  excerpt: text,
});

export const ReviewClaimSchema = z.object({
  id,
  text,
  verification_status: text,
});

export const ReviewSchema = z.object({
  key: text,
  reason: text,
  claim_id: id.nullable(),
  claim_text: nullableText,
  candidates: z.array(CandidateSchema),
  claims: z.array(ReviewClaimSchema),
});

/** Health is a flat map of strings. Replay mode is read from it when present. */
export const HealthSchema = z.record(z.string(), z.string());

/** Names and booleans only. The server never sends a key value. */
const KeyStatusSchema = z.object({
  variable: z.string(),
  domain: z.string().nullable().optional(),
  configured: z.boolean(),
});
export const SourceStatusSchema = z.object({
  base: z.array(KeyStatusSchema),
  base_ready: z.boolean(),
  add_ons: z.array(KeyStatusSchema),
});

/** The response shape does not match the contract. Shown as a typed error, never guessed around. */
export class ContractError extends Error {
  constructor(readonly route: string) {
    super("The server sent a response this app does not understand.");
    this.name = "ContractError";
  }
}

/** Checks a response against its schema. A mismatch is a ContractError, not a guess. */
export function checked<T extends z.ZodType>(
  schema: T,
  data: unknown,
  route: string,
): z.output<T> {
  const result = schema.safeParse(data);
  if (!result.success) throw new ContractError(route);
  return result.data;
}
