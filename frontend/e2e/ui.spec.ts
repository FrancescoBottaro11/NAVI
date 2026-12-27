import { expect, test, type Locator, type Page } from "@playwright/test";

type Rect = { x: number; y: number; width: number; height: number };
const hit = (a: Rect, b: Rect) => a.x < b.x + b.width - 1 && b.x < a.x + a.width - 1 && a.y < b.y + b.height - 1 && b.y < a.y + a.height - 1;
const boxes = async (l: Locator) => (await l.all()).length ? Promise.all((await l.all()).map(async (e) => (await e.boundingBox())!)) : [];
const quiet = (page: Page) => page.addInitScript(() => localStorage.setItem("navi-tour-dismissed", "1"));

const ROUTES = ["/", "/fleet", "/problems", "/optimize", "/interventions", "/data", "/reports", "/learn", "/settings", "/vessels/libeccio", "/vessels/ostro"];

test("every page: one h1, named buttons, hidden decorations, no floating button", async ({ page }) => {
  test.setTimeout(90_000);
  await quiet(page);
  const errors: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(`${page.url()} ${m.text()}`); });
  page.on("pageerror", (e) => errors.push(`${page.url()} ${e.message}`));
  page.on("response", (r) => { if (r.status() >= 500) errors.push(`${r.status()} ${r.url()}`); });
  for (const theme of ["day", "night"]) {
    for (const route of ROUTES) {
      await page.goto(route);
      await page.evaluate((t) => { document.documentElement.dataset.theme = t; }, theme);
      await expect(page.locator("h1"), route).toHaveCount(1);
      await page.waitForLoadState("networkidle");
      const found = await page.evaluate(() => ({
        unnamed: [...document.querySelectorAll("button")].filter((b) => !(b.getAttribute("aria-label") || b.textContent?.trim() || b.getAttribute("title"))).length,
        svgs: [...document.querySelectorAll("svg")].filter((s) => !s.closest("[aria-hidden='true']") && !s.hasAttribute("aria-label") && !s.getAttribute("role")).length,
        floating: [...document.querySelectorAll(".ask-navi")].filter((b) => getComputedStyle(b).position === "fixed").length,
        wide: document.documentElement.scrollWidth - innerWidth,
      }));
      expect(found, `${route} ${theme}`).toEqual({ unnamed: 0, svgs: 0, floating: 0, wide: 0 });
    }
  }
  expect(errors).toEqual([]);
});

test("engine charts: no overlapping labels, uncertainty, keyboard", async ({ page }) => {
  await quiet(page);
  await page.goto("/optimize?vessel=scirocco");
  const chart = page.locator("svg.engine-chart");
  if (!(await chart.count())) await page.getByRole("button", { name: /Find the best settings|Search again/ }).click();
  await expect(chart).toBeVisible();
  await page.waitForTimeout(2200); // the drawing animation
  const marks = await boxes(chart.locator(".trial-label, .anchor, .beyond-label"));
  expect(marks.length).toBeGreaterThan(1);
  for (let i = 0; i < marks.length; i++) for (let j = i + 1; j < marks.length; j++) expect(hit(marks[i], marks[j]), `marks ${i} and ${j}`).toBe(false);
  await chart.focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByText(/^Trial now:/)).toHaveCount(1);
  await page.keyboard.press("ArrowRight");
  await expect(page.getByText(/^Trial 1:/)).toHaveCount(1);
  await page.getByRole("radio", { name: "Uncertainty map" }).click();
  await expect(page.getByText("Darker means less certain")).toBeVisible();

  await page.goto("/optimize?vessel=ostro");
  if (!(await chart.count())) await page.getByRole("button", { name: /Find the best settings|Search again/ }).click();
  await expect(page.locator("path.ci-band")).toHaveCount(1);
});

test("map, engine drawing, curve keyboard, dialog focus", async ({ page }, info) => {
  await quiet(page);
  await page.goto("/fleet");
  const ocean = page.locator("text.ocean", { hasText: "Indian Ocean" }), ship = page.getByRole("link", { name: /^Scirocco,/ });
  await expect(ship).toBeVisible();
  if (info.project.name === "desktop") expect(hit((await ocean.boundingBox())!, (await ship.boundingBox())!)).toBe(false);

  await page.goto("/vessels/libeccio");
  const cylinder = page.locator("text[data-cylinder]").first();
  await expect(cylinder).toBeAttached();
  const gap = await cylinder.evaluate((t) => t.closest("div")!.getBoundingClientRect().bottom - t.getBoundingClientRect().bottom);
  expect(gap).toBeGreaterThanOrEqual(8);
  const curve = page.locator('svg[aria-label*="against load"]').first();
  if (await curve.count()) { await curve.focus(); await page.keyboard.press("ArrowLeft"); await expect(page.getByText(/at \d+% load/).first()).toBeAttached(); }

  const opener = page.getByRole("button", { name: "Add measurement" }).first();
  await opener.click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: "Close", exact: true }).click();
  await expect(opener).toBeFocused();
});

test("today: waiting approvals are counted and open their chat", async ({ page }, info) => {
  await quiet(page);
  await page.goto("/");
  const box = page.getByLabel("Message NAVI");
  await box.fill("Optimize Scirocco and apply it");
  const answered = page.waitForResponse((r) => r.url().includes("/messages/stream"));
  await box.press("Enter");
  await (await answered).finished();
  await expect(page.getByText("Needs your ok").first()).toBeVisible();
  if (info.project.name !== "desktop") return;
  await expect(page.locator("nav .pending-count")).toContainText("1");
  const today = page.getByRole("complementary", { name: "Today" });
  await expect(today.getByText("Check sensor")).toBeVisible();
  await today.getByRole("button", { name: /Approval needed/ }).click();
  await expect(page).toHaveURL(/\?chat=/);
  await expect(page.locator("[data-pending]").first()).toBeInViewport();
});

test("guided tour: five steps, each answers", async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto("/");
  const tour = page.getByRole("region", { name: "Guided tour" });
  for (const prompt of ["How is the fleet doing?", "Can I trust Ponente's data?", "Why is Libeccio wasting fuel?", "Optimize Scirocco"]) {
    const answered = page.waitForResponse((r) => r.url().includes("/messages/stream"));
    await tour.getByRole("button", { name: prompt }).click();
    await (await answered).finished();
    await expect(page.getByRole("status").filter({ hasText: "…" })).toHaveCount(0);
    await expect(page.getByRole("alert").filter({ hasText: /./ })).toHaveCount(0);
    await tour.getByRole("button", { name: "Next" }).click();
  }
  await tour.getByRole("link", { name: "Open Data" }).click();
  await expect(page).toHaveURL(/\/data/);
  await page.goto("/");
  await tour.getByRole("button", { name: "Close the tour" }).click();
  await page.reload();
  await expect(page.getByLabel("Message NAVI")).toBeVisible();
  await expect(tour).toHaveCount(0);
});

test("problems: choose one from the list and act on it", async ({ page }) => {
  await quiet(page);
  await page.goto("/problems");
  const row = page.getByRole("button", { name: /Grecale.*Fouled hull/ });
  await row.click();
  await expect(row).toHaveAttribute("aria-expanded", "true");
  // One problem open at a time, with its own actions
  await expect(page.getByText("Model confidence")).toHaveCount(1);
  await expect(page.getByRole("button", { name: "False alarm" })).toHaveCount(1);
  await expect(page.getByText("Clean the hull and polish the propeller.")).toBeVisible();
});

test("every page can be reached from the navigation of this screen", async ({ page }, info) => {
  await quiet(page);
  await page.goto("/fleet");
  for (const [name, path] of [["Interventions", "/interventions"], ["Reports", "/reports"], ["Settings", "/settings"]]) {
    if (info.project.name === "mobile") await page.getByRole("button", { name: "More" }).click();
    await page.getByRole("link", { name, exact: true }).click();
    await expect(page).toHaveURL(new RegExp(`${path}$`));
    await expect(page.getByRole("navigation", { name: "More pages" })).toHaveCount(0);
  }
});
