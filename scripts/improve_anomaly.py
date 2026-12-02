"""Refresh only anomaly detection; preserve fitted forecasting/controller weights.

Run after prepare/train have generated the frozen 120-VM feature sample.
Validation-only selection precedes all audit/confirmation measurements.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
import sys

import joblib
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ml.preprocessing.dataset import load_mapping, list_vm_files, load_vm_set
from ml.preprocessing.features import build_supervised_frame, chronological_masks, matrix
from ml.training.train import _train_anomaly_detector, _raw_anomaly_probe, _synthetic_anomaly_scores
from ml.training.anomaly_benchmark import binary_scores
from ml.training.burst_calibration import inject_bounded_bursts


def contract(bundle):
    return {"anomaly_model": bundle["model"], "anomaly_columns": bundle["columns"], "anomaly_medians": bundle["medians"]}


def additional_burst_checks(raw, detectors, interval, seed):
    """Predeclared size/duration checks with frozen detectors, identical rows."""
    results = {}
    common = list(dict.fromkeys(name for bundle in detectors.values() for name in bundle["columns"]))
    for offset, cpu, memory, duration in ((1, 15., 10., 1), (2, 25., 15., 2), (3, 45., 30., 6)):
        mutated, positives = inject_bounded_bursts(raw, seed + offset, cpu, memory, duration, warmup=48)
        ready = build_supervised_frame(mutated, interval=interval).dropna(subset=common)
        actual = np.array([(str(vm), float(stamp)) in positives for vm, stamp in zip(ready.vm_id, ready.timestamp)])
        name = f"cpu{cpu:g}_memory{memory:g}_duration{duration}"
        results[name] = {}
        for label, bundle in detectors.items():
            values, _ = matrix(ready, bundle["columns"], bundle["medians"])
            results[name][label] = binary_scores(actual, bundle["model"].predict(values) == -1)
    return results


def main():
    models = ROOT / "models"
    baseline = models / "archive/pre-recall-fix"
    if not (baseline / "anomaly_detector.joblib").exists():
        raise SystemExit("Preserve the pre-recall artifacts before refreshing detection.")
    resource = joblib.load(baseline / "resource_forecaster.joblib")
    old = joblib.load(baseline / "anomaly_detector.joblib")
    metrics = json.loads((baseline / "evaluation_metrics.json").read_text())
    metadata = json.loads((baseline / "model_metadata.json").read_text())
    mapping = load_mapping(ROOT)
    seed = int(mapping["training"]["random_seed"])
    interval = int(resource["interval_seconds"])
    temporal = pd.read_parquet(ROOT / "data/processed/vm_features.parquet")
    sample = pd.read_parquet(ROOT / "data/processed/vm_sample.parquet")
    train_ids = set(resource["train_vm_ids"])
    assert set(temporal.vm_id) == train_ids == set(mapping["training"]["fixed_train_vm_ids"])
    train_raw = sample[sample.vm_id.isin(train_ids)].copy()
    # Refresh optional causal anomaly context without changing forecast columns.
    temporal = build_supervised_frame(train_raw, interval=interval, horizon=resource["horizon_steps"])
    temporal["split"] = chronological_masks(temporal, mapping["training"]["train_fraction"], mapping["training"]["val_fraction"])
    temporal.to_parquet(ROOT / "data/processed/vm_features.parquet", index=False)
    print("Selecting VM detector using training-VM validation only.", flush=True)
    trained = _train_anomaly_detector(temporal, train_raw, interval, seed)
    if not trained["available"]:
        raise SystemExit(trained["reason"])
    selected = trained.pop("model")
    # Record the frozen configuration before reading any final VM outcomes.
    frozen = {key: value for key, value in trained.items() if key != "medians"}
    frozen_path = ROOT / "docs/anomaly_recall_frozen_config.json"
    if frozen_path.exists():
        previous_choice = json.loads(frozen_path.read_text())
        for key in ("columns", "selected_calibration", "calibration_seed", "calibration_vm_ids"):
            if previous_choice[key] != frozen[key]:
                raise ValueError("VM calibration changed after confirmation was opened. Reserve a new evaluation protocol before claiming a fresh check.")
    frozen_path.write_text(json.dumps(frozen, indent=2))
    print("Frozen VM cutoffs:", selected.cutoffs, flush=True)
    bundle = {"model": selected, "columns": trained["columns"], "medians": trained["medians"]}
    metrics["anomaly"] = trained
    metrics["synthetic_anomaly_test"] = _synthetic_anomaly_scores(contract(bundle), temporal[temporal.split == "test"], .05, seed)
    audit = sample[sample.vm_id.isin(resource["audit_vm_ids"])]
    audit_features = build_supervised_frame(audit, interval=interval)
    metrics["audit_anomaly_test"] = _synthetic_anomaly_scores(contract(bundle), audit_features, .05, seed + 7919)
    metrics["audit_raw_anomaly_test"] = _raw_anomaly_probe(contract(bundle), audit, interval, seed + 15401)
    report = {"previous_model_version": metrics["model_version"], "configuration_frozen_before_confirmation": True,
              "limitation": "VM burst labels are synthetic. Previous evaluation VMs are regression checks now; fresh VMs were reserved before selection."}
    reservation = json.loads((ROOT / "docs/anomaly_recall_vm_reservation.json").read_text())
    new_ids = set(reservation["vm_ids"])
    assert not new_ids.intersection(reservation["excluded_vm_ids"])
    actual_exclusions = train_ids | set(trained["calibration_vm_ids"]) | set(resource["holdout_vm_ids"]) | set(resource["audit_vm_ids"]) | set(mapping["training"]["confirmation_vm_ids"])
    assert not new_ids.intersection(actual_exclusions)
    files = list_vm_files(ROOT / mapping["primary_dataset"]["path"], mapping)
    for name, ids, probe_seed in (("previous_confirmation", set(mapping["training"]["confirmation_vm_ids"]), seed + 65539),
                                  ("fresh_confirmation", new_ids, seed + 99139)):
        raw = load_vm_set([path for path in files if path.stem in ids], mapping)
        assert set(raw.vm_id) == ids, "Reserved VM sources must all be present and unique."
        features = build_supervised_frame(raw, interval=interval)
        common_columns = list(dict.fromkeys(old["columns"] + bundle["columns"]))
        features = features.dropna(subset=common_columns)
        report[name] = {"vm_ids": sorted(ids, key=int)}
        for label, detector in (("previous", old), ("selected", bundle)):
            report[name][label] = {"raw_bursts": _raw_anomaly_probe(contract(detector), raw, interval, probe_seed, eligibility_columns=common_columns),
                                  "feature_spikes": _synthetic_anomaly_scores(contract(detector), features, .05, probe_seed + 2)}
        if name == "fresh_confirmation":
            report[name]["additional_protocols"] = additional_burst_checks(raw, {"previous": old, "selected": bundle}, interval, seed + 171139)
        print(name, {label: report[name][label]["raw_bursts"] for label in ("previous", "selected")}, flush=True)
    print("Loading the separately reproduced, fixed-configuration NAB study.", flush=True)
    nab_path = ROOT / "docs/nab_hybrid_evaluation.json"
    if not nab_path.exists():
        raise SystemExit("Finish the NAB diversity and hybrid studies before publishing the anomaly release.")
    from ml.training.nab_release import load_nab_release
    metrics["nab_anomaly_test"] = load_nab_release(ROOT)
    version = datetime.now(timezone.utc).strftime("cloudpilot-%Y%m%dT%H%M%S%fZ")
    provenance = {"previous_model_version": resource["model_version"], "scope": "Anomaly detector and benchmark refreshed; forecasting and simulator weights reused unchanged."}
    metrics.update(model_version=version, release_provenance=provenance)
    metadata.update(model_version=version, anomaly_model=trained["detector"], release_provenance=provenance)
    report["model_version"] = version
    bundle.update(model_version=version, trained_on="training_vm_validation_calibrated_causal_deviations", dataset_mapping=mapping,
                  train_vm_ids=list(resource["train_vm_ids"]), calibration_vm_ids=trained["calibration_vm_ids"])
    joblib.dump(bundle, models / "anomaly_detector.joblib")
    for filename in ("resource_forecaster.joblib", "preprocessing_pipeline.joblib", "simulator_forecaster.joblib", "simulator_anomaly.joblib"):
        inherited = joblib.load(baseline / filename)
        inherited.update(model_version=version, weights_origin_version=resource["model_version"])
        joblib.dump(inherited, models / filename)
    from ml.evaluation.incident_validation import run_incident_evaluation, save_report
    incident_path = ROOT / mapping.get("incident_validation", {}).get("annotations", "config/incident_annotations.csv")
    incident = run_incident_evaluation(ROOT, incident_path)
    incident["model_version"] = version
    save_report(incident, ROOT / "docs/incident_validation_results.json")
    metrics["incident_validation"] = incident
    for filename, value in (("evaluation_metrics.json", metrics), ("model_metadata.json", metadata), ("anomaly_recall_comparison.json", report)):
        (models / filename).write_text(json.dumps(value, indent=2, allow_nan=False))
    print("Saved anomaly release", version, flush=True)


if __name__ == "__main__":
    main()
