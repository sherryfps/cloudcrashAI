"""Train dataset models and a separate simulator-trained controller model."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest, RandomForestRegressor
from sklearn.model_selection import GroupKFold
from xgboost import XGBRegressor

from ml.inference.baselines import ColumnBaseline
from ml.inference.adaptive import ResidualForecaster
from ml.preprocessing.dataset import load_mapping, load_vm_set, repo_root, select_vm_files, list_vm_files
from ml.preprocessing.features import (
    ANOMALY_COLUMNS,
    FEATURE_COLUMNS,
    SIM_ANOMALY_COLUMNS,
    SIM_FEATURE_COLUMNS,
    build_supervised_frame,
    chronological_masks,
    matrix,
    regression_scores,
    simulator_feature_row,
)

def _regressor(name: str, seed: int):
    if name == "xgboost":
        return XGBRegressor(
            n_estimators=180,
            max_depth=6,
            learning_rate=0.08,
            subsample=0.85,
            colsample_bytree=0.85,
            min_child_weight=4,
            objective="reg:squarederror",
            tree_method="hist",
            random_state=seed,
            n_jobs=4,
        )
    return RandomForestRegressor(
        n_estimators=30,
        max_depth=12,
        min_samples_leaf=10,
        n_jobs=4,
        random_state=seed,
    )


def _fit_target(train, val, test, holdout, target: str, seed: int, columns: list[str] | None = None, audit=None) -> dict:
    columns = columns or FEATURE_COLUMNS
    medians_frame = train[columns]
    medians = {column: float(medians_frame[column].median()) for column in columns}
    x_train, medians = matrix(train, columns, medians)
    y_train = train[target].to_numpy(dtype=float)
    x_val, _ = matrix(val, columns, medians)
    y_val = val[target].to_numpy(dtype=float)
    x_test, _ = matrix(test, columns, medians)
    y_test = test[target].to_numpy(dtype=float)
    x_hold, _ = matrix(holdout, columns, medians) if len(holdout) else (np.empty((0, len(columns))), medians)
    y_hold = holdout[target].to_numpy(dtype=float) if len(holdout) else np.empty(0)

    candidates = {}
    models = {}
    last_pred = test["cpu_now"].to_numpy(dtype=float) if target == "cpu_target" else test["mem_now"].to_numpy(dtype=float)
    roll_col = "cpu_roll_mean_6" if target == "cpu_target" else "mem_roll_mean_6"
    roll_pred = test[roll_col].fillna(test["cpu_now"] if target == "cpu_target" else test["mem_now"]).to_numpy(dtype=float)
    candidates["last_observed"] = {
        "validation": regression_scores(y_val, (val["cpu_now"] if target == "cpu_target" else val["mem_now"]).to_numpy(dtype=float)),
        "test": regression_scores(y_test, last_pred),
    }
    candidates["rolling_mean_6"] = {
        "validation": regression_scores(
            y_val,
            val[roll_col].fillna(val["cpu_now"] if target == "cpu_target" else val["mem_now"]).to_numpy(dtype=float),
        ),
        "test": regression_scores(y_test, roll_pred),
    }
    if len(holdout):
        hold_last = (holdout["cpu_now"] if target == "cpu_target" else holdout["mem_now"]).to_numpy(dtype=float)
        candidates["last_observed"]["holdout_vms"] = regression_scores(y_hold, hold_last)
        candidates["rolling_mean_6"]["holdout_vms"] = regression_scores(
            y_hold,
            holdout[roll_col].fillna(holdout["cpu_now"] if target == "cpu_target" else holdout["mem_now"]).to_numpy(dtype=float),
        )

    tree_names = ["random_forest", "xgboost"]
    if target == "mem_target":
        tree_names += ["residual_random_forest", "residual_xgboost"]
    for name in tree_names:
        print(f"  {target}: fitting {name}", flush=True)
        model = _candidate_model(name, columns, seed)
        model.fit(x_train, y_train)
        val_pred = model.predict(x_val)
        test_pred = model.predict(x_test)
        record = {
            "validation": regression_scores(y_val, val_pred),
            "test": regression_scores(y_test, test_pred),
        }
        if len(holdout):
            record["holdout_vms"] = regression_scores(y_hold, model.predict(x_hold))
        candidates[name] = record
        models[name] = model

    ranking = {name: candidates[name]["validation"]["mae"] for name in candidates}
    selection_rule = "lowest temporal validation MAE, including baselines"
    group_protocol = None
    if target == "mem_target" and train.vm_id.nunique() >= 2:
        # Group validation uses only the chronological TRAIN partition. The old
        # holdout, temporal test and fresh audit VMs never affect selection.
        folds = list(GroupKFold(n_splits=min(3, train.vm_id.nunique())).split(train, groups=train.vm_id))
        for name, record in candidates.items():
            print(f"  {target}: unseen-VM validation for {name}", flush=True)
            errors = []
            for fit_indexes, validation_indexes in folds:
                fitting, scoring = train.iloc[fit_indexes], train.iloc[validation_indexes]
                fitting_values, fold_medians = matrix(fitting, columns)
                scoring_values, _ = matrix(scoring, columns, fold_medians)
                model = _candidate_model(name, columns, seed)
                if hasattr(model, "fit"):
                    model.fit(fitting_values, fitting[target])
                errors.append(regression_scores(scoring[target], model.predict(scoring_values))["mae"])
            record["group_validation"] = {"mae": float(np.mean(errors)), "fold_mae": errors}
        temporal_reference = max(candidates["last_observed"]["validation"]["mae"], 1e-9)
        group_reference = max(candidates["last_observed"]["group_validation"]["mae"], 1e-9)
        ranking = {name: .5 * (record["validation"]["mae"] / temporal_reference + record["group_validation"]["mae"] / group_reference)
                   for name, record in candidates.items()}
        for name, record in candidates.items():
            record["selection_score"] = ranking[name]
        selection_rule = "lowest mean of temporal and unseen-VM group-validation MAE, each normalized to persistence"
        group_protocol = [{"fit_vm_ids": sorted(train.iloc[fit_idx].vm_id.unique()),
                           "validation_vm_ids": sorted(train.iloc[val_idx].vm_id.unique())}
                          for fit_idx, val_idx in folds]
    winner = min(ranking, key=ranking.get)
    # All choices are now frozen; the additional VMs are an evaluation only.
    if audit is not None and len(audit):
        audit_values, _ = matrix(audit, columns, medians)
        for name, record in candidates.items():
            predictor = models.get(name) or _candidate_model(name, columns, seed, target)
            record["audit_vms"] = regression_scores(audit[target], predictor.predict(audit_values))
    importance = {}
    tree_importance = {}
    for name, model in models.items():
        if hasattr(model, "feature_importances_"):
            tree_importance[name] = {
                column: float(value)
                for column, value in sorted(
                    zip(columns, model.feature_importances_),
                    key=lambda item: item[1],
                    reverse=True,
                )
            }
    if winner in models:
        model = models[winner]
        importance = tree_importance.get(winner, {})
    else:
        column = "cpu_now" if winner == "last_observed" and target == "cpu_target" else None
        if winner == "last_observed" and target == "mem_target":
            column = "mem_now"
        if winner == "rolling_mean_6" and target == "cpu_target":
            column = "cpu_roll_mean_6"
        if winner == "rolling_mean_6" and target == "mem_target":
            column = "mem_roll_mean_6"
        model = ColumnBaseline(columns.index(column), winner)
    return {
        "winner": winner,
        "selection_rule": selection_rule,
        "group_validation_protocol": group_protocol,
        "tree_importance": tree_importance,
        "candidates": candidates,
        "medians": medians,
        "importance": importance,
        "model": model,
        "evaluation_preview": [
            {"timestamp": int(row["timestamp"]), "input_timestamp": int(row["timestamp"]),
             "target_timestamp": int(row["target_timestamp"]), "actual": float(row[target]), "predicted": float(prediction)}
            for (_, row), prediction in zip(test.head(80).iterrows(), model.predict(x_test[:80]))
        ],
        "counts": {
            "train": int(len(train)),
            "validation": int(len(val)),
            "test": int(len(test)),
            "holdout_vms": int(len(holdout)),
            "audit_vms": int(len(audit)) if audit is not None else 0,
        },
    }


def _candidate_model(name, columns, seed, target="mem_target"):
    if name in {"last_observed", "rolling_mean_6"}:
        prefix = "cpu" if target == "cpu_target" else "mem"
        column = f"{prefix}_now" if name == "last_observed" else f"{prefix}_roll_mean_6"
        return ColumnBaseline(columns.index(column), name)
    if name.startswith("residual_"):
        return ResidualForecaster(_regressor(name.removeprefix("residual_"), seed), columns)
    return _regressor(name, seed)


def _ready(frame: pd.DataFrame, target: str, columns: list[str] | None = None) -> pd.DataFrame:
    needed = (columns or FEATURE_COLUMNS) + [target]
    return frame.dropna(subset=needed).copy()


def _available_columns(frame: pd.DataFrame, candidates: list[str]) -> list[str]:
    # Feature support is decided from training data only, never held-out values.
    return [column for column in candidates if column in frame and frame[column].notna().any()]


def train_dataset_models(root: Path | None = None) -> dict:
    root = root or repo_root()
    mapping = load_mapping(root)
    training = mapping["training"]
    primary = mapping["primary_dataset"]
    interval = int(primary["timestamp"]["sample_interval_seconds"])
    horizon = int(training["horizon_steps"])
    data_dir = root / primary["path"]
    files = list_vm_files(data_dir, mapping)
    train_files, hold_files = select_vm_files(files, int(training["max_train_vms"]), int(training["holdout_vms"]))
    fixed_holdouts = training.get("fixed_holdout_vm_ids")
    fixed_audits = training.get("fixed_audit_vm_ids")
    if fixed_holdouts and not primary.get("entity_column"):
        hold_files = [path for path in files if path.stem in set(map(str, fixed_holdouts))]
        excluded = set(map(str, fixed_holdouts)) | set(map(str, fixed_audits or [])) | set(map(str, training.get("confirmation_vm_ids", [])))
        eligible_files = [path for path in files if path.stem not in excluded]
        count = min(len(eligible_files), int(training["max_train_vms"]))
        train_files = [eligible_files[int(index)] for index in np.linspace(0, len(eligible_files) - 1, count, dtype=int)]
    if training.get("fixed_train_vm_ids") and not primary.get("entity_column"):
        wanted = set(map(str, training["fixed_train_vm_ids"]))
        train_files = [path for path in files if path.stem in wanted]
        if {path.stem for path in train_files} != wanted:
            raise ValueError("A configured training VM source was not found.")
        if set(train_files).intersection(hold_files) or any(path.stem in set(map(str, fixed_audits or [])) | set(map(str, training.get("confirmation_vm_ids", []))) for path in train_files):
            raise ValueError("Configured training entities overlap a held-out evaluation cohort.")
    print(f"Loading {len(train_files)} train sources and {len(hold_files)} holdout sources from {len(files)} files.", flush=True)
    train_raw = load_vm_set(train_files, mapping)
    hold_raw = load_vm_set(hold_files, mapping)
    # Additional final audit entities are chosen before fitting. Neither their
    # features nor labels participate in preprocessing, fitting or selection.
    unused_files = [path for path in files if path not in train_files and path not in hold_files]
    audit_count = min(int(training.get("audit_vms", 0)), len(unused_files))
    audit_files = [unused_files[int(index)] for index in np.linspace(0, len(unused_files) - 1, audit_count, dtype=int)] if audit_count else []
    if fixed_audits and not primary.get("entity_column"):
        audit_files = [path for path in files if path.stem in set(map(str, fixed_audits))]
    audit_raw = load_vm_set(audit_files, mapping) if audit_files else hold_raw.iloc[:0].copy()
    if primary.get("entity_column"):
        # Multiple related tables may contain the same entities. Hold out entire
        # entities after consolidation instead of leaking them across files.
        consolidated = pd.concat([train_raw, hold_raw], ignore_index=True).drop_duplicates(["vm_id", "timestamp"], keep="last")
        identities = sorted(consolidated["vm_id"].unique())
        count = int(training["max_train_vms"])
        train_ids = identities[:count]
        hold_ids = identities[count:count + int(training["holdout_vms"])]
        train_raw = consolidated[consolidated["vm_id"].isin(train_ids)].copy()
        hold_raw = consolidated[consolidated["vm_id"].isin(hold_ids)].copy()
    elif set(train_raw["vm_id"]).intersection(hold_raw["vm_id"]):
        raise ValueError("Training and held-out sources share an entity name. Configure entity_column or use unique source filenames.")
    audit_raw = audit_raw[~audit_raw.vm_id.isin(set(train_raw.vm_id) | set(hold_raw.vm_id))].copy()
    supervised = build_supervised_frame(train_raw, interval=interval, horizon=horizon)
    hold_supervised = build_supervised_frame(hold_raw, interval=interval, horizon=horizon)
    audit_supervised = build_supervised_frame(audit_raw, interval=interval, horizon=horizon)
    if not len(supervised):
        raise ValueError("No mapped telemetry rows available. Run inspect_dataset.py and check the mapping.")
    supervised["split"] = chronological_masks(supervised, float(training["train_fraction"]), float(training["val_fraction"]))
    if len(hold_supervised):
        hold_supervised["split"] = "holdout"
    processed = root / "data" / "processed"
    processed.mkdir(parents=True, exist_ok=True)
    raw_out = pd.concat([train_raw, hold_raw, audit_raw], ignore_index=True)
    raw_out.to_parquet(processed / "vm_sample.parquet", index=False)
    supervised.to_parquet(processed / "vm_features.parquet", index=False)
    version = datetime.now(timezone.utc).strftime("cloudpilot-%Y%m%dT%H%M%S%fZ")
    bundle = {"feature_columns": FEATURE_COLUMNS, "model_version": version,
              "horizon_steps": horizon, "horizon_seconds": interval * horizon, "interval_seconds": interval,
              "timestamp_interpretation": primary["timestamp"].get("interpreted_unit"),
              "train_vm_ids": list(train_raw["vm_id"].unique()), "holdout_vm_ids": list(hold_raw["vm_id"].unique()),
              "audit_vm_ids": list(audit_raw["vm_id"].unique()),
              "dataset_mapping": mapping}
    results = {"model_version": version, "split_protocol": f"Per entity chronological fractions {training['train_fraction']}/{training['val_fraction']}/{1 - training['train_fraction'] - training['val_fraction']:.3f}; labels whose target timestamp leaves a split are purged.",
               "purged_rows": int((supervised["split"] == "purged").sum())}
    fitting = supervised[supervised["split"] == "train"]
    for target, key in (("cpu_target", "cpu"), ("mem_target", "memory")):
        columns = _available_columns(fitting, FEATURE_COLUMNS)
        ready = _ready(supervised, target, columns)
        hold_ready = _ready(hold_supervised, target, columns) if len(hold_supervised) else ready.iloc[:0]
        audit_ready = _ready(audit_supervised, target, columns) if len(audit_supervised) else ready.iloc[:0]
        counts = {label: int((ready["split"] == label).sum()) for label in ("train", "val", "test")}
        if any(counts[label] < 2 for label in counts):
            bundle.update({f"{key}_model": None, f"{key}_winner": None, f"{key}_medians": {}, f"{key}_columns": columns})
            results[key] = {"available": False, "reason": f"Insufficient mapped {key} observations or regular history in each split.", "counts": counts}
            print(f"Skipping {key}: {results[key]['reason']}", flush=True)
            continue
        print(f"Training {key}: {counts}; held-out rows {len(hold_ready)}", flush=True)
        trained = _fit_target(ready[ready["split"] == "train"], ready[ready["split"] == "val"], ready[ready["split"] == "test"], hold_ready, target, int(training["random_seed"]), columns, audit=audit_ready)
        if len(audit_ready):
            audit_values, _ = matrix(audit_ready, columns, trained["medians"])
            trained["audit_vms"] = {"vm_ids": list(audit_raw.vm_id.unique()), "rows": len(audit_ready),
                                    "metrics": regression_scores(audit_ready[target], trained["model"].predict(audit_values)),
                                    "persistence": regression_scores(audit_ready[target], audit_ready["cpu_now" if target == "cpu_target" else "mem_now"]),
                                    "rolling_mean_6": regression_scores(audit_ready[target], audit_ready["cpu_roll_mean_6" if target == "cpu_target" else "mem_roll_mean_6"])}
        bundle[f"{key}_model"] = trained.pop("model")
        bundle[f"{key}_medians"] = trained["medians"]
        bundle[f"{key}_winner"] = trained["winner"]
        bundle[f"{key}_columns"] = columns
        results[key] = {"available": True, "feature_columns": columns, **trained}
    anomaly = _train_anomaly_detector(supervised, train_raw, interval, int(training["random_seed"]))
    bundle["anomaly_model"] = anomaly.pop("model", None)
    bundle["anomaly_medians"] = anomaly.get("medians", {})
    bundle["anomaly_columns"] = anomaly.get("columns", [])
    results["anomaly"] = anomaly
    results["synthetic_anomaly_test"] = _synthetic_anomaly_scores(bundle, supervised[supervised["split"] == "test"], float(training["synthetic_anomaly_fraction"]), int(training["random_seed"])) if bundle["anomaly_model"] is not None else {"status": "unavailable", "reason": "No trace anomaly model trained."}
    if bundle["anomaly_model"] is not None and len(audit_raw):
        results["audit_anomaly_test"] = _synthetic_anomaly_scores(bundle, audit_supervised, float(training["synthetic_anomaly_fraction"]), int(training["random_seed"]) + 7919)
        results["audit_raw_anomaly_test"] = _raw_anomaly_probe(bundle, audit_raw, interval, int(training["random_seed"]) + 15401)
    results["nab_anomaly_test"] = _nab_scores(root, int(training["random_seed"]))
    results.update(rows_raw_sample=int(len(raw_out)), vm_files_total=len(files))
    results["failure_classifier"] = {"trained": False, "reason": "No trustworthy incident-type label mapping is configured. NAB windows are anomaly intervals, not failure classes."}
    sim_bundle, sim_metrics = _train_simulator_models(int(training["random_seed"]))
    results["simulator_model"] = sim_metrics
    models = root / "models"
    models.mkdir(parents=True, exist_ok=True)
    if bundle["cpu_model"] is not None or bundle["memory_model"] is not None:
        resource = {key: value for key, value in bundle.items() if not key.startswith("anomaly_")}
        joblib.dump(resource, models / "resource_forecaster.joblib")
    else:
        (models / "resource_forecaster.joblib").unlink(missing_ok=True)
    if bundle["anomaly_model"] is not None:
        joblib.dump({"model": bundle["anomaly_model"], "columns": bundle["anomaly_columns"], "medians": bundle["anomaly_medians"], "trained_on": "vm_telemetry_validation_calibrated", "model_version": version, "dataset_mapping": mapping,
                     "train_vm_ids": bundle["train_vm_ids"], "calibration_vm_ids": anomaly.get("calibration_vm_ids", [])}, models / "anomaly_detector.joblib")
    else:
        (models / "anomaly_detector.joblib").unlink(missing_ok=True)
    joblib.dump({key: bundle[key] for key in ("feature_columns", "cpu_columns", "memory_columns", "cpu_medians", "memory_medians", "model_version")}, models / "preprocessing_pipeline.joblib")
    for key, filename in (("forecaster", "simulator_forecaster.joblib"), ("anomaly", "simulator_anomaly.joblib")):
        sim_bundle[key]["model_version"] = version
        joblib.dump(sim_bundle[key], models / filename)
    from ml.evaluation.incident_validation import run_incident_evaluation, save_report
    incident_path = root / mapping.get("incident_validation", {}).get("annotations", "config/incident_annotations.csv")
    results["incident_validation"] = run_incident_evaluation(root, incident_path)
    results["incident_validation"]["model_version"] = version
    save_report(results["incident_validation"], root / "docs/incident_validation_results.json")
    serializable = json.loads(json.dumps(results, default=_json_default))
    (models / "evaluation_metrics.json").write_text(json.dumps(serializable, indent=2), encoding="utf-8")
    metadata = {"model_version": version, "dataset": primary["path"], "horizon_seconds": interval * horizon, "horizon_steps": horizon, "interval_seconds": interval,
                "cpu_model": bundle["cpu_winner"], "memory_model": bundle["memory_winner"], "anomaly_model": anomaly.get("detector") if bundle["anomaly_model"] is not None else None,
                "failure_classifier": None, "simulator_forecaster": "xgboost trained on simulator telemetry",
                "train_vms": len(bundle["train_vm_ids"]), "holdout_vms": len(bundle["holdout_vm_ids"]),
                "audit_vms": len(bundle["audit_vm_ids"]),
                "feature_columns": FEATURE_COLUMNS, "split_protocol": results["split_protocol"], "purged_rows": results["purged_rows"]}
    (models / "model_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    _write_plots(root, supervised, bundle)
    print("Saved model artifacts to", models, flush=True)
    return serializable


def _train_anomaly_detector(supervised: pd.DataFrame, raw: pd.DataFrame, interval: int, seed: int) -> dict:
    from ml.training.burst_calibration import calibrate_vm_detector
    fitting = supervised[supervised["split"] == "train"]
    candidates = [name for resource in ("cpu", "mem") for name in
                  (f"{resource}_now", f"{resource}_context_median", f"{resource}_context_scale")]
    columns = _available_columns(fitting, candidates)
    train = fitting.dropna(subset=columns)
    validation = supervised[supervised["split"] == "val"].dropna(subset=columns)
    test = supervised[supervised["split"] == "test"].dropna(subset=columns)
    if not {"cpu_now", "mem_now"}.intersection(columns) or len(train) < 10 or not len(test) or len(validation) < 20:
        return {"available": False, "reason": "Insufficient mapped resource observations for anomaly detection.", "columns": columns}
    calibrated = calibrate_vm_detector(supervised, raw, interval, seed + 104729)
    columns = calibrated["columns"]
    test = supervised[supervised["split"] == "test"].dropna(subset=columns)
    values, _ = matrix(test, columns, calibrated["medians"])
    return {"available": True, **calibrated, "train_rows": int(len(fitting.dropna(subset=columns))),
            "held_out_alert_rate": float(np.mean(calibrated["model"].predict(values) == -1)),
            "note": "Causal CPU/memory deviations use separately calibrated resource cutoffs. Selection uses varied raw validation bursts under a 1% unchanged-validation alert budget. VM traces have no incident labels; an alert rate is not verified real-world specificity."}


def _inject_feature_spikes(frame, columns, fraction, seed):
    rng = np.random.default_rng(seed)
    mutated = frame.copy()
    labels = np.zeros(len(frame), dtype=int)
    picked = rng.choice(len(frame), size=max(1, int(len(frame) * fraction)), replace=False)
    labels[picked] = 1
    resource = "cpu_now" if "cpu_now" in columns else "mem_now"
    mutated.iloc[picked, mutated.columns.get_loc(resource)] = np.clip(mutated.iloc[picked][resource].to_numpy() * 2.5 + 40, 0, 180)
    if "cpu_growth" in mutated:
        mutated.iloc[picked, mutated.columns.get_loc("cpu_growth")] += 30
    return mutated, labels


def _synthetic_anomaly_scores(bundle, test: pd.DataFrame, fraction: float, seed: int) -> dict:
    from sklearn.metrics import f1_score, precision_score, recall_score

    columns = bundle.get("anomaly_columns", ANOMALY_COLUMNS)
    usable = test.dropna(subset=columns).copy()
    if len(usable) < 20:
        return {"status": "skipped", "reason": "Not enough test rows."}
    mutated, labels = _inject_feature_spikes(usable, columns, fraction, seed)
    values, _ = matrix(mutated, columns, bundle["anomaly_medians"])
    predicted = (bundle["anomaly_model"].predict(values) == -1).astype(int)
    true_positive = int(np.sum((predicted == 1) & (labels == 1)))
    false_positive = int(np.sum((predicted == 1) & (labels == 0)))
    return {
        "protocol": "feature-space spikes injected into held-out VM rows",
        "limitation": "This is not real incident-detection accuracy.",
        "injected_fraction": fraction,
        "rows": int(len(usable)),
        "precision": float(precision_score(labels, predicted, zero_division=0)),
        "recall": float(recall_score(labels, predicted, zero_division=0)),
        "f1": float(f1_score(labels, predicted, zero_division=0)),
        "false_positive_rate": float(false_positive / max(1, int(np.sum(labels == 0)))),
        "true_positives": true_positive,
        "false_positives": false_positive,
        "seed": seed,
    }


def _raw_anomaly_probe(bundle, raw, interval, seed, eligibility_columns=None):
    from ml.training.anomaly_benchmark import binary_scores
    rng = np.random.default_rng(seed)
    mutated = raw.copy()
    labelled = set()
    resource_labels = {"cpu": set(), "memory": set()}
    events = []
    for vm_id, part in raw.groupby("vm_id"):
        ordered = part.sort_values("timestamp")
        if len(ordered) < 40:
            continue
        starts = rng.choice(np.arange(15, len(ordered) - 4), size=max(1, len(ordered) // 100), replace=False)
        for n, start in enumerate(starts):
            indexes = ordered.index[start:start + 3]
            resource = "cpu_usage_pct" if n % 2 == 0 else "memory_usage_pct"
            available = indexes[mutated.loc[indexes, resource].notna()]
            if not len(available):
                continue
            original = mutated.loc[available, resource]
            amount = 30 if resource == "cpu_usage_pct" else 20
            direction = np.where(original > 100 - amount, -1, 1)
            mutated.loc[available, resource] = np.clip(original + direction * amount, 0, 100)
            keys = {(vm_id, stamp) for stamp in mutated.loc[available, "timestamp"]}
            labelled.update(keys)
            resource_labels["cpu" if resource == "cpu_usage_pct" else "memory"].update(keys)
            events.append(keys)
    built = build_supervised_frame(mutated, interval=interval)
    columns = bundle["anomaly_columns"]
    ready = built.dropna(subset=list(dict.fromkeys(columns + list(eligibility_columns or []))))
    values, _ = matrix(ready, columns, bundle["anomaly_medians"])
    labels = np.array([(vm, stamp) in labelled for vm, stamp in zip(ready.vm_id, ready.timestamp)])
    predictions = bundle["anomaly_model"].predict(values) == -1
    scores = binary_scores(labels, predictions)
    keys = list(zip(ready.vm_id, ready.timestamp))
    eligible_keys = set(keys)
    detected = {key for key, flagged in zip(keys, predictions) if flagged}
    eligible_events = [event & eligible_keys for event in events if event & eligible_keys]
    per_resource = {}
    for name, positives in resource_labels.items():
        # Other-resource injected rows cannot be counted as reviewed negatives.
        keep = np.array([key not in labelled or key in positives for key in keys])
        actual = np.array([key in positives for key in keys])
        per_resource[name] = binary_scores(actual[keep], predictions[keep])
    scores.update(per_resource=per_resource,
                  event_recall=float(np.mean([bool(event & detected) for event in eligible_events])) if eligible_events else None,
                  events=len(eligible_events))
    return {"protocol": "Three-observation CPU +/-30pp and memory +/-20pp bursts in additional audit VM raw telemetry; bounded 0..100; history recomputed causally.",
            "limitation": "Injected labels, not real incident accuracy.", "seed": seed, **scores}


def _nab_scores(root, seed):
    if (root / "docs/nab_diversity_protocol.json").exists():
        from ml.training.nab_diversity import evaluate_nab_diversity
        from ml.training.nab_hybrid import evaluate_nab_hybrid
        from ml.training.nab_release import load_nab_release
        evaluate_nab_diversity(root, seed)
        evaluate_nab_hybrid(root, seed)
        return load_nab_release(root)
    from ml.training.anomaly_benchmark import evaluate_nab
    return evaluate_nab(root, seed)


def _train_simulator_models(seed: int) -> tuple[dict, dict]:
    import sys

    root = repo_root()
    backend = root / "backend"
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    from app.simulation.engine import SimulationEngine
    from app.simulation.experiment import SCENARIOS, traffic_schedule, low_demand_schedule

    feature_rows = []
    normal_rows = []
    plans = [("traffic_spike", 12), ("cpu_overload", 6), ("server_crash", 4), ("low_demand", 6), ("normal", 8)]
    for name, runs in plans:
        for offset in range(runs):
            engine = SimulationEngine(controller="threshold", seed=seed + offset + (len(name) * 17))
            if name == "traffic_spike":
                engine.workload.schedule = traffic_schedule
            elif name == "low_demand":
                engine.config.initial_servers = 5
                engine.reset()
                engine.workload.schedule = low_demand_schedule
            spec = SCENARIOS.get(name, {"faults": [], "ticks": 40})
            ticks = 40 if name == "normal" else spec.get("ticks", 40)
            for _ in range(ticks):
                upcoming = engine.tick + 1
                for fault in spec.get("faults", []):
                    if fault["at"] == upcoming:
                        engine.inject(
                            fault["kind"],
                            server_id=fault.get("server_id"),
                            duration=int(fault.get("duration", 1)),
                            magnitude=float(fault.get("magnitude", 1)),
                            recoverable=bool(fault.get("recoverable", False)),
                        )
                engine.step()
                history = engine.history
                if len(history) < 5:
                    continue
                features = simulator_feature_row(history[:-1])
                if features is None:
                    continue
                features["target_cpu"] = history[-1]["cpu"]
                features["scenario"] = name
                features["split"] = "train" if engine.tick < int(ticks * 0.8) else "test"
                feature_rows.append(features)
                if name == "normal":
                    for server in engine.servers:
                        normal_rows.append(
                            {
                                "cpu_utilization": server.cpu_utilization,
                                "memory_utilization": server.memory_utilization,
                                "queue_length": server.queue_length,
                                "latency_ms": server.latency_ms,
                                "current_load": server.current_load,
                            }
                        )
    frame = pd.DataFrame(feature_rows)
    train = frame[frame["split"] == "train"]
    test = frame[frame["split"] == "test"]
    x_train, medians = matrix(train, SIM_FEATURE_COLUMNS)
    y_train = train["target_cpu"].to_numpy(dtype=float)
    model = XGBRegressor(
        n_estimators=80,
        max_depth=4,
        learning_rate=0.08,
        subsample=0.9,
        objective="reg:squarederror",
        tree_method="hist",
        random_state=seed,
        n_jobs=4,
    )
    model.fit(x_train, y_train)
    x_test, _ = matrix(test, SIM_FEATURE_COLUMNS, medians)
    predicted = model.predict(x_test)
    scores = regression_scores(test["target_cpu"], predicted)
    normal = pd.DataFrame(normal_rows)
    anomaly = IsolationForest(n_estimators=100, contamination=0.05, random_state=seed, n_jobs=2)
    anomaly_values, anomaly_medians = matrix(normal, SIM_ANOMALY_COLUMNS)
    anomaly.fit(anomaly_values)
    metrics = {
        "rows": int(len(frame)),
        "train_rows": int(len(train)),
        "test_rows": int(len(test)),
        "test_metrics": scores,
        "label": "simulator_trained",
        "limitation": "These metrics are on simulator telemetry. They are not VM-trace accuracy and are not evidence of transfer.",
    }
    return (
        {
            "forecaster": {
                "model": model,
                "columns": SIM_FEATURE_COLUMNS,
                "medians": medians,
                "horizon_seconds": engine.config.tick_seconds,
                "horizon_steps": 1,
                "trained_on": "simulator",
            },
            "anomaly": {"model": anomaly, "columns": SIM_ANOMALY_COLUMNS, "medians": anomaly_medians, "trained_on": "simulator_normal"},
        },
        metrics,
    )


def _write_plots(root: Path, supervised: pd.DataFrame, bundle: dict) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    figures = root / "docs" / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    for key, target in (("cpu", "cpu_target"), ("memory", "mem_target")):
        if bundle.get(f"{key}_model") is None:
            (figures / f"{key}_actual_vs_predicted.png").unlink(missing_ok=True)
            continue
        columns = bundle.get(f"{key}_columns", FEATURE_COLUMNS)
        test = _ready(supervised[supervised["split"] == "test"], target, columns)
        if not len(test):
            continue
        sample = test.sample(n=min(2500, len(test)), random_state=42)
        values, _ = matrix(sample, columns, bundle[f"{key}_medians"])
        predicted = bundle[f"{key}_model"].predict(values)
        figure, axis = plt.subplots(figsize=(6, 6))
        axis.scatter(sample[target], predicted, s=8, alpha=0.35)
        limit = max(float(sample[target].max()), float(np.max(predicted)))
        axis.plot([0, limit], [0, limit], color="black", linewidth=1)
        axis.set_xlabel(f"Actual {key} %")
        axis.set_ylabel(f"Predicted {key} %")
        axis.set_title(f"Temporal test rows, {bundle['horizon_seconds']} second {key} forecast")
        figure.tight_layout()
        figure.savefig(figures / f"{key}_actual_vs_predicted.png", dpi=120)
        plt.close(figure)


def _json_default(value):
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    raise TypeError(type(value))


if __name__ == "__main__":
    train_dataset_models()
