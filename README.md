# CloudPilot AI

Local self-healing infrastructure simulator, FastAPI/SQLite backend, and eight-page Next.js dashboard. Trace-trained forecasts and the simulator-trained controller use separate model artifacts. Original supplied data stays read-only.

## Windows setup

Use Node.js 20.19+ (this workspace was verified with Node 24) and Python 3.12. The setup script checks that Python actually executes, preserves unusable copied environments, installs locked dependencies, and stops if a command fails.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

If Python 3.12 is absent, bootstrap the official Python Software Foundation build into `.python/`. This option requires internet access and makes no registry or PATH changes:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -BootstrapPython
```

An existing installation can be selected with `-PythonPath "C:\path\to\python.exe"`. Do not copy `.venv` between computers; recreate it with setup. The repaired environment in this workspace uses `.python/tools/python.exe`. The original copied environment is preserved in `.venv.copied-20261117/`.

## Run

On Windows, double-click `Start_CloudPilot.bat` in the project folder. It checks dependencies, builds the frontend when missing or changed, starts the backend and frontend, and opens the dashboard once both are ready. Keep the launcher window open; press **Q** or **Ctrl+C** there to stop both servers. Logs are saved in `.logs/`. It reports occupied ports without stopping other programs. Run the setup instructions above first on a new computer. Use `Start_CloudPilot.bat -Rebuild` to force a fresh frontend build.

From the project root in one terminal:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

In another terminal:

```powershell
Set-Location frontend
npm run dev
```

Open the [dashboard](http://localhost:3000) or [API documentation](http://127.0.0.1:8000/docs). The dashboard creates an independent session and connects with Server-Sent Events. `NEXT_PUBLIC_API_URL` defaults to `http://127.0.0.1:8000`. SQLite defaults to `backend/cloudpilot.db` regardless of the launch directory; `DATABASE_URL` overrides it.

For production-mode local UI, run `npm run build` then `npm run start` from `frontend`. A headless crash/recovery demonstration is available without either server:

```powershell
.\.venv\Scripts\python.exe scripts\run_demo.py
```

## Data, training, and experiments

```powershell
.\.venv\Scripts\python.exe scripts\inspect_dataset.py
.\.venv\Scripts\python.exe scripts\prepare_data.py
.\.venv\Scripts\python.exe scripts\train_models.py
.\.venv\Scripts\python.exe scripts\evaluate_models.py
.\.venv\Scripts\python.exe scripts\verify_accuracy.py
.\.venv\Scripts\python.exe scripts\write_accuracy_report.py
.\.venv\Scripts\python.exe scripts\run_experiments.py
```

Inspect the supplied files before editing `config/dataset_mapping.yaml`. It declares the source path, formats, column meanings, timestamp units, sampling interval, optional entity ID, resource units, sample size, and horizon. Recursive CSV, JSON/JSONL, Parquet, XLSX, and ZIP members are supported. Missing resource measurements stay missing; unsupported CPU or memory tasks are disabled independently. No failure classifier is trained without trustworthy labels.

Clean data goes to `data/processed/`; generated experiments go to `data/synthetic/`. Training compares XGBoost, random forest, last-observed, and rolling-mean baselines using purged chronological splits and disjoint held-out VMs. Selection uses validation MAE. Evaluation independently recomputes selected forecast metrics from serialized models. Restart the API after training to load the new artifacts.

Trace forecasts use the trained horizon (currently one 300-second sample); the controller forecast uses one 5-second simulation tick. Unsupported horizon changes are rejected. To change the trace horizon, edit the mapping, retrain, evaluate, and restart the API. Settings display the supported artifact horizon instead of relabelling predictions.

`config/settings.yaml` supplies simulator equations, bounds, objective weights, seed, and speed defaults. The hard recurring budget is `replicas * cost_per_server_tick <= cost_budget_per_tick`; cost is an internal simulation unit. Disruptive actions also require serving replicas and capacity headroom. Initial replica edits apply only to a paused session at tick 0, after reset if needed. Settings are validated atomically and apply to that session.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -q
Set-Location frontend
npm test
npm run build
npx playwright install chromium
npm run test:e2e
```

Start the backend on port 8000 before the browser suite. Playwright starts the production frontend itself and checks desktop/mobile navigation, topology connections and inspection, CPU/memory inference and model plots, recovery timelines, settings validation, and seeded comparison charts. Browser binaries are a separate one-time download. Test reports are under `frontend/test-results/`.

## Results and limits

Read `IMPLEMENTATION_STATUS.md`, `docs/REMEDIATION_RESULTS.md`, `docs/MODEL_EVALUATION.md`, and `docs/RESULTS.md` for executed evidence. The original audit is retained as historical evidence in `docs/PROGRESS_AUDIT.md`.

Training uses 120 VMs spanning the supplied range, with chronological 70/15/15 splits and purged crossing targets. The original 8 holdout VMs and 12 audit VMs remain excluded. Another 20 unused VMs were reserved before expanded-training results for final confirmation. Grouped memory validation uses only chronological training rows, with disjoint VM identities. Fitting and selection never use evaluation labels. 

CPU selects random_forest (validation MAE 0.6685, test 0.7270). Memory selects xgboost using temporal and unseen-VM validation: test MAE 1.7573, original-holdout MAE 3.0496 versus the previous 7.1289. Independent 20-VM confirmation MAE is 2.2136 versus previous 2.7593. 

The resource-specific causal detector improves fresh 30-VM raw-burst recall from 40.7% to 77.6% and F1 from 0.5391 to 0.7349; synthetic-negative FPR rises from 0.3146% to 1.0213%. The separate labeled NAB hybrid improves 39-series point recall from 8.4% to 24.0% and macro F1 from 0.1105 to 0.2276, retaining 37/39 event windows; FPR rises from 2.10% to 5.96%. NAB results are post-hoc descriptive group cross-validation, not fresh holdout evidence. False alarms remain high in some regimes. Real primary-VM incident accuracy requires trustworthy annotations; the new incident evaluator reports unverified while they are absent. Full measured methods and limits: [model evaluation](docs/MODEL_EVALUATION.md), [accuracy improvement results](docs/ML_IMPROVEMENT_RESULTS.md). The simulator remains a local academic model, with separate trained controller artifacts and no public-cloud deployment.

To reproduce only the anomaly repair while preserving forecast weights, run `scripts/evaluate_nab_diversity.py`, `scripts/evaluate_nab_hybrid.py`, `scripts/improve_anomaly.py`, and `scripts/verify_anomaly_release.py` with the project Python. See [anomaly recall results](docs/ANOMALY_RECALL_RESULTS.md) for the full protocol and false-alarm tradeoffs.

Real incident scoring requires reviewed labels. Populate a separate CSV using [the header-only template](config/incident_annotations.template.csv), then run `scripts/evaluate_incidents.py --annotations C:\path\to\reviewed.csv`. See [incident validation](docs/INCIDENT_VALIDATION.md); missing labels deliberately produce an unavailable report and exit code 2.
