"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { LiveChart } from "@/components/live-chart";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { useSimulation } from "@/hooks/use-simulation";
import { api } from "@/lib/api";
import { formatNumber } from "@/lib/format";

const faults = [
  ["cpu-spike", "CPU spike"],
  ["memory-pressure", "Memory pressure"],
  ["server-crash", "Crash"],
  ["traffic-spike", "Traffic spike"],
  ["recovery-failure", "Failed recovery"],
];

const actions = ["NO_ACTION", "SCALE_UP", "SCALE_DOWN", "RESTART_SERVER", "REPLACE_SERVER", "REROUTE_TRAFFIC", "ROLLBACK"];

type Preview = {
  decision: {
    action: string;
    reason: string;
    used_ml: boolean;
    controller: string;
    objective: number | null;
    forecast_cpu: number | null;
    forecast_source: string;
    scores: Record<string, number | null>;
  };
};

export default function ControlPage() {
  const { snapshot, history, busy, command, sessionId } = useSimulation();
  const [serverId, setServerId] = useState("app-1");
  const [multiplier, setMultiplier] = useState(1);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [events, setEvents] = useState<{ incident_id: string; server_id: string; tick: number; type: string; detail: string }[]>([]);
  const servers = snapshot?.servers || [];
  const decision = snapshot?.last_decision;

  useEffect(() => {
    if (!sessionId) return;
    api<{ events: typeof events }>(`/api/incidents/timeline?session_id=${encodeURIComponent(sessionId)}`)
      .then((result) => setEvents(result.events.slice(-12)))
      .catch((err: unknown) => setNote(err instanceof Error ? err.message : "Could not load recovery timeline"));
  }, [sessionId, snapshot?.tick]);

  async function evaluate() {
    if (!sessionId) return;
    try {
      setPreview(await api<Preview>("/api/recovery/evaluate", { method: "POST", body: JSON.stringify({ session_id: sessionId }) }));
      setNote(null);
    } catch (err: unknown) {
      setNote(err instanceof Error ? err.message : "Evaluate failed");
    }
  }

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-lg font-semibold">Self-healing control</h1>
        <p className="max-w-3xl text-sm text-mist">
          CloudPilot AI minimizes an objective over discrete actions using the simulator-trained forecast. If that forecast is missing, the same screen shows a threshold fallback and marks ML as unused. Fixed never scales or restarts.
        </p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => command("/api/simulation/start")} disabled={busy}>Start</Button>
        <Button variant="quiet" onClick={() => command("/api/simulation/pause")} disabled={busy}>Pause</Button>
        <Button variant="quiet" onClick={() => command("/api/simulation/step")} disabled={busy}>Step</Button>
        <Button variant="quiet" onClick={() => command("/api/simulation/reset")} disabled={busy}>Reset</Button>
        {([1, 2, 4] as const).map((speed) => (
          <Button
            key={speed}
            variant="quiet"
            onClick={() =>
              api("/api/system/settings", {
                method: "PUT",
                body: JSON.stringify({ session_id: sessionId, playback_speed: speed }),
              }).then(() => setNote(`Playback ${speed}×`))
                .catch((err: unknown) => setNote(err instanceof Error ? err.message : "Playback update failed"))
            }
          >
            {speed}×
          </Button>
        ))}
        <Link href="/comparison" className="rounded border border-line px-3 py-1.5 text-sm text-cyan">Run controller comparison</Link>
      </div>
      <div className="grid gap-3 lg:grid-cols-3">
        <section className="space-y-3 rounded-lg border border-line bg-panel p-3">
          <h2 className="text-sm font-medium">Controller</h2>
          <div className="flex gap-2">
            {["fixed", "threshold", "ai"].map((name) => (
              <Button key={name} variant={snapshot?.controller === name ? "default" : "quiet"} onClick={() => command("/api/simulation/controller", { controller: name })}>
                {name}
              </Button>
            ))}
          </div>
          <label className="block text-sm text-mist">
            Workload multiplier {multiplier.toFixed(1)}
            <input
              className="mt-1 w-full"
              type="range"
              min={0}
              max={4}
              step={0.1}
              value={multiplier}
              onChange={(event) => setMultiplier(Number(event.target.value))}
            />
          </label>
          <Button variant="quiet" onClick={() => command("/api/simulation/workload", { multiplier })}>Apply workload</Button>
          <label className="block text-sm text-mist">
            Target server
            <select className="mt-1 w-full rounded border border-line bg-ink px-2 py-1 text-foam" value={serverId} onChange={(event) => setServerId(event.target.value)}>
              {servers.map((server) => (
                <option key={server.id} value={server.id}>{server.name}</option>
              ))}
            </select>
          </label>
          <div className="flex flex-wrap gap-2">
            {faults.map(([kind, label]) => (
              <Button
                key={kind}
                variant="danger"
                onClick={() =>
                  command(`/api/faults/${kind}`, {
                    server_id: kind === "traffic-spike" ? null : serverId,
                    recoverable: false,
                  })
                }
              >
                {label}
              </Button>
            ))}
          </div>
        </section>
        <section className="rounded-lg border border-line bg-panel p-3 lg:col-span-2">
          <div className="flex items-start justify-between gap-3">
            <div>
              <div className="text-[11px] uppercase text-mist">Applied last tick</div>
              <div className="font-mono text-2xl text-cyan">{decision?.action || "—"}</div>
              <p className="mt-1 text-sm text-mist">{decision?.reason || "No action recorded yet."}</p>
            </div>
            <Button variant="quiet" onClick={evaluate}>Preview next action</Button>
          </div>
          <dl className="mt-3 grid gap-2 text-sm sm:grid-cols-3">
            <div>Controller <span className="font-mono text-foam">{decision?.controller || snapshot?.controller}</span></div>
            <div>ML <span className="font-mono text-foam">{decision?.used_ml ? "used" : "not used"}</span></div>
            <div>Forecast <span className="font-mono text-foam">{formatNumber(snapshot?.forecast.cpu)} ({snapshot?.forecast.source})</span></div>
          </dl>
          {snapshot?.forecast.input_tick != null ? <p className="mt-2 text-xs text-mist">Observed through tick {snapshot.forecast.input_tick} → forecast target tick {snapshot.forecast.target_tick}. Model {snapshot.forecast.model_version || "unavailable"}.</p> : null}
          {snapshot?.forecast.note ? <p className="mt-2 text-xs text-mist">{snapshot.forecast.note}</p> : null}
          {preview ? (
            <div className="mt-3 border-t border-line pt-3">
              <div className="text-sm">Preview {preview.decision.action} · objective {formatNumber(preview.decision.objective, 2)} · {preview.decision.controller}</div>
              <p className="text-xs text-mist">{preview.decision.reason}</p>
              <div className="mt-2 grid gap-1 font-mono text-[11px] text-mist sm:grid-cols-2">
                {Object.entries(preview.decision.scores || {}).map(([action, score]) => (
                  <div key={action}>{action}: {score == null ? "—" : score.toFixed(2)}</div>
                ))}
              </div>
            </div>
          ) : null}
          {note ? <p className="mt-2 text-sm text-amber-100">{note}</p> : null}
        </section>
      </div>
      <LiveChart points={history} />
      <div className="grid gap-3 lg:grid-cols-2">
        <LiveChart points={history} kind="traffic" />
        <LiveChart points={history} kind="replicas" />
      </div>
      <section className="rounded-lg border border-line bg-panel p-3"><h2 className="text-sm font-medium">Recovery timeline</h2>{events.length === 0 ? <p className="mt-2 text-sm text-mist">No recovery events yet. Inject a fault and step the simulation.</p> : <ol className="mt-2 space-y-2">{events.map((event, index) => <li key={`${event.incident_id}-${event.tick}-${index}`} className="border-l border-cyan/40 pl-3 text-sm"><span className="font-mono text-cyan">t{event.tick}</span> {event.server_id} · {event.type}<p className="text-xs text-mist">{event.detail}</p></li>)}</ol>}</section>
      <section className="rounded-lg border border-line bg-panel p-3">
        <h2 className="mb-2 text-sm font-medium">Manual recovery</h2>
        <div className="flex flex-wrap gap-2">
          {actions.map((action) => (
            <Button key={action} variant="quiet" onClick={() => command("/api/recovery/execute", { action, server_id: serverId })}>
              {action}
            </Button>
          ))}
        </div>
        <div className="mt-3 overflow-x-auto"><table className="w-full min-w-[680px] text-left text-sm">
          <thead className="text-[11px] uppercase text-mist">
            <tr>
              <th className="py-1">Server</th>
              <th>State</th>
              <th>CPU</th>
              <th>Memory</th>
              <th>Queue</th>
              <th>Restarts</th>
              <th>Traffic</th>
            </tr>
          </thead>
          <tbody>
            {servers.map((server) => (
              <tr key={server.id} className="border-t border-line">
                <td className="py-1.5 font-mono">{server.name}</td>
                <td><StatusBadge status={server.status} /></td>
                <td className="font-mono">{formatNumber(server.cpu_utilization)}</td>
                <td className="font-mono">{formatNumber(server.memory_utilization)}</td>
                <td className="font-mono">{server.queue_length}</td>
                <td className="font-mono">{server.restart_count}</td>
                <td className="font-mono">{server.accepts_traffic ? "yes" : "no"}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      </section>
    </div>
  );
}
