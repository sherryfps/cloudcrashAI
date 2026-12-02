"""Evaluate frozen anomaly predictions against explicitly reviewed intervals.

Intervals are inclusive Unix seconds. Only observations inside an annotated
incident or reviewed-normal interval enter pointwise metrics. Unlabelled time
is unknown, never an implicit negative.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd


ANNOTATION_COLUMNS = ["vm_id", "start_timestamp", "end_timestamp", "label"]


def validate_annotations(annotations: pd.DataFrame) -> pd.DataFrame:
    """Reject ambiguous labels before consulting model predictions."""
    missing = set(ANNOTATION_COLUMNS) - set(annotations.columns)
    if missing:
        raise ValueError(f"Annotation columns are missing: {', '.join(sorted(missing))}.")
    unknown = set(annotations.columns) - set(ANNOTATION_COLUMNS + ["incident_id"])
    if unknown:
        raise ValueError(f"Unknown annotation columns: {', '.join(sorted(unknown))}.")
    if annotations.empty:
        raise ValueError("No incident annotations were supplied; a header-only template is not ground truth.")
    data = annotations.copy()
    if data[ANNOTATION_COLUMNS].isna().any().any():
        raise ValueError("Annotation fields must not be empty.")
    data["vm_id"] = data.vm_id.astype(str).str.strip()
    if data.vm_id.eq("").any():
        raise ValueError("Each annotation needs a nonempty vm_id.")
    for column in ("start_timestamp", "end_timestamp"):
        data[column] = pd.to_numeric(data[column], errors="coerce")
        if not np.isfinite(data[column]).all():
            raise ValueError("Annotation timestamps must be finite Unix seconds.")
    if (data.end_timestamp < data.start_timestamp).any():
        raise ValueError("Annotation end_timestamp must be >= start_timestamp.")
    if not data.label.isin(["incident", "normal"]).all():
        raise ValueError("Annotation label must be exactly incident or normal.")
    if set(data.label) != {"incident", "normal"}:
        raise ValueError("Both incident and explicitly reviewed normal intervals are required.")
    if "incident_id" not in data:
        data["incident_id"] = [f"interval-{i + 1}" for i in range(len(data))]
    else:
        data["incident_id"] = data.incident_id.fillna("").astype(str).str.strip()
        incident = data.label.eq("incident")
        if data.loc[incident, "incident_id"].eq("").any() or data.loc[incident, "incident_id"].duplicated().any():
            raise ValueError("Incident rows need unique, nonempty incident_id values when that column is present.")
    data = data.sort_values(["vm_id", "start_timestamp", "end_timestamp"]).reset_index(drop=True)
    for vm_id, group in data.groupby("vm_id", sort=False):
        if (group.start_timestamp.iloc[1:].to_numpy() <= group.end_timestamp.iloc[:-1].to_numpy()).any():
            raise ValueError(f"Annotation intervals overlap for VM {vm_id}; inclusive endpoints must not overlap.")
    return data


def _point_scores(actual, predicted):
    actual, predicted = np.asarray(actual, bool), np.asarray(predicted, bool)
    tp = int(np.sum(actual & predicted))
    fp = int(np.sum(~actual & predicted))
    fn = int(np.sum(actual & ~predicted))
    tn = int(np.sum(~actual & ~predicted))
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {"rows": len(actual), "true_positives": tp, "false_positives": fp,
            "false_negatives": fn, "true_negatives": tn, "precision": precision,
            "recall": recall, "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0,
            "false_positive_rate": fp / (fp + tn) if fp + tn else 0.0}


def evaluate_incident_windows(scored: pd.DataFrame, annotations: pd.DataFrame,
                              *, model_version: str, interval_seconds: int) -> dict:
    """Score supplied rows with no threshold selection or model fitting.

    Every annotation must intersect at least one scored observation. Incomplete
    coverage is reported per interval; metrics describe observed rows only.
    """
    labels = validate_annotations(annotations)
    required = {"vm_id", "timestamp", "anomaly"}
    if not required.issubset(scored.columns) or scored.empty:
        raise ValueError("Nonempty scored telemetry needs vm_id, timestamp, and anomaly columns.")
    if not isinstance(interval_seconds, int) or interval_seconds < 1:
        raise ValueError("interval_seconds must be a positive integer.")
    rows = scored.copy().reset_index(drop=True)
    if rows[list(required)].isna().any().any():
        raise ValueError("Scored telemetry fields must not be empty.")
    rows["vm_id"] = rows.vm_id.astype(str).str.strip()
    rows["timestamp"] = pd.to_numeric(rows.timestamp, errors="coerce")
    if not np.isfinite(rows.timestamp).all():
        raise ValueError("Scored timestamps must be finite Unix seconds.")
    if not rows.anomaly.map(lambda value: isinstance(value, (bool, np.bool_, int, np.integer)) and value in (0, 1)).all():
        raise ValueError("Scored anomaly flags must be booleans or integer 0/1.")
    if rows.duplicated(["vm_id", "timestamp"]).any():
        raise ValueError("Duplicate scored VM/timestamp observations are ambiguous.")
    actual = pd.Series(False, index=rows.index)
    covered = pd.Series(False, index=rows.index)
    intervals = []
    for annotation in labels.itertuples(index=False):
        selected = rows.vm_id.eq(annotation.vm_id) & rows.timestamp.between(annotation.start_timestamp, annotation.end_timestamp)
        observed = rows.loc[selected].sort_values("timestamp")
        if observed.empty:
            raise ValueError(f"Annotation {annotation.incident_id} for VM {annotation.vm_id} has no scorable observations.")
        covered |= selected
        is_incident = annotation.label == "incident"
        actual.loc[selected] = is_incident
        flags = observed.anomaly.astype(bool)
        first_alert = float(observed.loc[flags, "timestamp"].iloc[0]) if flags.any() else None
        gap_count = int((observed.timestamp.diff().dropna() > interval_seconds).sum())
        intervals.append({"vm_id": annotation.vm_id, "incident_id": annotation.incident_id,
                          "label": annotation.label, "start_timestamp": float(annotation.start_timestamp),
                          "end_timestamp": float(annotation.end_timestamp), "observed_rows": len(observed),
                          "first_observed_timestamp": float(observed.timestamp.iloc[0]),
                          "last_observed_timestamp": float(observed.timestamp.iloc[-1]),
                          "observed_gap_count": gap_count, "alert_rows": int(flags.sum()),
                          "detected": bool(flags.any()) if is_incident else None,
                          "first_alert_timestamp": first_alert,
                          "detection_delay_seconds": first_alert - float(annotation.start_timestamp) if is_incident and first_alert is not None else None,
                          "delay_from_first_observation_seconds": first_alert - float(observed.timestamp.iloc[0]) if is_incident and first_alert is not None else None})
    incidents = [row for row in intervals if row["label"] == "incident"]
    normals = [row for row in intervals if row["label"] == "normal"]
    pointwise = _point_scores(actual.loc[covered], rows.loc[covered, "anomaly"])
    # Annotation validation requires both classes, and every interval has rows.
    assert pointwise["true_positives"] + pointwise["false_negatives"] > 0
    assert pointwise["false_positives"] + pointwise["true_negatives"] > 0
    delays = [row["detection_delay_seconds"] for row in incidents if row["detected"]]
    return {"status": "scored_user_annotations", "real_incident_accuracy": "evaluated_against_user_annotations",
            "model_version": model_version, "interval_seconds": interval_seconds,
            "protocol": "Frozen production predictions; inclusive reviewed intervals; unlabelled rows excluded; no fitting or threshold selection. Metrics cover observed rows only. Incident windows describe anomaly presence, not failure classes.",
            "pointwise": pointwise,
            "eventwise": {"incidents": len(incidents), "detected_incidents": sum(row["detected"] for row in incidents),
                          "recall": sum(row["detected"] for row in incidents) / len(incidents),
                          "median_detection_delay_seconds": float(np.median(delays)) if delays else None,
                          "reviewed_normal_windows": len(normals),
                          "normal_windows_with_alerts": sum(row["alert_rows"] > 0 for row in normals)},
            "coverage": {"input_scored_rows": len(rows), "reviewed_rows": int(covered.sum()),
                         "unlabelled_rows_excluded": int((~covered).sum()), "annotated_intervals": len(intervals),
                         "intervals_with_observed_gaps": sum(row["observed_gap_count"] > 0 for row in intervals)},
            "intervals": intervals}


def unavailable_report(reason: str, annotation_path: Path) -> dict:
    return {"status": "unavailable", "real_incident_accuracy": "unverified", "reason": reason,
            "annotation_path": str(annotation_path),
            "required_columns": ANNOTATION_COLUMNS,
            "required_labels": ["incident", "normal"],
            "note": "NAB anomaly windows and synthetic injections do not verify incidents in the primary VM telemetry."}


def run_incident_evaluation(root: Path, annotation_path: Path) -> dict:
    """Load reviewed labels, require unseen VMs, and score the deployed artifact."""
    if not annotation_path.exists():
        return unavailable_report("Primary VM incident annotations are not supplied.", annotation_path)
    try:
        annotations = validate_annotations(pd.read_csv(annotation_path, dtype={"vm_id": str, "incident_id": str}))
        from ml.inference.service import ModelStore, detect_vm_anomaly
        from ml.preprocessing.dataset import load_mapping
        store = ModelStore(root)
        if store.anomaly is None:
            raise ValueError(f"The deployed anomaly artifact is unavailable: {store.load_errors}.")
        mapping = store.anomaly.get("dataset_mapping") or load_mapping(root)
        training_ids = set(map(str, store.anomaly.get("train_vm_ids", mapping.get("training", {}).get("fixed_train_vm_ids", []))))
        training_ids.update(map(str, store.anomaly.get("calibration_vm_ids", [])))
        if not training_ids:
            raise ValueError("The artifact does not identify fitting/calibration VMs; independent incident evaluation cannot be established.")
        overlap = training_ids.intersection(annotations.vm_id)
        if overlap:
            raise ValueError(f"Incident evaluation requires VMs excluded from fitting and calibration; overlapping IDs: {', '.join(sorted(overlap))}.")
        scored = []
        for vm_id in annotations.vm_id.unique():
            result = detect_vm_anomaly(store, vm_id, limit=2_147_483_647)
            if not result["available"]:
                raise ValueError(f"Cannot score VM {vm_id}: {result.get('reason', 'model unavailable')}.")
            scored.extend({"vm_id": vm_id, **row} for row in result["rows"])
        interval = int(mapping["primary_dataset"]["timestamp"]["sample_interval_seconds"])
        report = evaluate_incident_windows(pd.DataFrame(scored), annotations,
                                          model_version=store.anomaly.get("model_version", "legacy-unversioned"),
                                          interval_seconds=interval)
        report["annotation_path"] = str(annotation_path)
        report["annotation_sha256"] = hashlib.sha256(annotation_path.read_bytes()).hexdigest()
        report["model_sha256"] = hashlib.sha256((root / "models/anomaly_detector.joblib").read_bytes()).hexdigest()
        report["independent_vm_check"] = {"passed": True, "fitting_calibration_vm_count": len(training_ids),
                                          "evaluation_vm_ids": sorted(annotations.vm_id.unique())}
        return report
    except (ValueError, OSError, KeyError) as error:
        return unavailable_report(str(error), annotation_path)


def save_report(report: dict, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
