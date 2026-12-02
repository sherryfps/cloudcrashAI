"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { useSimulation } from "@/hooks/use-simulation";
import { api } from "@/lib/api";

type Settings = {
  session_id: string;
  controller: string;
  playback_speed: number;
  initial_servers: number;
  min_replicas: number;
  max_replicas: number;
  cpu_scale_up_threshold: number;
  cpu_scale_down_threshold: number;
  memory_scale_up_threshold: number;
  scale_cooldown_ticks: number;
  cost_per_server_tick: number;
  cost_budget_per_tick: number;
  min_serving_replicas: number;
  capacity_headroom: number;
  forecast_horizon_steps: number | null;
  supported_forecast_horizon_steps: number[];
  forecast_horizon_note: string;
  forecast_horizon_seconds_dataset: number | null;
  forecast_horizon_seconds_simulator: number;
};

const fields: { key: keyof Settings; label: string; step?: string; min: number; max?: number }[] = [
  { key: "initial_servers", label: "Initial server count (reset first)", min: 1, max: 12 },
  { key: "min_replicas", label: "Minimum replicas", min: 1, max: 12 },
  { key: "max_replicas", label: "Maximum replicas", min: 1, max: 12 },
  { key: "min_serving_replicas", label: "Minimum servers accepting traffic", min: 1, max: 12 },
  { key: "cpu_scale_up_threshold", label: "CPU scale-up threshold (%)", min: 1, max: 100 },
  { key: "cpu_scale_down_threshold", label: "CPU scale-down threshold (%)", min: 0, max: 99 },
  { key: "memory_scale_up_threshold", label: "Memory scale-up threshold (%)", min: 1, max: 100 },
  { key: "scale_cooldown_ticks", label: "Scale cooldown (ticks)", min: 0, max: 50 },
  { key: "cost_per_server_tick", label: "Cost per server-tick", step: "0.1", min: 0, max: 100 },
  { key: "cost_budget_per_tick", label: "Maximum cost per tick", step: "0.1", min: 0, max: 1200 },
  { key: "capacity_headroom", label: "Capacity headroom fraction", step: "0.05", min: 0, max: 0.95 },
  { key: "playback_speed", label: "Playback speed", step: "0.5", min: 0.5, max: 20 },
];

export default function SettingsPage() {
  const { sessionId, snapshot } = useSimulation();
  const [settings, setSettings] = useState<Settings | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [dataset, setDataset] = useState<string>("");
  const [saved, setSaved] = useState<Settings | null>(null);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!sessionId) return;
    api<Settings>(`/api/system/settings?session_id=${encodeURIComponent(sessionId)}`)
      .then((value) => { setSettings(value); setSaved(value); })
      .catch((err: unknown) => setMessage(err instanceof Error ? err.message : "Could not load settings"));
    api<{ primary: { files: number; path: string }; anomaly_benchmark: { files: number; role: string } }>("/api/datasets/info")
      .then((info) => setDataset(`${info.primary.files} dataset files. NAB files ${info.anomaly_benchmark.files} (${info.anomaly_benchmark.role}).`))
      .catch(() => setDataset(""));
  }, [sessionId]);

  async function save() {
    if (!settings) return;
    setSaving(true);
    setFailed(false);
    try {
      const changes = Object.fromEntries(Object.entries(settings).filter(([key, value]) => !saved || value !== saved[key as keyof Settings]));
      const updated = await api<Settings>("/api/system/settings", { method: "PUT", body: JSON.stringify({ session_id: sessionId, ...changes }) });
      setSettings(updated);
      setSaved(updated);
      setMessage("Saved on this session.");
    } catch (err: unknown) {
      setFailed(true);
      setMessage(err instanceof Error ? err.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  if (!settings) return <p className="text-sm text-mist">{message || "Loading session settings."}</p>;

  return (
    <div className="max-w-xl space-y-4">
      <div>
        <h1 className="text-lg font-semibold">Settings</h1>
        <p className="text-sm text-mist">
          Dataset horizon {settings.forecast_horizon_seconds_dataset == null ? "unavailable" : `${settings.forecast_horizon_seconds_dataset}s`}. Simulator horizon {settings.forecast_horizon_seconds_simulator}s. {dataset}
        </p>
      </div>
      <form
        className="space-y-3 rounded-lg border border-line bg-panel p-3"
        onSubmit={(event) => {
          event.preventDefault();
          save();
        }}
      >
        <p className="text-xs text-mist">Initial count changes apply only at paused tick 0. Reset the simulation before changing it. Cost is measured in simulator units.</p>
        <label className="block text-sm text-mist">Controller<select className="mt-1 w-full rounded border border-line bg-ink px-2 py-1 text-foam" value={settings.controller} onChange={(event) => setSettings({ ...settings, controller: event.target.value })}><option value="fixed">Fixed infrastructure</option><option value="threshold">Threshold autoscaling</option><option value="ai">CloudPilot AI</option></select></label>
        {fields.map((field) => (
          <label key={field.key} className="block text-sm text-mist">
            {field.label}
            <input
              className="mt-1 w-full rounded border border-line bg-ink px-2 py-1 font-mono text-foam"
              type="number"
              min={field.min}
              max={field.max}
              required
              disabled={saving || (field.key === "initial_servers" && (snapshot?.tick !== 0 || snapshot?.status === "running"))}
              step={field.step || "1"}
              value={Number(settings[field.key])}
              onChange={(event) =>
                setSettings({ ...settings, [field.key]: Number(event.target.value) })
              }
            />
          </label>
        ))}
        <label className="block text-sm text-mist">
          Dataset forecast horizon (samples)
          <select className="mt-1 w-full rounded border border-line bg-ink px-2 py-1 font-mono text-foam" disabled={saving || !settings.supported_forecast_horizon_steps?.length} value={settings.forecast_horizon_steps ?? ""} onChange={(event) => setSettings({ ...settings, forecast_horizon_steps: Number(event.target.value) })}>
            {!settings.supported_forecast_horizon_steps?.length ? <option value="">Unavailable: train a dataset model</option> : settings.supported_forecast_horizon_steps.map((steps) => <option key={steps} value={steps}>{steps} sample{steps === 1 ? "" : "s"}</option>)}
          </select>
        </label>
        <p className="text-xs text-mist">{settings.forecast_horizon_note || "A different forecast horizon requires retraining a compatible dataset model."}</p>
        <Button type="submit" disabled={saving}>{saving ? "Saving" : "Save"}</Button>
        {message ? <p role={failed ? "alert" : "status"} className={`text-sm ${failed ? "text-rose-200" : "text-mist"}`}>{message}</p> : null}
      </form>
    </div>
  );
}
