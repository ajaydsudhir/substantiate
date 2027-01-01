/* global console, localStorage, process */
// Captures the README screenshots from the running replay server (`just replay`).
// Writes PNG files into docs/. Run with: just screenshots
import { chromium } from "@playwright/test";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const BASE_URL = process.env.BASE_URL ?? "http://127.0.0.1:8001";
const OUT = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "docs");
// A recorded question with one claim (see replay/investigations). Replay accepts any key.
const KEY = "k".repeat(40);
const QUESTION =
  "Do dense retrievers beat BM25 zero-shot on new, out-of-domain retrieval datasets without tuning?";
const VIEWPORT = { width: 1280, height: 800 };

const browser = await chromium.launch({
  executablePath: process.env.SUBSTANTIATE_CHROME_PATH || undefined,
});

async function newPage() {
  const context = await browser.newContext({ viewport: VIEWPORT, colorScheme: "light" });
  await context.addInitScript(() => {
    localStorage.setItem(
      "substantiate.theme",
      JSON.stringify({ state: { mode: "light" }, version: 0 }),
    );
  });
  const page = await context.newPage();
  await page.goto(`${BASE_URL}/app/`);
  await page.getByLabel("Access key").fill(KEY);
  // Continue checks the key; when the server lacks base keys, "Open workspace" follows.
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  const composer = page.getByRole("textbox", { name: "Question", exact: true });
  const open = page.getByRole("button", { name: "Open workspace", exact: true });
  if (
    await open
      .or(composer)
      .first()
      .waitFor()
      .then(() => open.isVisible())
  )
    await open.click();
  await composer.waitFor();
  return { page, composer };
}

try {
  // 1. Answer with claims, status, gaps and trace.
  const { page, composer } = await newPage();
  await composer.fill(QUESTION);
  await page.getByRole("button", { name: "Send" }).click();
  await page.getByRole("status").filter({ hasText: "Confidence:" }).waitFor();
  await page.screenshot({ path: join(OUT, "screenshot-answer.png") });

  // 2. Evidence: open the first claim, then its first passage.
  await page.getByRole("button", { name: /^Claim 1, / }).click();
  await page
    .getByRole("button", { name: /^Open passage from / })
    .first()
    .click();
  await page.getByRole("article", { name: "Passage" }).waitFor();
  await page.screenshot({ path: join(OUT, "screenshot-evidence.png") });
  await page.context().close();

  // 3. Settings with key status (names and on/off only).
  const settings = await newPage();
  await settings.page.getByRole("button", { name: "Settings", exact: true }).click();
  await settings.page.getByRole("region", { name: "Key status" }).waitFor();
  await settings.page.screenshot({ path: join(OUT, "screenshot-settings.png") });
  console.log(
    `wrote ${join(OUT, "screenshot-answer.png")}, screenshot-evidence.png, screenshot-settings.png`,
  );
} finally {
  await browser.close();
}
