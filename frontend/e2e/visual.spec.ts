import { expect, test } from "@playwright/test";
import { ask, QUESTION, signIn } from "./helpers";

// Baselines are per platform. Font rendering differs between systems, so a small tolerance
// is allowed. Times are masked: they change on every run.
const SNAPSHOT_OPTIONS = { animations: "disabled" as const, maxDiffPixelRatio: 0.02 };

for (const mode of ["light", "dark"] as const) {
  test(`answered workspace, ${mode} theme, 1280 px`, async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.addInitScript((choice) => {
      localStorage.setItem(
        "substantiate.theme",
        JSON.stringify({ state: { mode: choice }, version: 0 }),
      );
    }, mode);
    await signIn(page);
    await ask(page, QUESTION);
    await expect(page).toHaveScreenshot(`workspace-${mode}-1280.png`, {
      ...SNAPSHOT_OPTIONS,
      mask: [page.locator("time")],
    });
  });
}

test("the start screen, light theme, 360 px", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await page.addInitScript(() => {
    localStorage.setItem(
      "substantiate.theme",
      JSON.stringify({ state: { mode: "light" }, version: 0 }),
    );
  });
  await signIn(page);
  await expect(page).toHaveScreenshot("start-light-360.png", SNAPSHOT_OPTIONS);
});

test("settings with key status, light theme, 1280 px", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.addInitScript(() => {
    localStorage.setItem(
      "substantiate.theme",
      JSON.stringify({ state: { mode: "light" }, version: 0 }),
    );
  });
  await signIn(page);
  await page.getByRole("button", { name: "Settings", exact: true }).click();
  await expect(page.getByRole("region", { name: "Key status" })).toBeVisible();
  await expect(page).toHaveScreenshot("settings-light-1280.png", SNAPSHOT_OPTIONS);
});
