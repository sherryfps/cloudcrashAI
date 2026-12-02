"""Mapped I/O and training lifecycle regression coverage."""
import json
from pathlib import Path
from zipfile import ZipFile

import joblib
import numpy as np
import pandas as pd
import pytest
import yaml
from sklearn.dummy import DummyRegressor

from ml.inference.service import ModelStore, predict_vm_series
from ml.preprocessing.dataset import discover_dataset_files, inspect_source, list_vm_files, load_vm_csv, load_vm_set, task_availability
from ml.preprocessing.features import build_supervised_frame, chronological_masks
from ml.training import train as training


def mapping(path="data", format="auto"):
    return {"primary_dataset": {"path": path, "format": format, "file_pattern": "*", "delimiter": ",", "timestamp": {"column": "at", "interpreted_unit": "unix_milliseconds", "sample_interval_seconds": 60},
            "columns": {"timestamp": "at", "cpu_usage_pct": {"column": "util", "unit": "fraction"}, "memory_usage_pct": "ram"}},
            "training": {"max_train_vms": 2, "holdout_vms": 1, "horizon_steps": 2, "train_fraction": .7, "val_fraction": .15, "random_seed": 42, "isolation_forest_contamination": .02, "synthetic_anomaly_fraction": .05}}


@pytest.mark.parametrize("suffix", ["csv", "json", "jsonl", "parquet", "xlsx"])
def test_formats_mapping_timestamp_and_units(tmp_path, suffix):
    raw = pd.DataFrame({"at": [1700000000000, 1700000060000, 1700000060000], "util": [.25, .40, .50]})
    nested = tmp_path / "nested"
    nested.mkdir()
    path = nested / f"vm.{suffix}"
    if suffix == "csv":
        raw.to_csv(path, index=False)
    elif suffix in {"json", "jsonl"}:
        raw.to_json(path, orient="records", lines=suffix == "jsonl")
    elif suffix == "parquet":
        raw.to_parquet(path, index=False)
    else:
        raw.to_excel(path, index=False)
    config = mapping()
    sources = list_vm_files(tmp_path, config)
    assert sources == [path]
    frame = load_vm_csv(path, mapping=config)
    assert frame.timestamp.tolist() == [1700000000, 1700000060]
    assert frame.cpu_usage_pct.tolist() == [25, 50]
    assert frame.memory_usage_pct.isna().all()
    assert task_availability(frame) == {"cpu_forecast": True, "memory_forecast": False, "anomaly_detection": True, "failure_classification": False}
    inspection = inspect_source(path, config)
    assert inspection["rows"] == 3
    assert inspection["observed_interval_seconds"] == 60
    assert inspection["missing_mapped_columns"] == ["memory_usage_pct"]


def test_zip_discovery_reads_without_extraction_and_checks_size(tmp_path):
    archive = tmp_path / "trace.zip"
    with ZipFile(archive, "w") as handle:
        handle.writestr("../nested/vm.csv", "at,util\n1700000000000,0.7\n")
        handle.writestr("ignored.txt", "hello")
    config = mapping()
    sources = list_vm_files(tmp_path, config)
    assert len(sources) == 1
    assert load_vm_csv(sources[0], mapping=config).cpu_usage_pct.iloc[0] == 70
    assert not (tmp_path / "nested").exists()
    config["primary_dataset"]["max_zip_member_bytes"] = 2
    with pytest.raises(ValueError, match="byte limit"):
        load_vm_csv(sources[0], mapping=config)


def test_missing_timestamp_fails_but_missing_cpu_preserves_memory(tmp_path):
    path = tmp_path / "ram.csv"
    path.write_text("at,ram\n1700000000000,65\n1700000060000,70\n")
    frame = load_vm_csv(path, mapping=mapping())
    assert frame.memory_usage_pct.tolist() == [65, 70]
    assert frame.cpu_usage_pct.isna().all()
    assert task_availability(frame)["memory_forecast"]
    path.write_text("ram\n65\n")
    with pytest.raises(ValueError, match="timestamp"):
        load_vm_csv(path, mapping=mapping())


def test_datetime_and_byte_memory_mapping(tmp_path):
    path = tmp_path / "datetime.csv"
    path.write_text("at,bytes,cap\n2026-11-17T00:00:00Z,1024,2048\n")
    config = mapping()
    config["primary_dataset"]["timestamp"]["interpreted_unit"] = "iso8601"
    config["primary_dataset"]["columns"] = {"timestamp": "at", "memory_usage_kb": {"column": "bytes", "unit": "bytes"}, "memory_capacity_kb": {"column": "cap", "unit": "bytes"}}
    frame = load_vm_csv(path, mapping=config)
    assert frame.memory_usage_kb.iloc[0] == 1
    assert frame.memory_usage_pct.iloc[0] == 50
    assert frame.timestamp.iloc[0] == pd.Timestamp("2026-11-17", tz="UTC").timestamp()


def test_split_purges_all_horizon_labels_across_boundaries():
    raw = pd.DataFrame({"timestamp": np.arange(100) * 60, "vm_id": "one", "cpu_usage_pct": np.arange(100), "memory_usage_pct": 50,
        "disk_read_kb_s": 1, "disk_write_kb_s": 1, "net_rx_kb_s": 1, "net_tx_kb_s": 1, "cpu_cores": 2})
    frame = build_supervised_frame(raw, interval=60, horizon=3)
    labels = chronological_masks(frame, .7, .15)
    assert (labels == "purged").sum() == 9
    for split in ("train", "val", "test"):
        subset = frame[labels == split]
        all_inputs = frame.loc[(labels == split) | (labels == "purged"), "timestamp"]
        # Every target remains inside its original temporal partition.
        upper = {"train": 69 * 60, "val": 84 * 60, "test": 99 * 60}[split]
        assert (subset.target_timestamp <= upper).all()
    assert frame.loc[labels == "train", "target_timestamp"].max() < frame.loc[labels == "val", "timestamp"].min()
    assert frame.loc[labels == "val", "target_timestamp"].max() < frame.loc[labels == "test", "timestamp"].min()


def test_missing_and_corrupt_artifacts_are_reported_without_startup_failure(tmp_path):
    assert not ModelStore(tmp_path).available()["resource_forecaster"]
    models = tmp_path / "models"
    models.mkdir()
    (models / "resource_forecaster.joblib").write_bytes(b"broken pickle")
    (models / "model_metadata.json").write_text("{broken")
    joblib.dump({"model": object()}, models / "simulator_forecaster.joblib")
    store = ModelStore(tmp_path)
    assert not store.available()["resource_forecaster"]
    assert "resource_forecaster.joblib" in store.load_errors
    assert "simulator_forecaster.joblib" in store.load_errors
    assert "model_metadata.json" in store.load_errors


def test_memory_only_training_reload_and_horizon_contract(tmp_path, monkeypatch):
    config = mapping("data", "csv")
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "dataset_mapping.yaml").write_text(yaml.safe_dump(config))
    (tmp_path / "data").mkdir()
    for vm in range(3):
        pd.DataFrame({"at": 1700000000000 + np.arange(120) * 60000, "ram": 40 + vm + 10 * np.sin(np.arange(120) / 9)}).to_csv(tmp_path / "data" / f"{vm}.csv", index=False)
    dummy = DummyRegressor().fit([[0]], [40])
    monkeypatch.setattr(training, "_train_simulator_models", lambda seed: ({"forecaster": {"model": dummy, "columns": ["cpu_now"], "medians": {"cpu_now": 0}, "horizon_steps": 1, "horizon_seconds": 5}, "anomaly": {"model": dummy, "columns": ["cpu_now"], "medians": {"cpu_now": 0}}}, {"label": "test fixture; simulator training covered separately"}))
    (tmp_path / "docs" / "figures").mkdir(parents=True)
    stale_cpu_plot = tmp_path / "docs" / "figures" / "cpu_actual_vs_predicted.png"
    stale_cpu_plot.write_bytes(b"stale plot from an earlier CPU model")
    result = training.train_dataset_models(tmp_path)
    assert not stale_cpu_plot.exists()
    assert (tmp_path / "docs" / "figures" / "memory_actual_vs_predicted.png").exists()
    assert not result["cpu"]["available"]
    assert result["memory"]["available"]
    assert result["purged_rows"] > 0
    store = ModelStore(tmp_path)
    assert not store.load_errors
    assert store.available()["memory_forecaster"]
    assert not store.available()["cpu_forecaster"]
    prediction = predict_vm_series(store, "0", target="memory", limit=3, horizon_steps=2)
    assert prediction["available"]
    assert prediction["model_version"] == store.metadata["model_version"]
    assert len(prediction["rows"]) == 3
    assert all(row["target_timestamp"] - row["input_timestamp"] == 120 for row in prediction["rows"])
    assert not predict_vm_series(store, "0", target="cpu")["available"]
    assert not predict_vm_series(store, "0", target="memory", horizon_steps=1)["available"]


def test_json_timestamp_unit_is_not_guessed_by_pandas(tmp_path):
    path = tmp_path / "timestamps.json"
    path.write_text('[{"timestamp":1700000000,"util":0.5}]')
    config = mapping()
    config["primary_dataset"]["columns"]["timestamp"] = "timestamp"
    config["primary_dataset"]["timestamp"]["interpreted_unit"] = "unix_seconds"
    assert load_vm_csv(path, mapping=config).timestamp.iloc[0] == 1700000000


def test_constant_target_evaluation_is_valid_json():
    import json
    from ml.preprocessing.features import regression_scores

    scores = regression_scores([50, 50, 50], [49, 50, 51])
    assert scores["r2"] is None
    assert scores["mae"] > 0
    # NaN would break strict artifact readers and FastAPI JSON responses.
    assert json.loads(json.dumps(scores, allow_nan=False))["r2"] is None
