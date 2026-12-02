# Primary VM incident validation

Inspected 18 November 2026 (Asia/Calcutta). Real incident accuracy in the primary VM traces remains **unverified because incident ground truth was not supplied**. This cannot be established by treating detector alerts as labels or by reporting injected anomalies as real incidents.

The supplied `data/2013-8` corpus contains 1,250 VM telemetry CSVs. The recorded complete-corpus inspection in `data/processed/dataset_profile.json` found a common 11-column schema: timestamp, CPU configuration/usage, memory capacity/usage, disk throughput and network throughput. It contains no incident flag, incident interval, confirmed failure type, or operator adjudication. The existing mapping therefore declares failure classification unavailable. The current data directory also contains NAB, processed telemetry and simulator results; there is no separately supplied primary-VM incident annotation table.

`data/NAB-master/labels/combined_windows.json` supplies anomaly windows for separate NAB series. Those labels support a labeled external anomaly benchmark. They do not identify incidents in `data/2013-8` and cannot be joined to its VM identifiers. The files under NAB `results/` are other detectors' outputs and are not ground truth. Synthetic spike and burst results establish sensitivity to the declared injections, with no claim about incident cause or production incident accuracy.

The project now has an executable validation path for real labels. It uses the frozen production anomaly artifact and the same `detect_vm_anomaly` inference function as the API. It performs no model fitting, candidate selection, threshold calibration, synthetic injection, or replacement of predictions. It rejects annotation VMs that participated in model fitting or calibration; the original artifact mapping supplies the frozen training cohort when explicit bundle IDs are absent. It records the model version and SHA-256 hashes of both the artifact and annotation CSV.

Provide a CSV with these columns:

| Column | Meaning |
|---|---|
| `vm_id` | Exact identifier of an existing mapped VM telemetry source. |
| `start_timestamp` | Inclusive interval start in Unix seconds, matching the interpreted telemetry timestamps. |
| `end_timestamp` | Inclusive interval end in Unix seconds; must be at or after the start. |
| `label` | Exactly `incident` or `normal`. A normal interval must have been reviewed for absence of an incident. |
| `incident_id` | Optional column. If supplied, incident rows need unique nonempty IDs; normal rows may leave it blank. |

`config/incident_annotations.template.csv` is a **header-only schema template**, with no invented events. Populate a separate file using independent operator records or another trustworthy source. Use a consistent, documented incident definition, retain the source of the adjudications, and include representative reviewed-normal periods as well as incident periods. Absence of an incident record does not make a telemetry row a verified negative. Freeze the label set before looking at model predictions; subsequent tuning requires a new untouched evaluation set.

Intervals for the same VM must not overlap, including their endpoints. Both incident and reviewed-normal intervals are required. Missing timestamps, invalid labels, duplicate incident IDs, ambiguous scored rows, missing VM sources, and annotations with no scorable observations are rejected. Unix seconds are intentional: the source CSV header says milliseconds, but inspection measured five-minute steps in Unix-second values. ISO strings and numeric timestamps in milliseconds should be converted before annotation import.

Run from the repository root:

```powershell
.\.venv\Scripts\python.exe scripts/evaluate_incidents.py --annotations C:\path\to\reviewed_incidents.csv
```

The default annotation path is `config/incident_annotations.csv`; an optional `incident_validation.annotations` entry in the dataset mapping can override it. The default report is `docs/incident_validation_results.json`; `--output` changes that destination. Missing or invalid labels produce `status: unavailable`, `real_incident_accuracy: unverified`, and exit code 2. A successful run produces `status: scored_user_annotations` and exit code 0. Success means scoring against supplied annotations; the project cannot independently certify their provenance.

Reported pointwise metrics are precision, recall, F1, false-positive rate and confusion counts **only within explicitly annotated intervals**. Unlabelled rows are excluded and counted. Event recall is the proportion of incident windows containing at least one alert; it is distinct from pointwise recall. Detection delay is the first alert timestamp minus the annotated start, summarized only across detected incidents. Missed incidents retain null delay. The report also includes delay from the first observed point, reviewed-normal windows with alerts, observed time boundaries and gaps for each interval. Metrics describe available, scorable observations: missing telemetry and feature warmup are not imputed. Broad windows can make event recall easier, so interval definitions and observed coverage must accompany any incident-accuracy claim.

This validator enables a reproducible real-incident check when trustworthy labels are available. It does not remove the present lack of primary-VM incident ground truth, and it does not turn anomaly-window labels into failure classes.
