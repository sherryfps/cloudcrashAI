"""Score frozen anomaly predictions against separately supplied VM incidents."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ml.evaluation.incident_validation import run_incident_evaluation, save_report
from ml.preprocessing.dataset import load_mapping


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--annotations", type=Path, help="Reviewed CSV incident and normal intervals; Unix seconds.")
    parser.add_argument("--output", type=Path, default=ROOT / "docs/incident_validation_results.json")
    args = parser.parse_args()
    configured = load_mapping(ROOT).get("incident_validation", {}).get("annotations", "config/incident_annotations.csv")
    path = args.annotations or ROOT / configured
    if not path.is_absolute():
        path = ROOT / path
    report = run_incident_evaluation(ROOT, path)
    save_report(report, args.output)
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0 if report["status"] == "scored_user_annotations" else 2


if __name__ == "__main__":
    raise SystemExit(main())
