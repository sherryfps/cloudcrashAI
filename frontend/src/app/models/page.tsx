"use client";

import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { API, api } from "@/lib/api";
import { formatNumber } from "@/lib/format";

type Scores = { mae: number; rmse: number; r2: number | null };
type Candidate = { validation: Scores; test: Scores; holdout_vms?: Scores; audit_vms?: Scores; group_validation?: { mae: number }; selection_score?: number };
type TargetBlock = {
  available?: boolean;
  reason?: string;
  winner: string;
  selection_rule: string;
  counts: Record<string, number>;
  candidates: Record<string, Candidate>;
  importance: Record<string, number>;
  tree_importance: Record<string, Record<string, number>>;
};
type AnomalyScores = { precision: number; recall: number; f1: number; false_positive_rate: number; event_recall?: number };
type NabScores = { macro_precision: number; macro_recall: number; macro_f1: number; series_count: number; micro?: { false_positive_rate: number }; events?: { window_recall: number } };
type Metrics = {
  anomaly_recall_confirmation?: { fresh_confirmation: { vm_ids: string[]; previous: { raw_bursts: AnomalyScores }; selected: { raw_bursts: AnomalyScores } } };
  incident_validation?: { status: string; real_incident_accuracy: string; reason?: string };
  independent_confirmation?: { memory_confirmation: { selected: Scores; previous_random_forest: Scores; persistence: Scores; rolling_mean_6: Scores }; confirmation_vm_ids: string[]; confirmation_spikes: { f1: number }; confirmation_raw_bursts: { f1: number } };
  cpu: TargetBlock | null;
  memory: TargetBlock | null;
  anomaly: { detector?: string; held_out_alert_rate: number; train_rows: number; note: string };
  synthetic_anomaly_test: { precision: number; recall: number; f1: number; false_positive_rate: number; limitation: string };
  nab_anomaly_test: NabScores & { winner?: string; protocol: string; note?: string; primary_evaluation?: string; confirmation_kind?: string; same_cohort_legacy?: NabScores; same_cohort_previous?: NabScores; confirmation?: NabScores };
  simulator_model: { rows: number; train_rows: number; test_rows: number; test_metrics: Scores; limitation: string };
  failure_classifier: { trained: boolean; reason: string };
};

type ModelMetadata = { model_version?: string; trained_at?: string; horizon_seconds?: number; dataset?: string; feature_columns?: string[] };

function CandidateTable({ title, block }: { title: string; block: TargetBlock | null }) {
  if (!block || block.available === false || !block.candidates) return <section className="rounded-lg border border-line bg-panel p-3"><h2 className="text-sm font-medium">{title}</h2><p className="mt-1 text-sm text-mist">{block?.reason || "This resource task is unavailable for the supplied dataset."}</p></section>;
  return (
    <section className="min-w-0 rounded-lg border border-line bg-panel p-3">
      <h2 className="text-sm font-medium">{title}</h2>
      <p className="mt-1 text-xs text-mist">
        Selected {block.winner} by {block.selection_rule}. Rows: train {block.counts.train}, validation {block.counts.validation}, test {block.counts.test}, holdout VMs {block.counts.holdout_vms}.
      </p>
      <div className="mt-2 overflow-x-auto"><table className="w-full min-w-[760px] whitespace-nowrap text-left text-sm [&_th]:pr-4 [&_td]:pr-4">
        <thead className="text-[11px] uppercase text-mist">
          <tr>
            <th className="py-1">Model</th>
            <th>Val MAE</th>
            <th>Unseen-VM CV</th>
            <th>Test MAE</th>
            <th>Test RMSE</th>
            <th>Test R²</th>
            <th>Holdout MAE</th>
            <th>New VM MAE</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(block.candidates).map(([name, scores]) => (
            <tr key={name} className="border-t border-line">
              <td className="py-1.5 font-mono">{name}{name === block.winner ? " · selected" : ""}</td>
              <td className="font-mono">{formatNumber(scores.validation.mae, 3)}</td>
              <td className="font-mono">{formatNumber(scores.group_validation?.mae, 3)}</td>
              <td className="font-mono">{formatNumber(scores.test.mae, 3)}</td>
              <td className="font-mono">{formatNumber(scores.test.rmse, 3)}</td>
              <td className="font-mono">{formatNumber(scores.test.r2, 3)}</td>
              <td className="font-mono">{formatNumber(scores.holdout_vms?.mae, 3)}</td>
              <td className="font-mono">{formatNumber(scores.audit_vms?.mae, 3)}</td>
            </tr>
          ))}
        </tbody>
      </table></div>
    </section>
  );
}

function Importance({ label, values }: { label: string; values: Record<string, number> }) {
  const ranked = Object.entries(values).sort((left, right) => right[1] - left[1]).slice(0, 8);
  if (ranked.length === 0) return <p className="text-xs text-mist">{label}: no importance vector available for this estimator.</p>;
  return (
    <div>
      <div className="text-xs text-mist">{label}</div>
      <ul className="mt-1 space-y-1">
        {ranked.map(([name, value]) => (
          <li key={name} className="grid grid-cols-[8rem_1fr_3rem] items-center gap-2 text-xs">
            <span className="font-mono">{name}</span>
            <span className="h-1.5 rounded bg-cyan/70" style={{ width: `${Math.max(4, value * 100)}%` }} />
            <span className="font-mono text-mist">{value.toFixed(3)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function ModelsPage() {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [metadata, setMetadata] = useState<ModelMetadata | null>(null);
  const [plots, setPlots] = useState<{ name: string; url: string }[]>([]);

  useEffect(() => {
    api<{ available: boolean; metrics?: Metrics; reason?: string }>("/api/ml/performance")
      .then((payload) => {
        if (!payload.available || !payload.metrics) {
          setError(payload.reason || "Metrics are not available.");
          return;
        }
        setMetrics(payload.metrics);
      })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "Could not load metrics"));
    api<{ metadata: ModelMetadata }>("/api/ml/models").then((payload) => setMetadata(payload.metadata)).catch(() => setMetadata(null));
    api<{ plots: { name: string; url: string }[] }>("/api/ml/plots").then((payload) => setPlots(payload.plots)).catch(() => setPlots([]));
  }, []);

  if (error) return <p className="text-sm text-rose-200">{error}</p>;
  if (!metrics) return <p className="text-sm text-mist">Loading evaluation_metrics.json from the API.</p>;

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-lg font-semibold">Model performance</h1>
        <p className="max-w-3xl text-sm text-mist">
          Numbers come from saved evaluations. Memory selection balances temporal and unseen-VM validation. SHAP is not installed.
        </p>
        {metadata ? <p className="mt-1 text-xs text-mist">Version {metadata.model_version || "legacy artifact"} · horizon {metadata.horizon_seconds ?? "unavailable"} seconds · {metadata.dataset}. {metadata.trained_at ? `Trained ${metadata.trained_at}.` : ""}</p> : null}
      </div>
      <div className="grid gap-3 lg:grid-cols-2">
        <CandidateTable title="CPU forecasting" block={metrics.cpu} />
        <CandidateTable title="Memory forecasting" block={metrics.memory} />
      </div>
      {metrics.independent_confirmation ? <section className="rounded-lg border border-line bg-panel p-3" aria-label="Independent model confirmation"><h2 className="text-sm font-medium">Independent confirmation on {metrics.independent_confirmation.confirmation_vm_ids.length} unused VMs</h2><p className="mt-1 text-sm text-mist">Memory MAE: previous model {formatNumber(metrics.independent_confirmation.memory_confirmation.previous_random_forest.mae, 3)} → selected {formatNumber(metrics.independent_confirmation.memory_confirmation.selected.mae, 3)} pp. Persistence {formatNumber(metrics.independent_confirmation.memory_confirmation.persistence.mae, 3)}; rolling mean {formatNumber(metrics.independent_confirmation.memory_confirmation.rolling_mean_6.mae, 3)}.</p><p className="mt-1 text-xs text-mist">Injected-spike F1 {formatNumber(metrics.independent_confirmation.confirmation_spikes.f1, 3)}; smaller raw-telemetry burst F1 {formatNumber(metrics.independent_confirmation.confirmation_raw_bursts.f1, 3)}. These injections do not establish real incident accuracy.</p></section> : null}
      {metrics.anomaly_recall_confirmation ? <section className="rounded-lg border border-line bg-panel p-3" aria-label="Fresh anomaly confirmation"><h2 className="text-sm font-medium">Fresh burst confirmation on {metrics.anomaly_recall_confirmation.fresh_confirmation.vm_ids.length} VMs</h2><p className="mt-1 font-mono text-sm">Recall {formatNumber(metrics.anomaly_recall_confirmation.fresh_confirmation.previous.raw_bursts.recall, 3)} → {formatNumber(metrics.anomaly_recall_confirmation.fresh_confirmation.selected.raw_bursts.recall, 3)} · F1 {formatNumber(metrics.anomaly_recall_confirmation.fresh_confirmation.previous.raw_bursts.f1, 3)} → {formatNumber(metrics.anomaly_recall_confirmation.fresh_confirmation.selected.raw_bursts.f1, 3)}</p><p className="mt-1 text-xs text-mist">The cohort was reserved before selection. Both detectors score identical raw injections and eligible observations. CPU ±30pp and memory ±20pp bursts last three observations; these labels are synthetic.</p></section> : null}
      <div className="grid gap-3 lg:grid-cols-2" aria-label="Model comparison charts">
        {(["cpu", "memory"] as const).map((target) => {
          const block = metrics[target];
          if (!block?.candidates) return null;
          const data = Object.entries(block.candidates).map(([model, scores]) => ({ model: model.replaceAll("_", " "), validation_mae: scores.validation.mae, test_mae: scores.test.mae }));
          return <section key={target} className="min-w-0 rounded-lg border border-line bg-panel p-3"><h2 className="text-sm font-medium">{target.toUpperCase()} model error comparison</h2><p className="text-xs text-mist">Lower MAE is better; selection uses validation.</p><div className="mt-2 h-64" role="img" aria-label={`${target} model validation and test error`}><ResponsiveContainer width="100%" height="100%"><BarChart data={data} layout="vertical" margin={{ left: 8, right: 8 }}><CartesianGrid stroke="#24384c" horizontal={false} /><XAxis type="number" stroke="#8ea4b8" fontSize={11} /><YAxis type="category" dataKey="model" stroke="#8ea4b8" fontSize={10} width={104} /><Tooltip contentStyle={{ background: "#101c2c", border: "1px solid #24384c" }} /><Bar dataKey="validation_mae" name="Validation MAE" fill="#3dd6f5" isAnimationActive={false} /><Bar dataKey="test_mae" name="Test MAE" fill="#9aa7ff" isAnimationActive={false} /></BarChart></ResponsiveContainer></div></section>;
        })}
      </div>
      {plots.length > 0 ? <section className="grid gap-3 lg:grid-cols-2" aria-label="Held-out evaluation plots">{plots.map((plot) => <figure key={plot.url} className="min-w-0 rounded-lg border border-line bg-panel p-3"><figcaption className="mb-2 text-sm">{plot.name.replaceAll("_", " ")}</figcaption><img src={`${API}${plot.url}`} alt={`${plot.name.replaceAll("_", " ")} actual versus predicted held-out evaluation`} className="h-auto w-full rounded" /></figure>)}</section> : <p className="text-xs text-mist">Held-out evaluation plots are unavailable. Train models to generate them; the predictions page can score dataset observations.</p>}
      <section className="grid gap-4 rounded-lg border border-line bg-panel p-3 lg:grid-cols-2">
        <Importance label="Selected CPU importance" values={metrics.cpu?.importance || {}} />
        <Importance label="Selected memory importance" values={metrics.memory?.importance || {}} />
        <Importance label="CPU XGBoost gain (candidate, not necessarily selected)" values={metrics.cpu?.tree_importance?.xgboost || {}} />
        <Importance label="Memory forest impurity importance" values={metrics.memory?.tree_importance?.random_forest || {}} />
      </section>
      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <article className="rounded-lg border border-line bg-panel p-3 text-sm">
          <h2 className="font-medium">Causal resource detector</h2>
          <p className="mt-1 text-mist">Held-out alert rate {formatNumber(metrics.anomaly.held_out_alert_rate * 100, 2)}% after {metrics.anomaly.train_rows} train rows. {metrics.anomaly.note}</p>
        </article>
        <article className="rounded-lg border border-line bg-panel p-3 text-sm">
          <h2 className="font-medium">Synthetic spike test</h2>
          <dl className="mt-1 font-mono"><div>Precision {formatNumber(metrics.synthetic_anomaly_test.precision, 3)}</div><div>Recall {formatNumber(metrics.synthetic_anomaly_test.recall, 3)}</div><div>F1 {formatNumber(metrics.synthetic_anomaly_test.f1, 3)}</div><div>False-positive rate {formatNumber(metrics.synthetic_anomaly_test.false_positive_rate, 3)}</div></dl>
          <p className="text-mist">{metrics.synthetic_anomaly_test.limitation}</p>
        </article>
        <article className="rounded-lg border border-line bg-panel p-3 text-sm">
          <h2 className="font-medium">NAB windows</h2>
          <p className="mt-1 font-mono">Precision {formatNumber(metrics.nab_anomaly_test.macro_precision, 3)} · point recall {formatNumber(metrics.nab_anomaly_test.macro_recall, 3)} · macro F1 {formatNumber(metrics.nab_anomaly_test.macro_f1, 3)} · {metrics.nab_anomaly_test.series_count} series</p>
          {metrics.nab_anomaly_test.events ? <p className="mt-1 font-mono">Event-window recall {formatNumber(metrics.nab_anomaly_test.events.window_recall, 3)}</p> : null}
          <p className="mt-1 text-xs text-mist">{metrics.nab_anomaly_test.primary_evaluation}. The hybrid was designed after inspecting component results; this is a development estimate.</p>
          {metrics.nab_anomaly_test.same_cohort_previous ? <p className="mt-1 text-xs text-mist">Prior configuration recall {formatNumber(metrics.nab_anomaly_test.same_cohort_previous.macro_recall, 3)}, F1 {formatNumber(metrics.nab_anomaly_test.same_cohort_previous.macro_f1, 3)}. Micro false-positive rate {formatNumber((metrics.nab_anomaly_test.same_cohort_previous.micro?.false_positive_rate ?? 0) * 100, 2)}% → {formatNumber((metrics.nab_anomaly_test.micro?.false_positive_rate ?? 0) * 100, 2)}%.</p> : null}
          {metrics.nab_anomaly_test.confirmation ? <p className="mt-1 text-xs text-mist">Synthetic validation on {metrics.nab_anomaly_test.confirmation.series_count} previously inspected series: recall {formatNumber(metrics.nab_anomaly_test.confirmation.macro_recall, 3)}, F1 {formatNumber(metrics.nab_anomaly_test.confirmation.macro_f1, 3)}, false-positive rate {formatNumber((metrics.nab_anomaly_test.confirmation.micro?.false_positive_rate ?? 0) * 100, 2)}%.</p> : null}
          <details className="mt-2 text-xs text-mist"><summary className="cursor-pointer text-foam">Evaluation method</summary><p className="mt-1">{metrics.nab_anomaly_test.protocol}</p></details>
        </article>
        <article className="rounded-lg border border-line bg-panel p-3 text-sm">
          <h2 className="font-medium">Simulator forecaster</h2>
          <p className="mt-1 font-mono">test MAE {formatNumber(metrics.simulator_model.test_metrics.mae, 3)} · RMSE {formatNumber(metrics.simulator_model.test_metrics.rmse, 3)} · R² {formatNumber(metrics.simulator_model.test_metrics.r2, 3)}</p>
          <p className="text-xs text-mist">Train {metrics.simulator_model.train_rows} · test {metrics.simulator_model.test_rows} rows</p>
          <p className="text-mist">{metrics.simulator_model.limitation} Failure classifier trained: {metrics.failure_classifier.trained ? "yes" : "no"}. {metrics.failure_classifier.reason}</p>
        </article>
      </section>
      <section className="rounded-lg border border-amber-300/30 bg-amber-300/5 p-3 text-sm text-mist"><h2 className="font-medium text-foam">Evaluation limits</h2><p className="mt-1">Held-out VM results measure transfer to different machines. Synthetic burst and NAB-window results measure separate anomaly tasks. Simulator models use generated telemetry and are evaluated separately from VM models.</p><p className="mt-2" aria-label="Real incident validation">Real incident accuracy: {metrics.incident_validation?.real_incident_accuracy?.replaceAll("_", " ") || "unverified"}. {metrics.incident_validation?.reason || "Separate reviewed incident and normal windows are required."}</p></section>
    </div>
  );
}
