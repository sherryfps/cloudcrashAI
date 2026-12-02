# Model evaluation

Release `cloudpilot-20261117T192436443259Z`. Verified 18 November 2026 (Asia/Calcutta).

The anomaly release inherits unchanged CPU, memory and simulator weights. Forecast selection uses chronological 70/15/15 partitions; labels crossing boundaries are purged. Training covers 120 frozen VMs, excluding the original eight holdout, 12 audit and 20 confirmation VMs. CPU selection minimizes temporal validation MAE. Memory selection averages validation/persistence MAE ratios across temporal and three VM-disjoint folds drawn only from chronological training rows. Neither test nor held-out labels select forecasting models. Units are percentage points.

## CPU forecasting

Selected `random_forest`. Eligible rows: {'train': 361243, 'validation': 73434, 'test': 73752, 'holdout_vms': 33208, 'audit_vms': 43406}.

| Candidate | Temporal val MAE | Unseen-VM CV MAE | Test MAE | Test RMSE | Test R² | Holdout MAE | Audit MAE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| last_observed | 0.6816 | — | 0.7485 | 4.3140 | 0.9374 | 0.1861 | 0.5037 |
| rolling_mean_6 | 1.1064 | — | 1.2109 | 6.4671 | 0.8594 | 0.1449 | 0.9669 |
| random_forest | 0.6685 | — | 0.7270 | 3.5845 | 0.9568 | 0.1726 | 0.5213 |
| xgboost | 0.6864 | — | 0.7347 | 3.4192 | 0.9607 | 0.3074 | 0.5160 |

## MEMORY forecasting

Selected `xgboost`. Eligible rows: {'train': 361236, 'validation': 73432, 'test': 73752, 'holdout_vms': 33208, 'audit_vms': 43405}.

| Candidate | Temporal val MAE | Unseen-VM CV MAE | Test MAE | Test RMSE | Test R² | Holdout MAE | Audit MAE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| last_observed | 2.7958 | 2.7463 | 2.7536 | 5.6349 | 0.7975 | 5.5050 | 3.5037 |
| rolling_mean_6 | 2.4266 | 2.4551 | 2.4057 | 4.9891 | 0.8413 | 3.9418 | 3.1073 |
| random_forest | 1.7728 | 2.1118 | 1.7608 | 3.4881 | 0.9224 | 3.0885 | 2.2448 |
| xgboost | 1.7661 | 2.0523 | 1.7573 | 3.4071 | 0.9260 | 3.0496 | 2.2437 |
| residual_random_forest | 2.1321 | 2.2034 | 2.1263 | 4.2644 | 0.8840 | 3.4925 | 2.7526 |
| residual_xgboost | 2.1531 | 2.2215 | 2.1551 | 4.4001 | 0.8765 | 3.5127 | 2.7792 |

Memory original-holdout MAE remains 3.0496, improved from the archived 7.1289. On the 20-VM forecast confirmation cohort, the previous forest scored 2.7593 and selected XGBoost 2.2136; persistence 2.3737, rolling mean 2.3236. These cohorts have been inspected and now serve as regression checks. Generalization to every workload is not guaranteed.

The separate simulator forecaster is unchanged: MAE 3.9998, RMSE 5.0056, R² 0.7946, on 432 later observations after 1,388 fitting observations. Its horizon is one five-second tick; trace forecasts use 300 seconds.

# Anomaly recall repair results

Verified 18 November 2026 (Asia/Calcutta).
Artifact release `cloudpilot-20261117T192436443259Z`. Anomaly detector and benchmark refreshed; forecasting and simulator weights reused unchanged.

## VM detector

The previous shared cutoff was dominated by the CPU tail and suppressed smaller memory deviations. The deployed detector is now an explicit robust statistical resource detector, not an Isolation Forest. Each resource compares its current value to strictly earlier local history, with a median center and IQR/1.349 scale floored at one percentage point. CPU and memory have independently calibrated cutoffs. The output score is the largest normalized resource deviation minus one; positive values alert.

Validation selected maximum history windows {'cpu': 12, 'mem': 48} and cutoffs {'cpu': 13.491666666666669, 'mem': 10.633323192596437}. History stops at telemetry gaps and requires 12 prior regular observations. Current and future observations never enter the reference. Both 12- and 48-observation candidates were compared on identical eligible validation rows.

Mean of CPU/memory macro F1 for each validation-only raw burst protocol: CPU/memory 15/10 pp (1 step), 30/20 pp (3 steps), 45/30 pp (6 steps), plus aggregate F1 for feature spikes. Per-resource 12/48-step causal context and resource-tail allocation selected with <=1% unmodified validation alerts on identical eligible rows. Robust cutoffs have a floor of 3; context is rebuilt from copied raw telemetry. Evaluation observations and labels never select the cutoffs.

Calibration observations: 73,422. Selected unchanged-validation alert rate: 0.8689%; unchanged temporal-test alert rate: 1.0062%. Unchanged VM telemetry has no incident annotations, so these are alert rates rather than verified real false-positive rates. Medians come from chronological training rows. The selected configuration was recorded before final measurements in docs/anomaly_recall_frozen_config.json.

## Frozen comparisons

The new 30-VM cohort was reserved before detector development finished and excluded from both detectors' fitting and calibration. The old 20-VM cohort is a regression check now. Every old/new comparison below uses identical raw mutations, seeds and eligible observations. Three-observation bursts add or subtract 30 CPU or 20 memory percentage points, stay within 0–100, and rebuild history from copied raw telemetry. Legacy randomly placed bursts can overlap; their event count describes injected starts, not independent incidents. The additional protocols below use nonoverlapping blocks. Source files are unchanged.

| Evaluation | Rows | Precision | Point recall | F1 | Synthetic-negative FPR |
| --- | ---: | ---: | ---: | ---: | ---: |
| Previous 20 VMs, previous | 94,921 | 0.7348 | 0.4296 | 0.5422 | 0.4823% |
| Previous 20 VMs, selected | 94,921 | 0.6332 | 0.7489 | 0.6862 | 1.3491% |
| Fresh 30 VMs, previous | 127,423 | 0.7973 | 0.4072 | 0.5391 | 0.3146% |
| Fresh 30 VMs, selected | 127,423 | 0.6978 | 0.7762 | 0.7349 | 1.0213% |

Fresh-cohort event recall (at least one alert within an injected burst): 0.4434 → 0.8123. This is distinct from point recall; no missed earlier points are relabeled after an alert.

| Fresh 30 VMs, injected resource | Previous recall | Selected recall | Previous F1 | Selected F1 |
| --- | ---: | ---: | ---: | ---: |
| cpu | 0.8069 | 0.8537 | 0.8014 | 0.6761 |
| memory | 0.0148 | 0.7018 | 0.0242 | 0.5929 |

Resource-specific rows score that resource's positive examples and unchanged rows, excluding the other resource's injected positives. The flag remains the overall production detector flag.

| Additional fresh-cohort protocol | Detector | Precision | Recall | F1 | Synthetic-negative FPR |
| --- | --- | ---: | ---: | ---: | ---: |
| cpu15_memory10_duration1 | previous | 0.0139 | 0.0048 | 0.0071 | 0.3384% |
| cpu15_memory10_duration1 | selected | 0.3279 | 0.5159 | 0.4010 | 1.0526% |
| cpu25_memory15_duration2 | previous | 0.0262 | 0.0044 | 0.0075 | 0.3274% |
| cpu25_memory15_duration2 | selected | 0.6016 | 0.7803 | 0.6794 | 1.0391% |
| cpu45_memory30_duration6 | previous | 0.8553 | 0.3077 | 0.4525 | 0.3261% |
| cpu45_memory30_duration6 | selected | 0.7833 | 0.5768 | 0.6644 | 0.9999% |

These strata were declared before opening the fresh VM cohort. Smaller signals and unusual workloads can still be missed. Feature-space spikes are an easier legacy regression probe: they include values up to 180%, unlike the bounded raw bursts.

| Feature-spike evaluation | Rows | Precision | Recall | F1 | Synthetic-negative FPR |
| --- | ---: | ---: | ---: | ---: | ---: |
| Temporal test | 73,745 | 0.8330 | 0.9607 | 0.8923 | 1.0134% |
| Fresh 30 VMs, previous | 127,423 | 0.9355 | 0.9203 | 0.9278 | 0.3337% |
| Fresh 30 VMs, selected | 127,423 | 0.8255 | 0.9502 | 0.8835 | 1.0574% |

## Labeled NAB benchmark

Alert iff original prefix compact_IF1% OR fixed cross-series HGB(probability>.65 with24-observation causal persistence) alerts. No back-filling or threshold search. Post-hoc development cross-validation after inspecting component complementarity; no fresh-holdout or real-incident-accuracy claim. The39-series primary CV block excludes the8 original hyperparameter-selection series; each supervised scoring series was wholly excluded from that fold's fitting. Only other-series first60% window labels fit HGB. Pooled47 includes development selection bias. Artificial11 scores are synthetic development validation. False-positive rates, event-window recall and causal delays are reported alongside unadjusted point metrics. Not official NAB scoring.

Selected benchmark: `causal_union_compact_if_0.01_fixed_hgb_15_1_0.65_24`, stored separately as models/nab_benchmark_hybrid.joblib and never substituted for VM or simulator inference. The classifier settings were frozen on eight development series. Expanding training diversity uses first-60% labeled prefixes from 46 other real series for each held-out series. The main 39-series block excludes the eight hyperparameter-selection series. Each new series supplies only unlabeled prefix level/scale history. The final hybrid takes the causal union of the original compact forest and the fixed classifier, preserving brief-event coverage. This union was added after inspecting component results, so its metrics are post-hoc descriptive cross-validation, not an untouched estimate. The independently reserved 30-VM result above remains a separate synthetic holdout experiment.

| Cohort / detector | Macro precision | Point recall | Macro F1 | Micro FPR | Event-window recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| 39-series CV / original IF | 0.3622 | 0.1844 | 0.1892 | 5.3062% | 0.9487 |
| 39-series CV / prior compact IF | 0.3918 | 0.0840 | 0.1105 | 2.1017% | 0.9487 |
| 39-series CV / hybrid | 0.4113 | 0.2404 | 0.2276 | 5.9591% | 0.9487 |
| Original 16, CV / hybrid | 0.3118 | 0.2197 | 0.1677 | 11.9625% | 0.8571 |
| Previous 23, CV / hybrid | 0.4776 | 0.2542 | 0.2676 | 3.2456% | 1.0000 |
| Synthetic 11 / prior compact IF | 0.3930 | 0.0422 | 0.0749 | 0.8208% | 1.0000 |
| Synthetic 11 / hybrid | 0.2982 | 0.2814 | 0.2848 | 19.7493% | 1.0000 |

Macro scores average series with positive scoring-window labels. Micro false-positive rates include zero-positive series. Event-window recall credits one alert per labeled event, so it is easier than point recall and must be read with false alarms and delay. Neither metric is official NAB leaderboard scoring. The hybrid improves recall by accepting more false alarms: the original 16-series FPR reaches about 12%, and the additional synthetic-corpus FPR is about 20%. It is unsuitable for an unconditional high-accuracy claim. The initial eight-prefix transfer study and the classifier-only diversity study remain saved, including their poorer event coverage. No new untouched real-series estimate exists for the hybrid. All per-series counts and delays remain in evaluation_metrics.json.

## Real primary-VM incidents

Status: **unverified**. Primary VM incident annotations are not supplied.

An executable evaluator now accepts independent incident and explicitly reviewed-normal windows, runs the frozen production inference, excludes unknown time, and reports point metrics, event recall, delays, coverage and artifact/annotation hashes. It rejects overlap with fitting/calibration VMs. The template contains headers only. See docs/INCIDENT_VALIDATION.md and scripts/evaluate_incidents.py. No real primary-VM incident-accuracy claim can be made until trustworthy annotations are supplied.

## Reproduction and lineage

Baseline artifacts: models/archive/pre-recall-fix. Reservations and frozen protocols remain under docs/anomaly_recall_*, docs/nab_recall_*, docs/nab_diversity_* and docs/nab_hybrid_*. Re-run scripts/evaluate_nab_diversity.py and scripts/evaluate_nab_hybrid.py, then scripts/improve_anomaly.py, scripts/evaluate_models.py, scripts/verify_accuracy.py, scripts/verify_anomaly_release.py and scripts/write_accuracy_report.py. The refresh reuses forecast/simulator weights and records their origin version; forecast and controller metrics remain unchanged.

## Verification

115 backend tests, 4 frontend tests, 10 desktop/mobile browser tests passed. Production build passed.

Evidence: docs/anomaly_backend_tests_run.log, docs/anomaly_frontend_tests_run.log, docs/anomaly_frontend_build_run.log, docs/anomaly_browser_tests_run.log, docs/anomaly_evaluation_run.log, docs/anomaly_release_verification.json, docs/anomaly_api_verification.json and docs/nab_hybrid_verification.json. Screenshots: docs/figures/anomaly_models_desktop.png and docs/figures/anomaly_models_mobile.png.
