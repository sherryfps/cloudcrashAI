"""Causality and series isolation for the labelled, separate NAB benchmark."""
import numpy as np
import pytest

from ml.training import anomaly_benchmark as nab


def test_context_features_exclude_unseen_future_and_use_only_fitting_prefix():
    values = np.sin(np.arange(200) / 7) + np.arange(200) / 100
    original = nab.causal_benchmark_features(values, 100)
    changed = values.copy()
    changed[151:] += 1000
    rebuilt = nab.causal_benchmark_features(changed, 100)
    np.testing.assert_allclose(original.iloc[100:151], rebuilt.iloc[100:151])
    assert np.isfinite(rebuilt.to_numpy()).all()
    with pytest.raises(ValueError):
        nab.causal_benchmark_features(values, 4)


def test_alert_persistence_is_bounded_and_never_backfills():
    margin = nab.causal_alert_margin([0, 0, .9, 0, 0, 0, 0], .5, 3)
    assert (margin > 0).tolist() == [False, False, True, True, True, False, False]
    with pytest.raises(ValueError):
        nab.causal_alert_margin([0], .5, 0)


def test_name_split_is_deterministic_disjoint_and_reserves_other_real_sources():
    keys = [f"realAWSCloudwatch/{i}.csv" for i in range(12)] + ["realTraffic/a.csv", "realTweets/b.csv", "artificialNoAnomaly/a.csv"]
    development, evaluation, confirmation = nab.split_benchmark_series(reversed(keys))
    assert len(development) == 4 and len(evaluation) == 8 and len(confirmation) == 2
    assert not set(development) & set(evaluation)
    assert not set(development + evaluation) & set(confirmation)
    assert (development, evaluation, confirmation) == nab.split_benchmark_series(keys)


def test_selection_enforces_development_false_alarm_budget():
    candidates = {
        "too_many_alerts": {"macro_f1": .9, "micro": {"false_positive_rate": .051}},
        "feasible": {"macro_f1": .6, "micro": {"false_positive_rate": .04}},
        "lower_f1": {"macro_f1": .5, "micro": {"false_positive_rate": .01}},
    }
    assert nab.select_configuration(candidates) == "feasible"


def test_event_detection_keeps_point_metrics_and_detection_delay_honest():
    actual = [False, True, True, True, True, True, False, True, True]
    predicted = [False, False, False, True, False, False, False, False, False]
    events = nab.event_scores(actual, predicted)
    assert events == {"windows": 2, "detected_windows": 1, "window_recall": .5,
                      "mean_detection_delay_samples": 2.0}
    assert nab.binary_scores(actual, predicted)["recall"] == pytest.approx(1 / 7)


def test_development_classifier_never_fits_the_held_out_series(monkeypatch):
    records = [{"series": str(i), "train_features": np.full((4, 2), i),
                "train_labels": np.array([False, True, False, False]),
                "test_features": np.full((3, 2), i), "labels": np.array([True, False, False]),
                "scores": {}} for i in range(3)]
    fitted = []

    def fake_classifier(training_records, leaf, weight, seed):
        ids = {r["series"] for r in training_records}
        fitted.append(ids)

        class Model:
            def predict_proba(self, features):
                assert str(int(features[0, 0])) not in ids
                return np.tile([.7, .3], (len(features), 1))

        return Model()

    monkeypatch.setattr(nab, "_classifier", fake_classifier)
    folds = nab._supervised_development_scores(records, 42)
    assert len(fitted) == 27
    assert all(fold["validation_series"] not in fold["fit_series"] for fold in folds)
    assert all(len(record["scores"]) == 162 for record in records)


def test_record_stores_fixed_numpy_targets_for_persistence(tmp_path):
    import pandas as pd
    timestamps = pd.date_range("2020-01-01", periods=100, freq="5min", tz="UTC")
    pd.DataFrame({"timestamp": timestamps.astype(str), "value": np.sin(np.arange(100))}).to_csv(tmp_path / "series.csv", index=False)
    record = nab._record(tmp_path, "series.csv", {"series.csv": [[str(timestamps[40]), str(timestamps[50])]]})
    assert isinstance(record["actual"], np.ndarray)
    assert isinstance(record["train_labels"], np.ndarray)
    assert len(record["train_features"]) == len(record["train_labels"])
    assert len(record["test_features"]) == len(record["labels"])


class PortablePatternStub:
    def predict_proba(self, features):
        probability = np.where(np.abs(features[:, 0]) > 3, .9, .1)
        return np.column_stack([1 - probability, probability])


def test_hybrid_preserves_components_is_causal_and_survives_reload(tmp_path):
    import joblib
    from ml.training.nab_hybrid import NabHybridDetector
    values = np.random.default_rng(19).normal(10, 1, 220)
    values[125:128] += 20
    detector = NabHybridDetector(PortablePatternStub(), seed=42)
    original = detector.score_series(values, fit_end=100)
    expected = (original["pattern_margin"] > 0) | (original["compact_margin"] > 0)
    np.testing.assert_array_equal(original["anomaly_score"] > 0, expected)
    changed = values.copy()
    changed[180:] += 1000
    rebuilt = detector.score_series(changed, fit_end=100)
    np.testing.assert_allclose(original["anomaly_score"][:80], rebuilt["anomaly_score"][:80])
    short = detector.score_series(values[:180], fit_end=100)
    np.testing.assert_allclose(original["anomaly_score"][:80], short["anomaly_score"])
    path = tmp_path / "hybrid.joblib"
    joblib.dump(detector, path)
    np.testing.assert_allclose(joblib.load(path).score_series(values, fit_end=100)["anomaly_score"], original["anomaly_score"])


def test_saved_hybrid_cv_scores_recompute_and_outer_series_are_disjoint():
    import hashlib
    import json
    from pathlib import Path
    from ml.training.nab_hybrid import HYBRID_NAME, _metrics
    root = Path(__file__).resolve().parents[2]
    report = json.loads((root / "docs/nab_hybrid_evaluation.json").read_text())
    path = root / report["artifacts"]["cv_predictions"]
    assert hashlib.sha256(path.read_bytes()).hexdigest() == report["artifacts"]["cv_predictions_sha256"]
    data = np.load(path, allow_pickle=False)
    np.testing.assert_array_equal(data["selected"], data["pattern"] | data["previous"])
    series = {str(key) for key in data["series"]}
    prefixes = {row["series"]: row for row in report["fit_prefixes"]}
    for fold in report["outer_folds"]:
        assert set(fold["fit_series"]) == series - {fold["held_out_series"]}
        assert fold["fit_uses_scoring_tail_labels"] is False
        assert fold["fit_prefix_rows"] == sum(prefixes[key]["rows"] for key in fold["fit_series"])
    records = []
    for index, key in enumerate(data["series"]):
        if str(key) in report["development_series"]:
            continue
        rows = slice(data["offsets"][index], data["offsets"][index + 1])
        records.append({"series": str(key), "labels": data["actual"][rows], "scores": {
            HYBRID_NAME: np.where(data["selected"][rows], 1., -1.),
            "pattern_only": np.where(data["pattern"][rows], 1., -1.),
            "compact_if_0.01": np.where(data["previous"][rows], 1., -1.),
            "legacy_if": np.where(data["legacy"][rows], 1., -1.)}})
    rebuilt = _metrics(records)
    expected = report["nondevelopment39_cross_validation"]
    assert len(records) == 39
    for key in ("macro_precision", "macro_recall", "macro_f1"):
        assert rebuilt[key] == pytest.approx(expected[key])
    assert rebuilt["micro"] == expected["micro"]
    assert rebuilt["events"] == expected["events"]
    assert rebuilt["events"]["window_recall"] >= rebuilt["same_cohort_previous"]["events"]["window_recall"]
