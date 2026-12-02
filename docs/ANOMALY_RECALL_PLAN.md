# Anomaly recall repair plan

Started 18 November 2026 (Asia/Calcutta).

1. Preserve the current artifacts and measurements as the comparison baseline. Keep CPU, memory and simulator weights unchanged.
2. Calibrate a resource-aware VM detector on the existing 120 training VMs only. Use raw, bounded, varied-size/duration CPU and memory bursts, rebuild causal history, and constrain alerts on unchanged validation telemetry. The unchanged telemetry is not incident-labeled, so this constraint is an alert-rate limit, not verified real-world specificity.
3. Fix the weak NAB operating point using causal detector candidates selected on the original eight development series. Report the previously inspected 16 evaluation series as regression evidence. Reserve previously unused real NAB series before inspecting their results and evaluate them only after configuration selection.
4. Reserve an additional VM cohort before detector development finishes. Compare frozen old/new detectors on identical burst injections, including per-resource scores. Previous 12-VM audit and 20-VM confirmation cohorts are regression checks now, not fresh holdouts.
5. Add a production-model incident evaluator requiring actual incident windows and explicitly reviewed normal coverage. Never turn absent incident annotations into negative labels. Missing ground truth must remain an explicit unavailable result.
6. Publish version-matched models, metrics and dashboard evidence. Run artifact reload, causality, calibration isolation, backend, frontend and browser checks. Update the results and limitations from measured outcomes.

No source telemetry is modified and no unrelated dataset is downloaded. Synthetic VM labels and NAB event windows do not verify incident accuracy for the primary VM corpus. If trustworthy primary incident annotations are absent, that remaining input requirement cannot be fixed by an algorithm or a passing test.

Completed: calibrated separate CPU/memory history and cutoffs on training-VM validation only; measured an untouched-at-time 30-VM synthetic confirmation; implemented a separate labeled NAB hybrid; independently reloaded models and reproduced stored results; verified API and desktop/mobile integration. The initial eight-series NAB transfer trial missed too many event windows. Expanding training diversity and combining fixed complementary components improved descriptive cross-validation recall while preserving event coverage, with higher false alarms. The hybrid composition followed component evaluation, so no fresh NAB estimate is claimed. Real primary-VM incident labels remain unavailable; the new evaluator and schema are ready, and the saved status remains unverified. Full evidence and remaining costs: [ANOMALY_RECALL_RESULTS.md](ANOMALY_RECALL_RESULTS.md).
