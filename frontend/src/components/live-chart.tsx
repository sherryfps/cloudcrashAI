"use client";

import { useEffect, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ReferenceDot, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { resourceChartData, SCALING_ACTIONS } from "@/lib/telemetry";
import type { MetricPoint } from "@/lib/types";

const charts = {
  resources: { title: "CPU and memory utilization", label: "CPU and memory utilization timeline" },
  traffic: { title: "Traffic and response latency", label: "Latency and request throughput timeline" },
  replicas: { title: "Replica scaling", label: "Replica scaling timeline" },
};
const axisColor = "#8ea4b8";
const cpuColor = "#3dd6f5";
const memoryColor = "#e7b341";
const forecastColor = "#9aa7ff";
const replicaColor = "#69e6a6";

export function LiveChart({ points, kind = "resources" }: { points: MetricPoint[]; kind?: keyof typeof charts }) {
  const [mounted, setMounted] = useState(false);
  useEffect(() => setMounted(true), []);

  const { title, label } = charts[kind];
  const data = kind === "resources" ? resourceChartData(points) : points;
  const last = points.at(-1);
  const markers = kind === "replicas" ? points.flatMap((point) => point.scaling_actions.map((action, index) => ({
    ...SCALING_ACTIONS[action], tick: point.tick, replicas: point.allocated_replicas, index,
  }))) : [];
  const latestAction = markers.at(-1);
  const hasData = kind === "resources"
    ? data.some((point) => point.cpu !== null || point.memory !== null || point.forecast_cpu !== null)
    : kind === "traffic"
      ? points.some((point) => point.arrivals !== null || point.queue !== null || point.latency_ms !== null)
      : points.some((point) => point.allocated_replicas !== null || point.active_replicas !== null);
  const firstTick = data[0]?.tick ?? 0;
  const lastTick = data.at(-1)?.tick ?? firstTick;
  const xDomain: [number, number] = [firstTick, Math.max(firstTick + 1, lastTick)];
  const dot = points.length <= 2 ? { r: 3 } : false;

  return (
    <section className="min-w-0 rounded-lg border border-line bg-panel px-3 pb-2 pt-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h2 className="text-sm font-medium text-foam">{title}</h2>
        {last && hasData ? <p className="text-xs text-mist">Observed through tick {last.tick}</p> : null}
      </div>
      <div className="mt-2 h-64 min-w-0" role="img" aria-label={label}>
        {mounted && hasData ? (
          <ResponsiveContainer width="100%" height="100%" minWidth={0}>
            <LineChart data={data} margin={{ top: 8, right: 8, bottom: 5, left: 3 }}>
              <CartesianGrid stroke="#24384c" strokeDasharray="3 3" />
              <XAxis type="number" dataKey="tick" domain={xDomain} allowDecimals={false} minTickGap={24}
                stroke={axisColor} fontSize={11} height={42}
                label={{ value: "Simulation tick", position: "insideBottom", offset: 2, fill: axisColor, fontSize: 11 }} />
              <YAxis yAxisId="main" domain={kind === "resources" ? [0, 100] : [0, "auto"]}
                allowDecimals={kind !== "replicas"} stroke={axisColor} width={42} fontSize={11}
                tickFormatter={kind === "resources" ? (value) => `${value}%` : undefined} />
              {kind === "traffic" && <YAxis yAxisId="ms" orientation="right" domain={[0, "auto"]}
                stroke={memoryColor} width={46} fontSize={11} tickFormatter={(value) => `${value} ms`} />}
              <Tooltip contentStyle={{ background: "#101c2c", border: "1px solid #24384c" }}
                labelFormatter={(tick, payload) => {
                  const actions = kind === "replicas" ? (payload[0]?.payload as MetricPoint | undefined)?.scaling_actions : undefined;
                  return `Tick ${tick}${actions?.length ? ` · ${actions.map((action) => SCALING_ACTIONS[action].label).join(", ")}` : ""}`;
                }} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              {/* Recharts 2 uses react-is 18 and cannot discover lines inside React 19 fragments. */}
              {kind === "resources" && <Line yAxisId="main" dataKey="cpu" name="CPU %" stroke={cpuColor} strokeWidth={2} dot={dot} isAnimationActive={false} />}
              {kind === "resources" && <Line yAxisId="main" dataKey="memory" name="Memory %" stroke={memoryColor} strokeWidth={2} dot={dot} isAnimationActive={false} />}
              {kind === "resources" && <Line yAxisId="main" dataKey="forecast_cpu" name="CPU forecast %" stroke={forecastColor} strokeWidth={2} strokeDasharray="4 3" dot={dot} isAnimationActive={false} />}
              {kind === "traffic" && <Line yAxisId="main" dataKey="arrivals" name="Incoming requests per tick" stroke={cpuColor} strokeWidth={2} dot={dot} isAnimationActive={false} />}
              {kind === "traffic" && <Line yAxisId="main" dataKey="queue" name="Queued requests" stroke={forecastColor} strokeWidth={2} dot={dot} isAnimationActive={false} />}
              {kind === "traffic" && <Line yAxisId="ms" dataKey="latency_ms" name="Response latency (ms)" stroke={memoryColor} strokeWidth={2} dot={dot} isAnimationActive={false} />}
              {kind === "replicas" && <Line yAxisId="main" dataKey="allocated_replicas" name="Allocated replicas" type="stepAfter" stroke={replicaColor} strokeWidth={2.5} dot={dot} isAnimationActive={false} />}
              {kind === "replicas" && <Line yAxisId="main" dataKey="active_replicas" name="Accepting traffic" type="stepAfter" stroke={cpuColor} strokeWidth={2} strokeDasharray="4 3" dot={dot} isAnimationActive={false} />}
              {markers.map(({ tick, replicas, label, color, index }) => replicas === null ? null : (
                <ReferenceDot key={`${tick}-${index}`} x={tick} y={replicas} yAxisId="main" isFront
                  shape={({ cx, cy }: { cx: number; cy: number }) => (
                    <circle cx={cx} cy={cy} r={4.5} fill={color} stroke="#101c2c" strokeWidth={1.5} data-scaling-tick={tick}>
                      <title>{`${label} at tick ${tick} · ${replicas} allocated replicas`}</title>
                    </circle>
                  )} />
              ))}
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <div className="flex h-full items-center justify-center text-center text-sm text-mist">
            Start or step the simulation to record telemetry.
          </div>
        )}
      </div>
      {latestAction && <p className="pb-1 text-xs text-mist">Latest scaling action · {latestAction.label} at tick {latestAction.tick}</p>}
    </section>
  );
}
