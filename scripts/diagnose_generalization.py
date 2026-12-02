"""Development diagnostic: only training/validation rows, no holdout selection."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ml.inference.adaptive import ResidualForecaster
from ml.inference.baselines import ColumnBaseline
from ml.preprocessing.features import FEATURE_COLUMNS, matrix, regression_scores
from ml.training.train import _regressor


def candidate(name, columns, seed=42):
    if name == "last_observed":
        return ColumnBaseline(columns.index("mem_now"), name)
    if name == "rolling_mean_6":
        return ColumnBaseline(columns.index("mem_roll_mean_6"), name)
    if name.startswith("residual_"):
        return ResidualForecaster(_regressor(name.removeprefix("residual_"), seed), columns)
    return _regressor(name, seed)


if __name__ == "__main__":
    frame = pd.read_parquet(ROOT / "data/processed/vm_features.parquet")
    ready = frame[frame.split.isin(["train", "val"])].dropna(subset=FEATURE_COLUMNS + ["mem_target"])
    train, val = ready[ready.split == "train"], ready[ready.split == "val"]
    names = ["last_observed", "rolling_mean_6", "random_forest", "xgboost", "residual_random_forest", "residual_xgboost"]
    for name in names:
        x, medians = matrix(train, FEATURE_COLUMNS)
        xv, _ = matrix(val, FEATURE_COLUMNS, medians)
        model = candidate(name, FEATURE_COLUMNS)
        if hasattr(model, "fit"):
            model.fit(x, train.mem_target)
        score = regression_scores(val.mem_target, model.predict(xv))["mae"]
        folds = []
        for fit_indexes, score_indexes in GroupKFold(3).split(train, groups=train.vm_id):
            fitting, scoring = train.iloc[fit_indexes], train.iloc[score_indexes]
            xf, medians = matrix(fitting, FEATURE_COLUMNS)
            xs, _ = matrix(scoring, FEATURE_COLUMNS, medians)
            grouped_model = candidate(name, FEATURE_COLUMNS)
            if hasattr(grouped_model, "fit"):
                grouped_model.fit(xf, fitting.mem_target)
            folds.append(regression_scores(scoring.mem_target, grouped_model.predict(xs))["mae"])
        print(name, "temporal", round(score, 5), "unseen-group", np.round(folds, 5), flush=True)
