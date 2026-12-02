# Forecast and anomaly improvement plan

17 November 2026 (Asia/Calcutta).

1. Preserve the previous scores and artifacts for a reproducible comparison.
2. Expand training to 120 VMs spanning the numeric range while excluding fixed evaluation identities. Add memory forecasts that predict local changes, with causal recent-history features, rather than transferring absolute VM memory levels. Select using both temporal validation and grouped, unseen-VM validation inside the development training VMs. Keep the original eight held-out VMs out of fitting and selection.
3. Compare contextual anomaly scores with the original Isolation Forest. Calibrate scores/thresholds on validation data, including explicitly labelled synthetic validation injections. Evaluate the locked detector on distinct temporal test injections, untouched test telemetry, and new held-out VMs. These synthetic labels do not establish real incident accuracy.
4. For NAB, use separate development and evaluation series, choose thresholds without evaluation labels, and report the original detector on the same evaluation slice. Include series without evaluation anomalies so false alarms remain visible. This remains a project protocol, not official NAB scoring.
5. Retrain and reload artifacts, independently recompute the metrics, verify inference and leakage boundaries with tests, and update dashboard descriptions and academic documentation from measured results.

The prior holdout scores have already been inspected in the previous audit. Improvements on those eight VMs are consequently a regression comparison, not a pristine final estimate. Reserve additional, previously unused VMs for an independent final generalization check after selecting the approach.

Completed: expanded to 120 fixed development VMs after identifying range-biased sampling; preserved original 8 holdouts and 12 audits; reserved and evaluated 20 additional VMs; retrained, independently reloaded/recomputed, and updated API/dashboard evidence. Remaining NAB and smaller-burst recall are disclosed in ML_IMPROVEMENT_RESULTS.md.
