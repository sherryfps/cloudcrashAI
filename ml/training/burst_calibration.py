"""Validation-only selection of resource-specific, causal anomaly cutoffs.

Source telemetry is never changed. Synthetic bursts are inserted in copies,
then every context feature is rebuilt. Supplied audit/test/confirmation frames
are not accepted as calibration data: only rows tagged ``val`` participate.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ml.inference.adaptive import CausalResourceDetector
from ml.preprocessing.features import build_supervised_frame, matrix


def _binary_scores(actual, predicted):
    """Confusion-count metrics, avoiding repeated sklearn array validation."""
    actual, predicted = np.asarray(actual, bool), np.asarray(predicted, bool)
    true_positive = int(np.sum(actual & predicted))
    false_positive = int(np.sum(~actual & predicted))
    positives = int(np.sum(actual))
    predicted_positives = true_positive + false_positive
    return {"precision": true_positive / predicted_positives if predicted_positives else 0.,
            "recall": true_positive / positives if positives else 0.,
            "f1": 2 * true_positive / (positives + predicted_positives) if positives + predicted_positives else 0.,
            "false_positive_rate": false_positive / max(1, len(actual) - positives),
            "true_positives": true_positive, "false_positives": false_positive,
            "positives": positives, "rows": len(actual)}


def inject_bounded_bursts(raw, seed, cpu_amount=30., memory_amount=20., duration=3, every=100, warmup=15):
    """Non-overlapping raw resource bursts; injected labels cover changed rows."""
    if duration < 1 or every <= duration:
        raise ValueError("Burst duration must be positive and shorter than spacing.")
    rng = np.random.default_rng(seed)
    mutated = raw.copy(deep=True)
    labelled = set()
    for vm_id, part in raw.groupby("vm_id", sort=True):
        ordered = part.sort_values("timestamp")
        available_resources = [(name, amount) for name, amount in (("cpu_usage_pct", cpu_amount), ("memory_usage_pct", memory_amount))
                               if ordered[name].notna().any()]
        if not available_resources:
            continue
        # A random offset in each separate block prevents overlapping injections.
        for event, block in enumerate(range(warmup, len(ordered) - duration, every)):
            last = min(block + every - duration, len(ordered) - duration)
            start = int(rng.integers(block, last + 1))
            resource, amount = available_resources[event % len(available_resources)]
            indexes = ordered.index[start:start + duration]
            indexes = indexes[mutated.loc[indexes, resource].notna()]
            if not len(indexes):
                continue
            original = mutated.loc[indexes, resource].to_numpy()
            direction = np.where(original > 100 - amount, -1., 1.)
            changed = np.clip(original + direction * amount, 0., 100.)
            mutated.loc[indexes, resource] = changed
            labelled.update((str(vm_id), float(stamp)) for stamp in mutated.loc[indexes, "timestamp"])
    return mutated, labelled


def _validation_raw(raw, validation, context_window=12):
    """Keep validation observations and their preceding context, never test."""
    pieces = []
    for vm_id, part in validation.groupby("vm_id", sort=False):
        ordered = raw[raw.vm_id == vm_id].sort_values("timestamp")
        start, end = part.timestamp.min(), part.timestamp.max()
        history = ordered[ordered.timestamp < start].tail(context_window)
        current = ordered[ordered.timestamp.between(start, end)]
        pieces.append(pd.concat([history, current]))
    return pd.concat(pieces, ignore_index=True) if pieces else raw.iloc[:0].copy()


def calibrate_vm_detector(supervised, raw, interval, seed, columns=None):
    """Select by mean protocol F1 with at most 1% clean validation alerts.

    Inputs must contain only the training-VM cohort. Test-tagged rows may be in
    the input feature frame but are never read for calibration. Three raw burst
    protocols vary both amplitude and duration; an independent feature-spike
    protocol preserves compatibility with the existing spike regression check.
    """
    validation = supervised.loc[supervised.split == "val"].copy()
    candidates = [f"{resource}_{suffix}" for resource in ("cpu", "mem")
                  for suffix in ("now", "context_median", "context_scale", "context_median_48", "context_scale_48")]
    columns = list(columns or [name for name in candidates if name in validation and validation[name].notna().any()])
    resources = [resource for resource in ("cpu", "mem")
                 if all(f"{resource}_{suffix}" in columns for suffix in ("now", "context_median", "context_scale"))]
    if not resources:
        raise ValueError("Calibration needs at least one mapped resource with causal context.")
    columns = [name for name in columns if any(name.startswith(resource + "_") for resource in resources)]
    windows = [12]
    if all(f"{resource}_context_{statistic}_48" in columns for resource in resources for statistic in ("median", "scale")):
        windows.append(48)
    original_validation_rows = len(validation)
    # Compare windows on exactly the same eligible observations.
    validation = validation.dropna(subset=columns)
    if len(validation) < 20:
        raise ValueError("Calibration needs at least 20 valid validation observations.")
    fitting = supervised.loc[supervised.split == "train"].dropna(subset=columns)
    if len(fitting) < 20:
        raise ValueError("Calibration needs at least 20 valid training observations.")
    _, medians = matrix(fitting, columns)
    values, _ = matrix(validation, columns, medians)
    innovations = {window: CausalResourceDetector(columns, {resource: 1. for resource in resources}, window).resource_scores(values)
                   for window in windows}
    raw_validation = _validation_raw(raw, validation, max(windows))
    allowed = set(zip(validation.vm_id.astype(str), validation.timestamp.astype(float)))
    protocols = []
    for offset, cpu, memory, duration in ((1009, 15., 10., 1), (2027, 30., 20., 3), (3037, 45., 30., 6)):
        changed, injected = inject_bounded_bursts(raw_validation, seed + offset, cpu, memory, duration, warmup=max(windows))
        rebuilt = build_supervised_frame(changed, interval=interval).dropna(subset=columns)
        eligible = np.array([(str(vm), float(stamp)) in allowed for vm, stamp in zip(rebuilt.vm_id, rebuilt.timestamp)])
        rebuilt = rebuilt.loc[eligible]
        labels = np.array([(str(vm), float(stamp)) in injected for vm, stamp in zip(rebuilt.vm_id, rebuilt.timestamp)])
        if not labels.any():
            raise ValueError("Raw-burst calibration produced no eligible positives; inspect validation coverage.")
        rebuilt_values, _ = matrix(rebuilt, columns, medians)
        resource_labels = {}
        for resource, canonical in (("cpu", "cpu_usage_pct"), ("mem", "memory_usage_pct")):
            changed_rows = changed[canonical].notna() & raw_validation[canonical].notna() & changed[canonical].ne(raw_validation[canonical])
            resource_keys = set(zip(changed.loc[changed_rows, "vm_id"].astype(str), changed.loc[changed_rows, "timestamp"].astype(float)))
            resource_labels[resource] = np.array([(str(vm), float(stamp)) in resource_keys for vm, stamp in zip(rebuilt.vm_id, rebuilt.timestamp)])
        protocols.append((f"raw_cpu{cpu:g}_memory{memory:g}_duration{duration}", rebuilt_values, labels, resource_labels))
    rng = np.random.default_rng(seed + 4073)
    changed = values.copy()
    labels = np.zeros(len(changed), bool)
    picked = rng.choice(len(changed), max(1, int(.05 * len(changed))), replace=False)
    labels[picked] = True
    index = columns.index("cpu_now" if "cpu" in resources else "mem_now")
    changed[picked, index] = np.clip(changed[picked, index] * 2.5 + 40, 0, 180)
    injected_resource = "cpu" if "cpu" in resources else "mem"
    protocols.append(("legacy_feature_spikes", changed, labels,
                      {resource: labels if resource == injected_resource else np.zeros(len(labels), bool) for resource in resources}))
    rates = (.00125, .0025, .005, .0075, .01)
    import itertools
    scored = []
    for window_choices, allocation in itertools.product(itertools.product(windows, repeat=len(resources)),
                                                       itertools.product(rates, repeat=len(resources))):
        resource_windows = dict(zip(resources, window_choices))
        # Bonferroni allocation also bounds the combined empirical alert rate.
        if sum(allocation) > .010000001:
            continue
        # The empirical upper quantile honors the budget even on small cohorts:
        # linear interpolation would guarantee at least one alert per resource.
        # A flat validation stream must not turn numerical noise into an alert.
        # At least three robust scales (each floored at1pp) are required.
        cutoffs = {resource: max(float(np.quantile(innovations[resource_windows[resource]][resource], 1 - rate, method="higher")), 3.)
                   for resource, rate in zip(resources, allocation)}
        detector = CausalResourceDetector(columns, cutoffs, resource_windows)
        clean_rate = float(np.mean(detector.predict(values) == -1))
        if clean_rate > .010000001:
            continue
        scores = {}
        for name, observations, labels, resource_labels in protocols:
            scores[name] = _binary_scores(labels, detector.predict(observations) == -1)
            scores[name]["per_resource"] = {resource: _binary_scores(resource_labels[resource], resource_score > 1.)
                                             for resource, resource_score in detector.resource_scores(observations).items()}
            positive_resources = [score for score in scores[name]["per_resource"].values() if score["positives"]]
            scores[name]["resource_macro_f1"] = float(np.mean([score["f1"] for score in positive_resources])) if positive_resources else 0.
        # Balance CPU and memory within each raw protocol. Aggregate F1 alone
        # can reward spending the alert budget on CPU while missing memory.
        selection_values = [score["resource_macro_f1"] if name.startswith("raw_") else score["f1"]
                            for name, score in scores.items()]
        scored.append({"context_window": detector.context_window, "context_windows": resource_windows,
                       "cutoffs": cutoffs, "tail_allocations": dict(zip(resources, allocation)),
                       "unmodified_validation_alert_rate": clean_rate, "protocols": scores,
                       "selection_score": float(np.mean(selection_values))})
    if not scored:
        raise ValueError("No anomaly candidate satisfied the validation alert budget.")
    winner = max(scored, key=lambda row: (row["selection_score"], -row["unmodified_validation_alert_rate"]))
    # Persist only the chosen context columns. Requiring the unused history at
    # inference would unnecessarily hide valid rows when the12step model wins.
    selected_columns = []
    for resource in resources:
        window = winner["context_windows"][resource]
        suffix = "" if window == 12 else f"_{window}"
        selected_columns.extend(f"{resource}_{name}" for name in ("now", f"context_median{suffix}", f"context_scale{suffix}"))
    model = CausalResourceDetector(selected_columns, winner["cutoffs"], winner["context_windows"])
    return {"model": model, "columns": selected_columns, "medians": {name: medians[name] for name in selected_columns}, "train_rows": len(fitting),
            "calibration_rows": len(validation), "calibration_seed": seed,
            "calibration_coverage": {"validation_input_rows": original_validation_rows, "common_eligible_rows": len(validation), "compared_context_windows": windows},
            "calibration_vm_ids": sorted(validation.vm_id.astype(str).unique()),
            "calibration_protocol": "Mean of CPU/memory macro F1 for each validation-only raw burst protocol: CPU/memory 15/10 pp (1 step), 30/20 pp (3 steps), 45/30 pp (6 steps), plus aggregate F1 for feature spikes. Per-resource 12/48-step causal context and resource-tail allocation selected with <=1% unmodified validation alerts on identical eligible rows. Robust cutoffs have a floor of 3; context is rebuilt from copied raw telemetry. Evaluation observations and labels never select the cutoffs.",
            "calibration_candidates": scored, "selected_calibration": winner,
            "threshold": model.threshold, "detector": type(model).__name__}
