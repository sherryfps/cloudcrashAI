"""Persistable predictors that express changes relative to each VM's history."""
from __future__ import annotations

import numpy as np
from sklearn.ensemble import IsolationForest


class ResidualForecaster:
    """Learn a bounded correction to a local baseline, not a VM's absolute level."""

    def __init__(self, estimator, columns, reference="mem_roll_mean_6"):
        self.estimator = estimator
        self.columns = list(columns)
        self.reference = reference

    def _features(self, values):
        data = np.asarray(values, dtype=float)
        anchor = data[:, self.columns.index(self.reference)]
        # Memory-only differences remove the absolute level that identifies a VM.
        indexes = [i for i, name in enumerate(self.columns) if name.startswith("mem_")]
        return data[:, indexes] - anchor[:, None]

    def fit(self, values, target):
        anchor = np.asarray(values)[:, self.columns.index(self.reference)]
        self.estimator.fit(self._features(values), np.asarray(target) - anchor)
        return self

    def predict(self, values):
        anchor = np.asarray(values)[:, self.columns.index(self.reference)]
        return np.clip(anchor + self.estimator.predict(self._features(values)), 0, 100)


class ContextualIsolationForest:
    """Isolation Forest plus local resource innovations, with a calibrated cutoff.

    Each local center/scale is calculated strictly before the observation being
    scored. A large CPU change cannot be hidden by unrelated I/O dimensions.
    The cutoff is calibrated on validation rows, never evaluation rows.
    """

    def __init__(self, columns, seed=42):
        self.columns = list(columns)
        self.forest = IsolationForest(n_estimators=150, max_samples=2048,
                                      contamination="auto", random_state=seed, n_jobs=4)
        self.threshold = None

    def _innovations(self, values):
        values = np.asarray(values, dtype=float)
        scores = []
        for resource in ("cpu", "mem"):
            if f"{resource}_context_median" not in self.columns:
                continue
            get = lambda name: values[:, self.columns.index(name)]
            center = get(f"{resource}_context_median")
            scale = np.maximum(get(f"{resource}_context_scale"), 1.0)
            scores.append(np.abs(get(f"{resource}_now") - center) / scale)
        return np.column_stack(scores)

    def fit(self, values):
        self.forest.set_params(max_samples=min(2048, len(values)))
        self.forest.fit(np.log1p(self._innovations(values)))
        self.forest_reference = np.sort(-self.forest.score_samples(np.log1p(self._innovations(values))))
        return self

    def score_samples(self, values):
        innovations = self._innovations(values)
        forest_score = -self.forest.score_samples(np.log1p(innovations))
        rank = np.searchsorted(self.forest_reference, forest_score, side="right") / len(self.forest_reference)
        tail = -np.log10(np.maximum(1 - rank, 1 / len(self.forest_reference)))
        # The forest finds joint deviations; the max preserves a single large
        # resource deviation. Both terms have fixed definitions before selection.
        return np.maximum(np.max(innovations, axis=1), tail)

    def decision_function(self, values):
        if self.threshold is None:
            raise ValueError("Anomaly threshold has not been calibrated.")
        return self.threshold - self.score_samples(values)

    def predict(self, values):
        return np.where(self.decision_function(values) < 0, -1, 1)


class CausalResourceDetector:
    """Resource-specific, calibrated deviations from strictly prior history.

    CPU and memory have different normal tail distributions. A shared cutoff
    lets CPU's intermittent activity hide meaningful changes in stable memory.
    Each resource therefore has its own validation-calibrated cutoff; a row's
    score is the largest fraction of those cutoffs. Scores above one alert.
    This is an explicit robust statistical detector, not an Isolation Forest.
    """

    def __init__(self, columns, cutoffs, context_window=12):
        self.columns = list(columns)
        self.cutoffs = {str(key): float(value) for key, value in cutoffs.items()}
        if not self.cutoffs or any(not np.isfinite(value) or value <= 0 for value in self.cutoffs.values()):
            raise ValueError("Resource cutoffs must be finite and positive.")
        self.context_windows = ({resource: int(context_window[resource]) for resource in self.cutoffs}
                                if isinstance(context_window, dict)
                                else {resource: int(context_window) for resource in self.cutoffs})
        if any(window not in (12, 48) for window in self.context_windows.values()):
            raise ValueError("Supported causal context windows are 12 and 48.")
        unique_windows = set(self.context_windows.values())
        self.context_window = unique_windows.pop() if len(unique_windows) == 1 else dict(self.context_windows)
        for resource in self.cutoffs:
            required = {f"{resource}_now", self._context_name(resource, "median"), self._context_name(resource, "scale")}
            if not required.issubset(self.columns):
                raise ValueError(f"Missing causal context for {resource}.")
        self.threshold = 1.0

    def _context_name(self, resource, statistic):
        window = self.context_windows[resource]
        suffix = "" if window == 12 else f"_{window}"
        return f"{resource}_context_{statistic}{suffix}"

    def resource_scores(self, values):
        values = np.asarray(values, dtype=float)
        if values.ndim != 2 or values.shape[1] != len(self.columns):
            raise ValueError("Anomaly feature matrix has the wrong shape.")
        scores = {}
        for resource, cutoff in self.cutoffs.items():
            now = values[:, self.columns.index(f"{resource}_now")]
            center = values[:, self.columns.index(self._context_name(resource, "median"))]
            scale = np.maximum(values[:, self.columns.index(self._context_name(resource, "scale"))], 1.0)
            scores[resource] = np.abs(now - center) / scale / cutoff
        return scores

    def score_samples(self, values):
        return np.max(np.column_stack(list(self.resource_scores(values).values())), axis=1)

    def decision_function(self, values):
        return self.threshold - self.score_samples(values)

    def predict(self, values):
        return np.where(self.decision_function(values) < 0, -1, 1)
