"use client";

import { useEffect, useState } from "react";
import { StatusBadge } from "@/components/status-badge";
import { useSimulation } from "@/hooks/use-simulation";
import { api } from "@/lib/api";
import type { Incident } from "@/lib/types";

type TimelineEvent = {
  incident_id: string;
  server_id: string;
  tick: number;
  type: string;
  detail: string;
};

export default function IncidentsPage() {
  const { sessionId, snapshot } = useSimulation();
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [events, setEvents] = useState<TimelineEvent[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!sessionId) return;
    const query = `session_id=${encodeURIComponent(sessionId)}`;
    Promise.all([
      api<{ incidents: Incident[] }>(`/api/incidents?${query}`),
      api<{ events: TimelineEvent[] }>(`/api/incidents/timeline?${query}`),
    ])
      .then(([incidentPayload, timeline]) => {
        setIncidents(incidentPayload.incidents);
        setEvents(timeline.events);
        setError(null);
      })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "Incident request failed"));
  }, [sessionId, snapshot?.tick]);

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-lg font-semibold">Incidents</h1>
        <p className="text-sm text-mist">
          An incident resolves only after the server is healthy or degraded and the health check passes. Exhausted recovery stays unresolved.
        </p>
      </div>
      {error ? <p className="text-sm text-rose-200">{error}</p> : null}
      <section className="rounded-lg border border-line bg-panel p-3">
        {incidents.length === 0 ? <p className="text-sm text-mist">No incidents in this session.</p> : null}
        <div className="overflow-x-auto"><table className="w-full min-w-[850px] text-left text-sm">
          <thead className="text-[11px] uppercase text-mist">
            <tr>
              <th className="py-1">Incident ID</th>
              <th>Server</th>
              <th>Type</th>
              <th>Severity</th>
              <th>Status</th>
              <th>Detected</th>
              <th>Resolved</th>
              <th>Recovery</th>
              <th>Selected action</th>
            </tr>
          </thead>
          <tbody>
            {incidents.map((incident) => (
              <tr key={incident.id} className="border-t border-line">
                <td className="py-1.5 font-mono text-xs">{incident.id}</td>
                <td className="font-mono">{incident.server_id}</td>
                <td>{incident.incident_type}</td>
                <td>{incident.severity}</td>
                <td><StatusBadge status={incident.status} /></td>
                <td className="font-mono">{incident.detected_at_tick}</td>
                <td className="font-mono">{incident.resolved_at_tick ?? "—"}</td>
                <td className="font-mono">{incident.recovery_status}</td>
                <td className="font-mono">{incident.recovery_action || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      </section>
      <section className="rounded-lg border border-line bg-panel p-3">
        <h2 className="mb-2 text-sm font-medium">Timeline</h2>
        <ol className="space-y-2">
          {events.map((event, index) => (
            <li key={`${event.incident_id}-${event.tick}-${index}`} className="border-l border-cyan/40 pl-3 text-sm">
              <span className="font-mono text-cyan">t{event.tick}</span> {event.type} · {event.server_id}
              <div className="text-mist">{event.detail}</div>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
