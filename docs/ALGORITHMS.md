# Algorithms

## Forecasting candidates

Each eligible VM observation predicts a later sample of the same VM. The interval and horizon come from `config/dataset_mapping.yaml`; the supplied mapping uses one 300-second step. Features never include the VM identifier. A target is valid only when its timestamp is exactly `horizon_steps * interval_seconds` after the input. Lag alignment and rolling-window gap checks exclude irregular history. Medians used to fill remaining missing inputs come from the training split of that target only.

Each VM is split chronologically by input time into training, validation, and test ranges. A row is purged if its target timestamp falls outside the same range. This removes labels that cross the training/validation or validation/test boundary. Earlier observations can supply validation/test history, as they would during live inference. Separate held-out VMs are never used for fitting or model selection. A missing CPU or memory mapping disables only that unsupported forecast task; it does not invent a replacement target.

The candidates are:

- Last observed value of the target channel (`cpu_now` or `mem_now`).
- Rolling mean of the last six samples.
- Random forest regression: 30 trees, depth 12, minimum leaf 10, seed 42 (Breiman, 2001).
- XGBoost regression: 180 trees, depth 6, learning rate 0.08, subsample 0.85, column subsample 0.85, minimum child weight 4, histogram tree method, squared error (Chen and Guestrin, 2016).

CPU uses lowest temporal validation MAE. Memory also compares residual RF/XGBoost candidates centered on the recent six-step memory mean, and selects the lowest average of temporal and unseen-VM grouped MAE ratios relative to persistence. The three group folds use only chronological training rows. The expanded dataset selects absolute-level XGBoost for memory; residual candidates are not forced to win. The winner, all candidate errors, and separate held-out-VM errors are recorded in `models/evaluation_metrics.json`. A baseline winner remains the actual inference model. XGBoost is always compared and is also used for the separate simulator forecast.

The simulator forecast uses a smaller XGBoost model: 80 trees, depth 4, learning rate 0.08. Its features are simulator history (CPU, memory, queue, latency, arrivals, replicas), and its label is CPU on the next tick. At decision tick `t`, history includes the measured telemetry at `t`; the forecast targets `t+1`. Responses carry input/target ticks, simulation times, horizon, and model version. The default horizon is five seconds. A model with an incompatible clock horizon is unavailable rather than silently relabelled. It is trained on runs of the simulator, not on the VM corpus.

## Causal VM anomaly detection

The deployed VM detector compares each CPU/memory value with strictly earlier local median/IQR history. Validation selects CPU history of 12 observations and memory history up to 48 observations, bounded by the last gap with at least 12 prior regular samples. IQR/1.349 scales have a one-percentage-point floor. The selected cutoffs are CPU 13.4917 and memory 10.6333 robust scales. The maximum normalized deviation minus one is the API score; positive values alert.

Calibration balances resource-level F1 across raw validation bursts of different sizes and durations plus a legacy feature-spike probe, subject to at most 1% unchanged-validation alerts. The 120 training VMs supply fitting and calibration; test, audit and reserved confirmation VMs do not select cutoffs. A further 30 VMs were reserved before this detector's outcomes. Synthetic sensitivity cannot establish real incident accuracy. This is an explicit robust statistical detector, replacing the previous forest/deviation hybrid whose alert boundary was already determined by local deviations.

The controller anomaly model remains a separate Isolation Forest (Liu, Ting, and Zhou, 2008): 100 trees, contamination 0.05, fitted on normal simulator runs. A flag changes the score of an otherwise eligible recovery action; it alone cannot authorize disruption.

## Separate NAB benchmark

The labeled benchmark combines a compact per-series forest fitted without labels on the first 60% of observations, and a fixed histogram gradient boosting classifier. Its settings were selected on eight development series, then training diversity expanded to 47 real series. Each cross-validation classifier fits only other series' labeled prefixes, never its held-out series or any scoring-tail labels. The main 39-series score excludes hyperparameter-selection series. The exact union preserves the compact component's event detections; the classifier's alert persistence extends forward at most 24 observations without backward adjustment.

This union was constructed after inspecting component results; it is post-hoc descriptive cross-validation, with no untouched-final-estimate claim. It improves point recall/F1 while increasing false alarms. The final benchmark artifact is separate from production VM and simulator detectors. All component studies, per-series counts, event delays, synthetic-corpus false alarms and provenance remain visible in ANOMALY_RECALL_RESULTS.md. This is not official NAB scoring (Ahmad, Lavin, Purdy, and Agha, 2017).

## Controllers

Three policies see the same observation.

The fixed controller returns `NO_ACTION`. It does not scale and it does not restart. That is the baseline, not a passive copy of the threshold policy.

The threshold controller restarts the first OFFLINE or UNHEALTHY server that has not exhausted recovery and has completed its recovery cooldown. It also checks individual servers for sustained memory pressure. A recoverable leak can be restarted; a non-recoverable leak requires replacement, subject to the availability checks below. Otherwise it scales up after sustained cluster CPU at or above 75, cluster memory at or above 80, or an individual server staying above either configured threshold. Per-server pressure counters use those configurable thresholds and the three-tick sustain requirement, independently of the status badge's 85%/90% cutoffs. It scales down when both cluster CPU and memory have stayed at or below 35 for three ticks. Scaling obeys cooldown, bounds, budget, and capacity headroom. Neither its decisions nor execution safety checks read the forecast. `used_ml` is false.

The AI controller requires `forecast_available`. If the forecast is missing it delegates to the threshold controller, renames itself `threshold_fallback`, and sets `used_ml` to false. When the forecast exists it enumerates feasible actions and chooses the minimum of:

```
score = sla + resource_cost + disruption + action_penalty
```

Expected CPU after an action is `forecast * (current_accepting / effective_accepting)`. A scale-up adds 0.35 to the effective accepting count because startup delays its benefit. Scale-down, reroute, and recovery of an accepting server reduce effective accepting by one; recovery of an already unavailable server receives only delayed startup credit. Expected queue and latency use the same capacity ratio. These estimates are hand-written decision heuristics, not learned action-outcome predictions.

SLA cost grows when expected CPU exceeds 78 (weight 5) and again above 90 (weight 8), when expected latency exceeds 80 ms (weight 0.12), and with expected queue (weight 0.15). Scale-down or rollback whose expected CPU is still above 60 adds `(expected - 60) * 2.5`. That headroom term stops a mild forecast from winning a scale-down only because three servers cost more than two. It is a design choice recorded in `controllers.py`, not a measured optimum.

Resource cost is the replica count after the action times 4. Action penalties are 0, 3, 2, 6, 9, 3, and 2 for no action, scale-up, scale-down, restart, replace, reroute, and rollback. Disruption adds 8, 12, or 4 for restart, replace, and reroute. Doing nothing while a server is OFFLINE or UNHEALTHY adds 40. Restarting or replacing such a server subtracts 28. An anomaly flag on an eligible recovery target subtracts 7. Restarting a recently restarted server while its memory is at least 80 adds 22. Local memory above its threshold adds four points per excess percentage point unless the candidate actually cures the leak. Sustained local CPU pressure adds its projected excess over the configured CPU threshold times the existing SLA CPU weight. The projection keeps the CPU-fault component and scales its work component by the capacity ratio; draining that target removes work but retains the external CPU fault. This keeps a hot server visible even when cluster mean and forecast are low. These are declared policy assumptions, not fitted optimal weights.

Infeasible actions score as infinity. The same hard checks run again when automatic or manual actions execute:

- Allocated replicas remain between two and eight by default. The default recurring cost ceiling is 32 units per tick: `replicas * cost_per_server_tick <= cost_budget_per_tick`.
- Removing an accepting server preserves at least `min_serving_replicas` (one by default). External simultaneous crashes can still cause an outage; this guard constrains controller actions.
- Remaining effective capacity reserves `capacity_headroom` (0.15 by default). Estimated demand is the larger of current arrivals and forecast-derived demand, plus the total queue divided by the startup interval. This must fit within `remaining_capacity * (1 - capacity_headroom)`. Threshold decisions use observed demand only.
- Scaling and rollback obey cooldown. A server cannot be restarted during recovery or beyond two restart attempts. An exhausted server cannot enter another recovery loop.

`default_config()` loads and validates `config/settings.yaml`. Unknown setting names and invalid bounds fail explicitly. Live settings validate a complete candidate before committing it.

## Recovery mechanics

`SCALE_UP` appends a server in `RESTARTING`. It begins accepting work after three startup ticks and then serves at 70% capacity during two recovering ticks before becoming healthy.

`SCALE_DOWN` removes the accepting server with the lowest CPU, breaking ties by id. `ROLLBACK` removes the server created by the latest scale-up.

`RESTART_SERVER` increments the restart count. If a failure token remains, the server stays `UNHEALTHY`, the token is consumed, and the action is stored as not applied. At the restart limit, recovery is marked exhausted, open incidents on that server become `unresolved`, and a fallback replace is attempted. If failure tokens remain, the replacement is created already unhealthy and exhausted, so the loop stops.

A recoverable memory fault is cleared when a restart actually begins. A non-recoverable leak stays. Replacement creates fresh hardware and retargets the incident. Pending hardware faults retain their original server id; removing that server does not move its fault to a healthy peer. An external CPU spike is reapplied to the same server while its injector remains active, including after a restart.

`REROUTE_TRAFFIC` drains a server for four ticks. Before restart, replacement, scale-down, rollback, or drain, waiting requests transfer to accepting peers within their queue bounds. Any unplaceable overflow is counted as failed. A crash loses its waiting work and counts it as failed. Requests assigned to a server that cannot run also fail. Every completed tick and manual action checks:

```
total arrivals = successful requests + failed requests + currently queued requests
```

Per-tick successes and failures remain recorded even if the controller removes a server after it processed work. Costs bill servers present during the completed tick; end-of-tick decisions change the next interval's recurring charge.

A server incident resolves only when the server is `HEALTHY` or `DEGRADED`, `health_ok` is true, and recovery status is not failed; memory and overload alerts also check their resource condition. `RECOVERING` is not enough. A cluster no-capacity incident resolves when serving capacity returns. Safe decommissioning closes the removed server's alert with an explicit decommissioning event. Retry exhaustion remains `unresolved`. Reporting separates open, exhausted, resolved, and combined active incidents; the comparison's `unresolved_incidents` includes both open and exhausted alerts.

## Workload

Arrivals are Poisson with mean `54 * user_multiplier * fault_multiplier * schedule(tick)`. The user multiplier is sticky. The fault multiplier resets to 1 every tick and is set again while a traffic fault is active. The random source is `numpy.random.Generator` with PCG64, seeded per session. The Python `random` module is not used.

Routing uses the largest-remainder method weighted by effective capacity minus queued work (with a minimum positive weight and deterministic tie break). Offline, restarting, unhealthy, and drained servers receive no new arrivals.

Effective throughput is nominal capacity multiplied by CPU-fault, memory, and lifecycle factors. Memory paging starts above 75%: its factor falls linearly to 0.1 at 100%. Latency is `base_service_ms / memory_factor + base_service_ms * queue / nominal_capacity`. Thus memory pressure can reduce throughput and increase latency even when peer capacity prevents request loss. This relationship is a documented simulator assumption, not a law inferred from the VM trace. Queues are bounded by nominal capacity times `max_queue_factor`; overflow fails explicitly.

Primary implementation references: [scikit-learn grouped cross-validation](https://scikit-learn.org/stable/modules/cross_validation.html#cross-validation-iterators-for-grouped-data), [IsolationForest scoring and offset](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.IsolationForest.html). The installed training runtime uses scikit-learn 1.5.2; project hyperparameters above describe the executed implementation.
