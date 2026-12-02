"""Load saved models and score VM-trace rows or simulator history."""

from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from ml.preprocessing.dataset import discover_dataset_files, list_vm_files, load_mapping, load_vm_csv, repo_root
from ml.preprocessing.features import (
    ANOMALY_COLUMNS,
    FEATURE_COLUMNS,
    SIM_ANOMALY_COLUMNS,
    SIM_FEATURE_COLUMNS,
    build_supervised_frame,
    matrix,
    simulator_feature_row,
)


class ModelStore:
    def __init__(self, root: Path | None = None):
        self.root = root or repo_root()
        self.load_errors = {}
        self.forecaster = self._load("resource_forecaster.joblib")
        self.anomaly = self._load("anomaly_detector.joblib")
        self.simulator_forecaster = self._load("simulator_forecaster.joblib")
        self.simulator_anomaly = self._load("simulator_anomaly.joblib")
        metrics_path = self.root / "models" / "evaluation_metrics.json"
        self.metrics = None
        if metrics_path.exists():
            import json
            try:
                self.metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
            except (ValueError, OSError) as error:
                self.load_errors[metrics_path.name] = str(error)
        meta_path = self.root / "models" / "model_metadata.json"
        self.metadata = None
        if meta_path.exists():
            import json
            try:
                self.metadata = json.loads(meta_path.read_text(encoding="utf-8"))
            except (ValueError, OSError) as error:
                self.load_errors[meta_path.name] = str(error)
        comparison_path = self.root / "models" / "accuracy_comparison.json"
        if comparison_path.exists() and self.metrics:
            import json
            try:
                comparison = json.loads(comparison_path.read_text(encoding="utf-8"))
                if comparison.get("model_version") == self.metrics.get("model_version"):
                    self.metrics["independent_confirmation"] = comparison
            except (ValueError, OSError) as error:
                self.load_errors[comparison_path.name] = str(error)
        recall_path = self.root / "models" / "anomaly_recall_comparison.json"
        if recall_path.exists() and self.metrics:
            import json
            try:
                recall = json.loads(recall_path.read_text(encoding="utf-8"))
                if recall.get("model_version") == self.metrics.get("model_version"):
                    self.metrics["anomaly_recall_confirmation"] = recall
            except (ValueError, OSError) as error:
                self.load_errors[recall_path.name] = str(error)

    def _load(self, name: str):
        path = self.root / "models" / name
        if not path.exists():
            return None
        try:
            bundle = joblib.load(path)
            if not isinstance(bundle, dict):
                raise ValueError("Expected a model bundle dictionary.")
            if "forecaster" in name and name != "resource_forecaster.joblib" and ("model" not in bundle or "columns" not in bundle):
                raise ValueError("Forecaster artifact lacks model or feature columns.")
            if name == "resource_forecaster.joblib" and (not bundle.get("horizon_steps") or not bundle.get("interval_seconds") or not any(bundle.get(key) is not None for key in ("cpu_model", "memory_model"))):
                raise ValueError("Resource artifact lacks trained targets or its horizon contract.")
            if name in {"anomaly_detector.joblib", "simulator_anomaly.joblib"} and ("model" not in bundle or not bundle.get("columns")):
                raise ValueError("Anomaly artifact lacks model or feature columns.")
            return bundle
        except Exception as error:
            self.load_errors[name] = f"{type(error).__name__}: {error}"
            return None

    def available(self) -> dict:
        return {
            "resource_forecaster": self.forecaster is not None,
            "cpu_forecaster": self.forecaster is not None and self.forecaster.get("cpu_model") is not None,
            "memory_forecaster": self.forecaster is not None and self.forecaster.get("memory_model") is not None,
            "anomaly_detector": self.anomaly is not None,
            "failure_classifier": False,
            "simulator_forecaster": self.simulator_forecaster is not None,
            "simulator_anomaly": self.simulator_anomaly is not None,
        }


def _vector(row: dict, columns: list[str], medians: dict) -> np.ndarray:
    frame = pd.DataFrame([{column: row.get(column) for column in columns}])
    values, _ = matrix(frame, columns, medians)
    return values


def forecast_simulator(store: ModelStore, history: list[dict]) -> dict:
    bundle = store.simulator_forecaster
    row = simulator_feature_row(history)
    if bundle is None or row is None:
        return {
            "cpu": None,
            "available": False,
            "source": "unavailable",
            "model_name": None,
            "horizon_seconds": 5,
            "input_tick": history[-1].get("tick") if history else None,
            "target_tick": None,
            "model_version": bundle.get("model_version") if bundle else None,
            "horizon_steps": 1,
            "note": "The controller needs a simulator-trained model and four ticks of history. Dataset models are not silently substituted.",
        }
    values = _vector(row, bundle["columns"], bundle["medians"])
    predicted = float(bundle["model"].predict(values)[0])
    return {
        "cpu": predicted,
        "available": True,
        "source": "simulator_trained_model",
        "model_name": "xgboost",
        "horizon_seconds": bundle.get("horizon_seconds", 5),
        "horizon_steps": bundle.get("horizon_steps", 1),
        "model_version": bundle.get("model_version", "legacy-unversioned"),
        "input_tick": history[-1].get("tick"),
        "target_tick": history[-1].get("tick", len(history)) + bundle.get("horizon_steps", 1),
        "note": "Trained on simulator telemetry. Horizon is one simulation tick, not the five-minute VM-trace horizon.",
    }


def score_simulator_anomaly(store: ModelStore, servers: list[dict]) -> dict:
    bundle = store.simulator_anomaly
    if bundle is None:
        return {"scores": {}, "flags": {}, "source": "unavailable"}
    scores = {}
    flags = {}
    for server in servers:
        row = {
            "cpu_utilization": server.get("cpu_utilization", 0),
            "memory_utilization": server.get("memory_utilization", 0),
            "queue_length": server.get("queue_length", 0),
            "latency_ms": server.get("latency_ms", 0),
            "current_load": server.get("current_load", 0),
        }
        values = _vector(row, bundle["columns"], bundle["medians"])
        score = float(-bundle["model"].decision_function(values)[0])
        flag = int(bundle["model"].predict(values)[0]) == -1
        scores[server["id"]] = score
        flags[server["id"]] = bool(flag)
    return {"scores": scores, "flags": flags, "source": "simulator_trained_model", "columns": SIM_ANOMALY_COLUMNS}


def _source_for_vm(store: ModelStore, vm_id: str, bundle: dict):
    mapping = bundle.get("dataset_mapping") or load_mapping(store.root)
    files = discover_dataset_files(store.root, mapping)
    if mapping["primary_dataset"].get("entity_column"):
        pieces = []
        for source in files:
            frame = load_vm_csv(source, mapping=mapping)
            part = frame[frame["vm_id"] == vm_id]
            if len(part):
                pieces.append(part)
        if pieces:
            merged = pd.concat(pieces, ignore_index=True).drop_duplicates(["vm_id", "timestamp"], keep="last").sort_values("timestamp")
            return merged, mapping
    else:
        direct = [source for source in files if source.stem == vm_id]
        if len(direct) == 1:
            return load_vm_csv(direct[0], vm_id, mapping), mapping
    return None, mapping


def predict_vm_series(store: ModelStore, vm_id: str, target: str = "cpu", limit: int = 180, horizon_steps: int | None = None) -> dict:
    bundle = store.forecaster
    if bundle is None:
        return {"available": False, "reason": "resource_forecaster.joblib is unavailable. Train models or inspect artifact load errors.", "load_errors": store.load_errors}
    if target not in {"cpu", "memory"}:
        return {"available": False, "reason": "Target must be cpu or memory."}
    if horizon_steps is not None and horizon_steps != bundle["horizon_steps"]:
        return {"available": False, "reason": f"Requested horizon {horizon_steps} is incompatible with trained horizon {bundle['horizon_steps']}. Retrain before changing the horizon.", "trained_horizon_steps": bundle["horizon_steps"]}
    model = bundle.get(f"{target}_model")
    if model is None:
        return {"available": False, "reason": f"The supplied dataset does not have a trained {target} forecaster."}
    raw, mapping = _source_for_vm(store, vm_id, bundle)
    if raw is None:
        return {"available": False, "reason": f"Mapped telemetry source for {vm_id} was not found."}
    supervised = build_supervised_frame(raw, interval=int(bundle["interval_seconds"]), horizon=int(bundle["horizon_steps"]))
    columns = bundle.get(f"{target}_columns", bundle.get("feature_columns", FEATURE_COLUMNS))
    target_column = "cpu_target" if target == "cpu" else "mem_target"
    ready = supervised.dropna(subset=columns + [target_column])
    if ready.empty:
        return {"available": False, "reason": "This source does not have enough regular mapped history for the trained feature contract."}
    tail = ready.tail(max(1, int(limit)))
    values, _ = matrix(tail, columns, bundle[f"{target}_medians"])
    rows = [{"timestamp": int(stamp), "input_timestamp": int(stamp), "target_timestamp": int(target_stamp), "actual": float(actual), "predicted": float(prediction)}
            for stamp, target_stamp, actual, prediction in zip(tail["timestamp"], tail["target_timestamp"], tail[target_column], model.predict(values))]
    return {"available": True, "vm_id": vm_id, "target": target, "model": bundle[f"{target}_winner"],
            "model_version": bundle.get("model_version", "legacy-unversioned"), "horizon_seconds": bundle["horizon_seconds"], "horizon_steps": bundle["horizon_steps"],
            "input_timestamp": rows[-1]["input_timestamp"], "target_timestamp": rows[-1]["target_timestamp"],
            "feature_columns": columns, "feature_availability": {column: column in columns for column in FEATURE_COLUMNS}, "rows": rows,
            "note": "Each prediction uses only its input timestamp and earlier observations. Actual values correspond to target_timestamp. Model selection uses validation data only."}


def detect_vm_anomaly(store: ModelStore, vm_id: str, limit: int = 180) -> dict:
    bundle = store.anomaly
    if bundle is None:
        return {"available": False, "reason": "anomaly_detector.joblib is unavailable.", "load_errors": store.load_errors}
    raw, mapping = _source_for_vm(store, vm_id, bundle)
    if raw is None:
        return {"available": False, "reason": f"Mapped telemetry source for {vm_id} was not found."}
    interval = int(mapping["primary_dataset"]["timestamp"]["sample_interval_seconds"])
    supervised = build_supervised_frame(raw, interval=interval)
    ready = supervised.dropna(subset=bundle["columns"]).tail(max(1, int(limit)))
    if ready.empty:
        return {"available": False, "reason": "Not enough mapped resource history to score."}
    values, _ = matrix(ready, bundle["columns"], bundle["medians"])
    flags = bundle["model"].predict(values)
    scores = -bundle["model"].decision_function(values)
    rows = [{"timestamp": int(stamp), "input_timestamp": int(stamp), "cpu_usage_pct": None if pd.isna(cpu) else float(cpu),
             "memory_usage_pct": None if pd.isna(mem) else float(mem), "anomaly_score": float(score), "anomaly": bool(flag == -1)}
            for stamp, cpu, mem, flag, score in zip(ready["timestamp"], ready["cpu_now"], ready["mem_now"], flags, scores)]
    return {"available": True, "vm_id": vm_id, "source": "vm_trace_causal_resource_detector", "detector": type(bundle["model"]).__name__,
            "model_version": bundle.get("model_version", "legacy-unversioned"), "feature_columns": bundle["columns"], "rows": rows,
            "note": "Deviations from strictly earlier local telemetry with resource-specific validation cutoffs. Positive scores exceed the cutoff. A flag is not a confirmed incident."}


def list_sample_vms(store: ModelStore, limit: int = 40) -> list[str]:
    if store.forecaster and store.forecaster.get("train_vm_ids"):
        return store.forecaster["train_vm_ids"][:limit]
    mapping = load_mapping(store.root)
    files = list_vm_files(store.root / mapping["primary_dataset"]["path"], mapping)
    return [path.stem for path in files[:limit]]
