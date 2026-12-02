import { expect, test, type Locator } from "@playwright/test";
import type { MetricPoint, Snapshot } from "../src/lib/types";

test("live charts plot measured ticks, scaling, pause, resume, reset and isolated sessions", async ({ page, browser }, testInfo) => {
  const api = process.env.PLAYWRIGHT_API_URL ?? "http://127.0.0.1:8000";
  const controlUrl = new URL("/control", testInfo.project.use.baseURL).href;
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const resources = page.getByRole("img", { name: "CPU and memory utilization timeline" });
  const traffic = page.getByRole("img", { name: "Latency and request throughput timeline" });
  const replicas = page.getByRole("img", { name: "Replica scaling timeline" });
  const colors = ["#3dd6f5", "#e7b341", "#9aa7ff"];

  async function hasCurves(chart: Locator, strokes: string[]) {
    await expect(chart).toBeVisible();
    for (const stroke of strokes) {
      const curve = chart.locator(`path.recharts-line-curve[stroke="${stroke}"]`);
      await expect(curve).toBeAttached();
      expect(await curve.evaluate((path: SVGPathElement) => {
        const style = getComputedStyle(path);
        return style.visibility === "visible" && Number.parseFloat(style.strokeWidth) > 0 ? path.getTotalLength() : 0;
      })).toBeGreaterThan(0);
    }
  }

  await page.goto(controlUrl);
  await expect(page.getByText(/stream open/)).toBeVisible();
  const sessionId = await page.evaluate(() => sessionStorage.getItem("cloudpilot-session"));
  expect(sessionId).toBeTruthy();
  async function status() {
    const response = await page.request.get(`${api}/api/simulation/status`, { params: { session_id: sessionId! } });
    expect(response.ok()).toBeTruthy();
    return await response.json() as Snapshot & { telemetry: (Omit<MetricPoint, "scaling_actions"> & { scaling_actions?: MetricPoint["scaling_actions"] })[] };
  }
  const existingMarkers = () => replicas.locator("circle[data-scaling-tick]");

  try {
    await button("Reset").click();
    await expect(resources).toContainText("Start or step");
    await button("4×").click();
    await expect(page.getByText("Playback 4×", { exact: true })).toBeVisible();
    await button("Start").click();
    await expect.poll(async () => (await status()).tick).toBeGreaterThanOrEqual(7);
    await hasCurves(resources, colors);
    await hasCurves(traffic, colors);
    await hasCurves(replicas, ["#69e6a6", "#3dd6f5"]);
    const before = await status();
    expect(before.telemetry.map(({ tick }) => tick)).toEqual(Array.from({ length: before.tick }, (_, i) => i + 1));
    await button("Traffic spike").click();
    await expect(existingMarkers().first()).toBeVisible();
    await button("Pause").click();
    await expect(page.getByText(/stream open · paused/)).toBeVisible();
    const paused = await status();
    const after = paused.telemetry.filter(({ tick }) => tick > before.tick);
    expect(Math.max(...after.map(({ arrivals }) => arrivals ?? 0))).toBeGreaterThan(Math.max(...before.telemetry.map(({ arrivals }) => arrivals ?? 0)));
    expect(Math.max(...after.map(({ cpu }) => cpu ?? 0))).toBeGreaterThan(Math.max(...before.telemetry.map(({ cpu }) => cpu ?? 0)));
    const scale = after.find(({ scaling_actions }) => scaling_actions?.includes("SCALE_UP"));
    expect(scale?.allocated_replicas).toBeGreaterThan(3);
    expect(scale?.active_replicas).toBeLessThan(scale!.allocated_replicas!);
    const marker = replicas.locator(`circle[data-scaling-tick="${scale!.tick}"]`);
    await expect(marker).toBeVisible();
    await expect(marker.locator("title")).toHaveText(`Scale up at tick ${scale!.tick} · ${scale!.allocated_replicas} allocated replicas`);
    await expect(page.getByText(`Observed through tick ${paused.tick}`, { exact: true })).toHaveCount(3);
    await page.screenshot({ path: testInfo.outputPath("control-telemetry.png"), fullPage: true });
    await expect.poll(async () => (await status()).tick).toBe(paused.tick);

    await page.reload();
    await expect(page.getByText(/stream open · paused/)).toBeVisible();
    await expect(page.getByText(`Observed through tick ${paused.tick}`, { exact: true })).toHaveCount(3);
    await hasCurves(resources, colors);
    await expect(existingMarkers().first()).toBeVisible();
    await page.getByRole("navigation").getByRole("link", { name: "Overview", exact: true }).click();
    await hasCurves(resources, colors);
    await hasCurves(traffic, colors);
    await page.screenshot({ path: testInfo.outputPath("overview-telemetry.png"), fullPage: true });
    await page.getByRole("navigation").getByRole("link", { name: "Self-healing", exact: true }).click();

    const second = await browser.newPage();
    try {
      await second.goto(controlUrl);
      await expect(second.getByText(/stream open/)).toBeVisible();
      const otherId = await second.evaluate(() => sessionStorage.getItem("cloudpilot-session"));
      expect(otherId).not.toBe(sessionId);
      await expect(second.getByRole("img", { name: "CPU and memory utilization timeline" })).toContainText("Start or step");
      await expect(existingMarkers().first()).toBeVisible();
    } finally { await second.close(); }

    await button("Start").click();
    await expect.poll(async () => (await status()).tick).toBeGreaterThan(paused.tick);
    await expect.poll(async () => {
      const captions = await page.getByText(/^Observed through tick \d+$/).allTextContents();
      return captions.length === 3 ? Math.min(...captions.map((caption) => Number(caption.split(" ").at(-1)))) : 0;
    }).toBeGreaterThan(paused.tick);
    await button("Reset").click();
    await expect(page.getByText(/stream open · paused/)).toBeVisible();
    for (const chart of [resources, traffic, replicas]) {
      await expect(chart).toContainText("Start or step");
      await expect(chart.locator("path.recharts-line-curve")).toHaveCount(0);
    }
    expect(await status()).toMatchObject({ tick: 0, telemetry: [] });
    await expect(existingMarkers()).toHaveCount(0);
  } finally {
    await page.request.post(`${api}/api/simulation/pause`, { data: { session_id: sessionId } });
  }
});
