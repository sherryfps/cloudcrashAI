"""Reload models and independently recompute selected held-out metrics.

Candidate ranking remains the validation-only ranking saved at training time;
this command never refits models or tunes against the test set.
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
from ml.inference.service import ModelStore, predict_vm_series
from ml.preprocessing.features import FEATURE_COLUMNS, build_supervised_frame, matrix, regression_scores
from ml.training.train import _synthetic_anomaly_scores, _raw_anomaly_probe


def main() -> None:
    store = ModelStore(ROOT)
    if store.load_errors:
        raise SystemExit(f"Invalid artifacts: {store.load_errors}")
    if not store.metadata or not store.metrics:
        raise SystemExit("Missing metadata/evaluation. Run scripts/train_models.py first.")
    pipeline_path = ROOT / "models" / "preprocessing_pipeline.joblib"
    if not pipeline_path.exists():
        raise SystemExit("Missing preprocessing_pipeline.joblib. Run scripts/train_models.py.")
    try:
        pipeline = joblib.load(pipeline_path)
    except Exception as error:
        raise SystemExit(f"Invalid preprocessing pipeline: {type(error).__name__}: {error}") from error
    required = {"feature_columns", "cpu_columns", "memory_columns", "cpu_medians", "memory_medians", "model_version"}
    if not isinstance(pipeline, dict) or not required.issubset(pipeline):
        raise SystemExit("Preprocessing pipeline lacks its feature/median/version contract.")
    if pipeline["model_version"] != store.metadata.get("model_version") or pipeline["feature_columns"] != FEATURE_COLUMNS:
        raise SystemExit("Preprocessing pipeline version/features disagree with metadata or code.")
    for target in ("cpu", "memory"):
        columns = pipeline[f"{target}_columns"]
        medians = pipeline[f"{target}_medians"]
        if store.forecaster and store.forecaster.get(f"{target}_model") is not None:
            if set(columns) != set(medians) or any(not np.isfinite(value) for value in medians.values()):
                raise SystemExit(f"Preprocessing medians do not match finite {target} features.")
            if columns != store.forecaster.get(f"{target}_columns") or medians != store.forecaster.get(f"{target}_medians"):
                raise SystemExit(f"Preprocessing pipeline disagrees with {target} model bundle.")
    print("Preprocessing pipeline reloaded; version, features and medians verified.")
    metrics = store.metrics
    forecaster = store.forecaster
    features_path = ROOT / "data" / "processed" / "vm_features.parquet"
    sample_path = ROOT / "data" / "processed" / "vm_sample.parquet"
    if forecaster is not None:
        if not features_path.exists() or not sample_path.exists():
            raise SystemExit("Processed evaluation data is missing. Run prepare_data.py then train_models.py.")
        temporal = pd.read_parquet(features_path)
        raw = pd.read_parquet(sample_path)
        held = raw[raw["vm_id"].isin(forecaster.get("holdout_vm_ids", []))]
        held_features = build_supervised_frame(held, interval=int(forecaster["interval_seconds"]), horizon=int(forecaster["horizon_steps"]))
        audit_raw = raw[raw["vm_id"].isin(forecaster.get("audit_vm_ids", []))]
        audit_features = build_supervised_frame(audit_raw, interval=int(forecaster["interval_seconds"]), horizon=int(forecaster["horizon_steps"]))
        assert not set(forecaster.get("audit_vm_ids", [])).intersection(forecaster["train_vm_ids"] + forecaster["holdout_vm_ids"])
        for key, target in (("cpu", "cpu_target"), ("memory", "mem_target")):
            block = metrics.get(key, {})
            model = forecaster.get(f"{key}_model")
            if model is None:
                print(f"{key}: unavailable. {block.get('reason', '')}")
                continue
            if forecaster[f"{key}_winner"] != store.metadata.get(f"{key}_model"):
                raise SystemExit(f"{key} metadata disagrees with the artifact.")
            columns = forecaster.get(f"{key}_columns", FEATURE_COLUMNS)
            for fold in block.get("group_validation_protocol") or []:
                assert not set(fold["fit_vm_ids"]).intersection(fold["validation_vm_ids"])
            print(f"{key}: selected {block['winner']} by {block['selection_rule']}")
            for split, label in (("val", "validation"), ("test", "test"), ("holdout", "holdout_vms"), ("audit", "audit_vms")):
                frame = audit_features if split == "audit" else held_features if split == "holdout" else temporal[temporal["split"] == split]
                if frame.empty:
                    print(f"  {label}: unavailable (no held-out entities)")
                    continue
                frame = frame.dropna(subset=columns + [target])
                if frame.empty:
                    print(f"  {label}: unavailable (no eligible mapped target rows)")
                    continue
                values, _ = matrix(frame, columns, forecaster[f"{key}_medians"])
                measured = regression_scores(frame[target], model.predict(values))
                saved = block["candidates"][block["winner"]][label]
                if any(
                    (measured[name] is None) != (saved[name] is None) or
                    (measured[name] is not None and not np.isclose(measured[name], saved[name], rtol=1e-6, atol=1e-6, equal_nan=True))
                    for name in measured
                ):
                    raise SystemExit(f"{key}/{label}: recomputed scores differ from saved scores: {measured} vs {saved}")
                r2 = "undefined" if measured['r2'] is None else f"{measured['r2']:.4f}"
                print(f"  {label}: n={len(frame)} MAE={measured['mae']:.4f} RMSE={measured['rmse']:.4f} R2={r2} (recomputed)")
            vm_id = forecaster["train_vm_ids"][0]
            probe = predict_vm_series(store, vm_id, target=key, limit=2)
            if not probe["available"] or any(row["target_timestamp"] - row["input_timestamp"] != forecaster["horizon_seconds"] for row in probe["rows"]):
                raise SystemExit(f"{key}: inference timestamp contract failed: {probe}")
    print(f"Purged temporal rows: {metrics.get('purged_rows', 'legacy artifact')}")
    if store.anomaly:
        anomaly = store.anomaly
        anomaly_bundle = {"anomaly_model": anomaly["model"], "anomaly_columns": anomaly["columns"], "anomaly_medians": anomaly["medians"]}
        checks = [("synthetic_anomaly_test", temporal[temporal.split == "test"]), ("audit_anomaly_test", audit_features)]
        for name, rows in checks:
            saved = metrics.get(name)
            if not saved:
                continue
            measured = _synthetic_anomaly_scores(anomaly_bundle, rows, saved["injected_fraction"], saved["seed"])
            for key in ("precision", "recall", "f1", "false_positive_rate", "true_positives", "false_positives", "rows"):
                assert np.isclose(measured[key], saved[key]), (name, key, measured[key], saved[key])
            print(f"{name}: F1={measured['f1']:.4f}, FPR={measured['false_positive_rate']:.4f} (recomputed)")
        if metrics.get("audit_raw_anomaly_test"):
            saved = metrics["audit_raw_anomaly_test"]
            measured = _raw_anomaly_probe(anomaly_bundle, audit_raw, int(forecaster["interval_seconds"]), saved["seed"])
            for key in ("precision", "recall", "f1", "false_positive_rate", "true_positives", "false_positives", "rows"):
                assert np.isclose(measured[key], saved[key]), ("raw_audit", key, measured[key], saved[key])
            print(f"Raw telemetry burst audit: F1={measured['f1']:.4f} (recomputed)")
    for name in ("anomaly", "synthetic_anomaly_test", "nab_anomaly_test", "simulator_model", "failure_classifier"):
        block = metrics.get(name, {})
        fields = ("available", "detector", "train_rows", "calibration_rows", "threshold", "held_out_alert_rate", "note",
                  "status", "winner", "series_count", "macro_precision", "macro_recall", "macro_f1", "micro", "events",
                  "precision", "recall", "f1", "false_positive_rate", "test_rows", "test_metrics", "trained", "reason", "limitation")
        print(f"{name}: {json.dumps({key: block[key] for key in fields if key in block}, default=str)}")
    if metrics.get("nab_anomaly_test", {}).get("primary_evaluation"):
        from ml.training.nab_release import load_nab_release
        nab = load_nab_release(ROOT)
        for key in ("macro_precision", "macro_recall", "macro_f1", "micro", "events"):
            assert metrics["nab_anomaly_test"][key] == nab[key]
        print("NAB primary report matches versioned study and prediction evidence checksum.")
    print("All available artifacts reloaded; selected trace forecast metrics recomputed successfully.")


if __name__ == "__main__":
    main()
