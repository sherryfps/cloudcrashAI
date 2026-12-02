"""Causal union of complementary, already-frozen NAB benchmark components.

This union was motivated after inspecting component CV results. Its reported CV
and synthetic scores are post-hoc development validation, not fresh holdouts.
Neither component's parameters nor the union threshold is searched or retuned.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from threadpoolctl import threadpool_limits

from ml.preprocessing.dataset import load_mapping
from ml.training.anomaly_benchmark import _record, _baseline_scores, _summarize, causal_alert_margin, causal_benchmark_features
from ml.training.nab_diversity import _add_event_delay

HYBRID_NAME = "causal_union_compact_if_0.01_fixed_hgb_15_1_0.65_24"


class NabHybridDetector:
    """Frozen cross-series pattern model plus per-series unsupervised novelty.

    The supplied prefix is a warm-up period. Its labels are not accepted. The
    returned suffix scores use current/past observations only. Extending the
    suffix cannot change an earlier score when fit_end is held fixed.
    """

    def __init__(self, pattern_model, seed=42):
        self.pattern_model = pattern_model
        self.seed = seed
        self.pattern_cutoff = .65
        self.alert_hold = 24
        self.prefix_tail_rate = .01

    def score_series(self, values, fit_end=None):
        values = np.asarray(values, dtype=float)
        if values.ndim != 1 or len(values) < 34 or not np.isfinite(values).all():
            raise ValueError("A benchmark series needs at least34 finite, ordered observations.")
        if fit_end is None:
            fit_end = 4 + int(.6 * (len(values) - 4))
        if fit_end < 5 or fit_end >= len(values):
            raise ValueError("A nonempty fitting prefix and scoring suffix are required.")
        features = causal_benchmark_features(values, fit_end).iloc[fit_end:].to_numpy()
        with threadpool_limits(limits=2):
            probability = self.pattern_model.predict_proba(features)[:, 1]
        pattern_margin = causal_alert_margin(probability, self.pattern_cutoff, self.alert_hold)
        compact_values = np.column_stack([values, np.r_[0, np.diff(values)]])
        compact = IsolationForest(n_estimators=100, contamination="auto", random_state=self.seed, n_jobs=2)
        compact.fit(compact_values[4:fit_end])
        cutoff = np.quantile(-compact.score_samples(compact_values[4:fit_end]), 1 - self.prefix_tail_rate)
        compact_margin = -compact.score_samples(compact_values[fit_end:]) - cutoff
        return {"fit_end": fit_end, "anomaly_score": np.maximum(pattern_margin, compact_margin),
                "pattern_margin": pattern_margin, "compact_margin": compact_margin,
                "pattern_probability": probability, "compact_cutoff": float(cutoff)}


def _metrics(records, selected=HYBRID_NAME):
    return {**_add_event_delay(_summarize(records, selected)),
            "same_cohort_previous": _add_event_delay(_summarize(records, "compact_if_0.01")),
            "same_cohort_legacy": _add_event_delay(_summarize(records, "legacy_if")),
            "same_cohort_pattern_only": _add_event_delay(_summarize(records, "pattern_only"))}


def evaluate_nab_hybrid(root: Path, seed=42):
    root = Path(root)
    diversity = json.loads((root / "docs/nab_diversity_evaluation.json").read_text())
    source_path = root / "models/nab_diversity_cv_predictions.npz"
    source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
    if source_hash != diversity["artifacts"]["cv_predictions_sha256"]:
        raise ValueError("Frozen component predictions changed.")
    protocol = {"name": HYBRID_NAME, "seed": seed,
                "rule": "Alert iff original prefix compact_IF1% OR fixed cross-series HGB(probability>.65 with24-observation causal persistence) alerts. No back-filling or threshold search.",
                "evaluation_status": "Post-hoc development cross-validation after inspecting component complementarity; no fresh-holdout or real-incident-accuracy claim.",
                "source_component_protocol_sha256": diversity["fixed_protocol"]["sha256"],
                "source_cv_predictions_sha256": source_hash,
                "preserve_baseline_event_detection": True,
                "fit_scoring_tail_labels": False}
    protocol["sha256"] = hashlib.sha256(json.dumps(protocol, sort_keys=True).encode()).hexdigest()
    protocol_path = root / "docs/nab_hybrid_protocol.json"
    if protocol_path.exists() and json.loads(protocol_path.read_text())["sha256"] != protocol["sha256"]:
        raise ValueError("Frozen hybrid rule changed.")
    protocol_path.write_text(json.dumps(protocol, indent=2, allow_nan=False))
    data = np.load(source_path, allow_pickle=False)
    records = []
    hybrid = data["selected"] | data["previous"]
    assert np.all(hybrid[data["previous"]])
    for index, key in enumerate(data["series"]):
        rows = slice(data["offsets"][index], data["offsets"][index + 1])
        records.append({"series": str(key), "labels": data["actual"][rows], "scores": {
            HYBRID_NAME: np.where(hybrid[rows], 1., -1.),
            "pattern_only": np.where(data["selected"][rows], 1., -1.),
            "compact_if_0.01": np.where(data["previous"][rows], 1., -1.),
            "legacy_if": np.where(data["legacy"][rows], 1., -1.)}})
    predictions_path = root / "models/nab_hybrid_cv_predictions.npz"
    np.savez_compressed(predictions_path, series=data["series"], offsets=data["offsets"], actual=data["actual"],
                        selected=hybrid, pattern=data["selected"], previous=data["previous"], legacy=data["legacy"])
    pattern_artifact = joblib.load(root / "models/nab_benchmark_diversity.joblib")
    detector = NabHybridDetector(pattern_artifact["model"], seed)
    model_version = "nab-hybrid-" + protocol["sha256"][:16]
    artifact = {"model": detector, "model_version": model_version, "protocol": protocol,
                "purpose": "Separate labelled NAB benchmark only; never used for VM/live alerting.",
                "pattern_model_provenance": {key: value for key, value in pattern_artifact.items() if key != "model"},
                "prefix_compact_params": {"n_estimators": 100, "contamination": "auto", "random_state": seed,
                                          "features": ["current_value", "value_minus_previous"], "fitting_prefix_excludes_first4": True,
                                          "threshold_quantile": .99, "threshold_quantile_method": "linear"},
                "source_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    artifact_path = root / "models/nab_benchmark_hybrid.joblib"
    joblib.dump(artifact, artifact_path)
    mapping = load_mapping(root).get("anomaly_benchmark", {})
    data_root = root / mapping.get("path", "data/NAB-master/data")
    windows = json.loads((root / mapping.get("labels", "data/NAB-master/labels/combined_windows.json")).read_text())
    artificial_ids = json.loads((root / "docs/nab_diversity_artificial_reservation.json").read_text())["series"]
    artificial = [_record(data_root, key, windows) for key in artificial_ids]
    artificial_arrays = {"actual": [], "selected": [], "pattern": [], "previous": [], "legacy": []}
    for record in artificial:
        record["scores"] = _baseline_scores(record, seed, development=False)
        scored = detector.score_series(record["values"], fit_end=int(record["test"].index[0]))
        # Independently rebuilt compact predictions must exactly reproduce the
        # original component; the final classifier itself is never refitted.
        np.testing.assert_array_equal(scored["compact_margin"] > 0, record["scores"]["compact_if_0.01"] > 0)
        record["scores"][HYBRID_NAME] = scored["anomaly_score"]
        record["scores"]["pattern_only"] = scored["pattern_margin"]
        artificial_arrays["actual"].append(record["labels"])
        for key, name in [("selected", HYBRID_NAME), ("pattern", "pattern_only"), ("previous", "compact_if_0.01"), ("legacy", "legacy_if")]:
            artificial_arrays[key].append(record["scores"][name] > 0)
    artificial_path = root / "models/nab_hybrid_artificial_predictions.npz"
    np.savez_compressed(artificial_path, series=np.asarray(artificial_ids),
                        offsets=np.r_[0, np.cumsum([len(record["labels"]) for record in artificial])],
                        **{name: np.concatenate(rows) for name, rows in artificial_arrays.items()})
    development_ids = set(diversity["development_series"])
    original_ids = set(diversity["limited_transfer_eight_prefixes"]["evaluation_series"])
    prior23_ids = set(diversity["limited_transfer_eight_prefixes"]["confirmation_series"])
    report = {"status": "scored", "winner": HYBRID_NAME, "model_version": model_version,
              "protocol": protocol["rule"] + " " + protocol["evaluation_status"] + " The39-series primary CV block excludes the8 original hyperparameter-selection series; each supervised scoring series was wholly excluded from that fold's fitting. Only other-series first60% window labels fit HGB. Pooled47 includes development selection bias. Artificial11 scores are synthetic development validation. False-positive rates, event-window recall and causal delays are reported alongside unadjusted point metrics. Not official NAB scoring.",
              "hybrid_protocol": protocol, "primary_evaluation": "nondevelopment39_cross_validation",
              "development_series": diversity["development_series"], "outer_folds": diversity["outer_folds"],
              "fit_prefixes": diversity["fit_prefixes"], "real_series": diversity["real_series"],
              **_metrics(records),
              "nondevelopment39_cross_validation": _metrics([record for record in records if record["series"] not in development_ids]),
              "original16_cross_validation": _metrics([record for record in records if record["series"] in original_ids]),
              "prior23_cross_validation": _metrics([record for record in records if record["series"] in prior23_ids]),
              "artificial_validation": _metrics(artificial),
              "artificial_confirmation": {**_metrics(artificial), "validation_status": "post_hoc_synthetic_validation", "is_real_incident_verification": False},
              "limited_transfer_eight_prefixes": diversity["limited_transfer_eight_prefixes"],
              "pattern_only_diversity_study": "docs/nab_diversity_evaluation.json",
              "limited_transfer_eight_prefixes_study": "docs/nab_recall_evaluation.json",
              "artifacts": {"model": "models/nab_benchmark_hybrid.joblib", "cv_predictions": "models/nab_hybrid_cv_predictions.npz",
                            "cv_predictions_sha256": hashlib.sha256(predictions_path.read_bytes()).hexdigest(),
                            "artificial_predictions": "models/nab_hybrid_artificial_predictions.npz"}}
    destination = root / "docs/nab_hybrid_evaluation.json"
    destination.write_text(json.dumps(report, indent=2, allow_nan=False))
    return report
