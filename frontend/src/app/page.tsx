"use client";

import { LiveChart } from "@/components/live-chart";
import { Metric } from "@/components/metric";
import { StatusBadge } from "@/components/status-badge";
import { useSimulation } from "@/hooks/use-simulation";
import { formatNumber, formatPercent } from "@/lib/format";

export default function OverviewPage() {
  const { snapshot, history } = useSimulation();
  const cluster = snapshot?.cluster;
  const decision = snapshot?.last_decision;
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-lg font-semibold">Overview</h1>
        <p className="text-sm text-mist">
          Tick {snapshot?.tick ?? "—"} · {snapshot?.simulation_time_seconds ?? 0}s simulated · controller {snapshot?.controller || "—"} · seed {snapshot?.seed ?? "—"}
        </p>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Metric label="Cluster CPU" value={formatPercent(cluster?.cpu)} hint="Mean of servers that are up" />
        <Metric label="Cluster memory" value={formatPercent(cluster?.memory)} />
        <Metric label="Latency" value={cluster?.latency_ms == null ? "—" : `${formatNumber(cluster.latency_ms)} ms`} />
        <Metric label="Replicas" value={String(cluster?.replicas ?? "—")} hint={`${cluster?.healthy ?? 0} healthy · ${cluster?.accepting ?? 0} accepting`} />
        <Metric label="Queue" value={String(cluster?.queue ?? "—")} />
        <Metric label="Failed requests" value={formatNumber(snapshot?.totals.failed_requests, 0)} />
        <Metric label="SLA ticks" value={String(snapshot?.totals.sla_violation_ticks ?? "—")} />
        <Metric label="Cost" value={formatNumber(snapshot?.totals.estimated_cost, 1)} hint="Server-ticks times unit cost" />
        <Metric label="Failed servers" value={String(cluster?.failed_servers ?? "—")} />
        <Metric label="Incoming requests / tick" value={formatNumber(cluster?.arrivals, 0)} />
        <Metric label="Active incidents" value={String(snapshot?.incidents_open ?? "—")} />
        <Metric label="Recovery success rate" value={snapshot?.recovery_success_rate == null ? "—" : formatPercent(snapshot.recovery_success_rate * 100)} />
      </div>
      <div className="grid gap-3 lg:grid-cols-2"><LiveChart points={history} /><LiveChart points={history} kind="traffic" /></div>
      <div className="grid gap-3 lg:grid-cols-3">
        <section className="rounded-lg border border-line bg-panel p-3 lg:col-span-2">
          <h2 className="mb-2 text-sm font-medium">Servers</h2>
          <div className="overflow-x-auto"><table className="w-full min-w-[460px] text-left text-sm">
            <thead className="text-[11px] uppercase text-mist">
              <tr>
                <th className="py-1">Name</th>
                <th>State</th>
                <th>CPU</th>
                <th>Memory</th>
                <th>Load</th>
              </tr>
            </thead>
            <tbody>
              {(snapshot?.servers || []).map((server) => (
                <tr key={server.id} className="border-t border-line">
                  <td className="py-1.5 font-mono">{server.name}</td>
                  <td><StatusBadge status={server.status} /></td>
                  <td className="font-mono">{formatPercent(server.cpu_utilization)}</td>
                  <td className="font-mono">{formatPercent(server.memory_utilization)}</td>
                  <td className="font-mono">{server.current_load}/{server.request_capacity}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        </section>
        <section className="rounded-lg border border-line bg-panel p-3">
          <h2 className="mb-2 text-sm font-medium">Latest decision</h2>
          <div className="font-mono text-cyan">{decision?.action || "NO DECISION YET"}</div>
          <p className="mt-2 text-sm text-mist">{decision?.reason || "The controller decides after each tick."}</p>
          <dl className="mt-3 space-y-1 text-xs text-mist">
            <div>ML used: {decision?.used_ml == null ? "—" : decision.used_ml ? "yes" : "no"}</div>
            <div>Forecast: {formatNumber(snapshot?.forecast.cpu)} from {snapshot?.forecast.source || "—"}</div>
            <div>Open incidents: {snapshot?.incidents_open ?? 0}</div>
          </dl>
        </section>
      </div>
    </div>
  );
}
