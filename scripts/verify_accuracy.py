"""Frozen-model regression comparison and additional, unused-VM confirmation.

This command never changes model weights, thresholds, or selected candidates.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ml.inference.service import ModelStore, detect_vm_anomaly, predict_vm_series
from ml.preprocessing.dataset import load_mapping, list_vm_files, load_vm_set
from ml.preprocessing.features import build_supervised_frame, chronological_masks, matrix, regression_scores
from ml.training.train import _synthetic_anomaly_scores, _raw_anomaly_probe


def main():
    store = ModelStore(ROOT)
    assert not store.load_errors, store.load_errors
    mapping = load_mapping(ROOT)
    seed = int(mapping["training"]["random_seed"])
    old_dir = ROOT / "models/archive/pre-accuracy-fix"
    old_resource = joblib.load(old_dir / "resource_forecaster.joblib")
    old_anomaly = joblib.load(old_dir / "anomaly_detector.joblib")
    resource = store.forecaster
    files = list_vm_files(ROOT / mapping["primary_dataset"]["path"], mapping)
    reserved = json.loads((ROOT / "docs/accuracy_confirmation_reservation.json").read_text())
    identifiers = set(reserved["vm_ids"])
    assert not identifiers.intersection(resource["train_vm_ids"] + resource["holdout_vm_ids"] + resource["audit_vm_ids"])
    assert not identifiers.intersection(old_resource["train_vm_ids"] + old_resource["holdout_vm_ids"])
    raw = load_vm_set([path for path in files if path.stem in identifiers], mapping)
    assert set(raw.vm_id) == identifiers
    final = build_supervised_frame(raw, interval=resource["interval_seconds"], horizon=resource["horizon_steps"])
    report = {"model_version": resource["model_version"], "previous_model_version": old_resource["model_version"],
              "confirmation_protocol": reserved["protocol"], "confirmation_vm_ids": reserved["vm_ids"], "memory_confirmation": {}}
    target = "mem_target"
    columns = resource["memory_columns"]
    ready = final.dropna(subset=list(set(columns + old_resource["memory_columns"])) + [target])
    for name, bundle in (("previous_random_forest", old_resource), ("selected", resource)):
        values, _ = matrix(ready, bundle["memory_columns"], bundle["memory_medians"])
        predicted = bundle["memory_model"].predict(values)
        vm_rows = [{"vm_id": vm_id, "rows": int(np.sum(ready.vm_id == vm_id)),
                    **regression_scores(ready.loc[ready.vm_id == vm_id, target], predicted[(ready.vm_id == vm_id).to_numpy()])}
                   for vm_id in ready.vm_id.unique()]
        report["memory_confirmation"][name] = {"rows": len(ready), **regression_scores(ready[target], predicted),
                                              "macro_vm_mae": float(np.mean([row["mae"] for row in vm_rows])), "per_vm": vm_rows}
    report["memory_confirmation"]["persistence"] = regression_scores(ready[target], ready.mem_now)
    report["memory_confirmation"]["rolling_mean_6"] = regression_scores(ready[target], ready.mem_roll_mean_6)
    # Rebuild the original temporal test cohort, then score both detectors on
    # exactly the same rows and injected positions. No cohort-size sleight of hand.
    old_raw = load_vm_set([path for path in files if path.stem in set(old_resource["train_vm_ids"])], mapping)
    original = build_supervised_frame(old_raw, interval=resource["interval_seconds"])
    original["split"] = chronological_masks(original, .7, .15)
    common = original[original.split == "test"].dropna(subset=list(set(store.anomaly["columns"] + old_anomaly["columns"])))
    for name, bundle in (("previous", old_anomaly), ("selected", store.anomaly)):
        contract = {"anomaly_model": bundle["model"], "anomaly_columns": bundle["columns"], "anomaly_medians": bundle["medians"]}
        report.setdefault("same_cohort_spikes", {})[name] = _synthetic_anomaly_scores(contract, common, .05, seed)
    contract = {"anomaly_model": store.anomaly["model"], "anomaly_columns": store.anomaly["columns"], "anomaly_medians": store.anomaly["medians"]}
    report["confirmation_spikes"] = _synthetic_anomaly_scores(contract, final, .05, seed + 65537)
    report["confirmation_raw_bursts"] = _raw_anomaly_probe(contract, raw, resource["interval_seconds"], seed + 65539)
    vm_id = reserved["vm_ids"][0]
    for key in ("cpu", "memory"):
        inference = predict_vm_series(store, vm_id, key, limit=10)
        assert inference["available"] and len(inference["rows"]) == 10
        assert all(row["target_timestamp"] - row["input_timestamp"] == resource["horizon_seconds"] for row in inference["rows"])
    anomalies = detect_vm_anomaly(store, vm_id, limit=10)
    assert anomalies["available"] and len(anomalies["rows"]) == 10
    assert all(row["anomaly"] == (row["anomaly_score"] > 0) for row in anomalies["rows"])
    report["inference_verified"] = True
    destination = ROOT / "models/accuracy_comparison.json"
    destination.write_text(json.dumps(report, indent=2, allow_nan=False))
    print(json.dumps({key: ({name: {field: value for field, value in score.items() if field != "per_vm"} for name, score in block.items()}
                            if key == "memory_confirmation" else block) for key, block in report.items()}, indent=2))
    print("Verified model comparisons and inference; saved", destination)


if __name__ == "__main__":
    main()
