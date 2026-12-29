import type { ProviderKeysIn } from "../api/types";

/** The provider keys a run can use, in the order the forms show them. */
export const PROVIDER_FIELDS: Array<{ key: keyof ProviderKeysIn; label: string }> = [
  { key: "anthropic_api_key", label: "Anthropic API key" },
  { key: "openai_api_key", label: "OpenAI API key" },
  { key: "gemini_api_key", label: "Gemini API key" },
  { key: "tavily_api_key", label: "Tavily API key" },
];
