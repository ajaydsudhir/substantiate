import { expect, type Page } from "@playwright/test";

export const KEY = "k".repeat(40);
// A recorded question with one claim, which is answered as "Outdated" (see replay/investigations).
export const QUESTION =
  "Do dense retrievers beat BM25 zero-shot on new, out-of-domain retrieval datasets without tuning?";

export function composer(page: Page) {
  return page.getByRole("textbox", { name: "Question", exact: true });
}

export async function signIn(page: Page): Promise<void> {
  await page.goto("/app/");
  await page.getByLabel("Access key").fill(KEY);
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(composer(page)).toBeVisible();
}

export async function ask(page: Page, question: string): Promise<void> {
  await composer(page).fill(question);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Confidence:" })).toBeVisible();
}
