"""Behavioral checks for validation-only, resource-specific anomaly calibration."""
import joblib
import numpy as np
import pandas as pd
import pytest

from ml.inference.adaptive import CausalResourceDetector
from ml.preprocessing.features import build_supervised_frame, chronological_masks
from ml.training.burst_calibration import calibrate_vm_detector, inject_bounded_bursts


COLUMNS = [f"{resource}_{suffix}" for resource in ("cpu", "mem")
           for suffix in ("now", "context_median", "context_scale")]


def test_resource_cutoffs_preserve_memory_sensitivity_and_reload(tmp_path):
    model = CausalResourceDetector(COLUMNS, {"cpu": 30., "mem": 8.})
    values = np.array([[20., 20., 1., 50., 50., 1.],
                       [20., 20., 1., 70., 50., 1.],
                       [65., 20., 1., 50., 50., 1.]])
    assert model.predict(values).tolist() == [1, -1, -1]
    assert model.resource_scores(values)["cpu"][1] == 0
    assert model.resource_scores(values)["mem"][1] == 2.5
    path = tmp_path / "detector.joblib"
    joblib.dump(model, path)
    restored = joblib.load(path)
    np.testing.assert_array_equal(restored.predict(values), model.predict(values))
    # A decision cannot depend on which subsequent observations share a batch.
    assert restored.score_samples(values[1:2])[0] == restored.score_samples(values)[1]
    assert np.array_equal(model.predict(values) == -1, model.decision_function(values) < 0)


def test_independent_context_windows_use_the_correct_resource_reference():
    columns = COLUMNS + [f"{resource}_context_{statistic}_48"
                         for resource in ("cpu", "mem") for statistic in ("median", "scale")]
    # The unused12step CPU and48step memory references deliberately disagree.
    values = np.array([[20., 100., 1., 50., 50., 1., 20., 1., 0., 1.],
                       [20., 100., 1., 70., 50., 1., 20., 1., 0., 1.]])
    model = CausalResourceDetector(columns, {"cpu": 30., "mem": 8.}, {"cpu": 48, "mem": 12})
    assert model.context_window == {"cpu": 48, "mem": 12}
    assert model.predict(values).tolist() == [1, -1]


def _raw_frame():
    rng = np.random.default_rng(11)
    count = 160
    return pd.DataFrame({"vm_id": np.repeat(["one", "two", "three", "four"], count),
                         "timestamp": np.tile(np.arange(count) * 300, 4),
                         "cpu_usage_pct": rng.normal(20, 2, count * 4),
                         "memory_usage_pct": rng.normal(50, 1, count * 4),
                         "disk_read_kb_s": 0., "disk_write_kb_s": 0.,
                         "net_rx_kb_s": 0., "net_tx_kb_s": 0., "cpu_cores": 1.})


def test_raw_bursts_are_bounded_and_do_not_change_source():
    raw = _raw_frame()
    snapshot = raw.copy(deep=True)
    changed, labels = inject_bounded_bursts(raw, 7, cpu_amount=90, memory_amount=60, duration=3)
    pd.testing.assert_frame_equal(raw, snapshot)
    assert changed.cpu_usage_pct.between(0, 100).all()
    assert changed.memory_usage_pct.between(0, 100).all()
    assert labels
    actual = changed.cpu_usage_pct.ne(raw.cpu_usage_pct) | changed.memory_usage_pct.ne(raw.memory_usage_pct)
    assert int(actual.sum()) == len(labels)


def test_long_context_excludes_current_future_and_resets_at_gaps():
    raw = _raw_frame().query("vm_id == 'one'").copy()
    original = build_supervised_frame(raw)
    changed = raw.copy()
    changed.loc[100:, "memory_usage_pct"] += 30
    rebuilt = build_supervised_frame(changed)
    for statistic in ("median", "scale"):
        column = f"mem_context_{statistic}_48"
        assert original.loc[100, column] == rebuilt.loc[100, column]
    changed.loc[100:, "timestamp"] += 300
    gapped = build_supervised_frame(changed)
    assert gapped.loc[100:111, "mem_context_median_48"].isna().all()
    assert pd.notna(gapped.loc[112, "mem_context_median_48"])


def test_calibration_ignores_evaluation_labels_and_future_observations():
    raw = _raw_frame()
    built = build_supervised_frame(raw)
    built["split"] = chronological_masks(built, .65, .20)
    first = calibrate_vm_detector(built, raw, 300, 17)
    changed = built.copy()
    # Test values and forecast targets are irrelevant to anomaly selection.
    test_mask = changed.split == "test"
    changed.loc[test_mask, COLUMNS] += 1e6
    changed["cpu_target"] += 1e6
    changed["mem_target"] -= 1e6
    future_raw = raw.copy()
    keys = set(zip(built.loc[test_mask, "vm_id"], built.loc[test_mask, "timestamp"]))
    future = [(vm, timestamp) in keys for vm, timestamp in zip(raw.vm_id, raw.timestamp)]
    future_raw.loc[future, ["cpu_usage_pct", "memory_usage_pct"]] += 1e6
    second = calibrate_vm_detector(changed, future_raw, 300, 17)
    assert first["selected_calibration"] == second["selected_calibration"]
    assert first["calibration_candidates"] == second["calibration_candidates"]
    assert first["selected_calibration"]["unmodified_validation_alert_rate"] <= .01
    assert all(cutoff >= 3. for cutoff in first["selected_calibration"]["cutoffs"].values())
    # Imputation provenance is training data, even though complete contexts need none.
    common = COLUMNS + [f"{resource}_context_{statistic}_48" for resource in ("cpu", "mem") for statistic in ("median", "scale")]
    assert first["medians"]["cpu_now"] == built.loc[built.split == "train"].dropna(subset=common).cpu_now.median()


@pytest.mark.parametrize("cutoffs", [{}, {"cpu": 0}, {"cpu": float("nan")}, {"cpu": -1}])
def test_invalid_cutoffs_fail_explicitly(cutoffs):
    with pytest.raises(ValueError):
        CausalResourceDetector(COLUMNS, cutoffs)
