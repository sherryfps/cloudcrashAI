# Viva questions

Answers describe the system that was built. They do not describe SHAP, drift detection, or a failure classifier, because those were not trained or installed.

1. **What is CloudPilot AI?**  
   A local simulator of a small service, a FastAPI backend, and a Next.js operations dashboard. A forecast and an anomaly score feed a discrete recovery decision. Trace models and simulator models are separate.

2. **Which algorithms are implemented?**  
   Random forest, XGBoost, persistence, rolling mean and residual memory forecasters are compared. The saved CPU model is random forest; memory is XGBoost. The VM detector uses separately calibrated causal resource deviations. A separate NAB benchmark combines a compact forest with a label-trained gradient boosting classifier. Simulator artifacts are separate.


3. **Why XGBoost?**  
   XGBoost learns nonlinear resource relationships efficiently. It wins the combined temporal/unseen-VM validation criterion for memory on the expanded 120-VM training sample. The controller also uses a smaller XGBoost fit on simulator ticks.



4. **Why was XGBoost not selected for VM CPU?**  
   CPU random forest validation MAE is 0.6685, persistence 0.6816, and XGBoost 0.6864. CPU selects lowest validation MAE. Memory combines temporal and unseen-VM validation ratios, never test scores.


5. **Why Isolation Forest?**  
   Isolation Forest remains the unsupervised simulator detector and a component of the separate NAB hybrid. The production VM detector now uses resource-specific causal median/IQR deviations, calibrated on varied validation injections. Its accuracy on real VM incidents remains unknown without reviewed incident labels.


6. **What is anomaly detection in this project?**  
   The resource-specific causal detector improves fresh 30-VM raw-burst recall from 40.7% to 77.6% and F1 from 0.5391 to 0.7349; synthetic-negative FPR rises from 0.3146% to 1.0213%. The separate labeled NAB hybrid improves 39-series point recall from 8.4% to 24.0% and macro F1 from 0.1105 to 0.2276, retaining 37/39 event windows; FPR rises from 2.10% to 5.96%. NAB results are post-hoc descriptive group cross-validation, not fresh holdout evidence. False alarms remain high in some regimes. Real primary-VM incident accuracy requires trustworthy annotations; the new incident evaluator reports unverified while they are absent. Positive anomaly scores exceed the calibrated cutoff; flags are not confirmed incidents.


7. **What is resource forecasting?**  
   Predicting the next CPU percentage or the next memory percentage, one 300-second sample ahead, from past measurements of the same virtual machine.

8. **What is autoscaling?**  
   Adding or removing an application server when the policy says capacity should change. New servers spend 3 ticks starting and 2 ticks recovering before they are fully healthy. They do not take a full share of traffic during startup.

9. **What is self-healing infrastructure here?**  
   The loop that detects a bad state, chooses restart, replace, reroute, scale, or no action, applies that change to server state, and resolves the incident only after the health check passes.

10. **How is machine learning connected to recovery?**  
    The AI controller reads the simulator forecast and the simulator anomaly flags. `used_ml` is true only when a forecast was available. The VM models are not consulted for that decision.

11. **What happens when a server crashes?**  
   It becomes OFFLINE, its queued work is explicitly counted as failed, and routing stops sending it traffic. An incident opens. Threshold and AI restart and verify health; fixed leaves it active. Every arrival remains successful, failed, or queued.

12. **How are anomalies detected on the live cluster?**  
    Each accepting server's CPU, memory, queue, latency, and load are scored by the simulator Isolation Forest. The VM causal resource detector is a separate artifact used by `/api/ml/detect-anomaly`.

13. **How are recovery actions chosen?**  
   AI ranks feasible actions for SLA risk, cost, disruption and action penalties. Replica limits, recurring budget, minimum serving replicas, capacity headroom, cooldown and retry limits are hard constraints. Manual operations obey the same execution guards.

14. **What is the dataset?**  
    `data/2013-8` has 1,250 CSV files and 11,221,800 rows from 12 August 2013 to 11 September 2013. The schema and dates match the Bitbrains fastStorage description. The folder has no provenance file. NAB is a second corpus used only for anomaly windows.

15. **How were the data cleaned?**  
   Configured readers convert declared timestamps and units, sort and deduplicate entity/time rows, and retain missing resources as missing. CPU and memory tasks adapt independently. Memory derived from usage/capacity is unavailable when capacity is invalid. Original files stay read-only.

16. **How was the model evaluated?**  
   Use chronological 70/15/15 partitions, purge targets crossing boundaries, and keep current/past features causal. CPU selects temporal validation MAE. Memory balances temporal MAE and three-fold VM-disjoint validation within training. The original 8 holdouts, 12 audits and 20 final confirmation VMs do not participate in selection.


17. **What is MAE?**  
    The mean of the absolute difference between prediction and the next sample. CPU test MAE for the selected model is 0.7270.

18. **What is RMSE?**  
    The square root of the mean squared error. Large misses count more than in MAE. CPU test RMSE for the selected model is 3.5845 percentage points.

19. **What is R²?**  
   R² measures explained variance relative to the evaluation mean. Selected CPU test R² is 0.9568; memory is 0.9260. It can be negative; it is undefined for constant targets. MAE governs selection.


20. **What is data leakage?**  
   Leakage lets information unavailable at prediction or fitting time enter the model. Targets crossing temporal partitions are purged; contextual anomaly baselines exclude the current observation; training medians exclude later splits; group folds and evaluation cohorts have disjoint VM identities.



21. **How is the simulator different from AWS?**  
    It is an in-process queueing model with a 5-second tick. It does not call a cloud API, create machines, or bill an account. Cost is an internal score of 4 per server-tick.

22. **How is CloudPilot different from the threshold autoscaler?**  
   Threshold uses sustained observed cluster and per-server pressure without ML, including in its execution checks. CloudPilot uses next-tick forecasts and anomaly scores to rank feasible actions. Missing or incompatible forecasts are explicitly labelled threshold_fallback with used_ml=false.

23. **What are the limitations?**  
   The model improves memory transfer and extreme-spike sensitivity, but smaller bursts and NAB recall remain weak. Traces lack true incident labels. The simulator uses modeled queues, cost and per-tick latency. Local sessions are not production cloud infrastructure.


24. **What is the future scope?**  
   Use more VMs and workload families, preserve an untouched final entity test set, compare objective ablations, model request deadlines, and add production identity/durability before external deployment. Optional SHAP or Docker would not resolve weak generalization alone.

25. **Why can CPU exceed 100%?**  
    The column is used as published. The maximum in this copy is 186.6. Training does not clip it. The simulator does clamp its own CPU to `[0, 100]`.

26. **Why is the timestamp header wrong?**  
    The header says milliseconds. Measured values are Unix seconds about 1.376e9, with a 300-second step. The loader follows the measurements.

27. **What does the fixed controller do on a crash?**  
   It takes no action. The crashed server stays OFFLINE and its open incident counts as active/unresolved. Fixed infrastructure no longer looks clean while a crash remains open.

28. **Does a restart clear memory pressure?**  
    Only if the fault was marked recoverable. The experiment fault is not recoverable. Leak remains. The objective also penalizes a fresh restart while memory is still high.

29. **How do single-server faults trigger a decision?**  
   Both active controllers see sustained per-server CPU and memory pressure using configured thresholds. A cluster mean cannot hide a hot server. Actions still require capacity, budget and safety checks; ML guides AI ranking.

30. **What happened on the traffic spike?**  
   Fixed fails 836.333 requests on average; both active policies fail zero. AI cost is 1434.667 versus threshold 1650.667 on seeds 7, 11 and 21. These finite experiments do not establish a universal winner.

31. **What happened when recovery was forced to fail?**  
   Retries exhaust and unsuccessful fallback leaves active incidents. Every policy now loses zero requests. AI costs 320 versus threshold 288 without repairing the exhausted fault. The earlier disruptive loss cascade is removed, while this cost limitation remains visible.

32. **Which tests were run?**  
   Backend pytest, frontend Vitest, production build, desktop/mobile Playwright, independent model evaluation, Windows setup, headless recovery and 54 scenario runs were executed. Current counts and log paths are in IMPLEMENTATION_STATUS.md and REMEDIATION_RESULTS.md.

33. **Where do the metrics on the model page come from?**  
    `GET /api/ml/performance` reads `models/evaluation_metrics.json`. The page does not hardcode MAE.

34. **What is the prediction horizon on each page?**  
   Saved trace artifacts forecast 300 seconds ahead. The simulator model targets the next five-second tick from the current observation. Both publish input and target timing. Incompatible horizons are rejected rather than relabelled.
