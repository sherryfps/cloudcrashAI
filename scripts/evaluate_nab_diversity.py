"""Reproduce the frozen-configuration, whole-series-out NAB diversity study."""
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ml.training.nab_diversity import evaluate_nab_diversity

if __name__ == "__main__":
    result = evaluate_nab_diversity(ROOT, 42)
    for name, block in [("pooled47", result), ("original16_cross_validation", result["original16_cross_validation"]),
                        ("prior23_cross_validation", result["prior23_cross_validation"]),
                        ("artificial_confirmation", result["artificial_confirmation"])]:
        print(name, json.dumps({key: block[key] for key in ["macro_precision", "macro_recall", "macro_f1", "micro", "events"]}), flush=True)
        print(name + " previous", json.dumps({key: block["same_cohort_previous"][key] for key in ["macro_precision", "macro_recall", "macro_f1", "micro", "events"]}), flush=True)
