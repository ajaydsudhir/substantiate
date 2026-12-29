import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

export const TOKENS_PATH = fileURLToPath(
  new URL("../src/styles/tokens.css", import.meta.url),
);

/** Reads `--name: value;` declarations from one selector block of tokens.css. */
export function readTokenBlock(selector: ":root" | ".dark"): Record<string, string> {
  const css = readFileSync(TOKENS_PATH, "utf-8");
  const escaped = selector.replace(".", "\\.");
  const match = new RegExp(`${escaped}\\s*\\{([^}]*)\\}`).exec(css);
  if (!match?.[1]) {
    throw new Error(`Selector ${selector} not found in tokens.css`);
  }
  const tokens: Record<string, string> = {};
  for (const line of match[1].split(";")) {
    const decl = /^\s*(--[\w-]+)\s*:\s*(#[0-9a-fA-F]{6})\s*$/.exec(line);
    if (decl?.[1] && decl[2]) {
      tokens[decl[1]] = decl[2];
    }
  }
  return tokens;
}
