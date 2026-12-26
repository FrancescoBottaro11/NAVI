import { expect, test, type Page } from "@playwright/test";

const ROUTES = ["/", "/flotta", "/navi/libeccio", "/diagnosi", "/ottimizza", "/interventi", "/dati", "/rapporti", "/capire", "/impostazioni"];

function watch(page: Page) {
  const problems: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("response", (r) => { if (r.status() >= 500) problems.push(`${r.status()} ${r.url()}`); });
  return problems;
}

test("primary routes render cleanly without horizontal overflow", async ({ page }) => {
  const problems = watch(page);
  for (const route of ROUTES) {
    await page.goto(route);
    await page.waitForLoadState("networkidle");
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, route).toBeLessThanOrEqual(0);
  }
  expect(problems).toEqual([]);
});
