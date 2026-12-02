import type { MetricPoint, ScalingAction, Snapshot } from "@/lib/types";

export const SCALING_ACTIONS: Record<ScalingAction, { label: string; color: string }> = {
  SCALE_UP: { label: "Scale up", color: "#69e6a6" },
  SCALE_DOWN: { label: "Scale down", color: "#e7b341" },
  ROLLBACK: { label: "Rollback", color: "#f59aba" },
};

function metric(value: unknown, maximum = Infinity, integer = false): number | null {
  const number = typeof value === "number" ? value :
    typeof value === "string" && value.trim() ? Number(value) : NaN;
  if (!Number.isFinite(number) || number < 0 || number > maximum) return null;
  return integer && !Number.isSafeInteger(number) ? null : number;
}

export function normalizeTelemetry(raw: unknown): MetricPoint[] {
  if (!Array.isArray(raw)) return [];
  const byTick = new Map<number, MetricPoint>();
  for (const row of raw) {
    if (!row || typeof row !== "object") continue;
    const tick = metric(row.tick, Infinity, true);
    if (tick === null) continue;
    const target = metric(row.forecast_target_tick, Infinity, true);
    byTick.set(tick, {
      tick,
      cpu: metric(row.cpu, 100),
      memory: metric(row.memory, 100),
      latency_ms: metric(row.latency_ms),
      arrivals: metric(row.arrivals, Infinity, true),
      queue: metric(row.queue, Infinity, true),
      allocated_replicas: metric(row.allocated_replicas, Infinity, true),
      active_replicas: metric(row.active_replicas, Infinity, true),
      forecast_cpu: metric(row.forecast_cpu, 100),
      forecast_target_tick: target !== null && target > tick ? target : null,
      scaling_actions: Array.isArray(row.scaling_actions) ? row.scaling_actions.filter(
        (action: unknown): action is ScalingAction => typeof action === "string" &&
          Object.prototype.hasOwnProperty.call(SCALING_ACTIONS, action),
      ) : [],
    });
  }
  return [...byTick.values()].sort((a, b) => a.tick - b.tick);
}

export function resourceChartData(points: MetricPoint[]) {
  const forecasts = new Map<number, number>();
  for (const point of points) {
    if (point.forecast_target_tick !== null && point.forecast_cpu !== null) {
      forecasts.set(point.forecast_target_tick, point.forecast_cpu);
    }
  }
  const data = points.map(({ tick, cpu, memory }) => ({ tick, cpu, memory, forecast_cpu: forecasts.get(tick) ?? null }));
  const last = points.at(-1);
  if (last && last.forecast_target_tick !== null && last.forecast_cpu !== null) {
    data.push({ tick: last.forecast_target_tick, cpu: null, memory: null, forecast_cpu: last.forecast_cpu });
  }
  return data;
}

export function acceptSnapshot(current: Snapshot | null, incoming: Snapshot, sessionId: string): Snapshot | null {
  if (incoming.session_id !== sessionId || !Number.isSafeInteger(incoming.snapshot_sequence)) return current;
  if (current?.session_id === sessionId && incoming.snapshot_sequence <= current.snapshot_sequence) return current;
  return incoming;
}
