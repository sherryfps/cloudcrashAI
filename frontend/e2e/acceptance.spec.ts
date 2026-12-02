import { expect, test, type Page } from "@playwright/test";

async function boot(page: Page, path = "/") {
  await page.goto(path);
  await expect(page.getByText(/stream open/)).toBeVisible();
}

test("all dashboards navigate and topology connections expose live server metrics", async ({ page }, testInfo) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await boot(page);
  for (const [label, heading] of [
    ["Topology", "Topology"], ["Predictions", "Dataset predictions"],
    ["Self-healing", "Self-healing control"], ["Incidents", "Incidents"],
    ["Comparison", "Controller comparison"], ["Models", "Model performance"],
    ["Settings", "Settings"], ["Overview", "Overview"],
  ]) {
    await page.getByRole("navigation").getByRole("link", { name: label, exact: true }).click();
    await expect(page.getByRole("heading", { name: heading, exact: true })).toBeVisible();
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  }
  await page.getByRole("link", { name: "Topology", exact: true }).click();
  await expect(page.locator(".react-flow__edge-path").first()).toBeVisible();
  await page.locator('.react-flow__node[data-id="app-1"]').click();
  const inspector = page.getByRole("region", { name: "Server inspector" });
  await expect(inspector.getByText("Accepting traffic")).toBeVisible();
  await expect(inspector.getByText("CPU", { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("topology.png"), fullPage: true });
  expect(errors).toEqual([]);
});

test("dataset inference and model dashboards show real scores and plots", async ({ page }, testInfo) => {
  await boot(page, "/predictions");
  const cpuResponse = page.waitForResponse((response) => response.url().endsWith("/api/ml/predict") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Score tail" }).click();
  const cpu = await (await cpuResponse).json();
  expect(cpu.rows.length).toBeGreaterThan(0);
  expect(cpu.model_version).toMatch(/^cloudpilot-/);
  await expect(page.getByText(/Model .+version cloudpilot-.+horizon/)).toBeVisible();
  await expect(page.getByText(/Latest input .+target/)).toBeVisible();
  await expect(page.getByRole("img", { name: "Dataset forecast versus observed target" }).locator("svg").first()).toBeVisible();
  await expect(page.getByRole("img", { name: "Anomaly score timeline" }).locator("svg").first()).toBeVisible();
  await page.getByRole("combobox", { name: "Target", exact: true }).selectOption("memory");
  const memoryResponse = page.waitForResponse((response) => response.url().endsWith("/api/ml/predict") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Score tail" }).click();
  const memory = await (await memoryResponse).json();
  expect(memory.rows.length).toBeGreaterThan(0);
  expect(memory.model_version).toMatch(/^cloudpilot-/);
  await expect(page.getByText(/Model .+version cloudpilot-.+horizon/)).toBeVisible();
  await expect(page.getByText(/Latest input .+target/)).toBeVisible();
  await expect(page.getByRole("img", { name: "Dataset forecast versus observed target" }).locator("svg").first()).toBeVisible();
  await page.getByRole("link", { name: "Models", exact: true }).click();
  await expect(page.getByRole("heading", { name: "CPU forecasting", exact: true })).toBeVisible();
  await expect(page.getByText("Test RMSE", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("img", { name: "cpu model validation and test error" }).locator("svg")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Evaluation limits" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Independent model confirmation" })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Unseen-VM CV", exact: true }).first()).toBeVisible();
  const performance = await page.request.get("http://127.0.0.1:8000/api/ml/performance").then((response) => response.json());
  expect(performance.metrics.independent_confirmation.model_version).toBe(performance.metrics.model_version);
  expect(performance.metrics.memory.group_validation_protocol.length).toBeGreaterThan(0);
  await expect(page.getByRole("region", { name: "Fresh anomaly confirmation" })).toBeVisible();
  expect(performance.metrics.anomaly_recall_confirmation.model_version).toBe(performance.metrics.model_version);
  expect(performance.metrics.anomaly_recall_confirmation.fresh_confirmation.vm_ids.length).toBe(30);
  await expect(page.getByLabel("Real incident validation")).toContainText("unverified");
  expect(performance.metrics.nab_anomaly_test.confirmation.series_count).toBeGreaterThan(0);
  const plots = page.locator('[aria-label="Held-out evaluation plots"] img');
  await expect(plots.first()).toBeVisible();
  await expect.poll(() => plots.evaluateAll((images) => images.every((image) => (image as HTMLImageElement).naturalWidth > 0))).toBe(true);
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.screenshot({ path: testInfo.outputPath("models.png"), fullPage: true });
});

test("crash injection produces a recovery action and a verified incident timeline", async ({ page }) => {
  await boot(page, "/control");
  const step = page.getByRole("button", { name: "Step", exact: true });
  for (let tick = 0; tick < 6; tick++) { await step.click(); await expect(step).toBeEnabled(); }
  await page.getByRole("button", { name: "Crash", exact: true }).click();
  await expect(step).toBeEnabled();
  await step.click();
  await expect(page.getByText("RESTART_SERVER", { exact: true }).first()).toBeVisible();
  await expect(page.getByRole("heading", { name: "Recovery timeline" })).toBeVisible();
  for (let tick = 0; tick < 7; tick++) { await expect(step).toBeEnabled(); await step.click(); }
  await expect(step).toBeEnabled();
  await page.getByRole("navigation").getByRole("link", { name: "Incidents", exact: true }).click();
  await expect(page.getByText("resolved", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Timeline", exact: true })).toBeVisible();
  await expect(page.getByText(/health.*verified|health.*pass|verified.*health/i).first()).toBeVisible();
});

test("settings apply initial count and reject invalid updates without changing the live configuration", async ({ page, request }, testInfo) => {
  await boot(page, "/settings");
  await page.getByLabel("Initial server count (reset first)").fill("4");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("status")).toHaveText("Saved on this session.");
  await page.getByLabel("Minimum replicas", { exact: true }).fill("9");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("main").getByRole("alert")).toBeVisible();
  const session = await page.evaluate(() => window.sessionStorage.getItem("cloudpilot-session"));
  const settings = await request.get(`http://127.0.0.1:8000/api/system/settings?session_id=${session}`).then((response) => response.json());
  expect(settings.min_replicas).toBe(2);
  expect(settings.initial_servers).toBe(4);
  await expect(page.getByLabel("Dataset forecast horizon (samples)")).toHaveValue(String(settings.forecast_horizon_steps));
  await page.screenshot({ path: testInfo.outputPath("settings.png"), fullPage: true });
});

test("seeded comparisons render measured charts and variability", async ({ page }, testInfo) => {
  await boot(page, "/comparison");
  await page.getByLabel("Scenario", { exact: true }).selectOption("server_crash");
  await page.getByRole("button", { name: "Run scenario", exact: true }).click();
  await expect(page.getByRole("img", { name: "Mean latency (ms) by controller" }).locator("svg")).toBeVisible();
  await expect(page.getByRole("img", { name: "Final replica count by controller" }).locator("svg")).toBeVisible();
  await expect(page.getByText("mean_recovery_ticks", { exact: true })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "fixed", exact: true })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "threshold", exact: true })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "ai", exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("comparison.png"), fullPage: true });
});
