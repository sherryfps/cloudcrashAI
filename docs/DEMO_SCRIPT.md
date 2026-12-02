# Demonstration script

Verified revision: 18 November 2026 (Asia/Calcutta). Use README.md for setup and start the API and UI in separate terminals.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

```powershell
Set-Location frontend
npm run dev
```

Open [Self-healing](http://localhost:3000/control) and [API docs](http://127.0.0.1:8000/docs). The dashboard creates a session and opens its stream. The headless equivalent is `.\.venv\Scripts\python.exe scripts\run_demo.py`.

## 1. Establish the model boundary

Show Models. CPU selects `random_forest` by temporal validation MAE; memory selects `xgboost` by temporal plus unseen-VM validation. Show the candidate errors, the original-holdout memory improvement, and the independent 20-VM confirmation card. Contrast the strong extreme-spike probe with the weaker raw-burst and NAB recall; do not call these real failure accuracy. No real failure classifier is trained. Predictions scores a supplied VM using the trace artifacts, with a 300-second horizon, version, and input/target times.

The live controller uses a different XGBoost and Isolation Forest trained on simulator telemetry. Its horizon is one five-second tick. Do not describe this as transfer from the VM model.

## 2. Healthy cluster and topology

Reset, choose AI, and step six times. The forecast becomes available after enough history; early decisions explicitly say `threshold_fallback` and `used_ml=false`. Once available, the forecast input tick equals the decision tick and target tick is the next tick.

Open Topology. Connections should be visible. Click app-1 and inspect its measured CPU, memory, capacity, queue and health. Overview charts show resource, latency and throughput data from the same session.

## 3. Forecast-assisted scaling

On Self-healing, apply workload multiplier 2, start, and observe decisions and the action timeline. Capacity additions pass the hard budget and cooldown constraints. New servers start before accepting traffic and become fully healthy after verification. Pause to read the selected objective and its alternatives.

Comparison can run the traffic-spike scenario with all three policies on the same seeds. Read its charts and mean/standard-deviation table. The request computes the experiments; it is not an animated canned result.

## 4. Crash and verified recovery

Reset to a calm session, step six times, select app-2, inject Crash and step once. Under AI or threshold, app-2 begins restart. Continue stepping until health is verified. Incidents shows detection, action, verification and resolution events. The headless demo reaches tick 14 with three healthy servers and no active crash incident.

Repeat with Fixed to show that it leaves the server offline. The incident remains active/unresolved even though two peers can absorb this workload without failed requests.

## 5. Resource faults and failed recovery

Run CPU overload and memory pressure in Comparison. Per-server checks use the configured thresholds even when the cluster mean is low. Memory paging changes capacity and latency. The persistent leak is not cured by restarting; the active policies can replace the process. Fixed infrastructure leaves an active memory incident.

Run Failed recovery. Restart attempts and fallback can fail. Retry limits terminate the loop and leave exhausted incidents. In the final three-seed runs every policy loses zero requests, but AI costs 320 versus threshold 288 and does not resolve the forced exhausted fault. Show this limitation plainly.

## 6. Settings and export

Reset and pause before changing initial server count. Settings exposes replica bounds, thresholds, recurring cost budget, headroom and speed. A rejected min/max combination leaves live state unchanged. The trace horizon selector lists only the compatible saved horizon; another horizon requires mapping changes, retraining, evaluation and API restart.

After running Comparison, use its CSV download. The API export is `/api/experiments/<id>/export`. The documented batch is `data/synthetic/controller_comparison.json`; `scripts/write_results.py` creates the measured Markdown tables from that file.

## Values to explain

CPU selects random_forest (validation MAE 0.6685, test 0.7270). Memory selects xgboost using temporal and unseen-VM validation: test MAE 1.7573, original-holdout MAE 3.0496 versus the previous 7.1289. Independent 20-VM confirmation MAE is 2.2136 versus previous 2.7593. The resource-specific causal detector improves fresh 30-VM raw-burst recall from 40.7% to 77.6% and F1 from 0.5391 to 0.7349; synthetic-negative FPR rises from 0.3146% to 1.0213%. The separate labeled NAB hybrid improves 39-series point recall from 8.4% to 24.0% and macro F1 from 0.1105 to 0.2276, retaining 37/39 event windows; FPR rises from 2.10% to 5.96%. NAB results are post-hoc descriptive group cross-validation, not fresh holdout evidence. False alarms remain high in some regimes. Real primary-VM incident accuracy requires trustworthy annotations; the new incident evaluator reports unverified while they are absent.

Traffic-spike mean failed requests: fixed 836.333, threshold 0, AI 0. Corresponding active-policy costs: threshold 1,650.667, AI 1,434.667. All 54 runs have zero request-conservation error. Full tables and remaining modeling limits are in RESULTS.md, MODEL_EVALUATION.md and LIMITATIONS.md.
