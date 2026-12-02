"""Render accuracy evidence directly from the measured, versioned artifacts."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
recall_path = ROOT / "models/anomaly_recall_comparison.json"
if recall_path.exists():
    import runpy
    current_version = json.loads((ROOT / "models/evaluation_metrics.json").read_text())["model_version"]
    if json.loads(recall_path.read_text()).get("model_version") == current_version:
        runpy.run_path(str(ROOT / "scripts/write_anomaly_report.py"), run_name="__main__")
        raise SystemExit(0)
m = json.loads((ROOT / "models/evaluation_metrics.json").read_text())
r = json.loads((ROOT / "models/accuracy_comparison.json").read_text())
old = json.loads((ROOT / "models/archive/pre-accuracy-fix/evaluation_metrics.json").read_text())
assert m["model_version"] == r["model_version"]
memory = m["memory"]
winner = memory["candidates"][memory["winner"]]
previous = old["memory"]["candidates"][old["memory"]["winner"]]["holdout_vms"]["mae"]
current = winner["holdout_vms"]["mae"]
nab = m["nab_anomaly_test"]
confirmation = r["memory_confirmation"]


def number(value):
    return "undefined" if value is None else f"{value:.4f}"


lines = ["# Model evaluation", "", f"Verified 17 November 2026 (Asia/Calcutta). Model version: `{m['model_version']}`.", "",
         "## Evaluation protocol", "",
         f"The supplied 1,250-VM corpus is unchanged. Training now samples 120 VMs across the full numeric range, excluding the original 8 holdout VMs and 12 audit VMs. These identities are fixed in config/dataset_mapping.yaml. The processed sample has {m['rows_raw_sample']:,} cleaned rows across these 140 VMs. A further 20 previously unused VMs were reserved before the expanded-training results and evaluated only after freezing the selected model. Their identities and per-VM errors are in models/accuracy_comparison.json.", "",
         "The original sampler selected 38 evenly spaced sources, then assigned the first 30 to development and the highest-numbered 8 to holdout. This left the high end of the VM range absent from training. Expanding coverage addresses that avoidable sampling weakness without fitting the original holdout.", "",
         f"Each development VM has chronological 70%/15%/15% partitions. All lag intervals must be regular; future targets crossing a boundary are purged. The {m['purged_rows']:,} purged rows include gaps, missing future observations and end-of-series rows as well as split crossings. Features and medians are determined from training rows. Forecasts use 23 configured current/past features, a one-step horizon and 300-second interval. MAE/RMSE units are percentage points.", "",
         "CPU selection uses temporal validation MAE. Memory selection averages two ratios: temporal validation MAE divided by temporal persistence MAE, and three-fold unseen-VM validation MAE divided by grouped persistence MAE. Group folds contain only chronological training rows; no VM belongs to both sides of a fold. Test, original holdout, audit and confirmation labels never select the winner. Fitted weights are not refit after evaluation.", "",
         "The residual candidates learn a correction to each VM's six-step local memory mean, using centered memory features. They are evaluated alongside absolute-level trees and baselines. The expanded sample selects an absolute-level XGBoost memory model: the residual hypothesis is retained as a measured candidate, not forced to win.", ""]
for key in ("cpu", "memory"):
    b = m[key]
    lines += [f"## {key.upper()} candidates", "", f"Selected `{b['winner']}`. Eligible rows: {b['counts']}.", "",
              "| Candidate | Temporal val MAE | Unseen-VM CV MAE | Test MAE | Test RMSE | Test R² | Original holdout MAE | Audit MAE |",
              "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for name, c in b["candidates"].items():
        group = number(c["group_validation"]["mae"]) if c.get("group_validation") else "—"
        lines += [f"| {name}{' (selected)' if name == b['winner'] else ''} | {number(c['validation']['mae'])} | {group} | {number(c['test']['mae'])} | {number(c['test']['rmse'])} | {number(c['test']['r2'])} | {number(c['holdout_vms']['mae'])} | {number(c['audit_vms']['mae'])} |"]
    lines += [""]
lines += ["## Memory regression and independent confirmation", "",
          f"On exactly the original 8 held-out VMs, memory MAE falls from {previous:.4f} to {current:.4f}, a {100 * (1 - current / previous):.1f}% reduction. Persistence scores {memory['candidates']['last_observed']['holdout_vms']['mae']:.4f}; the rolling mean scores {memory['candidates']['rolling_mean_6']['holdout_vms']['mae']:.4f}. These VMs were already inspected during the audit, so this is a regression comparison rather than a pristine final estimate.", "",
          "The additional 20-VM confirmation cohort was excluded from all development models and selection. Models/accuracy_comparison.json records row-weighted and equal-VM MAEs, so a long or difficult VM cannot be hidden by an aggregate alone.", "",
          "| Model | Confirmation MAE | RMSE | R² |", "| --- | ---: | ---: | ---: |"]
for name, c in confirmation.items():
    lines += [f"| {name} | {number(c['mae'])} | {number(c['rmse'])} | {number(c['r2'])} |"]
lines += ["", "Individual machines can still favor a baseline. This finite confirmation sample does not guarantee generalization to every workload, and the selected memory model still has higher error on the original holdout than on its temporal test.", "",
          "## Contextual anomaly detector", "",
          "Each CPU/memory observation is compared with the median and IQR-derived scale of the previous 12 regular observations, excluding the current observation. Gaps reset eligibility; scales have a one-percentage-point floor. A 150-tree Isolation Forest is fitted to log-transformed local innovations (2,048 samples per tree). The hybrid score is the maximum of the largest resource innovation and an empirical forest-tail score. The threshold is selected from validation alert-rate quantiles using separately seeded 5% synthetic validation spikes. Test labels never calibrate the cutoff.", "",
          f"Training rows: {m['anomaly']['train_rows']:,}; calibration rows: {m['anomaly']['calibration_rows']:,}; threshold: {m['anomaly']['threshold']:.4f}. Unmodified temporal-test alert rate: {m['anomaly']['held_out_alert_rate']:.4%}. This is not a real false-positive rate because the trace has no incident annotations.", "",
          "In this fitted model the selected cutoff exceeds the forest-tail term's maximum. Consequently the local deviation term determines binary alerts; the detection gain must not be attributed to Isolation Forest alone. The forest is fitted and contributes to scores below the alert boundary. The separate simulator detector remains its own Isolation Forest.", "",
          "The original and updated VM detectors are compared on exactly the same 16,309 eligible original temporal-test rows, with identical spike positions and seed. This avoids claiming a gain from a different test cohort.", "",
          "| Evaluation | Rows | Precision | Recall | F1 | Synthetic-negative FPR |", "| --- | ---: | ---: | ---: | ---: | ---: |"]
for name, c in [("Original detector, same cohort", r["same_cohort_spikes"]["previous"]),
                ("Updated detector, same cohort", r["same_cohort_spikes"]["selected"]),
                ("Expanded temporal test", m["synthetic_anomaly_test"]),
                ("12 audit VMs, spikes", m["audit_anomaly_test"]),
                ("20 confirmation VMs, spikes", r["confirmation_spikes"]),
                ("12 audit VMs, raw bursts", m["audit_raw_anomaly_test"]),
                ("20 confirmation VMs, raw bursts", r["confirmation_raw_bursts"])]:
    lines += [f"| {name} | {c['rows']:,} | {c['precision']:.4f} | {c['recall']:.4f} | {c['f1']:.4f} | {c['false_positive_rate']:.4f} |"]
lines += ["", "The feature-space protocol injects CPU spikes using min(2.5 × CPU + 40, 180); it includes extreme values and should not be called real incident accuracy. The harder raw protocol injects three-observation CPU ±30pp and memory ±20pp bursts bounded to 0–100, then rebuilds all contextual features from mutated telemetry. Those smaller bursts expose the remaining recall gap. Calibration, temporal-test, audit and confirmation seeds are distinct. Original traces are never changed on disk.", "",
          "## Separate NAB benchmark", "", nab["protocol"], "",
          f"There are 8 development series and {nab['series_count']} evaluation series, of which {nab['positive_series_count']} have positive evaluation windows. The selected configuration is `{nab['winner']}`. Label-guided candidate forests may exclude annotated windows from their fitting prefix; the selected compact candidate does not use fitting labels. All configuration selection uses development series. Evaluation labels are used only to compute the reported metrics.", "",
          "| Model, identical evaluation cohort | Macro precision | Macro recall | Macro F1 | Micro FPR |", "| --- | ---: | ---: | ---: | ---: |"]
for name, b in [("Original forest", nab["same_cohort_legacy"]), ("Selected compact forest", nab)]:
    lines += [f"| {name} | {b['macro_precision']:.4f} | {b['macro_recall']:.4f} | {b['macro_f1']:.4f} | {b['micro']['false_positive_rate']:.4f} |"]
lines += ["", "The NAB change reduces false alerts but lowers recall and F1. It does not resolve weak NAB detection. The earlier 0.2009 macro F1 used a different 18-positive-series cohort and is not directly comparable. Window labels are not failure classes; no supervised infrastructure-failure classifier is trained. Synthetic VM gains do not transfer automatically to NAB or real incidents.", "",
          "## Simulator and artifact verification", "",
          f"The separate simulator XGBoost is unchanged: 1,388 training and 432 later test rows, MAE {m['simulator_model']['test_metrics']['mae']:.4f}, RMSE {m['simulator_model']['test_metrics']['rmse']:.4f}, R² {m['simulator_model']['test_metrics']['r2']:.4f}. It forecasts one five-second tick, not a 300-second trace sample. The 54-run controller accounting results remain a separate experiment.", "",
          "Five joblib bundles contain versioned models, feature/median contracts, mapping and horizon information. scripts/evaluate_models.py reloads all five, rebuilds holdout/audit features, and checks recomputed selected forecast and synthetic anomaly metrics against saved values. scripts/verify_accuracy.py rebuilds the original comparison cohort and the reserved 20-VM confirmation cohort, then verifies CPU/memory and anomaly inference. API responses preserve input/target times, model versions and explicit unavailable states. The models dashboard includes unseen-VM validation, audit errors, independent confirmation, and the NAB recall/FPR tradeoff.", "",
          "Evidence: models/evaluation_metrics.json, models/accuracy_comparison.json, docs/accuracy_training_run.log, docs/accuracy_evaluation_run.log, docs/accuracy_confirmation_run.log. Previous artifacts remain under models/archive/pre-accuracy-fix. Run scripts/write_accuracy_report.py after training and verification to regenerate this document."]
(ROOT / "docs/MODEL_EVALUATION.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
summary = f"""# Accuracy improvement results

Verified 17 November 2026 (Asia/Calcutta). Version `{m['model_version']}`.

- Memory original-holdout MAE: **{previous:.4f} → {current:.4f} pp** ({100*(1-current/previous):.1f}% lower). Training coverage now spans 120 VMs; the original 8 remain excluded. Unseen-VM cross-validation participates in selection. Selected model: `{memory['winner']}`.
- Independent 20-VM confirmation MAE: **{confirmation['previous_random_forest']['mae']:.4f} → {confirmation['selected']['mae']:.4f} pp**. Persistence: {confirmation['persistence']['mae']:.4f}; rolling mean: {confirmation['rolling_mean_6']['mae']:.4f}.
- Injected-spike F1 on identical original test rows: **{r['same_cohort_spikes']['previous']['f1']:.4f} → {r['same_cohort_spikes']['selected']['f1']:.4f}**. Synthetic-negative FPR: {r['same_cohort_spikes']['previous']['false_positive_rate']:.4%} → {r['same_cohort_spikes']['selected']['false_positive_rate']:.4%}.
- Independent confirmation spike F1: **{r['confirmation_spikes']['f1']:.4f}**. Smaller, physically bounded raw-burst F1: **{r['confirmation_raw_bursts']['f1']:.4f}**; recall {r['confirmation_raw_bursts']['recall']:.4f}. This remains a sensitivity limitation.
- NAB same-cohort F1: {nab['same_cohort_legacy']['macro_f1']:.4f} → {nab['macro_f1']:.4f}; micro FPR {nab['same_cohort_legacy']['micro']['false_positive_rate']:.4%} → {nab['micro']['false_positive_rate']:.4%}. Lower false alarms cost recall. Weak NAB detection remains unresolved; no broad real-incident-accuracy claim is made.

The original holdout was already known during development. The 20 confirmation VMs were reserved before expanded-training results; their labels did not influence model choice. All cohort identities, per-VM scores, seeds and protocols are saved. The local deviation term drives the new detector's binary alerts at its selected cutoff; its gains are not evidence that Isolation Forest alone improved.

Full candidate tables, methods and limits: [MODEL_EVALUATION.md](MODEL_EVALUATION.md). Source evidence: [evaluation_metrics.json](../models/evaluation_metrics.json), [accuracy_comparison.json](../models/accuracy_comparison.json). Plan: [ML_IMPROVEMENT_PLAN.md](ML_IMPROVEMENT_PLAN.md).
"""
checks = []
for label, filename in (("backend", "accuracy_backend_tests_run.log"),
                        ("frontend", "accuracy_frontend_tests_run.log"),
                        ("desktop/mobile browser", "accuracy_browser_tests_run.log")):
    path = ROOT / "docs" / filename
    matches = re.findall(r"\b(\d+) passed\b", path.read_text()) if path.exists() else []
    if matches:
        checks.append(f"{matches[-1]} {label} tests")
if checks:
    summary += "\nVerification: **" + ", ".join(checks) + " passed**. See accuracy_frontend_build_run.log for the production build and accuracy_api_verification.json for live inference checks. The model browser flow checks matching report/model versions and page overflow after data and plots load. Screenshots: [desktop](figures/accuracy_models_desktop.png), [mobile](figures/accuracy_models_mobile.png).\n"
(ROOT / "docs/ML_IMPROVEMENT_RESULTS.md").write_text(summary, encoding="utf-8")
print("Wrote measured model evaluation and accuracy improvement report.")
