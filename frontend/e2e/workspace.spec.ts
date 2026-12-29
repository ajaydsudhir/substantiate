import { readFileSync } from "node:fs";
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

test("the knowledge view lists sources, opens one, and shows the run steps", async ({
  page,
}) => {
  await signIn(page);
  await ask(page, QUESTION);
  await page.getByRole("button", { name: "Knowledge", exact: true }).click();

  await expect(page.getByRole("searchbox", { name: "Search sources" })).toBeVisible();
  await page
    .getByRole("button", { name: /^Open source / })
    .first()
    .click();
  await expect(page.getByRole("region", { name: "Source inspector" })).toBeVisible();
  await page.getByRole("button", { name: "Back to sources" }).click();

  await page.locator("details").first().locator("summary").click();
  await expect(page.getByText(/^\d+\. interpret/).first()).toBeVisible();
});

test("the activity tab lists the run's steps in order", async ({ page }) => {
  await signIn(page);
  await ask(page, QUESTION);
  await page.getByRole("tab", { name: "Activity" }).click();

  const steps = page.getByRole("list", { name: "Run steps" }).getByRole("listitem");
  await expect(steps.first()).toContainText("0. Reading the question");
  await expect(steps.last()).toContainText("Completed");
});

test("a waiting run shows its decision, and a chosen passage is sent as a select action", async ({
  page,
}) => {
  // Replay holds finished runs only, so the waiting state and the decision route are served
  // here. The detail and passages come from the recorded answer.
  const sent: unknown[] = [];
  const ids = { claim: "", evidence: "" };
  await page.route(/\/v1\/investigations\/[0-9a-f-]{36}$/, async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    const body = await (await route.fetch()).json();
    body.status = "awaiting_review";
    await route.fulfill({ json: body });
  });
  await page.route(/\/v1\/investigations\/[0-9a-f-]{36}\/review$/, async (route) => {
    const detailUrl = route
      .request()
      .url()
      .replace(/\/review$/, "");
    const detail = await (await route.fetch({ url: detailUrl })).json();
    const claim = detail.claims[0];
    ids.claim = claim.id;
    ids.evidence = claim.evidence[0].evidence_id;
    await route.fulfill({
      json: {
        key: "review-key",
        reason: "review_before_answer",
        claim_id: claim.id,
        claim_text: claim.text,
        claims: [],
        candidates: claim.evidence.map((item: Record<string, unknown>) => ({
          evidence_id: item.evidence_id,
          relationship_type: item.relationship_type,
          verification_status: item.verification_status,
          explanation: item.explanation,
          origin: item.origin,
          excerpt: item.excerpt,
        })),
      },
    });
  });
  await page.route(/\/v1\/investigations\/[0-9a-f-]{36}\/decisions$/, async (route) => {
    sent.push(route.request().postDataJSON());
    await route.fulfill({
      status: 202,
      json: { investigation_id: "run", status: "running" },
    });
  });

  await signIn(page);
  await composer(page).fill(QUESTION);
  await page.getByRole("button", { name: "Send" }).click();
  await page.getByRole("tab", { name: "Review" }).click();

  await expect(
    page.getByRole("heading", { name: "Waiting for your decision" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Use passage 1" }).click();
  await page.getByRole("button", { name: "Send decisions" }).click();

  await expect.poll(() => sent.length).toBe(1);
  expect(sent[0]).toEqual({
    actions: [{ type: "select", claim_id: ids.claim, evidence_id: ids.evidence }],
  });
});

test("the report links findings to claims, exports the route's response, and prints", async ({
  page,
}) => {
  await signIn(page);
  await ask(page, QUESTION);
  await page.getByRole("button", { name: "Report", exact: true }).click();

  const report = page.getByRole("article", { name: "Report" });
  await expect(report.getByRole("region", { name: "Findings" })).toBeVisible();
  await expect(report.getByRole("region", { name: "Evidence bibliography" })).toBeVisible();

  const fixture = "# fixture report\n";
  await page.route(/\/export\?format=markdown$/, (route) =>
    route.fulfill({ body: fixture, contentType: "text/markdown" }),
  );
  const download = page.waitForEvent("download");
  await report.getByRole("button", { name: "Export Markdown" }).click();
  const file = await download;
  expect(file.suggestedFilename()).toMatch(/^investigation-.+\.md$/);
  expect(readFileSync(await file.path(), "utf8")).toBe(fixture);

  await page.emulateMedia({ media: "print" });
  await expect(page.getByRole("button", { name: "New chat" })).toBeHidden();
  await expect(report.getByRole("region", { name: "Findings" })).toBeVisible();
  await page.emulateMedia({ media: "screen" });

  await report.getByRole("button", { name: /^Claim 1, / }).click();
  await expect(page.getByRole("region", { name: "Claim evidence" })).toBeVisible();
});

test("a rate-limited ask shows the retry time", async ({ page }) => {
  await signIn(page);
  await page.route(/\/v1\/sessions\/[0-9a-f-]{36}\/ask$/, (route) =>
    route.fulfill({
      status: 429,
      headers: { "Retry-After": "7" },
      json: { detail: "slow down" },
    }),
  );
  await composer(page).fill(QUESTION);
  await page.getByRole("button", { name: "Send" }).click();
  await expect(page.getByRole("alert")).toContainText("Try again in 7 s.");
});

test("a refused key returns to the access gate and is not kept", async ({ page }) => {
  await signIn(page);
  await page.route(/\/v1\/sessions$/, (route) => {
    if (route.request().method() !== "POST") return route.continue();
    return route.fulfill({ status: 401, json: { detail: "no" } });
  });
  await composer(page).fill(QUESTION);
  await page.getByRole("button", { name: "Send" }).click();

  await expect(page.getByLabel("Access key")).toBeVisible();
  const stored = await page.evaluate(() =>
    sessionStorage.getItem("substantiate.credentials"),
  );
  expect(stored ?? "").not.toContain(KEY);
});

test("a default option starts every new question", async ({ page }) => {
  await signIn(page);
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await page.getByLabel("Low-cost mode").check();
  await page.getByRole("button", { name: "Back to conversation" }).click();

  const request = page.waitForRequest(
    (req) => req.method() === "POST" && req.url().includes("/ask"),
  );
  await ask(page, QUESTION);
  expect((await request).postDataJSON()).toEqual({ query: QUESTION, low_cost: true });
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
