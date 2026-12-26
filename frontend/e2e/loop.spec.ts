import { expect, test, type Page } from "@playwright/test";

function watch(page: Page) {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("response", (r) => { if (r.status() >= 500) problems.push(`${r.status()} ${r.url()}`); });
  return problems;
}

test("chat shows progress and the connection test answers", async ({ page }) => {
  const problems = watch(page);
  await page.goto("/settings");
  await page.getByRole("button", { name: "Test connection" }).click();
  await expect(page.getByText("The local brain needs no connection.")).toBeVisible();
  await page.goto("/");
  const streamed = page.waitForResponse((r) => r.url().includes("/messages/stream"));
  await page.getByLabel("Message NAVI").fill("Can we trust the data of Ponente?");
  await page.getByRole("button", { name: "Send" }).click();
  const r = await streamed;
  expect(r.headers()["content-type"]).toContain("text/event-stream");
  await expect(page.getByText("From:").last()).toBeVisible();
  expect(problems).toEqual([]);
});

test("real vessel: noon reports, column preview, manual measurement, limits, sheet", async ({ page, request }, info) => {
  const problems = watch(page), name = `Loop ${info.project.name}`;
  const vessel = await (await request.post("/api/v1/vessels", { data: { name, power_kw: 12000, rpm: 100, dwt: 80000, type: "bulk_carrier", speed_knots: 14 } })).json();

  await page.goto(`/data?vessel=${vessel.id}`);
  const noon = await (await request.get(`/api/v1/sample-noon.csv?vessel_id=${vessel.id}`)).body();
  await page.locator('input[type="file"]').setInputFiles({ name: `noon-${info.project.name}.csv`, mimeType: "text/csv", buffer: noon });
  const file = page.locator("li", { hasText: `noon-${info.project.name}.csv` });
  await expect(file.getByRole("columnheader", { name: "NAVI reads it as" })).toBeVisible();
  await file.getByRole("button", { name: "Import the noon reports" }).click();
  await expect(page.getByText(/45 noon reports added/)).toBeVisible();

  await page.getByRole("button", { name: "Add measurement manually" }).click();
  const form = page.getByRole("dialog");
  for (const [label, value] of [["Load (%)", "70"], ["SFOC (g/kWh)", "172"], ["Pmax (bar)", "150"], ["Pcomp (bar)", "122"], ["Temp. before turbine (°C)", "370"], ["Scavenge air pressure (bar)", "3"]])
    await form.getByLabel(label, { exact: true }).fill(value);
  await form.getByRole("button", { name: "Save measurement" }).click();
  await expect(form).toHaveCount(0);
  await expect(page.locator("tbody tr").first()).toContainText("172");

  await page.goto(`/vessels/${vessel.id}`);
  await expect(page.getByText("CO₂ rating of the year")).toBeVisible();
  await expect(page.getByText(/fouled hull/i).first()).toBeVisible();
  await page.getByRole("button", { name: "Generic limits: enter Technical File" }).click();
  const limits = page.getByRole("dialog");
  await limits.locator('input[name="lo_pmax"]').fill("-2");
  await limits.locator('input[name="hi_pmax"]').fill("2");
  await limits.getByRole("checkbox").check();
  await limits.getByRole("button", { name: "Save engine data" }).click();
  await expect(limits).toHaveCount(0);

  await page.goto(`/optimize?vessel=${vessel.id}`);
  await page.getByRole("button", { name: "Find the best settings" }).click();
  await page.getByRole("link", { name: "Open the Chief Engineer sheet" }).click();
  await expect(page.getByRole("heading", { name: /Record Book of Engine Parameters/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Abort criteria" })).toBeVisible();

  await page.goto(`/data?vessel=${vessel.id}`);
  await page.locator("tbody tr").first().getByRole("button").click();
  await page.getByRole("button", { name: "Delete measurement" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete", exact: true }).click();
  await expect(page.getByText("This vessel has no measurements yet")).toBeVisible();
  expect(problems).toEqual([]);
});
