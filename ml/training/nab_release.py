"""Adapt the separately reproduced NAB study to the dashboard contract."""
from pathlib import Path
import hashlib
import json


def load_nab_release(root: Path):
    study = json.loads((root / "docs/nab_hybrid_evaluation.json").read_text())
    path = root / study["artifacts"]["cv_predictions"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != study["artifacts"]["cv_predictions_sha256"]:
        raise ValueError("NAB prediction evidence differs from its recorded checksum.")
    # Exclude the eight hyperparameter-selection series from the headline score.
    primary = study["nondevelopment39_cross_validation"]
    return {**study, **primary, "primary_evaluation": "39-series post-hoc group cross-validation",
            "confirmation": study["artificial_confirmation"],
            "confirmation_kind": "Synthetic NAB development validation (previously inspected)",
            "pooled47_series_count": study["series_count"],
            "note": "The causal union was added after inspecting component results. These measurements are descriptive development cross-validation, not an untouched final estimate. Higher recall costs more false alarms."}
