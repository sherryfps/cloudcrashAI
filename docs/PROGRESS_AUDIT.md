# CloudPilot AI progress audit

Historical audit. Its confirmed software issues were addressed on 17 November 2026; current verification and remaining scientific limitations are recorded in [REMEDIATION_RESULTS.md](REMEDIATION_RESULTS.md) and [../IMPLEMENTATION_STATUS.md](../IMPLEMENTATION_STATUS.md). The observations below describe the pre-fix version.

Audit session: 16–17 November 2026, Asia/Calcutta. Compared the supplied master prompt with this workspace, executed checks, and exercised the live dashboard.

## Overall assessment

**A substantial working MVP exists. Correctness, reproducibility, and final acceptance work remain before this can be called complete or submission-ready.**

This is working software: saved ML artifacts load, FastAPI serves stateful simulation data, SSE updates the dashboard, and a browser-injected crash triggers restart and incident resolution. However, normal Python setup on this computer is broken, several requested features are partial, and confirmed simulator/forecast/evaluation defects qualify the experimental results.

The folder was still receiving files during the first inventory. The frontend source, ML package, models, and scripts subsequently appeared and were included in the final audit. They are present, not missing.

## Executed verification

| Check | Result | Scope |
| --- | --- | --- |
| Frontend production build | Passed | All eight application routes compiled and prerendered. |
| Frontend Vitest | 2 passed | Formatting tests only. |
| Backend pytest | 21 passed, 1 warning | Temporary Python 3.12.10 runtime with copied project dependencies. |
| Model artifact evaluation script | Passed | All five joblib files reloaded; baseline and metadata checks passed. This prints saved metrics rather than rerunning held-out evaluation. |
| Headless crash demo | Passed | At tick 14 all servers were healthy, crash incident resolved, decision used ML. |
| API checks | Passed | Health; dataset info/schema/summary/validation; model list/performance/importance; memory inference; bounded SSE. OpenAPI exposes 44 operations. |
| Browser smoke check | Passed with topology gaps | Navigation, SSE, simulation steps, ML decisions, crash/restart/incident resolution, CPU prediction chart, model metrics, comparison, settings display. |
| Controller comparison | Executed for server crash | Browser used seeds 7, 11, 21. Threshold and AI recovered in a mean of 5 ticks; fixed did not resolve its crash. |
| Experiment CSV export | Passed | Additional seed-7 crash comparison returned computed CSV. |
| Full training and six-scenario rerun | Not performed | Existing training/results inspected; no model artifacts or original datasets replaced. |
| Automated browser/responsive suite | Incomplete | Browser smoke check is not a repository Playwright suite. |

The backend warning concerns a deprecated AnyIO BlockingPortal alias used by Starlette; it did not fail the tests. All servers launched for this audit used an isolated temporary database.

## Completion matrix

| Requirement area | Status | Evidence / missing scope |
| --- | --- | --- |
| Dataset inspection and provenance | Implemented for supplied corpus | Profile, schema, gaps, units, missing/invalid measurements, and limitations documented. |
| Configurable discovery/mapping | Partial | Actual loaders still hardcode the VM schema, CSV delimiter, and several dataset paths. Other formats and independently missing resource columns are not supported end to end. |
| Preprocessing and chronological evaluation | Implemented with defect | Past-only features and chronological masks exist; target timestamps are not purged at split boundaries. |
| Real ML training/artifacts/inference | Implemented | XGBoost, random forest, Isolation Forest, and baselines have actual code/artifacts. Models load and score. |
| Failure classifier | Correctly unavailable | Supplied VM traces have no trustworthy failure-class labels. |
| Stateful simulator | Implemented with correctness gaps | Queues, arrivals, resource equations, lifecycle, deterministic seeds, startup/recovery delays, and faults exist. Request accounting and memory-pressure effects need fixes. |
| Fixed / threshold / AI controllers | Implemented | AI consumes simulator-trained forecasts and anomaly flags; missing forecast is explicitly labelled threshold fallback. |
| Recovery constraints | Partial | Bounds, cooldown, restart limits, health checks, and audit logs exist. No hard cost budget; unsafe disruptive actions need guards. |
| Incidents and failed recovery | Working with reporting gap | Crash recovery and retry exhaustion tested; comparison unresolved count omits open incidents. |
| Controller experiment framework | Executable; revalidation needed | Identical seeded workloads and fault schedules; separate engines. Accounting/timing defects affect interpretation. |
| API / SQLite / SSE | Working | Tests, live reads/inference/export, foreign-key enabling, session isolation, and stream verified. |
| Eight frontend pages | Implemented and buildable | Overview, topology, predictions, control, incidents, comparison, models, settings. |
| Topology and visualization requirements | Partial | Nodes render but connections are invisible and server-click inspection is absent. Comparison uses tables without requested comparison charts. |
| Settings | Partial with validation bug | Invalid updates can persist after HTTP 400; horizon field ignored; initial replica count/horizon editors absent. |
| Installation / faculty demo | Works with workaround | Standard project Python command fails on this computer; temporary runtime demonstrated the loop. |
| Academic documentation | Substantial draft present | All 10 requested Markdown files; 349-word abstract; 34 viva Q&As; report sections and Mermaid diagrams. Results need revision after fixes. |
| Test coverage | Passing but narrow | No full dataset/training/browser/concurrency acceptance coverage. |

## Verified data and saved model results

Independent line counting of the 1,250 numeric VM CSV files confirmed **11,221,800 data records**, matching the profile. Original files were read only. There are 58 NAB data CSV files. The existing NAB evaluation selects 18 qualifying series from its chosen subsets.

The 11 raw VM fields cover timestamp, CPU cores, provisioned CPU MHz, used CPU MHz, CPU percent, provisioned/used memory KB, disk read/write KB/s, and network received/transmitted KB/s. Exact headers are in DATASET_ANALYSIS.md and data/processed/dataset_profile.json. The timestamp header says milliseconds; measured values are interpreted as Unix seconds at a nominal 300-second interval. Memory percent is derived from capacity and use, with invalid capacities handled separately.

The processed sample contains **341,235 rows** across 30 training VMs and 8 held-out VMs. The feature Parquet contains **272,193 rows** before target/feature eligibility filtering.

| Target/model | Train | Validation | Test | Held-out VM rows | Saved result |
| --- | ---: | ---: | ---: | ---: | --- |
| VM CPU: last_observed | 86,091 | 16,049 | 16,309 | 33,208 | Test MAE 0.7019, RMSE 4.3512, R² 0.9387 |
| VM memory: random_forest | 86,088 | 16,048 | 16,308 | 33,208 | Test MAE 1.3756, RMSE 3.4384, R² 0.8605 |
| VM Isolation Forest | 127,510 | — | — | — | Unmodified test alert rate 0.0295; injected-spike F1 0.0883 |
| Simulator XGBoost | 1,388 | — | 432 | — | Test MAE 4.9569, RMSE 6.3022, R² 0.7368 |

These are saved artifact metrics, not freshly retrained measurements. CPU persistence wins validation MAE (0.6864 versus XGBoost 0.7619), which is consistent with the prompt's selection rule. Memory forest wins validation MAE (1.2996) but loses to persistence on held-out VMs (7.4431 versus 5.5050). NAB macro F1 is 0.2009 under the project's own protocol, not official NAB leaderboard scoring. Weak accuracy is disclosed and should not be presented as a successful failure classifier.

## Confirmed issues and resume priorities

### 1. Repair Windows setup

The copied .venv/pyvenv.cfg points to Python under C:/Users/HP.DESKTOP-LG6I0U2/AppData/Local/Programs/Python/Python312. The project interpreter cannot execute. scripts/setup.ps1 checks whether the venv executable exists, so it does not detect and recreate a copied unusable environment.

For this audit, an official temporary CPython 3.12.10 embeddable runtime loaded the existing .venv/Lib/site-packages and source paths. **This did not repair the project's venv or make standard README commands work.** Resume by selecting/installing a working Python 3.12 interpreter, creating a replacement local environment, and checking setup failures explicitly. Keep the copied environment until the replacement is verified.

### 2. Preserve queued requests during disruptive actions

backend/app/simulation/recovery.py clears the queue on restart and removes a queue with its server on scale-down, without rerouting requests or counting them as failures.

Probe: fixed controller, seed 7, multiplier 4, 10 ticks. Before action: 2,154 arrivals = 1,200 successes + 474 failures + 480 queued. Restarting or removing app-1 discarded its 160 queued requests. Afterwards 320 requests remained queued, failures stayed at 474, and **160 requests were unaccounted for**.

Review crash/replacement paths too. Implement an explicit drain/drop/reroute policy, enforce request conservation, and rerun comparisons before relying on failed-request metrics.

### 3. Align live predictions with future decisions

SimulationEngine.step processes tick t, then calls _predict before adding tick t to history. The one-step model receives history through t-1 and predicts t, which has already been processed. An instrumented predictor confirmed decision tick 6 received history ending at tick 5.

The controller uses real inference, but the advertised one-tick horizon is not ahead of the decision. Include current observations before forecasting or reorder the loop consistently; return input and target timestamps and verify timing.

### 4. Purge targets at temporal split boundaries

ml/training/train.py constructs next-step targets before chronological_masks labels rows. There is no purge keeping target timestamps inside their split. In the saved feature frame, **21 eligible CPU training rows and 21 eligible memory training rows target the first validation timestamp**. Repair the split contract and rerun training/evaluation before claiming leakage-free validation.

### 5. Make memory pressure affect processing and improve availability guards

Server.process includes memory leakage in utilization/status but not processing capacity or latency. Probe: seed 7, persistent leak on app-2, tick 30. Memory reached 100%, status OVERLOADED, and one incident remained open, yet both calm and leaky runs completed 1,627 requests with 0 failures and mean latency 25 ms.

The controller also has a cluster-mean blind spot for one hot server. Add a documented memory-failure model, per-server checks, safe capacity/headroom constraints, and the required hard cost budget.

Existing saved results report approximately 367.7 failed requests for AI versus 0 for threshold on failed_recovery, and many AI restarts/replacements during traffic spikes. Those results need rerunning after accounting fixes; they do not support universal AI superiority.

### 6. Validate settings before mutation and finish controls

PUT /api/system/settings mutates live configuration before checking min/max. Sending minimum 9 to a session with maximum 8 returned HTTP 400, but the subsequent configuration still had minimum 9 and maximum 8. Validate a candidate configuration and commit atomically.

forecast_horizon_steps is accepted by the schema but ignored: setting 3 returned HTTP 200 with the dataset horizon still 300 seconds. The UI also lacks initial-server-count and horizon editors. Horizon changes require model compatibility/retraining, not just relabelling. config/settings.yaml is not loaded by default_config, which returns dataclass defaults.

### 7. Complete topology and requested charts

The browser displayed all nodes but no edges. InfraNode in frontend/src/app/topology/page.tsx lacks connection handles, and there is no server-click metrics inspector. The comparison page has computed tables but no requested comparison charts. Some requested model-page displays are also absent. Add focused browser coverage for these flows.

![Topology renders nodes without connections](figures/progress_audit_topology.jpg)

### 8. Count all active incidents

SimulationEngine.metrics counts only status unresolved, excluding open. The memory probe had one open incident and reported zero unresolved incidents. Fixed infrastructure similarly appears clean while a crashed server remains down. Report open, exhausted, and resolved statuses separately and an explicit combined active count where appropriate.

### 9. Complete schema adaptation and metadata

YAML is read, but load_vm_csv uses hardcoded COLUMN_MAP and semicolon CSV parsing. Inspection and several inference paths hardcode data/2013-8. YAML column/format changes therefore do not adapt the pipeline, and a missing resource column cannot independently disable only its unsupported task. Complete the required discovery/mapping/units behavior or explicitly document a narrower submission scope.

Predictions also lack the requested model version and a clear input/target timestamp contract.

## Recommended continuation order

1. Repair normal Windows setup and verify documented commands without the audit runtime.
2. Fix request conservation, forecast timing, and temporal target boundaries; add focused regression checks.
3. Add memory-failure effects, availability guards, active-incident accounting, and the cost-budget constraint.
4. Retrain as needed, rerun all six scenarios across documented seeds, and revise results/academic claims.
5. Finish topology, settings, charts, metadata, data adaptation, and automated browser/responsive acceptance checks.

SHAP is optional in the prompt. Docker, drift detection, and what-if analysis are not required by it. Training on every VM is not mandatory when sampling is disclosed. The untrained failure classifier is appropriate without real labels. These should not distract from the correctness work.

## Browser evidence and limits

![Browser-verified resolved crash incident](figures/progress_audit_recovery.jpg)

This smoke check did not verify every fault button, every responsive breakpoint, long-running sessions, a clean-machine installation, or all historical scenario results. Research references were not independently checked. A passing build and current tests do not establish full completion of the master prompt.
