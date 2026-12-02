"""Run the same workload and fault schedule under each controller."""

from __future__ import annotations

from statistics import mean, pstdev

from .engine import SimulationEngine


def traffic_schedule(tick: int) -> float:
    if tick < 15:
        return 1.0
    if tick < 30:
        return 1.0 + 2.0 * ((tick - 15) / 15.0)
    if tick < 55:
        return 3.0
    if tick < 70:
        return max(1.0, 3.0 - 2.0 * ((tick - 55) / 15.0))
    return 1.0


def low_demand_schedule(tick: int) -> float:
    if tick < 8:
        return 1.0
    return 0.25


SCENARIOS = {
    "traffic_spike": {
        "ticks": 80,
        "initial_servers": 3,
        "schedule": traffic_schedule,
        "faults": [],
    },
    "cpu_overload": {
        "ticks": 50,
        "initial_servers": 3,
        "schedule": None,
        "faults": [{"at": 8, "kind": "cpu_spike", "server_id": "app-1", "duration": 18, "magnitude": 55}],
    },
    "memory_pressure": {
        "ticks": 40,
        "initial_servers": 3,
        "schedule": None,
        "faults": [
            {
                "at": 6,
                "kind": "memory_pressure",
                "server_id": "app-2",
                "duration": 24,
                "magnitude": 7,
                "recoverable": False,
            }
        ],
    },
    "server_crash": {
        "ticks": 36,
        "initial_servers": 3,
        "schedule": None,
        "faults": [{"at": 10, "kind": "server_crash", "server_id": "app-2", "duration": 1, "magnitude": 1}],
    },
    "low_demand": {
        "ticks": 40,
        "initial_servers": 5,
        "schedule": low_demand_schedule,
        "faults": [],
    },
    "failed_recovery": {
        "ticks": 24,
        "initial_servers": 3,
        "schedule": None,
        "faults": [
            {"at": 8, "kind": "recovery_failure", "server_id": "app-1", "duration": 1, "magnitude": 5},
            {"at": 8, "kind": "server_crash", "server_id": "app-1", "duration": 1, "magnitude": 1},
        ],
    },
}


def run_one(controller: str, scenario: str, seed: int, predictor=None, ticks: int | None = None) -> dict:
    spec = SCENARIOS[scenario]
    engine = SimulationEngine(
        controller=controller,
        seed=seed,
        predictor=predictor,
        initial_servers=spec["initial_servers"],
    )
    if spec["schedule"] is not None:
        engine.workload.schedule = spec["schedule"]
    total = ticks or spec["ticks"]
    faults = spec["faults"]
    for _ in range(total):
        upcoming = engine.tick + 1
        for fault in faults:
            if fault["at"] == upcoming:
                engine.inject(
                    fault["kind"],
                    server_id=fault.get("server_id"),
                    duration=int(fault.get("duration", 1)),
                    magnitude=float(fault.get("magnitude", 1)),
                    recoverable=bool(fault.get("recoverable", False)),
                )
        engine.step()
    metrics = engine.metrics()
    metrics.update(
        {
            "controller": controller,
            "scenario": scenario,
            "seed": seed,
            "actions": [
                {"tick": item["tick"], "action": item["action"], "outcome": item.get("outcome"), "used_ml": item.get("used_ml")}
                for item in engine.actions
                if item.get("applied")
            ],
        }
    )
    return metrics


def _aggregate(rows: list[dict]) -> dict:
    keys = [
        "mean_latency_ms",
        "p95_latency_ms",
        "failed_requests",
        "sla_violation_ticks",
        "mean_recovery_ticks",
        "estimated_cost",
        "scaling_actions",
        "mean_cpu",
        "final_replicas",
        "unresolved_incidents",
        "open_incidents",
        "exhausted_incidents",
        "active_incidents",
        "queued_requests",
        "request_conservation_error",
    ]
    summary = {}
    for key in keys:
        values = [row[key] for row in rows if row.get(key) is not None]
        if not values:
            summary[key] = {"mean": None, "stdev": None, "n": 0}
            continue
        summary[key] = {
            "mean": mean(values),
            "stdev": pstdev(values) if len(values) > 1 else 0.0,
            "n": len(values),
        }
    return summary


def run_comparison(
    scenario: str = "traffic_spike",
    seeds: list[int] | None = None,
    controllers: list[str] | None = None,
    predictor=None,
    ticks: int | None = None,
) -> dict:
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario '{scenario}'.")
    seeds = seeds or [7, 11, 21]
    controllers = controllers or ["fixed", "threshold", "ai"]
    runs = [run_one(controller, scenario, seed, predictor=predictor, ticks=ticks) for controller in controllers for seed in seeds]
    by_controller = {
        controller: _aggregate([row for row in runs if row["controller"] == controller]) for controller in controllers
    }
    return {
        "scenario": scenario,
        "seeds": seeds,
        "controllers": controllers,
        "ticks": ticks or SCENARIOS[scenario]["ticks"],
        "identical_conditions": {
            "initial_servers": SCENARIOS[scenario]["initial_servers"],
            "faults": SCENARIOS[scenario]["faults"],
            "schedule": None if SCENARIOS[scenario]["schedule"] is None else SCENARIOS[scenario]["schedule"].__name__,
        },
        "runs": runs,
        "summary": by_controller,
        "note": "Each controller sees only telemetry and, for AI, a forecast from past ticks. The future schedule is not passed to the controller.",
    }
