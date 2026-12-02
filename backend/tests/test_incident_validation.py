"""Incident metrics require explicit coverage and never count unknown time normal."""
import numpy as np
import pandas as pd
import pytest

from ml.evaluation.incident_validation import (
    evaluate_incident_windows, run_incident_evaluation, validate_annotations,
)


def _labels():
    return pd.DataFrame([
        {"vm_id": "a", "start_timestamp": 300, "end_timestamp": 900, "label": "incident", "incident_id": "incident-a"},
        {"vm_id": "a", "start_timestamp": 1200, "end_timestamp": 1500, "label": "normal", "incident_id": ""},
        {"vm_id": "b", "start_timestamp": 0, "end_timestamp": 300, "label": "incident", "incident_id": "incident-b"},
    ])


def _scores():
    return pd.DataFrame({"vm_id": ["a"] * 7 + ["b"] * 2,
                         "timestamp": [0, 300, 600, 900, 1200, 1500, 1800, 0, 300],
                         "anomaly": [True, False, True, False, True, False, True, False, False]})


def test_metrics_exclude_unreviewed_time_and_measure_missed_events_and_delay():
    result = evaluate_incident_windows(_scores(), _labels(), model_version="frozen", interval_seconds=300)
    assert result["pointwise"] == {
        "rows": 7, "true_positives": 1, "false_positives": 1, "false_negatives": 4,
        "true_negatives": 1, "precision": .5, "recall": .2, "f1": 2 / 7, "false_positive_rate": .5,
    }
    assert result["coverage"]["unlabelled_rows_excluded"] == 2
    assert result["eventwise"]["recall"] == .5
    assert result["eventwise"]["median_detection_delay_seconds"] == 300
    assert result["eventwise"]["normal_windows_with_alerts"] == 1
    missed = next(row for row in result["intervals"] if row["incident_id"] == "incident-b")
    assert not missed["detected"] and missed["detection_delay_seconds"] is None
    # Huge false-positive changes outside reviewed intervals cannot change metrics.
    changed = _scores()
    changed.loc[changed.timestamp.isin([0, 1800]) & changed.vm_id.eq("a"), "anomaly"] = False
    assert evaluate_incident_windows(changed, _labels(), model_version="frozen", interval_seconds=300)["pointwise"] == result["pointwise"]


@pytest.mark.parametrize("problem", ["missing", "empty", "no_normals", "bad_label", "reversed", "nan", "overlap", "duplicate_id", "unknown_column"])
def test_invalid_annotations_rejected(problem):
    labels = _labels()
    if problem == "missing":
        labels = labels.drop(columns="label")
    elif problem == "empty":
        labels = labels.iloc[:0]
    elif problem == "no_normals":
        labels = labels[labels.label == "incident"]
    elif problem == "bad_label":
        labels.loc[0, "label"] = "failure"
    elif problem == "reversed":
        labels.loc[0, "end_timestamp"] = 0
    elif problem == "nan":
        labels.loc[0, "start_timestamp"] = np.nan
    elif problem == "overlap":
        labels.loc[1, "start_timestamp"] = 900  # Inclusive endpoints conflict.
    elif problem == "duplicate_id":
        labels.loc[2, "incident_id"] = "incident-a"
    elif problem == "unknown_column":
        labels["is_synthetic"] = False
    with pytest.raises(ValueError):
        validate_annotations(labels)


def test_intervals_without_scorable_telemetry_are_rejected():
    labels = _labels()
    labels.loc[2, "vm_id"] = "unknown"
    with pytest.raises(ValueError, match="no scorable observations"):
        evaluate_incident_windows(_scores(), labels, model_version="frozen", interval_seconds=300)


@pytest.mark.parametrize("problem", ["duplicate", "nan", "string_flag"])
def test_invalid_predictions_rejected(problem):
    scored = _scores()
    if problem == "duplicate":
        scored = pd.concat([scored, scored.iloc[:1]])
    elif problem == "nan":
        scored["timestamp"] = scored.timestamp.astype(float)
        scored.loc[0, "timestamp"] = np.inf
    else:
        scored["anomaly"] = scored.anomaly.astype(str)
    with pytest.raises(ValueError):
        evaluate_incident_windows(scored, _labels(), model_version="frozen", interval_seconds=300)


def test_incomplete_observed_coverage_is_reported_without_imputing_labels():
    scored = _scores().drop(index=2)
    result = evaluate_incident_windows(scored, _labels(), model_version="frozen", interval_seconds=300)
    assert result["coverage"]["intervals_with_observed_gaps"] == 1
    assert result["pointwise"]["rows"] == 6
    assert result["eventwise"]["recall"] == 0


def test_missing_or_header_only_annotations_never_report_accuracy_verified(tmp_path):
    path = tmp_path / "incidents.csv"
    missing = run_incident_evaluation(tmp_path, path)
    assert missing["status"] == "unavailable"
    assert missing["real_incident_accuracy"] == "unverified"
    path.write_text("vm_id,start_timestamp,end_timestamp,label,incident_id\n")
    empty = run_incident_evaluation(tmp_path, path)
    assert empty["status"] == "unavailable"
    assert "header-only" in empty["reason"]


def test_runner_rejects_fitting_vms_before_scoring(tmp_path, monkeypatch):
    from ml.inference import service
    path = tmp_path / "incidents.csv"
    _labels().to_csv(path, index=False)

    class FittingStore:
        def __init__(self, root):
            self.anomaly = {"train_vm_ids": ["a"], "dataset_mapping": {"primary_dataset": {}}}

    monkeypatch.setattr(service, "ModelStore", FittingStore)
    monkeypatch.setattr(service, "detect_vm_anomaly", lambda *args, **kwargs: pytest.fail("Must reject fitting IDs before inference."))
    result = run_incident_evaluation(tmp_path, path)
    assert result["status"] == "unavailable"
    assert "excluded from fitting and calibration" in result["reason"]


def test_runner_uses_frozen_production_predictions_and_hashes_sources(tmp_path, monkeypatch):
    from ml.inference import service
    path = tmp_path / "incidents.csv"
    _labels().to_csv(path, index=False)
    model_path = tmp_path / "models/anomaly_detector.joblib"
    model_path.parent.mkdir()
    model_path.write_bytes(b"test fixture artifact, not trained telemetry")

    class FrozenStore:
        def __init__(self, root):
            self.anomaly = {"train_vm_ids": ["fit-only"], "calibration_vm_ids": ["calibration-only"],
                            "model_version": "fixture-v1", "dataset_mapping": {
                                "primary_dataset": {"timestamp": {"sample_interval_seconds": 300}}}}

    calls = []
    def production_prediction(store, vm_id, limit):
        calls.append((vm_id, limit))
        return {"available": True, "rows": _scores().loc[_scores().vm_id == vm_id].drop(columns="vm_id").to_dict("records")}

    monkeypatch.setattr(service, "ModelStore", FrozenStore)
    monkeypatch.setattr(service, "detect_vm_anomaly", production_prediction)
    result = run_incident_evaluation(tmp_path, path)
    assert result["status"] == "scored_user_annotations"
    assert result["model_version"] == "fixture-v1"
    assert result["independent_vm_check"]["fitting_calibration_vm_count"] == 2
    assert len(result["annotation_sha256"]) == len(result["model_sha256"]) == 64
    assert result["eventwise"]["recall"] == .5
    assert set(vm_id for vm_id, _ in calls) == {"a", "b"}
    assert all(limit > len(_scores()) for _, limit in calls)
