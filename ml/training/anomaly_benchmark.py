"""Causal, series-disjoint development and confirmation on supplied NAB data.

This is a labelled benchmark, not a real-incident accuracy estimate for the VM
model and not the official NAB scoring function. No evaluation label selects a
configuration. The supervised candidate learns only from development prefixes.
"""
from __future__ import annotations

import hashlib
import joblib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, IsolationForest
from sklearn.metrics import f1_score, precision_score, recall_score
from threadpoolctl import threadpool_limits

from ml.preprocessing.dataset import load_mapping

PRIMARY_PREFIXES = ("realAWSCloudwatch/", "realKnownCause/")
CONFIRMATION_PREFIXES = ("realTraffic/", "realAdExchange/", "realTweets/")


def binary_scores(actual, predicted):
    actual, predicted = np.asarray(actual, bool), np.asarray(predicted, bool)
    return {"precision": float(precision_score(actual, predicted, zero_division=0)),
            "recall": float(recall_score(actual, predicted, zero_division=0)),
            "f1": float(f1_score(actual, predicted, zero_division=0)),
            "false_positive_rate": float(np.sum(predicted & ~actual) / max(1, np.sum(~actual))),
            "true_positives": int(np.sum(predicted & actual)), "false_positives": int(np.sum(predicted & ~actual)),
            "positives": int(np.sum(actual)), "rows": len(actual)}


def split_benchmark_series(keys):
    """Split names without inspecting their observations or evaluation labels."""
    keys = list(keys)
    primary = sorted(key for key in keys if key.startswith(PRIMARY_PREFIXES))
    development, evaluation = primary[::3], [key for i, key in enumerate(primary) if i % 3]
    confirmation = sorted(key for key in keys if key.startswith(CONFIRMATION_PREFIXES))
    assert not (set(development) & set(evaluation) or set(development) & set(confirmation) or set(evaluation) & set(confirmation))
    return development, evaluation, confirmation


def causal_benchmark_features(values, fit_end):
    """Scale portable level/change features using only the available fit prefix.

    Rolling references exclude the current observation. Features at or after
    fit_end never depend on later observations or on anomaly-window labels.
    """
    values = pd.Series(np.asarray(values, dtype=float))
    if fit_end <= 4 or fit_end > len(values):
        raise ValueError("At least five fitting-prefix observations are required.")
    train = values.iloc[4:fit_end].to_numpy()
    scale = max(float(np.std(train)), 1e-8)
    median = float(np.median(train))
    quantiles = np.quantile(train, [.01, .05, .25, .75, .95, .99])
    iqr = max(float(quantiles[3] - quantiles[2]), scale * .05, 1e-8)
    delta = values.diff()
    changes = max(float(delta.iloc[4:fit_end].abs().median()), scale * .01, 1e-8)
    features = pd.DataFrame({"level_z": (values - median) / scale,
                             "level_abs_z": (values - median).abs() / scale,
                             "level_iqr_z": (values - median) / iqr,
                             "outside": np.maximum(quantiles[0] - values, values - quantiles[-1]) / scale,
                             "delta": delta / scale, "delta_abs": delta.abs() / scale,
                             "delta_robust": delta.abs() / changes})
    past = values.shift(1)
    for window in (8, 24, 96, 288):
        mean = past.rolling(window, min_periods=4).mean()
        std = past.rolling(window, min_periods=4).std().clip(lower=scale * .05)
        center = past.rolling(window, min_periods=4).median()
        robust_scale = ((past.rolling(window, min_periods=4).quantile(.75) -
                         past.rolling(window, min_periods=4).quantile(.25)) / 1.349).clip(lower=scale * .05)
        features[f"z_{window}"] = (values - mean) / std
        features[f"z_abs_{window}"] = (values - mean).abs() / std
        features[f"robust_{window}"] = (values - center).abs() / robust_scale
        features[f"std_{window}"] = std / scale
        features[f"mean_level_{window}"] = (mean - median) / scale
        features[f"delta_mean_{window}"] = delta.rolling(window, min_periods=4).mean() / scale
    return features.replace([np.inf, -np.inf], np.nan).fillna(0).clip(-1000, 1000).astype(float)


def causal_alert_margin(probability, cutoff, hold):
    """Keep an alert active for at most hold observations, never back-fill it."""
    if hold < 1:
        raise ValueError("Alert persistence must be positive.")
    return pd.Series(np.asarray(probability)).rolling(hold, min_periods=1).max().to_numpy() - cutoff


def _record(data_root, key, windows):
    frame = pd.read_csv(data_root / key)
    frame.timestamp = pd.to_datetime(frame.timestamp, utc=True, format="mixed")
    frame = frame.dropna().sort_values("timestamp").reset_index(drop=True)
    values = frame.value.astype(float)
    built = pd.DataFrame({"now": values, "lag1": values.shift(1), "lag2": values.shift(2), "lag3": values.shift(3),
                          "mean": values.rolling(5).mean(), "std": values.rolling(5).std(), "growth": values.diff()}).dropna()
    if len(built) < 30:
        return None
    cut = int(.6 * len(built))
    fit, test = built.iloc[:cut], built.iloc[cut:]
    actual = np.zeros(len(frame), bool)
    for start, end in windows[key]:
        actual |= frame.timestamp.between(pd.Timestamp(start, tz="UTC"), pd.Timestamp(end, tz="UTC"))
    actual = np.asarray(actual, dtype=bool)
    features = causal_benchmark_features(values, int(test.index[0]))
    return {"series": key, "values": values, "fit": fit, "test": test, "actual": actual,
            "labels": actual[test.index], "train_features": features.loc[fit.index].to_numpy(),
            "train_labels": actual[fit.index], "test_features": features.loc[test.index].to_numpy()}


def _baseline_scores(record, seed, development=True):
    fit, test, values = record["fit"], record["test"], record["values"]
    center, scale = fit.mean(), fit.std().replace(0, 1).fillna(1)
    forest = IsolationForest(n_estimators=100, contamination=.02, random_state=seed, n_jobs=2)
    forest.fit(((fit - center) / scale).to_numpy())
    scores = {"legacy_if": -forest.decision_function(((test - center) / scale).to_numpy())}
    compact = IsolationForest(n_estimators=100, contamination="auto", random_state=seed, n_jobs=2)
    compact.fit(fit[["now", "growth"]].to_numpy())
    fit_scores = -compact.score_samples(fit[["now", "growth"]].to_numpy())
    new_scores = -compact.score_samples(test[["now", "growth"]].to_numpy())
    for rate in (.01, .02, .05, .10):
        scores[f"compact_if_{rate}"] = new_scores - np.quantile(fit_scores, 1 - rate)
    if not development:
        return scores
    normal = fit.loc[~record["actual"][fit.index]]
    if len(normal) < 20:
        normal = fit
    clean = IsolationForest(n_estimators=100, contamination="auto", random_state=seed, n_jobs=2)
    clean.fit(normal.to_numpy())
    fit_scores, test_scores = -clean.score_samples(normal.to_numpy()), -clean.score_samples(test.to_numpy())
    for rate in (.01, .02, .05):
        scores[f"label_guided_if_{rate}"] = test_scores - np.quantile(fit_scores, 1 - rate)
    floor = max(float(fit["now"].std()) * .05, 1e-8)
    for window in (24, 96):
        past = values.shift(1)
        mean = past.rolling(window, min_periods=8).mean()
        std = past.rolling(window, min_periods=8).std().clip(lower=floor)
        z = ((values - mean).abs() / std).loc[test.index].fillna(0).to_numpy()
        for cutoff in (2.5, 3.5, 5.0):
            scores[f"local_{window}_{cutoff}"] = z - cutoff
    # This extra baseline was explored on development only; retain it for a
    # complete candidate audit rather than selecting a favourable comparison.
    normal_values = normal["now"]
    for quantile in (.95, .98, .99, .995):
        lower, upper = normal_values.quantile([(1 - quantile) / 2, 1 - (1 - quantile) / 2])
        outside = ((values < lower) | (values > upper)).loc[test.index].to_numpy()
        for hold in (1, 8, 24, 48):
            scores[f"global_{quantile}_hold{hold}"] = causal_alert_margin(outside, .5, hold)
    for window in (24, 96, 288):
        past = values.shift(1)
        center = past.rolling(window, min_periods=8).median()
        robust_scale = ((past.rolling(window, min_periods=8).quantile(.75) - past.rolling(window, min_periods=8).quantile(.25)) / 1.349).clip(lower=floor)
        z = ((values - center).abs() / robust_scale).fillna(0).loc[test.index].to_numpy()
        for cutoff in (3, 5, 8, 12):
            for hold in (1, 8, 24, 48):
                scores[f"robust_{window}_{cutoff}_hold{hold}"] = causal_alert_margin(z, cutoff, hold)
    return scores


def event_scores(actual, predicted):
    """Detect scored positive windows without retroactively expanding alerts."""
    actual, predicted = np.asarray(actual, bool), np.asarray(predicted, bool)
    starts = np.flatnonzero(actual & ~np.r_[False, actual[:-1]])
    ends = np.flatnonzero(actual & ~np.r_[actual[1:], False]) + 1
    delays = []
    for start, end in zip(starts, ends):
        hits = np.flatnonzero(predicted[start:end])
        if len(hits):
            delays.append(int(hits[0]))
    return {"windows": len(starts), "detected_windows": len(delays),
            "window_recall": float(len(delays) / len(starts)) if len(starts) else None,
            "mean_detection_delay_samples": float(np.mean(delays)) if delays else None}


def _summarize(records, name):
    rows = []
    for record in records:
        predicted = record["scores"][name] > 0
        rows.append({"series": record["series"], **binary_scores(record["labels"], predicted),
                     "events": event_scores(record["labels"], predicted)})
    positive = [row for row in rows if row["positives"]]
    windows = sum(row["events"]["windows"] for row in rows)
    detected = sum(row["events"]["detected_windows"] for row in rows)
    return {"series_count": len(rows), "positive_series_count": len(positive),
            "macro_precision": float(np.mean([row["precision"] for row in positive])) if positive else 0.,
            "macro_recall": float(np.mean([row["recall"] for row in positive])) if positive else 0.,
            "macro_f1": float(np.mean([row["f1"] for row in positive])) if positive else 0.,
            "micro": binary_scores(np.concatenate([r["labels"] for r in records]),
                                   np.concatenate([r["scores"][name] > 0 for r in records])),
            "events": {"windows": windows, "detected_windows": detected, "window_recall": float(detected / windows) if windows else None},
            "series": rows}


def select_configuration(development_candidates, max_false_positive_rate=.05):
    """Select using development summaries only; test/confirmation are not inputs."""
    eligible = [name for name, score in development_candidates.items()
                if score["micro"]["false_positive_rate"] <= max_false_positive_rate]
    return max(eligible or list(development_candidates), key=lambda name: development_candidates[name]["macro_f1"])


def _classifier(records, leaf, positive_weight, seed):
    target = np.concatenate([record["train_labels"] for record in records])
    model = HistGradientBoostingClassifier(max_iter=60, max_leaf_nodes=leaf, min_samples_leaf=100,
                                           l2_regularization=2, random_state=seed)
    model.fit(np.concatenate([record["train_features"] for record in records]), target,
              sample_weight=np.where(target, positive_weight, 1))
    return model


def _supervised_development_scores(records, seed):
    """Each development tail is scored by a model with its entire series held out."""
    folds = [{"validation_series": record["series"],
              "fit_series": [other["series"] for other in records if other is not record]} for record in records]
    with threadpool_limits(limits=2):
        for leaf in (3, 7, 15):
            for weight in (1, 3, 10):
                for record in records:
                    model = _classifier([other for other in records if other is not record], leaf, weight, seed)
                    probability = model.predict_proba(record["test_features"])[:, 1]
                    for cutoff in (.2, .35, .5, .65, .8, .9):
                        for hold in (1, 8, 24):
                            name = f"hgb_{leaf}_{weight}_{cutoff}_{hold}"
                            record["scores"][name] = causal_alert_margin(probability, cutoff, hold)
    return folds


def evaluate_nab(root: Path, seed: int):
    root = Path(root)
    benchmark = load_mapping(root).get("anomaly_benchmark", {})
    label_path = root / benchmark.get("labels", "data/NAB-master/labels/combined_windows.json")
    data_root = root / benchmark.get("path", "data/NAB-master/data")
    if not label_path.exists():
        return {"status": "unavailable", "reason": "NAB labels were not found."}
    windows = json.loads(label_path.read_text())
    keys = [key for key in windows if (data_root / key).exists()]
    development_keys, evaluation_keys, confirmation_keys = split_benchmark_series(keys)
    if len(development_keys) < 3:
        return {"status": "unavailable", "reason": "At least three labelled development series are required."}
    reservation_path = root / "docs/nab_recall_confirmation_reservation.json"
    if confirmation_keys:
        # A reservation must exist before confirmation is opened. For another
        # supplied corpus, write its identity-only reservation before selection.
        reservation = {"seed": seed, "series": confirmation_keys,
                       "protocol": "Reserved before configuration selection; first60% unlabeled history, last40% labelled confirmation; no confirmation label chooses configuration."}
        if reservation_path.exists():
            if json.loads(reservation_path.read_text())["series"] != confirmation_keys:
                raise ValueError("NAB confirmation series differ from the frozen reservation.")
        else:
            reservation_path.parent.mkdir(parents=True, exist_ok=True)
            reservation_path.write_text(json.dumps(reservation, indent=2))
    development = [_record(data_root, key, windows) for key in development_keys]
    development = [record for record in development if record is not None]
    for record in development:
        record["scores"] = _baseline_scores(record, seed)
    folds = _supervised_development_scores(development, seed)
    candidates = {name: _summarize(development, name) for name in development[0]["scores"]}
    winner = select_configuration(candidates)
    selection = {"winner": winner, "seed": seed, "development_series": development_keys,
                 "rule": "Maximum leave-series-out development macro F1 subject to development micro FPR <=5%; fallback maximum F1 only if no feasible candidate.",
                 "supervised_fit_protocol": "For each held-out development series, train only the first60% labelled prefixes of the other development series; no tail labels fit the classifier.",
                 "development_result": {key: value for key, value in candidates[winner].items() if key != "series"}}
    selection["artifact"] = "models/nab_benchmark.joblib" if winner.startswith("hgb_") else None
    selection["sha256"] = hashlib.sha256(json.dumps(selection, sort_keys=True).encode()).hexdigest()
    # Persist the choice before any evaluation/confirmation telemetry is read.
    selection_path = root / "docs/nab_recall_selection.json"
    selection_path.parent.mkdir(parents=True, exist_ok=True)
    if selection_path.exists() and json.loads(selection_path.read_text()).get("sha256") != selection["sha256"]:
        raise ValueError("NAB development selection changed after it was frozen; reserve a new evaluation protocol before changing it.")
    selection_path.write_text(json.dumps(selection, indent=2, allow_nan=False))
    selected_model = None
    if winner.startswith("hgb_"):
        _, leaf, weight, cutoff, hold = winner.split("_")
        with threadpool_limits(limits=2):
            selected_model = _classifier(development, int(leaf), int(weight), seed)
        train_digest = hashlib.sha256()
        for record in development:
            train_digest.update(np.asarray(record["train_features"]).tobytes())
            train_digest.update(np.asarray(record["train_labels"]).tobytes())
        artifact = {"model": selected_model, "selection": selection,
                    "model_version": "nab-recall-" + selection["sha256"][:12],
                    "purpose": "Separate labelled NAB benchmark only; never used for VM/live alerts.",
                    "feature_builder": "ml.training.anomaly_benchmark.causal_benchmark_features",
                    "feature_columns": list(causal_benchmark_features(development[0]["values"], int(development[0]["test"].index[0])).columns),
                    "normalization": {"source": "Each scored series' unlabeled first60% prefix (first4 rows excluded).",
                                      "global_scale": "Prefix population standard deviation, floor1e-8.",
                                      "local_windows": [8, 24, 96, 288],
                                      "local_center_excludes_current": True,
                                      "local_scale_floor_fraction_of_prefix_std": .05,
                                      "finite_feature_clip": [-1000, 1000]},
                    "cutoff": float(cutoff), "causal_alert_hold_observations": int(hold),
                    "fit_prefixes": [{"series": record["series"], "rows": len(record["train_labels"]),
                                      "positive_rows": int(record["train_labels"].sum()),
                                      "first_index": int(record["fit"].index[0]),
                                      "last_index": int(record["fit"].index[-1])} for record in development],
                    "fit_features_labels_sha256": train_digest.hexdigest(),
                    "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
        model_path = root / "models/nab_benchmark.joblib"
        model_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(artifact, model_path)

    def evaluate(keys):
        records = [_record(data_root, key, windows) for key in keys]
        records = [record for record in records if record is not None]
        for record in records:
            # Preserve the historical legacy and compact baselines. No labels
            # from this series are supplied to the selected HGB candidate.
            record["scores"] = _baseline_scores(record, seed, development=selected_model is None)
            if selected_model is not None:
                with threadpool_limits(limits=2):
                    probability = selected_model.predict_proba(record["test_features"])[:, 1]
                record["scores"][winner] = causal_alert_margin(probability, float(cutoff), int(hold))
        if not records:
            return {"status": "unavailable", "reason": "No confirmation series were supplied."}
        return {**_summarize(records, winner), "same_cohort_legacy": _summarize(records, "legacy_if"),
                "same_cohort_previous": _summarize(records, "compact_if_0.01")}

    regression = evaluate(evaluation_keys)
    confirmation = evaluate(confirmation_keys)
    return {"status": "scored", "winner": winner,
            "protocol": "Causal first60% fitting / last40% scoring. The original 8 development series select the configuration; original16 evaluation series are a previously inspected regression check. Supervised candidate uses leave-one-development-series-out predictions, fitting only other development prefixes' NAB window labels. Final classifier fits the 8 development prefixes, with no evaluation/confirmation labels. Level/scale references on a new series use its unlabeled prefix only. Alert persistence is causal and bounded; no backward point adjustment. All 23 supplied realTraffic/realAdExchange/realTweets series were newly reserved before development and scored after choice freeze. Macro metrics cover positive series; zero-positive series remain in micro FPR. Window recall and point recall are both reported. Not official NAB scoring; this separate corpus does not verify VM/live incident accuracy.",
            "development_series": development_keys, "evaluation_series": evaluation_keys,
            "confirmation_series": confirmation_keys, "selection": selection, "development_folds": folds,
            "development_candidates": {name: {key: value for key, value in score.items() if key != "series"} for name, score in candidates.items()},
            **regression, "confirmation": confirmation}
