// User-facing strings (frontend plan 4: plain and specific, no marketing text).

/** Plain meaning of each answer status (enum in the API: AnswerStatus). */
export const ANSWER_STATUS: Record<string, string> = {
  strong: "Strong: the evidence supports the answer.",
  limited: "Limited: the evidence covers part of the question.",
  contradictory: "Contradictory: the sources disagree on this.",
  outdated: "Outdated: the evidence is older than the period the claim covers.",
  unreliable: "Unreliable: the evidence is too weak to rely on.",
  insufficient: "Insufficient: the evidence does not answer the question.",
  none: "No answer: no evidence was found to support one.",
};

/** Verification labels (enum: VerificationStatus). `pending` is shown as Unverified. */
export const VERIFICATION_LABEL: Record<string, string> = {
  pending: "Unverified",
  supported: "Supported",
  partially_supported: "Partially supported",
  contradicted: "Contradicted",
  insufficient: "Insufficient evidence",
};

/** Shown instead of a verification status when a person confirmed the claim. It says who
 * decided, not that the system verified anything. */
export const HUMAN_CONFIRMED_LABEL = "Human confirmed";

/** Pipeline stage names (trace `stage`). Unknown names are shown as "Other step". */
export const STAGE_LABEL: Record<string, string> = {
  interpret: "Reading the question",
  decompose: "Splitting the question",
  plan: "Planning the search",
  investigate: "Searching sources",
  extract: "Extracting claims",
  verify: "Checking claims",
  assess: "Judging sufficiency",
  refresh: "Refreshing evidence",
  answer: "Writing the answer",
};

/** The agent that made a step (trace `agent`). Unknown names are shown as written. */
export const AGENT_LABEL: Record<string, string> = {
  orchestrator: "Orchestrator",
  scout: "Scout",
  verifier: "Verifier",
  writer: "Writer",
  reviewer: "Human reviewer",
};

export function stageLabel(stage: string | null): string {
  if (!stage) return "Starting";
  return STAGE_LABEL[stage] ?? "Other step";
}

export const RUN_LABEL = {
  submitting: "Sending the question",
  paused: "Waiting for your decision",
  idle: "Ready",
} as const;

export const CONNECTION_LABEL = {
  connecting: "Connecting",
  live: "Connected",
  reconnecting: "Reconnecting",
  stale: "No update for a while",
  offline: "Offline",
} as const;

export const KEYS_NOTE = "Keys stay in this tab";
export const KEY_STATUS = {
  heading: "Key status",
  note: "Base keys are required for every question. Add-on keys are optional: each one turns on the sources of one domain.",
  checking: "Checking keys on the server",
  unavailable:
    "Could not check the server's keys. Base keys typed in this tab still count.",
  base: "Base keys (required)",
  addOns: "Add-on keys (optional)",
  tab: "Set in this tab",
  server: "Set on the server",
  missing: "Missing. Questions cannot run until it is set",
  on: "On",
  off: "Off",
} as const;
export const COMPOSER_PLACEHOLDER = "Ask a question. Answers cite their sources.";

export const RELATIONSHIP_LABEL: Record<string, string> = {
  supports: "Supports",
  contradicts: "Contradicts",
  partially_supports: "Partly supports",
  contextualizes: "Gives context",
  does_not_address: "Does not address",
  insufficient_information: "Insufficient information",
};

/** Provenance of a source. It describes the source only: it never says "verified" (frontend plan 8.3). */
export const TIER_LABEL: Record<string, string> = {
  primary: "Primary source",
  secondary: "Secondary source",
  tertiary: "Tertiary source",
  unrated: "Source not rated",
};

export const MODALITY_LABEL: Record<string, string> = {
  text: "Text",
  table: "Table",
  figure: "Figure",
  chart: "Chart",
  code: "Code",
};

/** Source type in words. Unknown types are shown as written, under "Other". */
export const SOURCE_TYPE_LABEL: Record<string, string> = {
  peer_reviewed_paper: "peer-reviewed paper",
  preprint: "preprint",
  official_documentation: "official documentation",
  official_report: "official report",
  code_repository: "code repository",
  news_article: "news article",
  blog_post: "blog post",
  wiki_article: "wiki article",
  forum_post: "forum post",
  social_post: "social post",
  other: "other",
};

/** Shown beside the toolbar when low-cost mode is on (backend step 259). */
export const LOW_COST_BANNER = "Low-cost mode: cheap models, lower limits";

/** Reasons for controls the v1.0 API cannot serve (frontend plan 7.4). */
export const UNAVAILABLE_REASON = {
  attachment: "Not available in v1.0: the API has no upload route.",
  voice: "Not available in v1.0: the API has no voice route.",
} as const;

export const STEP_STATUS_LABEL: Record<string, string> = {
  completed: "Completed",
  running: "Running",
  failed: "Failed",
  paused: "Waiting for your decision",
};
