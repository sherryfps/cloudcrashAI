"use client";

import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Button } from "@/components/ui/button";
import { API, api } from "@/lib/api";
import { formatNumber } from "@/lib/format";

const scenarios = ["traffic_spike", "cpu_overload", "memory_pressure", "server_crash", "low_demand", "failed_recovery"];

type Stat = { mean: number | null; stdev: number | null; n: number };
type Result = {
  id?: string;
  scenario: string;
  seeds: number[];
  ticks: number;
  summary: Record<string, Record<string, Stat>>;
  note: string;
};

const metricOrder = [
  "mean_latency_ms",
  "p95_latency_ms",
  "failed_requests",
  "sla_violation_ticks",
  "mean_recovery_ticks",
  "estimated_cost",
  "scaling_actions",
  "mean_cpu",
  "final_replicas",
  "unresolved_incidents",
  "open_incidents",
  "active_incidents",
];

const chartMetrics = [
  ["mean_latency_ms", "Mean latency (ms)"],
  ["failed_requests", "Failed requests"],
  ["sla_violation_ticks", "SLA violation ticks"],
  ["estimated_cost", "Estimated cost (simulation units)"],
  ["scaling_actions", "Scaling actions"],
  ["mean_cpu", "Mean CPU utilization (%)"],
  ["final_replicas", "Final replica count"],
  ["mean_recovery_ticks", "Mean recovery time (ticks)"],
];

export default function ComparisonPage() {
  const [scenario, setScenario] = useState("traffic_spike");
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      setResult(
        await api<Result>("/api/experiments/run", {
          method: "POST",
          body: JSON.stringify({
            scenario,
            seeds: [7, 11, 21],
            controllers: ["fixed", "threshold", "ai"],
          }),
        }),
      );
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Experiment failed");
    } finally {
      setBusy(false);
    }
  }

  const controllers = result ? Object.keys(result.summary) : [];
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-lg font-semibold">Controller comparison</h1>
        <p className="max-w-3xl text-sm text-mist">
          Each run uses the same seeds, workload, and faults. Cells are the mean across seeds, with the population standard deviation. A lower number is better for latency, failures, SLA ticks, recovery time, cost, and unresolved incidents. The table does not declare a winner.
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <select aria-label="Scenario" className="rounded border border-line bg-ink px-2 py-1 text-sm" value={scenario} onChange={(event) => setScenario(event.target.value)}>
          {scenarios.map((name) => (
            <option key={name} value={name}>{name}</option>
          ))}
        </select>
        <Button onClick={run} disabled={busy}>{busy ? "Running three seeds" : "Run scenario"}</Button>
      </div>
      {error ? <p className="text-sm text-rose-200">{error}</p> : null}
      {result ? (
        <>
          <p className="text-xs text-mist">
            {result.scenario} · seeds {result.seeds.join(", ")} · {result.ticks} ticks · {result.id}. {result.note} p95 is the 95th percentile of per-tick latency, not a per-request percentile.
          </p>
          {result.id ? <a className="inline-block text-sm text-cyan underline" href={`${API}/api/experiments/${encodeURIComponent(result.id)}/export`} download={`${result.scenario}.csv`}>Export computed CSV</a> : null}
          <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3" aria-label="Controller comparison charts">
            {chartMetrics.map(([metric, title]) => {
              const data = controllers.map((controller) => ({ controller, mean: result.summary[controller]?.[metric]?.mean ?? null }));
              const hasData = data.some((row) => row.mean !== null);
              return (
                <section key={metric} className="min-w-0 rounded-lg border border-line bg-panel p-3">
                  <h2 className="text-sm font-medium">{title}</h2>
                  <div className="mt-2 h-48" role="img" aria-label={`${title} by controller`}>
                    {hasData ? <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={data} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
                        <CartesianGrid stroke="#24384c" vertical={false} />
                        <XAxis dataKey="controller" stroke="#8ea4b8" fontSize={11} />
                        <YAxis stroke="#8ea4b8" fontSize={11} width={45} />
                        <Tooltip contentStyle={{ background: "#101c2c", border: "1px solid #24384c" }} formatter={(value: number) => [formatNumber(value, 2), "Mean"]} />
                        <Bar dataKey="mean" fill="#3dd6f5" maxBarSize={52} isAnimationActive={false} />
                      </BarChart>
                    </ResponsiveContainer> : <p className="pt-6 text-sm text-mist">No resolved incident supplied a recovery time.</p>}
                  </div>
                </section>
              );
            })}
          </div>
          <p className="text-xs text-mist">Charts show seed means; the table includes variability. Missing recovery time is unavailable, rather than zero.</p>
          <div className="overflow-x-auto rounded-lg border border-line">
            <table className="w-full text-left text-sm">
              <thead className="bg-panel text-[11px] uppercase text-mist">
                <tr>
                  <th className="px-2 py-2">Metric</th>
                  {controllers.map((name) => (
                    <th key={name} className="px-2 py-2">{name}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {metricOrder.map((metric) => (
                  <tr key={metric} className="border-t border-line">
                    <td className="px-2 py-1.5 font-mono text-xs">{metric}</td>
                    {controllers.map((name) => {
                      const stat = result.summary[name]?.[metric];
                      return (
                        <td key={name} className="px-2 py-1.5 font-mono">
                          {stat?.mean == null ? "—" : `${formatNumber(stat.mean, 2)} ± ${formatNumber(stat.stdev, 2)}`}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <p className="text-sm text-mist">No comparison has been run in this browser session.</p>
      )}
    </div>
  );
}
