"""Fixed-configuration NAB training-diversity experiment.

The HGB configuration is frozen by the earlier eight-series development study.
Every real series is scored by a classifier fitted to the labelled prefixes of
all *other* real series. No scoring-tail label is ever fitted. This is group
cross-validation, not a new untouched holdout result.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import joblib
import numpy as np
from threadpoolctl import threadpool_limits

from ml.preprocessing.dataset import load_mapping
from ml.training.anomaly_benchmark import (
    CONFIRMATION_PREFIXES, PRIMARY_PREFIXES, _baseline_scores, _classifier,
    _record, _summarize, causal_alert_margin, causal_benchmark_features,
)

FIXED_WINNER = "hgb_15_1_0.65_24"
FIXED_NAME = "fixed_diversity_" + FIXED_WINNER


def _add_event_delay(block):
    detected = block["events"]["detected_windows"]
    total_delay = sum((row["events"]["mean_detection_delay_samples"] or 0) * row["events"]["detected_windows"]
                      for row in block["series"])
    block["events"]["mean_detection_delay_samples"] = float(total_delay / detected) if detected else None
    return block


def _metric_block(records):
    return {**_add_event_delay(_summarize(records, FIXED_NAME)),
            "same_cohort_previous": _add_event_delay(_summarize(records, "compact_if_0.01")),
            "same_cohort_legacy": _add_event_delay(_summarize(records, "legacy_if"))}


def _fit_prefix_provenance(records):
    return [{"series": record["series"], "rows": len(record["train_labels"]),
             "positive_rows": int(record["train_labels"].sum()),
             "first_index": int(record["fit"].index[0]), "last_index": int(record["fit"].index[-1])}
            for record in records]


def evaluate_nab_diversity(root: Path, seed=42, progress=print):
    root = Path(root)
    mapping = load_mapping(root).get("anomaly_benchmark", {})
    data_root = root / mapping.get("path", "data/NAB-master/data")
    labels_path = root / mapping.get("labels", "data/NAB-master/labels/combined_windows.json")
    windows = json.loads(labels_path.read_text())
    frozen = json.loads((root / "docs/nab_recall_selection.json").read_text())
    if frozen["winner"] != FIXED_WINNER or frozen["seed"] != seed:
        raise ValueError("The fixed diversity experiment requires the original pre-confirmation HGB configuration.")
    limited_transfer = json.loads((root / "docs/nab_recall_evaluation.json").read_text())
    real_keys = sorted(key for key in windows if key.startswith(PRIMARY_PREFIXES + CONFIRMATION_PREFIXES)
                       and (data_root / key).exists())
    artificial_keys = sorted(key for key in windows if key.startswith(("artificialNoAnomaly/", "artificialWithAnomaly/"))
                             and (data_root / key).exists())
    reservation = json.loads((root / "docs/nab_diversity_artificial_reservation.json").read_text())
    if reservation["series"] != artificial_keys:
        raise ValueError("Artificial corpus identities differ from the pre-experiment reservation.")
    protocol = {"configuration": FIXED_WINNER, "original_selection_sha256": frozen["sha256"], "seed": seed,
                "real_series": real_keys, "artificial_series": artificial_keys,
                "configuration_changes_after_confirmation": False,
                "method": "Leave-one-entire-series-out; supervised fitting uses only first60% labelled prefixes of other real series, never any last40% scoring-tail labels. No configuration or cutoff is selected from these cross-validation outcomes. Artificial corpus is evaluated only after final47fit freeze."}
    protocol["sha256"] = hashlib.sha256(json.dumps(protocol, sort_keys=True).encode()).hexdigest()
    protocol_path = root / "docs/nab_diversity_protocol.json"
    if protocol_path.exists() and json.loads(protocol_path.read_text())["sha256"] != protocol["sha256"]:
        raise ValueError("Fixed NAB diversity protocol changed after freeze.")
    protocol_path.write_text(json.dumps(protocol, indent=2, allow_nan=False))
    started = time.monotonic()
    records = [_record(data_root, key, windows) for key in real_keys]
    if any(record is None for record in records):
        raise ValueError("Every frozen real-series identity must have at least30 usable observations.")
    for record in records:
        record["scores"] = _baseline_scores(record, seed, development=False)
    outer_folds = []
    probability = []
    for index, record in enumerate(records):
        fit_records = [other for other in records if other is not record]
        assert record["series"] not in {other["series"] for other in fit_records}
        fold_started = time.monotonic()
        with threadpool_limits(limits=2):
            model = _classifier(fit_records, leaf=15, positive_weight=1, seed=seed)
            values = model.predict_proba(record["test_features"])[:, 1]
        probability.append(values)
        record["scores"][FIXED_NAME] = causal_alert_margin(values, .65, 24)
        outer_folds.append({"held_out_series": record["series"],
                            "fit_series": [other["series"] for other in fit_records],
                            "fit_prefix_rows": sum(len(other["train_labels"]) for other in fit_records),
                            "scored_tail_rows": len(record["labels"]),
                            "fit_uses_scoring_tail_labels": False,
                            "elapsed_seconds": round(time.monotonic() - fold_started, 3)})
        if index == 0 or (index + 1) % 5 == 0 or index == len(records) - 1:
            elapsed = time.monotonic() - started
            progress(f"NAB fixed-config LOSO {index + 1}/{len(records)}; elapsed {elapsed:.1f}s; last fit {outer_folds[-1]['elapsed_seconds']:.1f}s", flush=True)
    all_actual = np.concatenate([record["labels"] for record in records])
    predictions_path = root / "models/nab_diversity_cv_predictions.npz"
    np.savez_compressed(predictions_path, series=np.asarray(real_keys),
                        offsets=np.r_[0, np.cumsum([len(record["labels"]) for record in records])],
                        actual=all_actual, probability=np.concatenate(probability).astype(np.float32),
                        selected=np.concatenate([record["scores"][FIXED_NAME] > 0 for record in records]),
                        previous=np.concatenate([record["scores"]["compact_if_0.01"] > 0 for record in records]),
                        legacy=np.concatenate([record["scores"]["legacy_if"] > 0 for record in records]))
    # Final model fitting is separate from CV predictions. It is not scored on
    # any real-series tail as an independent heldout estimate.
    with threadpool_limits(limits=2):
        final_model = _classifier(records, leaf=15, positive_weight=1, seed=seed)
    training_hash = hashlib.sha256()
    for record in records:
        training_hash.update(np.asarray(record["train_features"]).tobytes())
        training_hash.update(np.asarray(record["train_labels"]).tobytes())
    model_version = "nab-diversity-" + training_hash.hexdigest()[:16]
    artifact = {"model": final_model, "model_version": model_version, "fixed_protocol": protocol,
                "purpose": "Separate labelled NAB benchmark; never used for unlabelled VM/live alerts.",
                "feature_builder": "ml.training.anomaly_benchmark.causal_benchmark_features",
                "feature_columns": list(causal_benchmark_features(records[0]["values"], int(records[0]["test"].index[0])).columns),
                "normalization": {"source": "Each scored series' unlabeled first60% prefix, first4 rows excluded.",
                                  "global_scale": "Population standard deviation, floor1e-8.",
                                  "rolling_windows": [8, 24, 96, 288], "rolling_center_excludes_current": True,
                                  "local_scale_floor_fraction_of_prefix_std": .05, "finite_feature_clip": [-1000, 1000]},
                "classifier_params": final_model.get_params(), "cutoff": .65,
                "causal_alert_hold_observations": 24, "fit_prefixes": _fit_prefix_provenance(records),
                "fit_features_labels_sha256": training_hash.hexdigest(),
                "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    artifact_path = root / "models/nab_benchmark_diversity.joblib"
    joblib.dump(artifact, artifact_path)
    progress(f"Frozen final NAB classifier on {len(records)} real fitting prefixes; opening reserved artificial corpus now.", flush=True)
    artificial = [_record(data_root, key, windows) for key in artificial_keys]
    for record in artificial:
        record["scores"] = _baseline_scores(record, seed, development=False)
        with threadpool_limits(limits=2):
            values = final_model.predict_proba(record["test_features"])[:, 1]
        record["scores"][FIXED_NAME] = causal_alert_margin(values, .65, 24)
    original_ids = set(limited_transfer["evaluation_series"])
    confirmation_ids = set(limited_transfer["confirmation_series"])
    report = {"status": "scored", "winner": FIXED_NAME, "model_version": model_version,
              "primary_evaluation": "nondevelopment39_cross_validation",
              "protocol": protocol["method"] + " The primary estimate excludes the original8 hyperparameter-selection series: nondevelopment39_cross_validation. Pooled47 is descriptive and includes selection bias from those8. CV outcomes are a training-diversity study, not a new untouched holdout. All47 real-series identities had already been observed in prior experiments. Point metrics are never retrospectively adjusted; causal event-window recall/delay are separate. The final classifier is frozen before the11 additional artificial series are scored. Those are synthetic-corpus results, not real-incident verification. Not official NAB scoring.",
              "fixed_protocol": protocol, "development_series": frozen["development_series"],
              "development_candidates": limited_transfer["development_candidates"],
              "real_series": real_keys, "outer_folds": outer_folds, "fit_prefixes": artifact["fit_prefixes"],
              **_metric_block(records),
              "nondevelopment39_cross_validation": _metric_block([record for record in records if record["series"] not in set(frozen["development_series"])]),
              "original16_cross_validation": _metric_block([record for record in records if record["series"] in original_ids]),
              "prior23_cross_validation": _metric_block([record for record in records if record["series"] in confirmation_ids]),
              "artificial_confirmation": _metric_block(artificial),
              "limited_transfer_eight_prefixes": limited_transfer,
              "artifacts": {"model": "models/nab_benchmark_diversity.joblib", "cv_predictions": "models/nab_diversity_cv_predictions.npz",
                            "cv_predictions_sha256": hashlib.sha256(predictions_path.read_bytes()).hexdigest()},
              "elapsed_seconds": round(time.monotonic() - started, 3)}
    destination = root / "docs/nab_diversity_evaluation.json"
    destination.write_text(json.dumps(report, indent=2, allow_nan=False))
    return report
