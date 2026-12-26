import { expect, test, type Page } from "@playwright/test";

const ROUTES = ["/", "/fleet", "/vessels/libeccio", "/problems", "/optimize", "/interventions", "/data", "/reports", "/learn", "/settings"];

function watch(page: Page) {
  const problems: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") problems.push(m.text()); });
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("response", (r) => { if (r.status() >= 500) problems.push(`${r.status()} ${r.url()}`); });
  return problems;
}

/** Sends a chat message and waits for the answer to be complete. */
async function say(page: Page, text: string) {
  const box = page.getByLabel("Message NAVI");
  await box.fill(text);
  const answer = page.waitForResponse((r) => r.url().includes("/messages") && r.request().method() === "POST");
  await box.press("Enter");
  await answer;
}

async function openChat(page: Page) {
  await page.goto("/");
  // The first button is the chat title: the second opens a new chat. Wait for its thread before typing.
  await page.waitForLoadState("networkidle");
  const loaded = page.waitForResponse((r) => /\/api\/v1\/chats\/[^/]+$/.test(r.url()) && r.request().method() === "GET" && r.ok());
  await page.getByRole("button", { name: "New chat" }).last().click();
  await loaded;
  await page.waitForLoadState("networkidle");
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

test("addresses of the Italian version redirect", async ({ page }) => {
  await page.goto("/navi/libeccio");
  await expect(page).toHaveURL(/\/vessels\/libeccio$/);
  await page.goto("/flotta");
  await expect(page).toHaveURL(/\/fleet$/);
});

test("chat warns that Ponente's data cannot be trusted", async ({ page }) => {
  const problems = watch(page);
  await openChat(page);
  await say(page, "Can I trust Ponente's data?");
  await expect(page.getByText(/torque ?meter/i).first()).toBeVisible();
  expect(problems).toEqual([]);
});

test("chat diagnosis, create an intervention, undo it", async ({ page }) => {
  const problems = watch(page);
  await openChat(page);
  await say(page, "Why is Libeccio wasting fuel?");
  await expect(page.getByText("Model confidence").first()).toBeVisible();
  await say(page, "Schedule a hull cleaning on Libeccio");
  const undo = page.getByRole("button", { name: "Undo" }).last();
  await expect(undo).toBeVisible();
  await undo.click();
  await expect(page.getByText("Undone").last()).toBeVisible();
  expect(problems).toEqual([]);
});

test("chat optimize, ask to apply, confirm with the button", async ({ page }, info) => {
  // Each viewport has its own vessel: once settings are applied there is nothing left to apply.
  const vessel = info.project.name === "mobile" ? "Maestrale" : "Scirocco";
  const problems = watch(page);
  await openChat(page);
  await say(page, `Optimize ${vessel}`);
  await expect(page.getByRole("img", { name: new RegExp(`Engine chart of ${vessel}`) }).first()).toBeVisible();
  await say(page, `Apply the settings on ${vessel}`);
  const yes = page.getByRole("button", { name: "Yes, go ahead" }).last();
  await expect(yes).toBeVisible();
  await yes.click();
  await expect(page.getByText("Done", { exact: true }).last()).toBeVisible();
  expect(problems).toEqual([]);
});

test("upload a measurement file, preview it and import it", async ({ page, request }, info) => {
  const problems = watch(page);
  const sample = await (await request.get("/api/v1/sample.csv?vessel_id=tramontana")).body();
  const name = `sample-${info.project.name}.csv`;
  await page.goto("/data");
  await page.locator('input[type="file"]').setInputFiles({ name, mimeType: "text/csv", buffer: sample });
  const file = page.locator("li", { hasText: name });
  await expect(file.getByText(/columns recognised/)).toBeVisible();
  await file.getByLabel("Which vessel is it from").selectOption("tramontana");
  await file.getByRole("button", { name: "Import the measurements" }).click();
  await expect(page.getByRole("heading", { name: "Files read" })).toBeVisible();
  await expect(page.locator("li", { hasText: name }).getByRole("button", { name: "Discard" })).toHaveCount(0);
  expect(problems).toEqual([]);
});

test("add a real vessel", async ({ page }, info) => {
  const problems = watch(page);
  const name = `Bora ${info.project.name}`;
  await page.goto("/fleet");
  await page.getByRole("button", { name: "Add vessel" }).first().click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name", { exact: true }).fill(name);
  await dialog.getByLabel("Power (kW)").fill("9480");
  await dialog.getByRole("button", { name: "Add vessel" }).click();
  await expect(page).toHaveURL(/\/vessels\//);
  await expect(page.getByRole("heading", { name })).toBeVisible();
  await expect(page.getByText("No measurements yet")).toBeVisible();
  expect(problems).toEqual([]);
});
