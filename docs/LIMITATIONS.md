# Limitations

## Data and generalization

The VM folder has no provenance file. Bitbrains attribution is inferred from the schema, file count, and dates, compared with the cited literature; the original distribution has not been authenticated. The timestamp header says milliseconds although the measured values and cadence indicate Unix seconds. The mapping records that interpretation.

About 12.1% of raw steps are not 300 seconds after sorting and deduplication. Irregular history and invalid target timestamps are excluded. Eligible model rows therefore represent regular observations more strongly than gaps. Training uses 120 of 1,250 VMs, with separate 8-VM holdout, 12-VM audit and 20-VM confirmation cohorts; the full 11.2-million-row corpus is not fitted.

CPU above 100% is retained. Memory percentages outside `[0, 150]`, and rows with zero capacity, are missing. The full profile reports 1,589,208 zero-capacity rows. Missing measurements are not genuine zero utilization. Configurable loaders cover mapped CSV, JSON/JSONL, Parquet, XLSX, and ZIP members, but a new corpus still needs an explicit checked mapping, units, timestamp interpretation, and sampling interval. Discovery cannot establish provenance or guarantee semantic equivalence.

Training uses 120 VMs spanning the supplied range, with chronological 70/15/15 splits and purged crossing targets. The original 8 holdout VMs and 12 audit VMs remain excluded. Another 20 unused VMs were reserved before expanded-training results for final confirmation. Grouped memory validation uses only chronological training rows, with disjoint VM identities. Fitting and selection never use evaluation labels. CPU selects random_forest (validation MAE 0.6685, test 0.7270). Memory selects xgboost using temporal and unseen-VM validation: test MAE 1.7573, original-holdout MAE 3.0496 versus the previous 7.1289. Independent 20-VM confirmation MAE is 2.2136 versus previous 2.7593. Finite validation groups cannot establish universal transfer. Changing data, mapping, interval or horizon requires compatible retraining.

No trustworthy failure-class labels exist in the VM trace. The failure classifier remains unavailable. Simulator fault types and NAB windows cannot be relabelled as real VM failure classes.

## Anomaly detection

The VM trace has no ground-truth incident annotations. An unmodified held-out alert rate describes how often a detector flags observations; it does not measure detection accuracy. Injected feature-space spikes are a narrow synthetic sensitivity probe, not real outage recall. NAB uses first-60% fitting prefixes and last-40% scoring tails, with whole-series exclusion for supervised cross-validation. The headline 39-series subset excludes eight hyperparameter-selection series. The final hybrid was composed after inspecting component outcomes; these are descriptive development metrics, not a new untouched estimate or official NAB scoring. Fresh measured values and protocols appear in `docs/MODEL_EVALUATION.md`.

The VM detector calibrates resource-specific history windows and cutoffs using varied raw validation bursts under an unchanged-validation alert-rate constraint. The deployed VM detector is explicitly statistical; the simulator still uses Isolation Forest. The resource-specific causal detector improves fresh 30-VM raw-burst recall from 40.7% to 77.6% and F1 from 0.5391 to 0.7349; synthetic-negative FPR rises from 0.3146% to 1.0213%. The separate labeled NAB hybrid improves 39-series point recall from 8.4% to 24.0% and macro F1 from 0.1105 to 0.2276, retaining 37/39 event windows; FPR rises from 2.10% to 5.96%. NAB results are post-hoc descriptive group cross-validation, not fresh holdout evidence. False alarms remain high in some regimes. Real primary-VM incident accuracy requires trustworthy annotations; the new incident evaluator reports unverified while they are absent. An anomaly flag alone cannot authorize a restart or replacement. SHAP is optional and absent.

## Simulator and controller

The simulator uses deterministic queue/resource equations, not a real cloud provider. CPU faults reduce throughput; memory above 75% introduces a documented paging factor that reaches 10% throughput at 100% memory. These relationships are assumptions, not causal relationships fitted from the VM trace. Adaptive routing can let spare peers absorb a fault without lost requests, while the affected server still incurs lower throughput and higher latency.

The simulator forecast predicts one five-second tick. Trace forecasts use the configured trace interval and horizon (300 seconds by default). They are separate models and domains. The controller observes the completed current tick before forecasting the next one; compatible timing and version metadata do not establish transfer to a production workload.

The AI controller is a learned forecast plus a hand-written discrete-action objective. It is not a learned recovery policy or reinforcement-learning system. Startup credit, SLA weights, disruption penalties, memory-risk terms, and local CPU projections are declared heuristics. Their numerical scores are not calibrated probabilities or guaranteed action outcomes. Per-server pressure checks prevent a cluster average from hiding a hot server, but forecasts and capacity projections can still be wrong.

Hard budget, replica bounds, cooldown, retry, minimum-serving, and headroom checks constrain actions. They cannot prevent exogenous simultaneous crashes or guarantee an SLA under arbitrarily high offered load. The recurring cost ceiling can block necessary scale-up. It is a per-tick ceiling, not a cumulative monetary budget. A forced failed recovery remains exhausted with an active incident; it is not silently recorded as a successful repair.

Every tick and manual action enforce request conservation. Waiting work transfers before disruptive actions where possible, and unplaceable work fails explicitly. This closes the earlier accounting gap; it does not model request retry semantics, payload replay, durable queues, individual deadlines, or network transport. A crash loses its queued work. Recovery durations include natural fault expiry as well as controller mitigation, so the fixed controller can have a resolved incident without taking an action.

Latency p95 is a percentile of per-tick aggregate latency, not individual requests. Cost is an internal per-server-per-tick score, not currency or a cloud invoice. The completed interval bills the servers present before its end-of-tick decision. Open and exhausted alerts are separately reported and both count toward active/unresolved incidents. Safe decommissioning closes an alert with an explicit event; it does not claim the removed hardware passed a health check.

The six scenario families and finite deterministic seeds exercise selected conditions. Their means and population standard deviations are descriptive, not a large-sample confidence interval. The measured comparisons in `docs/RESULTS.md` must be read per metric. No universal AI advantage is claimed, and no policy weights should be retuned to make an evaluation table look better.

## Software and deployment

This is a local academic application backed by SQLite and in-process simulation sessions. Session locks isolate concurrent stepping and settings mutation; they do not provide distributed workers, high availability, authentication, production authorization, or durable engine restoration after a process restart. Stored telemetry and results are evidence, while active simulation state lives in memory.

Automated checks and browser acceptance evidence are listed in `IMPLEMENTATION_STATUS.md`. Passing those checks establishes the exercised behavior, not every possible fault sequence, browser, screen size, or clean-machine configuration. Windows setup now validates the interpreter and environment instead of trusting a copied executable; a Python installation and package availability are still external prerequisites.

Optional SHAP, drift detection, what-if analysis, and Docker are not implemented. They are not substitutes for accurate accounting, compatible models, and reproducible evaluation.
