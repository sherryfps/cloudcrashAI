"""Compare fixed, threshold, and AI controllers on the same scenarios.

The AI controller receives the simulator-trained forecaster. Results are written
to data/synthetic/controller_comparison.json. Nothing in this script edits weights
after seeing the scores.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app.ml.predictor import SimulatorPredictor
from app.simulation.experiment import SCENARIOS, run_comparison


def main() -> None:
    predictor = SimulatorPredictor()
    report = {"predictor": "simulator_trained_model", "scenarios": {}}
    for name in SCENARIOS:
        print(f"running {name}", flush=True)
        result = run_comparison(scenario=name, predictor=predictor)
        report["scenarios"][name] = result
        compact = {
            controller: {
                metric: None if stats["mean"] is None else round(stats["mean"], 4)
                for metric, stats in metrics.items()
            }
            for controller, metrics in result["summary"].items()
        }
        print(json.dumps({name: compact}, indent=2), flush=True)
    destination = ROOT / "data" / "synthetic" / "controller_comparison.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Wrote {destination}")


if __name__ == "__main__":
    main()
