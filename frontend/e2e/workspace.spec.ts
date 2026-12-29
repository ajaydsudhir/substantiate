import { expect, test, type Page } from "@playwright/test";

const KEY = "k".repeat(40);
// A recorded question with one claim, which is answered as "Outdated" (see replay/investigations).
const QUESTION =
  "Do dense retrievers beat BM25 zero-shot on new, out-of-domain retrieval datasets without tuning?";

function composer(page: Page) {
  return page.getByRole("textbox", { name: "Question", exact: true });
}

async function signIn(page: Page): Promise<void> {
  await page.goto("/app/");
  await page.getByLabel("Access key").fill(KEY);
  await page.getByRole("button", { name: "Continue" }).click();
  await expect(composer(page)).toBeVisible();
}

async function ask(page: Page, question: string): Promise<void> {
  await composer(page).fill(question);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Confidence:" })).toBeVisible();
}

test("asks a recorded question, reaches its answer, and keeps the key in sessionStorage", async ({
  page,
}) => {
  await signIn(page);
  await ask(page, QUESTION);

  await expect(page.getByRole("status").filter({ hasText: "Outdated:" })).toBeVisible();
  await expect(page.getByRole("button", { name: /^Claim 1, / })).toHaveCount(1);

  expect(page.url()).not.toContain(KEY);
  const storage = await page.evaluate(() => ({
    local: JSON.stringify(localStorage),
    session: JSON.stringify(sessionStorage),
  }));
  expect(storage.local).not.toContain(KEY);
  expect(storage.session).toContain(KEY);
});

const IMAGE_QUESTION =
  "Did JPMorganChase execute more than half of its planned $30 billion stock repurchase program by year-end?";

test("an open passage shows its source, page image and a back action", async ({ page }) => {
  await signIn(page);
  await ask(page, IMAGE_QUESTION);
  await page.getByRole("button", { name: /^Claim 1, / }).click();
  await page
    .getByRole("button", { name: /^Open passage from / })
    .first()
    .click();

  const passage = page.getByRole("article", { name: "Passage" });
  await expect(passage).toBeVisible();
  await expect(passage.getByRole("img", { name: /^Page image of / })).toBeVisible();
  await expect(passage.getByText(/Passage region \(PDF points/)).toBeVisible();
  await expect(passage.getByText("verified", { exact: false })).toHaveCount(0);

  await passage.getByRole("button", { name: "Back to claim" }).click();
  await expect(page.getByRole("region", { name: "Claim evidence" })).toBeVisible();
});

test("low-cost mode sends only its field and shows its banner", async ({ page }) => {
  await signIn(page);
  await page.getByRole("button", { name: "Question options" }).click();
  await page.getByLabel("Low-cost mode").check();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("note")).toContainText(
    "Low-cost mode: cheap models, lower limits",
  );

  const request = page.waitForRequest(
    (req) => req.method() === "POST" && req.url().includes("/ask"),
  );
  await ask(page, QUESTION);
  expect((await request).postDataJSON()).toEqual({ query: QUESTION, low_cost: true });
});

test("attachment and voice are unavailable and say why", async ({ page }) => {
  await signIn(page);
  for (const name of ["Attach", "Voice"]) {
    const control = page.getByRole("button", { name });
    await expect(control).toHaveAttribute("aria-disabled", "true");
    await expect(control).toHaveAccessibleDescription(/Not available in v1\.0/);
  }
});

test("a claim marker opens its passage in the evidence panel", async ({ page }) => {
  await signIn(page);
  await ask(page, QUESTION);
  await page.getByRole("button", { name: /^Claim 1, / }).click();

  const evidence = page.getByRole("region", { name: "Claim evidence" });
  await expect(evidence).toBeVisible();
  await expect(evidence.locator("blockquote").first()).not.toBeEmpty();
});

test("keyboard alone reaches the claim markers, sources and copy action", async ({
  page,
}) => {
  await signIn(page);
  await ask(page, QUESTION);
  await expect(page.getByRole("button", { name: /^Claim 1, / })).toBeVisible();

  const sourceChip = await page
    .getByRole("group", { name: "Sources in this answer" })
    .getByRole("button")
    .first()
    .textContent();

  const reached: string[] = [];
  for (let step = 0; step < 60; step += 1) {
    await page.keyboard.press("Tab");
    const label = await page.evaluate(
      () => document.activeElement?.textContent?.trim() ?? "",
    );
    const name = await page.evaluate(
      () => document.activeElement?.getAttribute("aria-label") ?? "",
    );
    reached.push(name || label);
  }
  expect(reached.some((item) => item.startsWith("Claim 1,"))).toBe(true);
  expect(reached).toContain("Copy");
  expect(reached).toContain(sourceChip?.trim());
});

test("the slash key focuses the composer", async ({ page }) => {
  await signIn(page);
  await page.locator("body").click();
  await page.keyboard.press("/");
  await expect(composer(page)).toBeFocused();
});

test.describe("1280 px wide", () => {
  test.use({ viewport: { width: 1280, height: 800 } });

  test("the answer status is visible without scrolling and nothing scrolls sideways", async ({
    page,
  }) => {
    await signIn(page);
    await ask(page, QUESTION);
    await expect(
      page.getByRole("status").filter({ hasText: "Outdated:" }),
    ).toBeInViewport();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
});

test.describe("360 px wide", () => {
  test.use({ viewport: { width: 360, height: 740 } });

  test("no horizontal scroll, and the answer and composer are usable", async ({ page }) => {
    await signIn(page);
    await ask(page, QUESTION);
    await expect(page.getByRole("button", { name: /^Claim 1, / })).toBeVisible();
    await expect(composer(page)).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
  });
});
