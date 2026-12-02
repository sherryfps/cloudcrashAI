# CloudPilot AI

Intelligent self-healing control of a local cloud simulator, with resource forecasts trained on the supplied virtual-machine trace.

Verified revision: 18 November 2026 (Asia/Calcutta). Model version `cloudpilot-20261117T192436443259Z`.

Companion files: `DATASET_ANALYSIS.md`, `ALGORITHMS.md`, `ARCHITECTURE.md`, `MODEL_EVALUATION.md`, `RESULTS.md`, `LIMITATIONS.md`.

## 1. Introduction

Operators scale and restart services when utilization, latency, or health checks cross a line. A forecast can move that decision earlier, and an anomaly score can mark a server that does not look like the recent past. CloudPilot AI implements that loop on a stateful simulator. Trace models and simulator models are trained and evaluated separately, and the numbers in this report come from those runs.

## 2. Problem statement

A controller that is allowed to add capacity, remove capacity, restart a server, or replace it needs a score for each choice and a record of what the choice did. The supplied trace can support short-horizon resource forecasts. It cannot support a supervised classifier of failure types, because those labels are absent. A demonstration also needs a world in which an action changes the next tick. Public cloud accounts are outside the scope of this project.

## 3. Objectives

1. Inspect the files in `data/` and adapt the pipeline to their schema.
2. Train and compare forecasting models with chronological splits and simple baselines.
3. Train an unsupervised anomaly detector and evaluate separately labelled probes; disable failure classification without genuine class labels.
4. Run a simulator whose CPU, memory, queue, and latency come from one set of equations.
5. Compare a fixed policy, a threshold policy, and a forecast-based policy on identical seeds.
6. Show the loop in a local operations dashboard.

## 4. Motivation

Autoscaling surveys show that rules and predictive controllers answer different questions, and that a controller can add cost while it removes latency (Lorido-Botran, Miguel-Alonso, and Lozano, 2014). Production systems such as Borg and Autopilot separate measurement from the decision to add machines (Verma et al., 2015; Rzadca et al., 2020). A final-year project can make that separation visible if the forecast, the action, and the resulting queue are all computed rather than drawn.

## 5. Literature review

Shen, van Beek, and Iosup (2015) describe business-critical virtual-machine traces from Bitbrains, including the fastStorage set of 1,250 machines. That description matches the schema and dates of `data/2013-8`. The folder itself does not contain their paper or a checksum.

Chen and Guestrin (2016) present XGBoost as regularized gradient boosting over decision trees, with a histogram split finder that keeps the fit practical on a CPU. Breiman (2001) defines random forests as averaged trees trained on bootstrap samples and random feature subsets. Both are used here as regressors.

Liu, Ting, and Zhou (2008) introduce Isolation Forest. The method scores a point by how quickly random axis-aligned cuts isolate it. Ahmad, Lavin, Purdy, and Agha (2017) describe the Numenta Anomaly Benchmark, which labels intervals rather than points and scores detectors on streaming series. This project uses the NAB data and window file. It does not claim an official NAB leaderboard number.

Pedregosa et al. (2011) document scikit-learn, which supplies the random forest and Isolation Forest implementations used in training.

## 6. Existing system

The reference policies inside the simulator are the existing system. The fixed policy keeps the starting replica count and never restarts a failed server. The threshold policy is the usual reactive autoscaler: act after utilization has stayed high or low for a sustain window, and restart a server that fails its health check. Neither policy reads a forecast.

## 7. Proposed system

CloudPilot adds a third policy. It forecasts CPU one simulator tick ahead, scores each server with a simulator-trained Isolation Forest, and picks the feasible action with the lowest objective. The trace-trained models stay on the prediction and model pages. They are not silently inserted into the control loop. If the simulator forecast is unavailable, the policy names itself `threshold_fallback` and sets a flag that machine learning was not used.

## 8. Dataset analysis

`data/2013-8` has 1,250 CSV files and 11,221,800 rows. Timestamps run from 2013-08-12 13:40:46 UTC to 2013-09-11 13:39:58 UTC. The header says milliseconds. The values are Unix seconds, and the nominal step is 300 seconds. After sorting and dropping 452,577 duplicate timestamps, 12.12% of successive unique timestamps are not 300 seconds apart. CPU ranges from 0 to 186.6 with mean 7.216, and 319,082 rows exceed 100%. Memory is kilobytes. The derived percentage is kept only inside `[0, 150]`. There are 1,589,208 rows with zero memory capacity.

`data/NAB-master` is used only for labelled anomaly intervals. Details and column definitions are in `DATASET_ANALYSIS.md`.

## 9. Data preprocessing

The source loader reads the configured path, file patterns, format, delimiter or sheet, column mapping, units, timestamp interpretation, and optional entity ID. It supports recursive CSV, JSON/JSONL, Parquet, XLSX and ZIP tables. ZIP members are read without extraction. The supplied files use semicolons and Unix seconds despite the timestamp header. Invalid timestamps are removed, duplicate entity/timestamp rows keep the last observation, and rows are sorted. Missing or invalid resource measurements remain missing so CPU and memory tasks can be enabled independently. Original files are never rewritten.

Memory percentage is derived from measured usage and positive capacity when a direct mapped percentage is absent. Source units are explicitly declared rather than guessed. New data must be inspected before changing the mapping. Training uses 120 VMs spanning the supplied range, with chronological 70/15/15 splits and purged crossing targets. The original 8 holdout VMs and 12 audit VMs remain excluded. Another 20 unused VMs were reserved before expanded-training results for final confirmation. Grouped memory validation uses only chronological training rows, with disjoint VM identities. Fitting and selection never use evaluation labels. The main processed sample contains 1,223,868 cleaned rows.

## 10. Feature engineering

Twenty-three candidate features represent current and lagged CPU/memory, rolling summaries, resource growth, disk/network measurements, cores, and time. Entity IDs are not model features. Each intermediate timestamp in a lag or rolling window must be regular; gaps cannot cancel into an apparently valid endpoint delta. Targets use the exact configured future interval.

Each training VM is split chronologically 70%/15%/15%. A label is purged when its target timestamp leaves the same temporal partition. This fixes the earlier boundary leakage. The 132,206 rows labelled purged include invalid future timestamps and gaps as well as split-boundary rows; they are not all boundary leaks. Feature support and preprocessing statistics are determined from training data only. Held-out VMs never enter fitting or model selection.

## 11. XGBoost

CPU selects random_forest (validation MAE 0.6685, test 0.7270). Memory selects xgboost using temporal and unseen-VM validation: test MAE 1.7573, original-holdout MAE 3.0496 versus the previous 7.1289. Independent 20-VM confirmation MAE is 2.2136 versus previous 2.7593. Memory selection balances temporal and disjoint-VM group validation; CPU uses temporal validation MAE. All candidate and baseline errors remain visible in MODEL_EVALUATION.md.

A separate simulator XGBoost fit has 1,388 training and 432 later test rows. Its MAE is 3.9998, RMSE 5.0056, and R² 0.7946. Its horizon is one five-second simulation tick. This is not evidence of VM-to-simulator transfer.

## 12. Isolation Forest

The VM detector uses separately calibrated CPU/memory deviations from causal median/IQR history. The resource-specific causal detector improves fresh 30-VM raw-burst recall from 40.7% to 77.6% and F1 from 0.5391 to 0.7349; synthetic-negative FPR rises from 0.3146% to 1.0213%. The separate labeled NAB hybrid improves 39-series point recall from 8.4% to 24.0% and macro F1 from 0.1105 to 0.2276, retaining 37/39 event windows; FPR rises from 2.10% to 5.96%. NAB results are post-hoc descriptive group cross-validation, not fresh holdout evidence. False alarms remain high in some regimes. Real primary-VM incident accuracy requires trustworthy annotations; the new incident evaluator reports unverified while they are absent. The controller still uses a separate normal-simulator forest. An anomaly alone cannot authorize disruption.

## 13. Recovery decision algorithm

The AI policy enumerates feasible actions and minimizes SLA risk plus recurring resource cost, disruption, and action penalties. The forecast is computed after observing the completed current tick and targets the next tick. Local CPU and memory pressure remain visible when the cluster mean is low. A running server's restart or replacement removes immediate capacity in the objective.

Shared execution guards apply to manual and automatic actions: minimum/maximum replicas, recurring budget, minimum serving replicas, effective-capacity headroom, cooldown, restart limits, and verified health. The hard budget is replicas × unit cost per tick, not a cumulative monetary budget. Waiting requests transfer to peer queues before disruption; overflow and crash losses become explicit failures. Every tick and manual action enforce arrival conservation.

The fixed policy never recovers automatically. The threshold policy uses current and sustained per-server/cluster observations; neither its choice nor its execution guards read ML. Missing, incompatible, or insufficient-history forecasts produce an explicitly labelled threshold fallback. Exhausted recovery leaves active incidents and terminates retries.

## 14. System architecture

The Next.js dashboard talks to FastAPI. FastAPI owns sessions, SQLite, and model loading. The simulator thread steps a session only while it is running. `ARCHITECTURE.md` contains the system diagram, the training flowchart, the tick flowchart, the state machine, and the entity-relationship diagram.

```mermaid
flowchart LR
  dashboard[Dashboard] --> api[FastAPI]
  api --> engine[Simulator]
  engine --> simodel[Simulator models]
  api --> vmmodels[Trace models]
```

## 15. Infrastructure simulator

The world contains a logical load balancer, three default application servers, database, monitoring and decision services. App servers model queues, processing capacity, resource use, latency, lifecycle, health and recovery. Arrivals are Poisson from a seeded NumPy generator, and routing uses deterministic largest remainders.

CPU faults reduce capacity. Memory paging above 75% reduces effective throughput to 10% at saturation and increases service latency. These are documented simulation assumptions rather than fitted causal relationships from VM data. Latency combines paging-adjusted service time and queueing. Recovering capacity is multiplied by 0.7. Offline, unhealthy and starting servers do not process requests.

Restart clears only a recoverable memory cause. Persistent leakage survives restart; replacement creates a fresh process. Startup lasts three ticks and health verification two further recovery ticks. The completed interval bills its pre-decision replica count. All arrivals remain either successful, failed or queued even when servers are removed.

## 16. Backend implementation

FastAPI exposes typed routes for datasets, models, infrastructure, simulation, incidents, recovery and experiments. SQLAlchemy persists evidence in SQLite with foreign keys, WAL and a busy timeout. The default database location is independent of launch directory. Each session owns a reentrant lock and worker; concurrent steps serialize and sessions remain independent. Responses copy mutable state while locked. Shutdown joins workers.

Settings validate a complete candidate before any mutation. Rejected combinations leave controller, speed and configuration unchanged. Initial-server changes require a paused tick-zero session. Forecast horizons come from model artifacts and incompatible changes are rejected. Model loading handles missing/corrupt artifacts explicitly. Versioned predictions publish input and target timestamps. SSE has a bounded-event mode for tests and an open stream for the dashboard.

## 17. Frontend implementation

The Next.js App Router dashboard has overview, topology, predictions, self-healing control, incidents, comparison, models and settings pages. Recharts displays computed telemetry, forecasts, throughput, latency, model errors and controller comparisons. React Flow connection handles render edges, and clicking a server opens a live metrics inspector. Desktop and mobile layouts are exercised automatically.

Control supports clock operations, controller/workload changes, fault injection, action evaluation and manual recovery. Incidents show detection, action, verification, resolution and exhaustion events. Models display actual candidate scores, anomaly limits, feature importance and generated test plots. Settings expose initial replicas, compatible horizon, budget and headroom, and surface API rejection errors.

## 18. Experimental evaluation

Fresh training and independent artifact evaluation ran after the correctness changes. scripts/evaluate_models.py reloads all five artifacts and independently recomputes selected validation, test and held-out-VM scores. Candidate comparisons and anomaly experiments are generated by the training run; they are identified separately from this reload check.

The final comparison ran six scenarios × three controllers × three seeds = 54 runs. Evaluation seeds 7, 11 and 21 are disjoint from simulator training seeds. Each policy sees identical arrivals and fault schedules, without access to future schedule values. Every run has zero request-conservation error. Means and population standard deviations appear in RESULTS.md. These are finite scenario experiments, not production guarantees.

## 19. Results and analysis

Random forest wins CPU validation and XGBoost wins combined temporal/unseen-VM memory validation. Original-holdout memory MAE improves 57.2%, with a separate 20-VM confirmation gain. Extreme-spike sensitivity improves substantially; smaller-burst and NAB recall remain limited.

During traffic spikes, fixed infrastructure fails a mean 836.333 requests. Threshold and AI fail zero. AI cost is 1,434.667 versus threshold 1,650.667. On CPU overload, local-pressure checks now produce different policies even though spare capacity prevents losses. Memory pressure raises fixed-policy latency to 32.764 ms and leaves one active incident; both active policies mitigate it.

Crash recovery takes five ticks under threshold and AI, while fixed leaves the incident open. Low-demand cost is 416.000 for AI versus 493.333 for threshold. Forced recovery failure now loses zero requests under all policies, but AI costs 320.000 versus threshold 288.000 without resolving the exhausted fault. The previous request-loss cascade was a correctness problem; removing it does not establish universal AI superiority.

## 20. Limitations

The corpus has uncertain provenance and irregular samples. Training uses 120 of 1,250 VMs, with separate evaluation cohorts. Memory generalization and extreme-spike sensitivity improve, while smaller-burst and NAB recall remain limited. The simulator uses hand-designed queue/resource equations, internal cost units and per-tick latency aggregates. The AI objective is a heuristic constrained policy using learned forecasts, not a learned recovery policy. Budgets can block useful scale-up and forecasts can be wrong.

SQLite and in-process sessions serve a local academic demo, without production identity, distributed execution, or restoration of live engines after restart. Tests cover exercised paths rather than every possible workload/fault combination. LIMITATIONS.md records these remaining limits.

## 21. Future scope

Future evaluation could use more VMs, larger independent entity samples beyond the implemented grouped validation and 20-VM confirmation, broader workload families, objective ablations, and request-level latency/deadline modeling. Real deployments would require authentication, durable queues and engine restoration, production instrumentation and operational security. Optional SHAP and packaging can follow these stronger experiments; they are not claimed as completed.

## 22. Conclusion

CloudPilot implements a reproducible local monitoring, prediction, anomaly, decision, recovery and verification loop. It trains genuine models, keeps trace and simulation domains separate, enforces constrained recovery and reports unsuccessful recovery. Final checks cover setup, regression tests, production build, desktop/mobile browser flows and all six seeded comparisons. The measured scientific limitations remain explicit: memory transfer is imperfect, smaller-burst and NAB anomaly recall remain limited, and AI adds cost without resolving a forced exhausted fault.

## 23. References

Ahmad, S., Lavin, A., Purdy, S., and Agha, Z. (2017). Unsupervised real-time anomaly detection for streaming data. *Neurocomputing*, 262, 134–147.

Breiman, L. (2001). Random forests. *Machine Learning*, 45(1), 5–32.

Chen, T., and Guestrin, C. (2016). XGBoost: A scalable tree boosting system. In *Proceedings of the 22nd ACM SIGKDD International Conference on Knowledge Discovery and Data Mining* (pp. 785–794).

Liu, F. T., Ting, K. M., and Zhou, Z.-H. (2008). Isolation forest. In *Proceedings of the 2008 Eighth IEEE International Conference on Data Mining* (pp. 413–422).

Lorido-Botran, T., Miguel-Alonso, J., and Lozano, J. A. (2014). A review of auto-scaling techniques for elastic applications in cloud environments. *Journal of Grid Computing*, 12(4), 559–592.

Pedregosa, F., Varoquaux, G., Gramfort, A., Michel, V., Thirion, B., Grisel, O., Blondel, M., Prettenhofer, P., Weiss, R., Dubourg, V., Vanderplas, J., Passos, A., Cournapeau, D., Brucher, M., Perrot, M., and Duchesnay, E. (2011). Scikit-learn: Machine learning in Python. *Journal of Machine Learning Research*, 12, 2825–2830.

Rzadca, K., Findeisen, P., Swiderski, J., Zych, P., Broniek, P., Kusmierek, J., Nowak, P., Strack, B., Witusowski, P., Hand, S., and Wilkes, J. (2020). Autopilot: Workload autoscaling at Google. In *Proceedings of the Fifteenth European Conference on Computer Systems*.

Shen, S., van Beek, V., and Iosup, A. (2015). Statistical characterization of business-critical workloads hosted in cloud datacenters. In *15th IEEE/ACM International Symposium on Cluster, Cloud and Grid Computing* (pp. 465–474).

Verma, A., Pedrosa, L., Korupolu, M., Oppenheimer, D., Tune, E., and Wilkes, J. (2015). Large-scale cluster management at Google with Borg. In *Proceedings of the Tenth European Conference on Computer Systems*.
