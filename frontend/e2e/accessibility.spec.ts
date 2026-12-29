import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { ask, QUESTION, signIn } from "./helpers";

const WIDTHS = [360, 1280];

/** Serious and critical violations fail. Minor and moderate ones are listed in the report. */
async function expectNoSeriousViolations(page: Page): Promise<void> {
  const results = await new AxeBuilder({ page }).analyze();
  const blocking = results.violations
    .filter(
      (violation) => violation.impact === "serious" || violation.impact === "critical",
    )
    .map(
      (violation) =>
        `${violation.impact}: ${violation.id} (${violation.nodes.length} nodes)`,
    );
  expect(blocking).toEqual([]);
}

for (const width of WIDTHS) {
  test.describe(`${width} px`, () => {
    test.use({ viewport: { width, height: width < 768 ? 740 : 800 } });

    test("start screen", async ({ page }) => {
      await signIn(page);
      await expectNoSeriousViolations(page);
    });

    test("answered conversation", async ({ page }) => {
      await signIn(page);
      await ask(page, QUESTION);
      await expectNoSeriousViolations(page);
    });

    test("evidence panel with a passage open", async ({ page }) => {
      await signIn(page);
      await ask(page, QUESTION);
      await page.getByRole("button", { name: /^Claim 1, / }).click();
      await page
        .getByRole("button", { name: /^Open passage from / })
        .first()
        .click();
      await expect(page.getByRole("article", { name: "Passage" })).toBeVisible();
      await expectNoSeriousViolations(page);
    });

    test("settings", async ({ page }) => {
      await signIn(page);
      if (width < 768) await page.getByRole("button", { name: "Open sessions" }).click();
      await page.getByRole("button", { name: "Settings", exact: true }).click();
      await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
      await expectNoSeriousViolations(page);
    });

    test("report", async ({ page }) => {
      await signIn(page);
      await ask(page, QUESTION);
      await page.getByRole("button", { name: "Report", exact: true }).click();
      await expect(page.getByRole("article", { name: "Report" })).toBeVisible();
      await expectNoSeriousViolations(page);
    });
  });
}
