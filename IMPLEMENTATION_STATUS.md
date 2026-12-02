# Implementation status

Verified 18 November 2026 (Asia/Calcutta). **The confirmed software issues in the progress audit are resolved and the integrated local capstone has been revalidated.** Scientific and deployment limitations remain explicit; this is not a production cloud platform or a claim of high anomaly accuracy.

Plan: [docs/REMEDIATION_PLAN.md](docs/REMEDIATION_PLAN.md). Full outcomes and evidence: [docs/REMEDIATION_RESULTS.md](docs/REMEDIATION_RESULTS.md). Accuracy improvements and independent confirmation: [docs/ML_IMPROVEMENT_RESULTS.md](docs/ML_IMPROVEMENT_RESULTS.md). The original [progress audit](docs/PROGRESS_AUDIT.md) is historical.

## Executed verification

| Check | Final result |
| --- | --- |
| Windows setup | Passed with the normal `.venv` commands; official project-local Python 3.12.10, locked backend dependencies and `npm ci` |
| Backend pytest | **115 passed**; upstream Starlette/Matplotlib deprecation warnings only |
| Frontend Vitest | **4 passed** |
| Frontend production build | Passed; all eight application routes |
| Desktop/mobile Playwright | **10 passed** using the real API and current versioned artifacts |
| Dependency checks | `pip check` passed; `npm audit` reported zero vulnerabilities at verification |
| Dataset inspection | All 1,250 VM files, 11,221,800 raw records, zero source-read errors |
| Training | Causal VM detector recalibrated; CPU/memory and simulator fitted weights preserved and verified; five production bundles plus separate NAB benchmark artifacts |
| Independent evaluation | Reloaded all five artifacts; selected validation/test/held-out-VM forecast metrics recomputed and matched |
| Controller batch | Six scenarios Ã— three policies Ã— three seeds = **54 runs**; zero request-conservation error in every run |
| Live API | Dataset/model routes, CPU/memory inference, generated plots, bounded SSE and computed CSV export passed; 46 OpenAPI operations |
| Headless recovery | Tick 14: three healthy servers, crash resolved, `used_ml=true` |

## Resolved audit issues

- Copied interpreter failure: the old environment is preserved as `.venv.copied-20261117`; `.venv` now uses working `.python/tools/python.exe`. Setup detects unusable environments and stops on installation failures.
- Queued work no longer disappears. Crash losses and overflow count as failures; disruption transfers waiting requests, and assertions enforce arrival conservation.
- Decision-time forecasts observe the current tick and target the next one, with input/target timing and model version. The simulator latency feature now reads the actual telemetry field.
- Chronological targets cannot cross split boundaries; gaps are checked through every intermediate lag/target interval. Models were retrained after these fixes.
- Memory paging affects capacity and latency. Per-server sustained CPU/memory checks use configured thresholds. Availability/headroom, recurring budget, cooldown and recovery limits guard both manual and automatic actions.
- Threshold policy execution is independent of ML. AI fallback is explicit. Exhausted recovery stops and leaves active incidents.
- Settings validate before mutation, expose initial count/budget/headroom, and reject incompatible artifact horizons. YAML defaults now feed execution.
- Open and exhausted incidents both count as active/unresolved, with separate status metrics and coherent lifecycle events.
- Topology edges and server inspection work. Comparison/model/latency/throughput/anomaly charts, full incident timelines, settings controls and responsive layouts are verified.
- Recursive mapped CSV, JSON/JSONL, Parquet, XLSX and ZIP loading honors units/timestamps and independently disables unsupported resources. Missing/corrupt artifacts and constant-target RÂ² are represented explicitly.

## Fresh measured results and remaining limits

Model version: `cloudpilot-20261117T192436443259Z` (UTC identifier; anomaly release verified on 18 November in Asia/Calcutta; inherited forecast weights retain origin metadata).

- CPU selects random_forest (validation MAE 0.6685, test 0.7270). Memory selects xgboost using temporal and unseen-VM validation: test MAE 1.7573, original-holdout MAE 3.0496 versus the previous 7.1289. Independent 20-VM confirmation MAE is 2.2136 versus previous 2.7593.
- The resource-specific causal detector improves fresh 30-VM raw-burst recall from 40.7% to 77.6% and F1 from 0.5391 to 0.7349; synthetic-negative FPR rises from 0.3146% to 1.0213%. The separate labeled NAB hybrid improves 39-series point recall from 8.4% to 24.0% and macro F1 from 0.1105 to 0.2276, retaining 37/39 event windows; FPR rises from 2.10% to 5.96%. NAB results are post-hoc descriptive group cross-validation, not fresh holdout evidence. False alarms remain high in some regimes. Real primary-VM incident accuracy requires trustworthy annotations; the new incident evaluator reports unverified while they are absent.
- Simulator XGBoost test MAE 3.9998, RMSE 5.0056, RÂ² 0.7946. Its five-second horizon is separate from the 300-second trace horizon.
- All policies lose zero requests under forced recovery failure, but AI costs 320 versus threshold 288 and does not resolve the exhausted fault. No universal AI advantage is claimed.

Training uses 120 VMs spanning the supplied range, with chronological 70/15/15 splits and purged crossing targets. The original 8 holdout VMs and 12 audit VMs remain excluded. Another 20 unused VMs were reserved before expanded-training results for final confirmation. Grouped memory validation uses only chronological training rows, with disjoint VM identities. Fitting and selection never use evaluation labels. Costs and per-tick latency are modeled quantities. Live sessions reside in memory and are not restored after API restart. SHAP, Docker, distributed deployment and production identity/security are outside the implementation. See [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Run and evidence

Use [README.md](README.md) for setup/run/test commands and [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) for the walkthrough. Academic documents and all measured result tables have been refreshed. Screenshots: [desktop topology](docs/figures/fixed_topology.png), [mobile topology](docs/figures/fixed_topology_mobile.png), [settings](docs/figures/fixed_settings.png), [comparison charts](docs/figures/fixed_comparison.png).

The current anomaly release evidence is in [docs/ANOMALY_RECALL_RESULTS.md](docs/ANOMALY_RECALL_RESULTS.md). Incident label schema and validation commands: [docs/INCIDENT_VALIDATION.md](docs/INCIDENT_VALIDATION.md). Historical 54-run controller measurements were preserved; browser recovery/comparison flows were rerun.
