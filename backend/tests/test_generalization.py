"""Regression tests for causal context and VM-independent model selection."""
import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.ensemble import RandomForestRegressor
from ml.inference.adaptive import ResidualForecaster, ContextualIsolationForest
from ml.preprocessing.features import build_supervised_frame


def test_residual_predictor_is_equivariant_to_vm_memory_level(tmp_path):
    columns = ["mem_now", "mem_lag_1", "mem_lag_3", "mem_roll_mean_6", "cpu_now"]
    rng = np.random.default_rng(17)
    values = rng.normal(40, 2, (120, 5))
    target = values[:, 3] + .5 * (values[:, 0] - values[:, 3])
    model = ResidualForecaster(RandomForestRegressor(n_estimators=5, random_state=1), columns).fit(values, target)
    shifted = values.copy()
    shifted[:, :4] += 25
    shifted[:, 4] += 800  # Unrelated CPU level must not identify the machine.
    np.testing.assert_allclose(model.predict(shifted), model.predict(values) + 25)
    path = tmp_path / "model.joblib"
    joblib.dump(model, path)
    np.testing.assert_allclose(joblib.load(path).predict(values), model.predict(values))


def test_anomaly_context_excludes_current_and_future_and_restarts_after_gaps():
    raw = pd.DataFrame({"vm_id": "one", "timestamp": np.arange(40) * 300,
                        "cpu_usage_pct": np.arange(40, dtype=float), "memory_usage_pct": 50.,
                        "disk_read_kb_s": 0., "disk_write_kb_s": 0., "net_rx_kb_s": 0., "net_tx_kb_s": 0., "cpu_cores": 1.})
    original = build_supervised_frame(raw)
    mutated = raw.copy()
    mutated.loc[20:, "cpu_usage_pct"] += 200
    changed = build_supervised_frame(mutated)
    assert original.loc[20, "cpu_context_median"] == changed.loc[20, "cpu_context_median"]
    assert original.loc[20, "cpu_context_scale"] == changed.loc[20, "cpu_context_scale"]
    mutated.loc[20:, "timestamp"] += 300
    gap = build_supervised_frame(mutated)
    assert gap.loc[20:31, "cpu_context_median"].isna().all()
    assert pd.notna(gap.loc[32, "cpu_context_median"])


def test_contextual_detector_catches_single_resource_spike_and_reloads(tmp_path):
    rng = np.random.default_rng(9)
    columns = ["cpu_now", "cpu_context_median", "cpu_context_scale", "mem_now", "mem_context_median", "mem_context_scale"]
    values = np.column_stack([rng.normal(20, 1, 200), np.full(200, 20), np.ones(200),
                              rng.normal(50, 1, 200), np.full(200, 50), np.ones(200)])
    model = ContextualIsolationForest(columns).fit(values[:150])
    model.threshold = float(np.quantile(model.score_samples(values[150:]), .99))
    spike = values[150:151].copy()
    spike[0, 0] += 40
    assert model.predict(spike)[0] == -1
    assert model.decision_function(spike)[0] < 0
    path = tmp_path / "anomaly.joblib"
    joblib.dump(model, path)
    np.testing.assert_array_equal(joblib.load(path).predict(values), model.predict(values))


@pytest.mark.parametrize("filename,metric", [("accuracy_comparison.json", "independent_confirmation"),
                                            ("anomaly_recall_comparison.json", "anomaly_recall_confirmation")])
def test_confirmation_metrics_cannot_mix_model_versions(tmp_path, filename, metric):
    import json
    from ml.inference.service import ModelStore
    models = tmp_path / "models"
    models.mkdir()
    (models / "evaluation_metrics.json").write_text(json.dumps({"model_version": "current"}))
    path = models / filename
    path.write_text(json.dumps({"model_version": "previous", "memory_confirmation": {}}))
    assert metric not in ModelStore(tmp_path).metrics
    path.write_text(json.dumps({"model_version": "current", "memory_confirmation": {}}))
    assert ModelStore(tmp_path).metrics[metric]["model_version"] == "current"


def test_memory_selection_ignores_test_and_holdout_labels(monkeypatch):
    from sklearn.tree import DecisionTreeRegressor
    from ml.training import train as training
    from ml.preprocessing.features import FEATURE_COLUMNS
    rng = np.random.default_rng(2)
    frame = pd.DataFrame(rng.uniform(30, 50, (120, len(FEATURE_COLUMNS))), columns=FEATURE_COLUMNS)
    frame["vm_id"] = np.repeat(["one", "two", "three", "four"], 30)
    frame["timestamp"] = np.tile(np.arange(30) * 300, 4)
    frame["target_timestamp"] = frame.timestamp + 300
    frame["mem_target"] = frame.mem_now + rng.normal(0, 1, len(frame))
    fitting = frame.groupby("vm_id", sort=False).head(20)
    validation = frame.groupby("vm_id", sort=False).tail(10)
    monkeypatch.setattr(training, "_regressor", lambda name, seed: DecisionTreeRegressor(max_depth=3, random_state=seed))
    original = training._fit_target(fitting, validation, validation.copy(), validation.copy(), "mem_target", 42)
    changed = validation.copy()
    changed["mem_target"] += 500
    rerun = training._fit_target(fitting, validation, changed, changed, "mem_target", 42)
    assert original["winner"] == rerun["winner"]
    for name, candidate in original["candidates"].items():
        assert candidate["selection_score"] == rerun["candidates"][name]["selection_score"]
        assert candidate["test"]["mae"] != rerun["candidates"][name]["test"]["mae"]
    for fold in rerun["group_validation_protocol"]:
        assert not set(fold["fit_vm_ids"]).intersection(fold["validation_vm_ids"])


def test_cpu_only_audit_uses_cpu_baselines(monkeypatch):
    from sklearn.tree import DecisionTreeRegressor
    from ml.training import train as training
    frame = pd.DataFrame({"cpu_now": np.arange(30), "cpu_roll_mean_6": np.arange(30) - 2,
                          "cpu_target": np.arange(30) + 1, "timestamp": np.arange(30) * 300,
                          "target_timestamp": (np.arange(30) + 1) * 300})
    monkeypatch.setattr(training, "_regressor", lambda name, seed: DecisionTreeRegressor(max_depth=3, random_state=seed))
    result = training._fit_target(frame.iloc[:15], frame.iloc[15:20], frame.iloc[20:25],
                                  frame.iloc[25:], "cpu_target", 42,
                                  ["cpu_now", "cpu_roll_mean_6"], audit=frame.iloc[25:])
    assert result["candidates"]["last_observed"]["audit_vms"]["mae"] == 1
    assert result["candidates"]["rolling_mean_6"]["audit_vms"]["mae"] == 3
