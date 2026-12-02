"""Feature timing: lags and targets must not see the future."""

import numpy as np
import pandas as pd

from ml.preprocessing.features import FEATURE_COLUMNS, build_supervised_frame


def _frame(values, step=300, start=1_376_314_846):
    rows = []
    for index, cpu in enumerate(values):
        rows.append(
            {
                "timestamp": start + index * step,
                "vm_id": "vm",
                "cpu_usage_pct": cpu,
                "memory_usage_pct": 20 + index,
                "disk_read_kb_s": 1,
                "disk_write_kb_s": 1,
                "net_rx_kb_s": 1,
                "net_tx_kb_s": 1,
                "cpu_cores": 2,
            }
        )
    return pd.DataFrame(rows)


def test_target_is_the_next_sample_and_lags_are_past():
    frame = build_supervised_frame(_frame(list(range(30))))
    row = frame.iloc[15]
    assert row["cpu_now"] == 15
    assert row["cpu_target"] == 16
    assert row["cpu_lag_1"] == 14
    assert row["cpu_lag_3"] == 12
    assert "cpu_target" not in FEATURE_COLUMNS
    assert "mem_target" not in FEATURE_COLUMNS


def test_lag_is_removed_across_a_gap():
    raw = _frame(list(range(20)))
    raw.loc[10:, "timestamp"] += 300
    frame = build_supervised_frame(raw)
    crossed = frame.iloc[10]
    assert np.isnan(crossed["cpu_lag_1"])
    assert np.isnan(crossed["cpu_target"]) or frame.iloc[9]["cpu_target"] != frame.iloc[9]["cpu_now"]


def test_simulator_uses_measured_latency_from_history():
    from ml.preprocessing.features import simulator_feature_row
    history = [{"cpu": 40 + tick, "memory": 50, "queue": 3, "latency_ms": 70 + tick, "arrivals": 20, "replicas": 3} for tick in range(4)]
    assert simulator_feature_row(history)["latency_now"] == 73


def test_compensating_irregular_steps_cannot_form_a_valid_lag_or_target():
    raw = _frame(list(range(30)))
    raw.loc[12, "timestamp"] += 100
    frame = build_supervised_frame(raw, horizon=2)
    # 400 + 200 seconds has the right endpoint delta, but not two regular steps.
    assert np.isnan(frame.iloc[13]["cpu_lag_2"])
    assert np.isnan(frame.iloc[14]["mem_lag_3"])
    assert np.isnan(frame.iloc[11]["cpu_target"])
    assert np.isnan(frame.iloc[11]["target_timestamp"])
