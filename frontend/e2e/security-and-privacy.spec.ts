import { expect, test } from "@playwright/test";
import { ask, KEY, QUESTION, signIn } from "./helpers";

test("the app shell is served with the content security policy", async ({ page }) => {
  const response = await page.request.get("/app/");
  const csp = response.headers()["content-security-policy"] ?? "";
  expect(csp).toContain("script-src 'self'");
  expect(csp).not.toContain("unsafe-eval");
  expect(csp).toContain("frame-ancestors 'none'");
  expect(response.headers()["x-content-type-options"]).toBe("nosniff");
});

test("the browser makes no third-party request and never puts the key in a URL", async ({
  page,
}) => {
  const urls: string[] = [];
  page.on("request", (request) => urls.push(request.url()));

  await signIn(page);
  await ask(page, QUESTION);
  await page.getByRole("button", { name: "Report", exact: true }).click();

  expect(urls.length).toBeGreaterThan(0);
  for (const url of urls) {
    expect(new URL(url).origin).toBe("http://127.0.0.1:8011");
    expect(url).not.toContain(KEY);
  }
});

test("the key lives only in sessionStorage, never in localStorage", async ({ page }) => {
  await signIn(page);
  const stores = await page.evaluate(() => ({
    local: JSON.stringify(localStorage),
    session: JSON.stringify(sessionStorage),
  }));
  expect(stores.local).not.toContain(KEY);
  expect(stores.session).toContain(KEY);
});

test("reduced motion removes transitions", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await signIn(page);
  const duration = await page
    .getByRole("button", { name: "New chat" })
    .evaluate((element) => {
      const seconds = getComputedStyle(element).transitionDuration.split(",")[0] ?? "0s";
      return parseFloat(seconds) * (seconds.endsWith("ms") ? 0.001 : 1);
    });
  expect(duration).toBeLessThanOrEqual(0.001);
});
