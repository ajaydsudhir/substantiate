import type { AskIn, AskMode, ProviderKeysIn } from "../api/types";

export interface AskOptions {
  review: boolean;
  reviewBeforeAnswer: boolean;
  lowCost: boolean;
  /** Fast answers within five minutes with the evidence so far. Normal has no time limit. */
  mode: AskMode;
  source: "all" | "github";
}

export const DEFAULT_OPTIONS: AskOptions = {
  review: false,
  reviewBeforeAnswer: false,
  lowCost: false,
  mode: "normal",
  source: "all",
};

/**
 * The body of an ask. Only fields that differ from the default are sent, and keys are sent
 * only when one is set (frontend plan 7.4, Stage 5 test).
 */
export function buildAskBody(
  query: string,
  options: AskOptions,
  keys: ProviderKeysIn,
): AskIn {
  const body: AskIn = { query };
  // Fast mode takes no review pause, so the review options are not sent with it.
  if (options.mode === "fast") {
    body.mode = "fast";
  } else {
    if (options.review) body.review = true;
    if (options.reviewBeforeAnswer) body.review_before_answer = true;
  }
  if (options.lowCost) body.low_cost = true;
  if (options.source !== "all") body.source = options.source;
  const setKeys = keysIfSet(keys);
  if (setKeys) body.keys = setKeys;
  return body;
}

/** Only the keys that hold a value, or null when none does. Shared by asks and decisions. */
export function keysIfSet(keys: ProviderKeysIn): ProviderKeysIn | null {
  const setKeys = Object.fromEntries(
    Object.entries(keys).filter(
      ([, value]) => typeof value === "string" && value.trim() !== "",
    ),
  ) as ProviderKeysIn;
  return Object.keys(setKeys).length > 0 ? setKeys : null;
}
