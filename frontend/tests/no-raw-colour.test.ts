// @vitest-environment node
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { TOKENS_PATH } from "./tokens";

const SRC = fileURLToPath(new URL("../src", import.meta.url));
const RAW_HEX = /#[0-9a-fA-F]{3,8}\b/g;

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) {
      return sourceFiles(path);
    }
    return /\.(tsx?|css)$/.test(name) ? [path] : [];
  });
}

// Components use token names only. Raw hex belongs in tokens.css (frontend plan 7.7, 10.2).
describe("colour", () => {
  it("uses no raw hex outside the token file", () => {
    const offenders = sourceFiles(SRC)
      .filter((file) => file !== TOKENS_PATH)
      .flatMap((file) => {
        const hits = readFileSync(file, "utf-8").match(RAW_HEX) ?? [];
        return hits.map((hex) => `${relative(SRC, file)}: ${hex}`);
      });
    expect(offenders).toEqual([]);
  });
});
