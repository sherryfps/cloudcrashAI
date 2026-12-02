"""Independently reload an anomaly release and recompute its reserved-VM check."""
from pathlib import Path
import json
import sys

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ml.inference.service import ModelStore, detect_vm_anomaly
from ml.preprocessing.dataset import list_vm_files, load_mapping, load_vm_set
from ml.preprocessing.features import matrix
from ml.training.train import _raw_anomaly_probe


def assert_same_fitted_model(previous, current):
    assert type(previous) is type(current)
    if hasattr(previous, "get_booster"):
        assert previous.get_booster().save_raw() == current.get_booster().save_raw()
        return
    assert previous.get_params() == current.get_params()
    assert len(previous.estimators_) == len(current.estimators_)
    for old_tree, new_tree in zip(previous.estimators_, current.estimators_):
        old_state, new_state = old_tree.tree_.__getstate__(), new_tree.tree_.__getstate__()
        for key in old_state:
            if isinstance(old_state[key], np.ndarray):
                assert np.array_equal(old_state[key], new_state[key]), key
            else:
                assert old_state[key] == new_state[key], key
    if hasattr(previous, "offset_"):
        assert previous.offset_ == current.offset_
        assert previous.max_samples_ == current.max_samples_
        for old_features, new_features in zip(previous.estimators_features_, current.estimators_features_):
            assert np.array_equal(old_features, new_features)


def main():
    store = ModelStore(ROOT)
    assert not store.load_errors, store.load_errors
    version = store.metrics["model_version"]
    baseline = ROOT / "models/archive/pre-recall-fix"
    old_resource = joblib.load(baseline / "resource_forecaster.joblib")
    old_anomaly = joblib.load(baseline / "anomaly_detector.joblib")
    temporal = pd.read_parquet(ROOT / "data/processed/vm_features.parquet")
    for name in ("resource_forecaster.joblib", "preprocessing_pipeline.joblib", "simulator_forecaster.joblib", "simulator_anomaly.joblib", "anomaly_detector.joblib"):
        assert joblib.load(ROOT / "models" / name)["model_version"] == version
    for target in ("cpu", "memory"):
        columns = store.forecaster[f"{target}_columns"]
        rows = temporal[temporal.split == "test"].dropna(subset=columns).head(1000)
        values, _ = matrix(rows, columns, store.forecaster[f"{target}_medians"])
        assert_same_fitted_model(old_resource[f"{target}_model"], store.forecaster[f"{target}_model"])
        # Parallel forest accumulation can differ by floating-point rounding.
        assert np.allclose(old_resource[f"{target}_model"].predict(values), store.forecaster[f"{target}_model"].predict(values), rtol=1e-13, atol=1e-13)
        assert store.metrics[target] == json.loads((baseline / "evaluation_metrics.json").read_text())[target]
    for name in ("simulator_forecaster.joblib", "simulator_anomaly.joblib"):
        old = joblib.load(baseline / name)
        new = joblib.load(ROOT / "models" / name)
        # Compare actual tree fields, avoiding uninitialized padding bytes in a
        # serialized sklearn node buffer that can make a byte hash unstable.
        assert_same_fitted_model(old["model"], new["model"])
    report = json.loads((ROOT / "models/anomaly_recall_comparison.json").read_text())
    reservation = json.loads((ROOT / "docs/anomaly_recall_vm_reservation.json").read_text())
    ids = set(reservation["vm_ids"])
    assert not ids.intersection(reservation["excluded_vm_ids"])
    assert not ids.intersection(store.anomaly["train_vm_ids"] + store.anomaly["calibration_vm_ids"])
    assert ids == set(report["fresh_confirmation"]["vm_ids"])
    mapping = load_mapping(ROOT)
    raw = load_vm_set([path for path in list_vm_files(ROOT / mapping["primary_dataset"]["path"], mapping) if path.stem in ids], mapping)
    assert set(raw.vm_id) == ids
    common = list(dict.fromkeys(old_anomaly["columns"] + store.anomaly["columns"]))
    for label, bundle in (("previous", old_anomaly), ("selected", store.anomaly)):
        saved = report["fresh_confirmation"][label]["raw_bursts"]
        contract = {"anomaly_model": bundle["model"], "anomaly_columns": bundle["columns"], "anomaly_medians": bundle["medians"]}
        actual = _raw_anomaly_probe(contract, raw, store.forecaster["interval_seconds"], saved["seed"], eligibility_columns=common)
        for key in ("rows", "true_positives", "false_positives", "precision", "recall", "f1", "false_positive_rate", "event_recall"):
            assert np.isclose(actual[key], saved[key]), (label, key, actual[key], saved[key])
        print(f"Reloaded {label}: reserved-VM raw-burst metrics reproduced.", flush=True)
    assert store.metrics["anomaly"]["selected_calibration"]["unmodified_validation_alert_rate"] <= .01
    for vm in sorted(ids, key=int)[:3]:
        scored = detect_vm_anomaly(store, vm, limit=30)
        assert scored["available"] and scored["model_version"] == version
        assert all(row["anomaly"] == (row["anomaly_score"] > 0) for row in scored["rows"])
    result = {"model_version": version, "forecast_predictions_unchanged": True, "simulator_weights_unchanged": True,
              "five_bundle_versions_match": True, "fresh_vm_ids_disjoint": True, "fresh_vm_metrics_reproduced": True,
              "inference_score_sign_verified": True,
              "real_incident_accuracy": store.metrics["incident_validation"]["real_incident_accuracy"]}
    (ROOT / "docs/anomaly_release_verification.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
