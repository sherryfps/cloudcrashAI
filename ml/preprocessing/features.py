"""Lag and rolling features built only from current and past observations."""

from __future__ import annotations

import numpy as np
import pandas as pd
from pandas.api.indexers import BaseIndexer


class _PriorSegmentIndexer(BaseIndexer):
    """Bound a prior-only rolling window by the latest telemetry gap."""

    def __init__(self, segment_starts, window):
        super().__init__(window_size=window)
        self.segment_starts = np.asarray(segment_starts, dtype=np.int64)

    def get_window_bounds(self, num_values=0, min_periods=None, center=None, closed=None, step=None):
        end = np.arange(num_values, dtype=np.int64)
        return np.maximum(self.segment_starts, end - self.window_size), end

INTERVAL_SECONDS = 300
HORIZON_STEPS = 1

FEATURE_COLUMNS = [
    "cpu_now",
    "cpu_lag_1",
    "cpu_lag_2",
    "cpu_lag_3",
    "cpu_lag_6",
    "cpu_lag_12",
    "mem_now",
    "mem_lag_1",
    "mem_lag_3",
    "cpu_roll_mean_6",
    "cpu_roll_std_6",
    "cpu_roll_mean_12",
    "mem_roll_mean_6",
    "cpu_growth",
    "disk_read_now",
    "disk_write_now",
    "net_rx_now",
    "net_tx_now",
    "cpu_cores",
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
]

ANOMALY_COLUMNS = [
    "cpu_now",
    "mem_now",
    "cpu_growth",
    "cpu_roll_std_6",
    "disk_read_now",
    "disk_write_now",
    "net_rx_now",
    "net_tx_now",
]

CONTEXT_ANOMALY_COLUMNS = [
    "cpu_now", "cpu_context_median", "cpu_context_scale",
    "mem_now", "mem_context_median", "mem_context_scale",
]

SIM_FEATURE_COLUMNS = [
    "cpu_now",
    "cpu_lag_1",
    "cpu_lag_2",
    "cpu_lag_3",
    "mem_now",
    "mem_lag_1",
    "queue_now",
    "latency_now",
    "arrivals_now",
    "replicas_now",
    "cpu_growth",
    "cpu_roll_mean_3",
]

SIM_ANOMALY_COLUMNS = [
    "cpu_utilization",
    "memory_utilization",
    "queue_length",
    "latency_ms",
    "current_load",
]


def build_supervised_frame(frame: pd.DataFrame, interval: int = INTERVAL_SECONDS, horizon: int = HORIZON_STEPS) -> pd.DataFrame:
    """One row per VM observation. Targets are the next observation horizon steps ahead."""
    if interval <= 0 or horizon < 1:
        raise ValueError("Interval and forecast horizon must be positive.")
    pieces = []
    for vm_id, part in frame.groupby("vm_id", sort=False):
        part = part.sort_values("timestamp").copy()
        timestamp = part["timestamp"].astype(float)
        cpu = part["cpu_usage_pct"].astype(float)
        memory = part["memory_usage_pct"].astype(float)
        regular_step = timestamp.diff().eq(interval)
        part["cpu_now"] = cpu
        part["mem_now"] = memory
        for resource, values in (("cpu", cpu), ("mem", memory)):
            # Exclude the current observation, and reset context at gaps.
            prior = values.shift(1)
            center = prior.rolling(12, min_periods=5).median()
            lower = prior.rolling(12, min_periods=5).quantile(.25)
            upper = prior.rolling(12, min_periods=5).quantile(.75)
            part[f"{resource}_context_median"] = center
            part[f"{resource}_context_scale"] = ((upper - lower) / 1.349).clip(lower=1.0)
            context_regular = regular_step.rolling(12, min_periods=12).sum().eq(12)
            part.loc[~context_regular, [f"{resource}_context_median", f"{resource}_context_scale"]] = np.nan
            # A longer, still strictly past-only reference prevents a short burst
            # from inflating its own robust scale. Prior artifacts keep the 12-step
            # columns; validation selects which window the new detector uses.
            positions = np.arange(len(part), dtype=np.int64)
            starts = np.maximum.accumulate(np.where(~regular_step.to_numpy(), positions, 0))
            history = values.rolling(_PriorSegmentIndexer(starts, 48), min_periods=12)
            part[f"{resource}_context_median_48"] = history.median()
            part[f"{resource}_context_scale_48"] = ((history.quantile(.75) - history.quantile(.25)) / 1.349).clip(lower=1.0)
        for lag in (1, 2, 3, 6, 12):
            shifted = cpu.shift(lag)
            aligned = regular_step.rolling(lag, min_periods=lag).sum().eq(lag)
            part[f"cpu_lag_{lag}"] = shifted.where(aligned)
        for lag in (1, 3):
            shifted = memory.shift(lag)
            aligned = regular_step.rolling(lag, min_periods=lag).sum().eq(lag)
            part[f"mem_lag_{lag}"] = shifted.where(aligned)
        part["cpu_growth"] = part["cpu_now"] - part["cpu_lag_1"]
        gap = timestamp.diff() != interval
        for window in (6, 12):
            part[f"cpu_roll_mean_{window}"] = cpu.rolling(window, min_periods=window).mean()
            if window == 6:
                part["cpu_roll_std_6"] = cpu.rolling(window, min_periods=window).std()
            bad = gap.rolling(window - 1, min_periods=window - 1).max()
            invalid = bad.fillna(1) > 0
            part.loc[invalid, f"cpu_roll_mean_{window}"] = np.nan
            if window == 6:
                part.loc[invalid, "cpu_roll_std_6"] = np.nan
        part["mem_roll_mean_6"] = memory.rolling(6, min_periods=6).mean()
        bad_mem = gap.rolling(5, min_periods=5).max().fillna(1) > 0
        part.loc[bad_mem, "mem_roll_mean_6"] = np.nan
        part["disk_read_now"] = part["disk_read_kb_s"].astype(float)
        part["disk_write_now"] = part["disk_write_kb_s"].astype(float)
        part["net_rx_now"] = part["net_rx_kb_s"].astype(float)
        part["net_tx_now"] = part["net_tx_kb_s"].astype(float)
        stamps = pd.to_datetime(timestamp, unit="s", utc=True)
        part["hour_sin"] = np.sin(2 * np.pi * stamps.dt.hour / 24)
        part["hour_cos"] = np.cos(2 * np.pi * stamps.dt.hour / 24)
        part["dow_sin"] = np.sin(2 * np.pi * stamps.dt.dayofweek / 7)
        part["dow_cos"] = np.cos(2 * np.pi * stamps.dt.dayofweek / 7)
        part["input_timestamp"] = timestamp
        part["target_timestamp"] = timestamp.shift(-horizon)
        part["cpu_target"] = cpu.shift(-horizon)
        part["mem_target"] = memory.shift(-horizon)
        future_ok = regular_step.rolling(horizon, min_periods=horizon).sum().shift(-horizon).eq(horizon)
        part.loc[~future_ok, "cpu_target"] = np.nan
        part.loc[~future_ok, "mem_target"] = np.nan
        part.loc[~future_ok, "target_timestamp"] = np.nan
        part["vm_id"] = vm_id
        pieces.append(part)
    if not pieces:
        return pd.DataFrame()
    return pd.concat(pieces, ignore_index=True)


def chronological_masks(frame: pd.DataFrame, train_fraction: float, val_fraction: float) -> pd.Series:
    """Split by input time and purge labels whose target leaves that split.

    Validation/test history may include earlier observations, as it would live;
    fitted training labels may never consume a later split observation.
    """
    if not 0 < train_fraction < 1 or not 0 < val_fraction < 1 or train_fraction + val_fraction >= 1:
        raise ValueError("Train and validation fractions must be positive and sum to less than one.")
    labels = pd.Series(index=frame.index, dtype=object)
    for _, part in frame.groupby("vm_id", sort=False):
        order = part.sort_values("timestamp").index
        count = len(order)
        train_end = max(1, int(count * train_fraction))
        val_end = max(train_end + 1, int(count * (train_fraction + val_fraction)))
        val_end = min(val_end, count - 1) if count > 2 else count
        labels.loc[order[:train_end]] = "train"
        labels.loc[order[train_end:val_end]] = "val"
        labels.loc[order[val_end:]] = "test"
        if "target_timestamp" in part:
            for split in ("train", "val", "test"):
                indexes = order[labels.loc[order].to_numpy() == split]
                if not len(indexes):
                    continue
                start = float(frame.loc[indexes, "timestamp"].min())
                end = float(frame.loc[indexes, "timestamp"].max())
                targets = frame.loc[indexes, "target_timestamp"]
                labels.loc[indexes[~targets.between(start, end).to_numpy()]] = "purged"
    return labels


def matrix(frame: pd.DataFrame, columns: list[str], medians: dict | None = None) -> tuple[np.ndarray, dict]:
    data = frame.loc[:, columns].apply(pd.to_numeric, errors="coerce")
    if medians is None:
        medians = {column: float(data[column].median()) for column in columns}
    for column in columns:
        fill = medians.get(column, 0.0)
        if fill is None or (isinstance(fill, float) and np.isnan(fill)):
            fill = 0.0
        data[column] = data[column].fillna(fill)
    return data.to_numpy(dtype=float), medians


def simulator_feature_row(history: list[dict]) -> dict | None:
    if len(history) < 4:
        return None
    cpu = [float(row["cpu"]) for row in history]
    latest = history[-1]
    return {
        "cpu_now": cpu[-1],
        "cpu_lag_1": cpu[-2],
        "cpu_lag_2": cpu[-3],
        "cpu_lag_3": cpu[-4],
        "mem_now": float(latest["memory"]),
        "mem_lag_1": float(history[-2]["memory"]),
        "queue_now": float(latest["queue"]),
        "latency_now": float(latest.get("latency_ms", latest.get("latency")) or 0.0),
        "arrivals_now": float(latest.get("arrivals") or 0.0),
        "replicas_now": float(latest["replicas"]),
        "cpu_growth": cpu[-1] - cpu[-2],
        "cpu_roll_mean_3": float(sum(cpu[-3:]) / 3.0),
    }


def regression_scores(actual, predicted) -> dict:
    actual = np.asarray(actual, dtype=float)
    predicted = np.asarray(predicted, dtype=float)
    error = predicted - actual
    mae = float(np.mean(np.abs(error)))
    rmse = float(np.sqrt(np.mean(error ** 2)))
    total = float(np.sum((actual - np.mean(actual)) ** 2))
    # R² is undefined for a constant target. JSON null preserves that meaning
    # and remains valid in FastAPI responses and the evaluation artifact.
    r2 = None if total == 0 else float(1.0 - np.sum(error ** 2) / total)
    return {"mae": mae, "rmse": rmse, "r2": r2}
