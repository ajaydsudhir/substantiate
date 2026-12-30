import type { ProviderKeysIn } from "../api/types";

/** Where a base key comes from. A key typed in this tab is sent with each question. */
export type BaseKeyState = "tab" | "server" | "missing";

/**
 * A base key counts as set when it is typed in this tab or configured on the server.
 * The tab wins when both are set, because the tab key is what a question sends.
 */
export function baseKeyState(
  variable: string,
  configuredOnServer: boolean,
  tabKeys: ProviderKeysIn,
): BaseKeyState {
  // OPENAI_API_KEY -> openai_api_key, the name the run request uses.
  const field = variable.toLowerCase() as keyof ProviderKeysIn;
  if (tabKeys[field]) return "tab";
  return configuredOnServer ? "server" : "missing";
}
