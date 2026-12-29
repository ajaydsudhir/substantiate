/* global console, process */
// Initial JavaScript of the workspace shell, gzipped, against the budget in frontend plan 12.1.
// Lazy chunks (for example the knowledge view) are not initial: they load when their tab opens.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";

const BUDGET_KB = 250;
const root = join(
  dirname(fileURLToPath(import.meta.url)),
  "..",
  "..",
  "src",
  "substantiate",
  "web",
);
const html = readFileSync(join(root, "index.html"), "utf8");

const scripts = [...html.matchAll(/<script[^>]*src="([^"]+)"/g)].map((match) => match[1]);
const preloads = [
  ...html.matchAll(/<link[^>]*rel="modulepreload"[^>]*href="([^"]+)"/g),
].map((match) => match[1]);
const files = [...new Set([...scripts, ...preloads])].filter((path) =>
  path.endsWith(".js"),
);

let total = 0;
for (const file of files) {
  // The HTML names files under the /app/ base path.
  const size = gzipSync(readFileSync(join(root, file.replace(/^\/?app\//, "")))).length;
  total += size;
  console.log(`${(size / 1024).toFixed(1).padStart(7)} KB gzip  ${file}`);
}
const totalKb = total / 1024;
console.log(
  `${totalKb.toFixed(1).padStart(7)} KB gzip  initial JavaScript (budget ${BUDGET_KB} KB)`,
);
if (files.length === 0 || totalKb > BUDGET_KB) {
  console.error("Bundle budget exceeded or no entry found.");
  process.exit(1);
}
