# Accuracy improvement results

Verified 18 November 2026 (Asia/Calcutta). Release `cloudpilot-20261117T192436443259Z`.

- Memory holdout MAE remains **7.1289 → 3.0496 pp**; its forecast weights were preserved.
- Fresh 30-VM smaller-burst recall: **0.4072 → 0.7762**; F1 **0.5391 → 0.7349**. Synthetic-negative FPR **0.3146% → 1.0213%**.
- NAB 39-series descriptive cross-validation: prior compact point recall **0.0840 → 0.2404**, macro F1 **0.1105 → 0.2276**. Event-window recall stays **94.8718%**. Micro FPR rises **2.1017% → 5.9591%**.
- NAB tradeoffs remain: original 16-series FPR **11.9625%**; additional synthetic-corpus FPR **19.7493%**. The hybrid was composed after inspecting component outcomes; no fresh real-series validation claim is made. It is separate from production VM detection.
- Real primary-VM incident accuracy remains **unverified**: trustworthy incident and reviewed-normal annotations were not supplied. The new evaluator is ready to score them; absent labels cannot be replaced by synthetic incidents.

Full comparisons, additional burst sizes, event recall, false alarms and methods: [ANOMALY_RECALL_RESULTS.md](ANOMALY_RECALL_RESULTS.md). Forecast tables: [MODEL_EVALUATION.md](MODEL_EVALUATION.md). Annotation format: [INCIDENT_VALIDATION.md](INCIDENT_VALIDATION.md).

Verification: 115 backend tests, 4 frontend tests, 10 desktop/mobile browser tests passed. Production build passed.
