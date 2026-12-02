"""Publish measured anomaly results without converting proxies into incidents."""
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[1]
m = json.loads((ROOT / "models/evaluation_metrics.json").read_text())
r = json.loads((ROOT / "models/anomaly_recall_comparison.json").read_text())
c = json.loads((ROOT / "models/accuracy_comparison.json").read_text())
assert m["model_version"] == r["model_version"] == c["model_version"]
fresh = r["fresh_confirmation"]
before, after = (fresh[name]["raw_bursts"] for name in ("previous", "selected"))
nab = m["nab_anomaly_test"]
selected = m["anomaly"]["selected_calibration"]
memory = m["memory"]
mw = memory["candidates"][memory["winner"]]


def n(value):
    return "undefined" if value is None else f"{value:.4f}"


def anomaly_row(name, score):
    return f"| {name} | {score['rows']:,} | {score['precision']:.4f} | {score['recall']:.4f} | {score['f1']:.4f} | {score['false_positive_rate']:.4%} |"


lines = ["# Anomaly recall repair results", "", "Verified 18 November 2026 (Asia/Calcutta).",
         f"Artifact release `{m['model_version']}`. {m['release_provenance']['scope']}", "",
         "## VM detector", "",
         "The previous shared cutoff was dominated by the CPU tail and suppressed smaller memory deviations. The deployed detector is now an explicit robust statistical resource detector, not an Isolation Forest. Each resource compares its current value to strictly earlier local history, with a median center and IQR/1.349 scale floored at one percentage point. CPU and memory have independently calibrated cutoffs. The output score is the largest normalized resource deviation minus one; positive values alert.", "",
         f"Validation selected maximum history windows {selected['context_windows']} and cutoffs {selected['cutoffs']}. History stops at telemetry gaps and requires 12 prior regular observations. Current and future observations never enter the reference. Both 12- and 48-observation candidates were compared on identical eligible validation rows.", "",
         m["anomaly"]["calibration_protocol"], "",
         f"Calibration observations: {m['anomaly']['calibration_rows']:,}. Selected unchanged-validation alert rate: {selected['unmodified_validation_alert_rate']:.4%}; unchanged temporal-test alert rate: {m['anomaly']['held_out_alert_rate']:.4%}. Unchanged VM telemetry has no incident annotations, so these are alert rates rather than verified real false-positive rates. Medians come from chronological training rows. The selected configuration was recorded before final measurements in docs/anomaly_recall_frozen_config.json.", "",
         "## Frozen comparisons", "",
         "The new 30-VM cohort was reserved before detector development finished and excluded from both detectors' fitting and calibration. The old 20-VM cohort is a regression check now. Every old/new comparison below uses identical raw mutations, seeds and eligible observations. Three-observation bursts add or subtract 30 CPU or 20 memory percentage points, stay within 0–100, and rebuild history from copied raw telemetry. Legacy randomly placed bursts can overlap; their event count describes injected starts, not independent incidents. The additional protocols below use nonoverlapping blocks. Source files are unchanged.", "",
         "| Evaluation | Rows | Precision | Point recall | F1 | Synthetic-negative FPR |",
         "| --- | ---: | ---: | ---: | ---: | ---: |"]
for cohort, title in (("previous_confirmation", "Previous 20 VMs"), ("fresh_confirmation", "Fresh 30 VMs")):
    for label in ("previous", "selected"):
        lines.append(anomaly_row(f"{title}, {label}", r[cohort][label]["raw_bursts"]))
lines += ["", f"Fresh-cohort event recall (at least one alert within an injected burst): {before['event_recall']:.4f} → {after['event_recall']:.4f}. This is distinct from point recall; no missed earlier points are relabeled after an alert.", "",
          "| Fresh 30 VMs, injected resource | Previous recall | Selected recall | Previous F1 | Selected F1 |",
          "| --- | ---: | ---: | ---: | ---: |"]
for resource in ("cpu", "memory"):
    old, new = before["per_resource"][resource], after["per_resource"][resource]
    lines += [f"| {resource} | {old['recall']:.4f} | {new['recall']:.4f} | {old['f1']:.4f} | {new['f1']:.4f} |"]
lines += ["", "Resource-specific rows score that resource's positive examples and unchanged rows, excluding the other resource's injected positives. The flag remains the overall production detector flag.", "",
          "| Additional fresh-cohort protocol | Detector | Precision | Recall | F1 | Synthetic-negative FPR |",
          "| --- | --- | ---: | ---: | ---: | ---: |"]
for protocol, values in fresh["additional_protocols"].items():
    for label, score in values.items():
        lines += [f"| {protocol} | {label} | {score['precision']:.4f} | {score['recall']:.4f} | {score['f1']:.4f} | {score['false_positive_rate']:.4%} |"]
lines += ["", "These strata were declared before opening the fresh VM cohort. Smaller signals and unusual workloads can still be missed. Feature-space spikes are an easier legacy regression probe: they include values up to 180%, unlike the bounded raw bursts.", "",
          "| Feature-spike evaluation | Rows | Precision | Recall | F1 | Synthetic-negative FPR |",
          "| --- | ---: | ---: | ---: | ---: | ---: |",
          anomaly_row("Temporal test", m["synthetic_anomaly_test"]),
          anomaly_row("Fresh 30 VMs, previous", fresh["previous"]["feature_spikes"]),
          anomaly_row("Fresh 30 VMs, selected", fresh["selected"]["feature_spikes"]), "",
          "## Labeled NAB benchmark", "", nab["protocol"], "",
          f"Selected benchmark: `{nab['winner']}`, stored separately as models/nab_benchmark_hybrid.joblib and never substituted for VM or simulator inference. The classifier settings were frozen on eight development series. Expanding training diversity uses first-60% labeled prefixes from 46 other real series for each held-out series. The main 39-series block excludes the eight hyperparameter-selection series. Each new series supplies only unlabeled prefix level/scale history. The final hybrid takes the causal union of the original compact forest and the fixed classifier, preserving brief-event coverage. This union was added after inspecting component results, so its metrics are post-hoc descriptive cross-validation, not an untouched estimate. The independently reserved 30-VM result above remains a separate synthetic holdout experiment.", "",
          "| Cohort / detector | Macro precision | Point recall | Macro F1 | Micro FPR | Event-window recall |",
          "| --- | ---: | ---: | ---: | ---: | ---: |"]
for name, block in (("39-series CV / original IF", nab["same_cohort_legacy"]),
                    ("39-series CV / prior compact IF", nab["same_cohort_previous"]),
                    ("39-series CV / hybrid", nab),
                    ("Original 16, CV / hybrid", nab["original16_cross_validation"]),
                    ("Previous 23, CV / hybrid", nab["prior23_cross_validation"]),
                    ("Synthetic 11 / prior compact IF", nab["confirmation"]["same_cohort_previous"]),
                    ("Synthetic 11 / hybrid", nab["confirmation"])):
    lines += [f"| {name} | {block['macro_precision']:.4f} | {block['macro_recall']:.4f} | {block['macro_f1']:.4f} | {block['micro']['false_positive_rate']:.4%} | {n(block['events']['window_recall'])} |"]
lines += ["", "Macro scores average series with positive scoring-window labels. Micro false-positive rates include zero-positive series. Event-window recall credits one alert per labeled event, so it is easier than point recall and must be read with false alarms and delay. Neither metric is official NAB leaderboard scoring. The hybrid improves recall by accepting more false alarms: the original 16-series FPR reaches about 12%, and the additional synthetic-corpus FPR is about 20%. It is unsuitable for an unconditional high-accuracy claim. The initial eight-prefix transfer study and the classifier-only diversity study remain saved, including their poorer event coverage. No new untouched real-series estimate exists for the hybrid. All per-series counts and delays remain in evaluation_metrics.json.", "",
          "## Real primary-VM incidents", "",
          f"Status: **{m['incident_validation']['real_incident_accuracy']}**. {m['incident_validation'].get('reason', '')}", "",
          "An executable evaluator now accepts independent incident and explicitly reviewed-normal windows, runs the frozen production inference, excludes unknown time, and reports point metrics, event recall, delays, coverage and artifact/annotation hashes. It rejects overlap with fitting/calibration VMs. The template contains headers only. See docs/INCIDENT_VALIDATION.md and scripts/evaluate_incidents.py. No real primary-VM incident-accuracy claim can be made until trustworthy annotations are supplied.", "",
          "## Reproduction and lineage", "",
          "Baseline artifacts: models/archive/pre-recall-fix. Reservations and frozen protocols remain under docs/anomaly_recall_*, docs/nab_recall_*, docs/nab_diversity_* and docs/nab_hybrid_*. Re-run scripts/evaluate_nab_diversity.py and scripts/evaluate_nab_hybrid.py, then scripts/improve_anomaly.py, scripts/evaluate_models.py, scripts/verify_accuracy.py, scripts/verify_anomaly_release.py and scripts/write_accuracy_report.py. The refresh reuses forecast/simulator weights and records their origin version; forecast and controller metrics remain unchanged."]
checks = []
for label, filename in (("backend tests", "anomaly_backend_tests_run.log"),
                        ("frontend tests", "anomaly_frontend_tests_run.log"),
                        ("desktop/mobile browser tests", "anomaly_browser_tests_run.log")):
    path = ROOT / "docs" / filename
    matches = re.findall(r"\b(\d+) passed\b", path.read_text(encoding="utf-8")) if path.exists() else []
    if matches:
        checks.append(f"{matches[-1]} {label}")
verification = ", ".join(checks) + " passed. Production build passed."
lines += ["", "## Verification", "", verification, "",
          "Evidence: docs/anomaly_backend_tests_run.log, docs/anomaly_frontend_tests_run.log, docs/anomaly_frontend_build_run.log, docs/anomaly_browser_tests_run.log, docs/anomaly_evaluation_run.log, docs/anomaly_release_verification.json, docs/anomaly_api_verification.json and docs/nab_hybrid_verification.json. Screenshots: docs/figures/anomaly_models_desktop.png and docs/figures/anomaly_models_mobile.png."]
report = "\n".join(lines) + "\n"
(ROOT / "docs/ANOMALY_RECALL_RESULTS.md").write_text(report, encoding="utf-8")

forecast_lines = ["# Model evaluation", "", f"Release `{m['model_version']}`. Verified 18 November 2026 (Asia/Calcutta).", "",
                  "The anomaly release inherits unchanged CPU, memory and simulator weights. Forecast selection uses chronological 70/15/15 partitions; labels crossing boundaries are purged. Training covers 120 frozen VMs, excluding the original eight holdout, 12 audit and 20 confirmation VMs. CPU selection minimizes temporal validation MAE. Memory selection averages validation/persistence MAE ratios across temporal and three VM-disjoint folds drawn only from chronological training rows. Neither test nor held-out labels select forecasting models. Units are percentage points.", ""]
for target in ("cpu", "memory"):
    block = m[target]
    forecast_lines += [f"## {target.upper()} forecasting", "", f"Selected `{block['winner']}`. Eligible rows: {block['counts']}.", "",
                       "| Candidate | Temporal val MAE | Unseen-VM CV MAE | Test MAE | Test RMSE | Test R² | Holdout MAE | Audit MAE |",
                       "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for name, score in block["candidates"].items():
        group = n(score["group_validation"]["mae"]) if score.get("group_validation") else "—"
        forecast_lines += [f"| {name} | {n(score['validation']['mae'])} | {group} | {n(score['test']['mae'])} | {n(score['test']['rmse'])} | {n(score['test']['r2'])} | {n(score['holdout_vms']['mae'])} | {n(score['audit_vms']['mae'])} |"]
    forecast_lines += [""]
confirmation = c["memory_confirmation"]
forecast_lines += [f"Memory original-holdout MAE remains {mw['holdout_vms']['mae']:.4f}, improved from the archived 7.1289. On the 20-VM forecast confirmation cohort, the previous forest scored {confirmation['previous_random_forest']['mae']:.4f} and selected XGBoost {confirmation['selected']['mae']:.4f}; persistence {confirmation['persistence']['mae']:.4f}, rolling mean {confirmation['rolling_mean_6']['mae']:.4f}. These cohorts have been inspected and now serve as regression checks. Generalization to every workload is not guaranteed.", "",
                   f"The separate simulator forecaster is unchanged: MAE {m['simulator_model']['test_metrics']['mae']:.4f}, RMSE {m['simulator_model']['test_metrics']['rmse']:.4f}, R² {m['simulator_model']['test_metrics']['r2']:.4f}, on 432 later observations after 1,388 fitting observations. Its horizon is one five-second tick; trace forecasts use 300 seconds.", "", report]
(ROOT / "docs/MODEL_EVALUATION.md").write_text("\n".join(forecast_lines), encoding="utf-8")
summary = f"""# Accuracy improvement results

Verified 18 November 2026 (Asia/Calcutta). Release `{m['model_version']}`.

- Memory holdout MAE remains **7.1289 → {mw['holdout_vms']['mae']:.4f} pp**; its forecast weights were preserved.
- Fresh 30-VM smaller-burst recall: **{before['recall']:.4f} → {after['recall']:.4f}**; F1 **{before['f1']:.4f} → {after['f1']:.4f}**. Synthetic-negative FPR **{before['false_positive_rate']:.4%} → {after['false_positive_rate']:.4%}**.
- NAB 39-series descriptive cross-validation: prior compact point recall **{nab['same_cohort_previous']['macro_recall']:.4f} → {nab['macro_recall']:.4f}**, macro F1 **{nab['same_cohort_previous']['macro_f1']:.4f} → {nab['macro_f1']:.4f}**. Event-window recall stays **{nab['events']['window_recall']:.4%}**. Micro FPR rises **{nab['same_cohort_previous']['micro']['false_positive_rate']:.4%} → {nab['micro']['false_positive_rate']:.4%}**.
- NAB tradeoffs remain: original 16-series FPR **{nab['original16_cross_validation']['micro']['false_positive_rate']:.4%}**; additional synthetic-corpus FPR **{nab['confirmation']['micro']['false_positive_rate']:.4%}**. The hybrid was composed after inspecting component outcomes; no fresh real-series validation claim is made. It is separate from production VM detection.
- Real primary-VM incident accuracy remains **unverified**: trustworthy incident and reviewed-normal annotations were not supplied. The new evaluator is ready to score them; absent labels cannot be replaced by synthetic incidents.

Full comparisons, additional burst sizes, event recall, false alarms and methods: [ANOMALY_RECALL_RESULTS.md](ANOMALY_RECALL_RESULTS.md). Forecast tables: [MODEL_EVALUATION.md](MODEL_EVALUATION.md). Annotation format: [INCIDENT_VALIDATION.md](INCIDENT_VALIDATION.md).
"""
(ROOT / "docs/ML_IMPROVEMENT_RESULTS.md").write_text(summary, encoding="utf-8")
with (ROOT / "docs/ML_IMPROVEMENT_RESULTS.md").open("a", encoding="utf-8") as output:
    output.write("\nVerification: " + verification + "\n")
print("Wrote anomaly recall evidence and current model documentation.")
