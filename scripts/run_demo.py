"""Exercise one seeded self-healing run and print the resulting states.

Starts no web server. The commands to open the dashboard are printed at the end.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app.ml.predictor import SimulatorPredictor
from app.simulation.engine import SimulationEngine


def main() -> None:
    engine = SimulationEngine(controller="ai", seed=11, predictor=SimulatorPredictor(), initial_servers=3)
    for _ in range(6):
        engine.step()
    engine.inject("server_crash", server_id="app-2", duration=1, magnitude=1)
    for _ in range(8):
        engine.step()
    print(f"tick {engine.tick} controller {engine.controller_name}")
    for server in engine.servers:
        print(
            f"  {server.id:8} {server.status.value:12} "
            f"cpu {server.cpu_utilization:6.1f} load {server.current_load:3} "
            f"restarts {server.restart_count}"
        )
    print(f"open or unresolved incidents: {sum(1 for item in engine.incidents if item['status'] != 'resolved')}")
    for incident in engine.incidents:
        print(f"  {incident['id']} {incident['incident_type']} {incident['status']} server {incident['server_id']}")
    if engine.actions:
        last = engine.actions[-1]
        print(f"last action {last.get('action')} ml={last.get('used_ml')} outcome={last.get('outcome')}")
    forecast = engine.last_forecast or {}
    print(f"forecast source {forecast.get('source')} cpu {forecast.get('cpu')}")
    print("Dashboard:")
    print("  .\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000")
    print("  cd frontend; npm run dev")
    print("  open http://localhost:3000/control")


if __name__ == "__main__":
    main()
