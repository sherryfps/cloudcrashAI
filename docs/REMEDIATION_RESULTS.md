# Software remediation results

The ML results below record the earlier 30-VM remediation run. They are superseded by [ML_IMPROVEMENT_RESULTS.md](ML_IMPROVEMENT_RESULTS.md) and [MODEL_EVALUATION.md](MODEL_EVALUATION.md); the software and simulator evidence remains applicable.

17 November 2026, Asia/Calcutta. This records execution after the plan in REMEDIATION_PLAN.md and supersedes the software status in PROGRESS_AUDIT.md.

## Outcome

The audited setup, request-accounting, forecast-timing, temporal-split, memory-pressure, controller-safety, settings, incident-reporting, dataset-adaptation, metadata and dashboard issues are fixed. Fresh models, experiments and academic results now correspond to the corrected implementation. The original data remains read-only. Weak measured accuracy and modeled-world limitations are retained, not presented as software fixes that guarantee better science.

## Verification and evidence

| Execution | Result | Saved evidence |
| --- | --- | --- |
| `scripts/setup.ps1` | Passed; usable Python/venv, locked backend install, clean frontend install | `setup_run.log` |
| Backend pytest | 72 passed | `backend_tests_run.log` |
| Vitest | 4 passed | `frontend_tests_run.log` |
| Production build | Eight routes passed | `frontend_build_run.log` |
| Playwright | 10 passed, desktop and mobile, real API and final model version | `browser_tests_run.log`, `../frontend/test-results/` |
| Full mapped inspection | 1,250 files, 11,221,800 raw records, no source errors | `inspection_run.log`, `../data/processed/dataset_profile.json` |
| Preparation and training | Completed actual training and serialization | `preparation_run.log`, `training_run.log` |
| Model evaluation | Reloaded five artifacts, verified preprocessing/version, recomputed selected held-out scores | `evaluation_run.log` |
| Six-scenario batch | 54 completed runs, every conservation error zero | `experiments_run.log`, `../data/synthetic/controller_comparison.json` |
| Live API | Dataset/model endpoints, two-resource inference, plots, bounded SSE, CSV export passed | `api_verification.json` |
| Headless demo | Three healthy servers and verified crash resolution at tick 14 | `demo_run.log` |
| Dependency health | `pip check` passed; npm audit zero known vulnerabilities at check time | `npm_audit_run.json`, locked dependency files |

Backend output includes dependency deprecation warnings from Starlette/AnyIO and Matplotlib/Pyparsing. Browser tooling reports a color-environment warning. These did not fail checks. The existing Recharts branch emits a maintenance warning on install; the exercised build and browser flows pass with the pinned version.

## Correctness evidence

Request conservation is asserted after every tick and manual action: arrivals = successes + failures + queued. Regression coverage includes restart, replacement, scale-down, rollback, rerouting, crashes, overflow, unavailable servers and retired-server per-tick accounting. A queued request cannot vanish when its server is removed.

Forecasts at decision tick t use telemetry through t and target t+1. Trace responses similarly identify both input and target timestamps, model version, actual horizon and feature availability. A model incompatible with the configured clock or requested horizon is rejected/falls back explicitly. Simulator training and inference now use the same latency field.

Target timestamps are purged when they leave the row's chronological split. Each lag and multi-step target checks all intermediate intervals. The 55,534 rows marked purged include invalid future gaps/endpoints as well as split-boundary labels; that number does not mean 55,534 leaked training labels. The earlier 21 eligible CPU/memory training-boundary targets are excluded. Eligibility on the supplied corpus was checked unchanged by the stricter gap-cancellation fix.

Memory paging reduces effective capacity and raises latency above 75% utilization. Spare peers can absorb light traffic, so pressure does not necessarily imply dropped requests. Persistent leakage survives restart; replacement explicitly creates a fresh process. Per-server pressure counters follow configured thresholds rather than relying on cluster means or unrelated status thresholds.

Budget, serving count, effective headroom, replica bounds, cooldown and retry exhaustion are shared execution constraints. The AI objective accounts for immediate capacity removed by restart/replacement. Anomaly flags alone do not authorize disruption. The threshold baseline does not consume ML through either its decision or its safety guard. Forced failed recovery terminates with active exhausted incidents; it is not counted as successful healing.

Settings are validated as a complete candidate before changing speed, controller or configuration. Rejected requests leave state unchanged. Initial replicas require paused tick zero. Concurrent step requests serialize under the session lock and reproduce independent seeded sessions. Mutable API responses are copied while locked. SQLite uses foreign keys, WAL and a busy timeout.

Dataset adapters use the declared mapping, units, timestamps, path and format. Tests exercise CSV/JSON/Parquet/XLSX/ZIP, missing-resource adaptation, actual memory-only training/reload, corrupt/missing artifacts, and horizon incompatibility. Constant-target R² is undefined (`null`), avoiding invalid NaN JSON. Unsupported resources do not leave stale evaluation plots.

## Browser acceptance

All eight routes navigate at desktop and mobile sizes without document-width overflow. Tests verify visible topology connections and server inspection; nonempty CPU and memory predictions with the fresh model version/timestamps; loaded evaluation PNGs; a crash progressing through restart and verified resolution; rejected settings preserving backend state; and computed three-seed comparison charts.

The last strengthened browser run exposed an exact-label selector mismatch when switching resource targets. It was corrected to use the observed combobox role/name, then all 10 flows passed. Screenshots were refreshed and inspected after the passing run: `figures/fixed_topology.png`, `fixed_topology_mobile.png`, `fixed_settings.png`, and `fixed_comparison.png`.

## Measured limits

CPU persistence wins validation; a baseline winner remains a valid result. Memory forest still generalizes worse to held-out VMs than persistence. Injected-spike F1 is 0.0818 and NAB-window macro F1 0.2009. No supervised failure classifier is claimed. The final simulator model has MAE 3.9998 and R² 0.7946 on simulator rows, not real VM incidents.

All 54 scenario runs conserve requests. Fixed infrastructure loses 836.333 mean requests under the traffic spike; both active policies lose zero. AI's traffic cost is 1,434.667 versus threshold 1,650.667 on these seeds. In failed recovery, all policies lose zero requests, but AI costs 320 versus threshold 288 and leaves the exhausted fault unresolved. Tables, standard deviations, action counts and exact protocols are in RESULTS.md and the generated JSON. Controller weights were not tuned to force a favorable evaluation table.

This verifies a local academic application, not a production deployment, every possible fault sequence, every browser, or a clean Windows machine. Setup was rerun on this host with an official project-local Python; the broken copied environment is preserved. A new machine still needs Node, internet/package availability and the documented bootstrap/install steps. Active sessions are in-process and are not restored from SQLite after a restart. Remaining scientific, provenance and deployment limits are detailed in LIMITATIONS.md.
