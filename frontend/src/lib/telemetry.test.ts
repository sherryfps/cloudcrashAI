import { describe, expect, it } from "vitest";
import { acceptSnapshot, normalizeTelemetry, resourceChartData } from "./telemetry";
import type { Snapshot } from "./types";

describe("simulation telemetry", () => {
  it("binds the backend keys and converts numbers without filling gaps", () => {
    const [point] = normalizeTelemetry([{
      tick: "8", cpu: "100", memory: 42.5, arrivals: "60", queue: "0", latency_ms: "25.1",
      replicas: 3, allocated_replicas: "4", active_replicas: 3, scaling_actions: ["SCALE_UP", "NO_ACTION"],
      forecast_cpu: "46.5", forecast_target_tick: "9",
    }]);
    expect(point).toEqual({
      tick: 8, cpu: 100, memory: 42.5, arrivals: 60, queue: 0, latency_ms: 25.1,
      allocated_replicas: 4, active_replicas: 3, scaling_actions: ["SCALE_UP"], forecast_cpu: 46.5, forecast_target_tick: 9,
    });
  });

  it("drops invalid ticks, sorts and deduplicates, and keeps invalid metrics as null", () => {
    const points = normalizeTelemetry([
      null, { tick: null }, { tick: " " }, { tick: 2.5 }, { tick: 3, cpu: 17 }, { tick: 1, cpu: 0 },
      { tick: 3, cpu: NaN, memory: 101, arrivals: false, queue: -1, latency_ms: "Infinity", active_replicas: 2.1,
        forecast_cpu: undefined, forecast_target_tick: 2 },
    ]);
    expect(points.map((point) => point.tick)).toEqual([1, 3]);
    expect(points[0].cpu).toBe(0);
    expect(points[1]).toEqual({ tick: 3, cpu: null, memory: null, arrivals: null, queue: null,
      latency_ms: null, allocated_replicas: null, active_replicas: null, forecast_cpu: null,
      forecast_target_tick: null, scaling_actions: [] });
  });

  it("plots predictions at the target tick with no invented measurements", () => {
    const points = normalizeTelemetry([
      { tick: 4, cpu: 30, forecast_cpu: 32, forecast_target_tick: 5 },
      { tick: 5, cpu: 31, forecast_cpu: 35, forecast_target_tick: 6 },
    ]);
    expect(resourceChartData(points)).toEqual([
      { tick: 4, cpu: 30, memory: null, forecast_cpu: null },
      { tick: 5, cpu: 31, memory: null, forecast_cpu: 32 },
      { tick: 6, cpu: null, memory: null, forecast_cpu: 35 },
    ]);
  });

  it("accepts an empty reset, rejects delayed snapshots, and isolates sessions", () => {
    const snapshot = (session_id: string, snapshot_sequence: number, telemetry: unknown) =>
      ({ session_id, snapshot_sequence, telemetry }) as Snapshot;
    const first = snapshot("A", 7, [{ tick: 30, cpu: 10 }]);
    const reset = snapshot("A", 8, []);
    const other = snapshot("B", 1, [{ tick: 1, cpu: 42 }]);
    expect(acceptSnapshot(null, first, "A")).toBe(first);
    expect(acceptSnapshot(first, reset, "A")).toBe(reset);
    expect(acceptSnapshot(reset, first, "A")).toBe(reset);
    expect(acceptSnapshot(reset, other, "A")).toBe(reset);
    expect(acceptSnapshot(reset, other, "B")).toBe(other);
  });
});
