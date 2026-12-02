"use client";

import { useEffect, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Button } from "@/components/ui/button";
import { useSimulation } from "@/hooks/use-simulation";
import { api } from "@/lib/api";

type PredictRow = { timestamp: number; input_timestamp?: number; target_timestamp?: number; actual: number; predicted: number };
type PredictResponse = {
  model: string;
  horizon_seconds: number;
  note: string;
  rows: PredictRow[];
  model_version?: string;
  input_timestamp?: number;
  target_timestamp?: number;
  feature_availability?: Record<string, boolean>;
};

type AnomalyRow = {
  timestamp: number;
  cpu_usage_pct: number;
  memory_usage_pct: number | null;
  anomaly_score: number;
  anomaly: boolean;
};

export default function PredictionsPage() {
  const { sessionId } = useSimulation();
  const [vms, setVms] = useState<string[]>([]);
  const [vmId, setVmId] = useState("");
  const [target, setTarget] = useState<"cpu" | "memory">("cpu");
  const [series, setSeries] = useState<PredictResponse | null>(null);
  const [anomalies, setAnomalies] = useState<AnomalyRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mounted, setMounted] = useState(false);
  const [anomalyNote, setAnomalyNote] = useState<string | null>(null);

  useEffect(() => setMounted(true), []);
  useEffect(() => {
    api<{ vm_ids: string[] }>("/api/ml/vms")
      .then((payload) => {
        setVms(payload.vm_ids);
        setVmId((current) => current || payload.vm_ids[0] || "");
      })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "Could not list VMs"));
  }, []);

  async function load() {
    if (!vmId) return;
    setBusy(true);
    try {
      const [forecast, anomaly] = await Promise.allSettled([
        api<PredictResponse>("/api/ml/predict", { method: "POST", body: JSON.stringify({ vm_id: vmId, target, limit: 160 }) }),
        api<{ rows: AnomalyRow[] }>("/api/ml/detect-anomaly", { method: "POST", body: JSON.stringify({ vm_id: vmId, limit: 160 }) }),
      ]);
      if (forecast.status === "rejected") throw forecast.reason;
      setSeries(forecast.value);
      setAnomalies(anomaly.status === "fulfilled" ? anomaly.value.rows : []);
      setAnomalyNote(anomaly.status === "rejected" ? String(anomaly.reason instanceof Error ? anomaly.reason.message : anomaly.reason) : null);
      setError(null);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Prediction failed");
    } finally {
      setBusy(false);
    }
  }

  const flagged = anomalies.filter((row) => row.anomaly).length;
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-lg font-semibold">Dataset predictions</h1>
        <p className="max-w-3xl text-sm text-mist">
          These forecasts use the dataset models. The live controller uses a separately trained simulator model. The trained horizon and observation times are returned with each result. Session {sessionId || "pending"}.
        </p>
      </div>
      <div className="flex flex-wrap items-end gap-2">
        <label className="text-sm text-mist">
          VM
          <select className="ml-2 rounded border border-line bg-ink px-2 py-1 text-foam" disabled={busy} value={vmId} onChange={(event) => { setVmId(event.target.value); setSeries(null); setAnomalies([]); }}>
            {vms.map((id) => (
              <option key={id} value={id}>{id}</option>
            ))}
          </select>
        </label>
        <label className="text-sm text-mist">
          Target
          <select className="ml-2 rounded border border-line bg-ink px-2 py-1 text-foam" disabled={busy} value={target} onChange={(event) => { setTarget(event.target.value as "cpu" | "memory"); setSeries(null); setAnomalies([]); }}>
            <option value="cpu">CPU</option>
            <option value="memory">Memory</option>
          </select>
        </label>
        <Button onClick={load} disabled={busy || !vmId}>{busy ? "Scoring" : "Score tail"}</Button>
      </div>
      {error ? <p className="text-sm text-rose-200">{error}</p> : null}
      {series ? (
        <div className="space-y-1 text-sm text-mist">
          <p>Model {series.model} · version {series.model_version || "legacy artifact"} · horizon {series.horizon_seconds}s · {series.note}</p>
          {series.input_timestamp != null && series.target_timestamp != null ? <p className="text-xs">Latest input {new Date(series.input_timestamp * 1000).toISOString()} → target {new Date(series.target_timestamp * 1000).toISOString()}</p> : null}
          {series.feature_availability ? <p className="text-xs">Available input features: {Object.values(series.feature_availability).filter(Boolean).length} / {Object.keys(series.feature_availability).length}.</p> : null}
          {series.feature_availability ? <details className="text-xs"><summary className="cursor-pointer text-cyan">Input feature availability</summary><ul className="mt-1 grid gap-1 font-mono sm:grid-cols-3">{Object.entries(series.feature_availability).map(([feature, available]) => <li key={feature}>{feature}: {available ? "available" : "unavailable"}</li>)}</ul></details> : null}
          <p>Anomaly flags in this window: {flagged} of {anomalies.length}.</p>
          {anomalyNote ? <p className="text-xs">Anomaly task unavailable: {anomalyNote}</p> : null}
        </div>
      ) : null}
      <div className="h-80 rounded-lg border border-line bg-panel p-2" role="img" aria-label="Dataset forecast versus observed target">
        {mounted && series ? (
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={series.rows.map((row) => ({ ...row, time: new Date((row.target_timestamp ?? (row.timestamp + series.horizon_seconds)) * 1000).toISOString().slice(5, 16) }))}>
              <CartesianGrid stroke="#24384c" />
              <XAxis dataKey="time" stroke="#8ea4b8" fontSize={11} minTickGap={24} />
              <YAxis stroke="#8ea4b8" fontSize={11} />
              <Tooltip contentStyle={{ background: "#101c2c", border: "1px solid #24384c" }} />
              <Legend />
              <Line dataKey="actual" name="Observed target" stroke="#e7eef6" dot={false} connectNulls={false} />
              <Line dataKey="predicted" name="Prediction" stroke="#3dd6f5" dot={false} />
            </LineChart>
          </ResponsiveContainer>
        ) : (
          <div className="flex h-full items-center justify-center text-sm text-mist">Choose a VM and score its recent rows.</div>
        )}
      </div>
      <p className="text-xs text-mist">These historical forecasts do not establish real failure prediction accuracy. Missing task models are reported as unavailable. Feature importance, validation results, and dataset limitations are available on the Models page.</p>
      {anomalies.length > 0 ? <section className="rounded-lg border border-line bg-panel p-3"><h2 className="text-sm font-medium">Contextual anomaly scores</h2><p className="mt-1 text-xs text-mist">Positive flags identify unusual observations under the trained detector. They are not verified incident labels.</p><div className="mt-2 h-52" role="img" aria-label="Anomaly score timeline"><ResponsiveContainer width="100%" height="100%"><LineChart data={anomalies.map((row) => ({ ...row, time: new Date(row.timestamp * 1000).toISOString().slice(5, 16), flagged_score: row.anomaly ? row.anomaly_score : null }))}><CartesianGrid stroke="#24384c" /><XAxis dataKey="time" stroke="#8ea4b8" fontSize={11} minTickGap={32} /><YAxis stroke="#8ea4b8" fontSize={11} /><Tooltip contentStyle={{ background: "#101c2c", border: "1px solid #24384c" }} /><Legend /><Line dataKey="anomaly_score" name="Anomaly score" stroke="#9aa7ff" dot={false} /><Line dataKey="flagged_score" name="Flagged" stroke="#fb7185" dot={{ r: 3 }} strokeWidth={0} connectNulls={false} /></LineChart></ResponsiveContainer></div></section> : null}
    </div>
  );
}
