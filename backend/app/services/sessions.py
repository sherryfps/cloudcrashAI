"""Independent simulation sessions. Each session has its own engine and lock."""

from __future__ import annotations

import json
import threading
import time
import uuid
from copy import deepcopy

from app.database import get_engine, open_db
from app.db_models import (
    ExperimentRow,
    IncidentRow,
    PredictionRow,
    RecoveryActionRow,
    ServerRow,
    SimulationSessionRow,
    TelemetryRow,
)
from app.ml.predictor import SimulatorPredictor
from app.simulation.engine import SimulationEngine, default_config
from ml.inference.service import ModelStore
from app.config import ROOT, session_defaults


class LiveSession:
    def __init__(self, session_id: str, engine: SimulationEngine, speed: float):
        self.id = session_id
        self.engine = engine
        self.speed = speed
        self.status = "paused"
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None
        self.persisted_actions = 0
        self.snapshot_sequence = 0
        self.error: str | None = None

    def public_snapshot(self) -> dict:
        with self.lock:
            snapshot = self.engine.snapshot()
            snapshot["session_id"] = self.id
            snapshot["status"] = self.status
            snapshot["speed"] = self.speed
            snapshot["error"] = self.error
            # Stream and command responses can reach the browser out of order.
            self.snapshot_sequence += 1
            snapshot["snapshot_sequence"] = self.snapshot_sequence
            snapshot["telemetry"] = self.engine.chart_history()
            return deepcopy(snapshot)


class SessionManager:
    def __init__(self):
        self.sessions: dict[str, LiveSession] = {}
        self.lock = threading.Lock()
        self.store = ModelStore(ROOT)
        self.predictor = SimulatorPredictor(self.store)
        self.experiments: dict[str, dict] = {}

    def create(self, controller: str, seed: int | None, initial_servers: int | None, speed: float | None) -> LiveSession:
        config = default_config()
        defaults = session_defaults()
        seed = defaults["seed"] if seed is None else seed
        speed = defaults["speed"] if speed is None else speed
        initial_servers = config.initial_servers if initial_servers is None else initial_servers
        config.initial_servers = initial_servers
        engine = SimulationEngine(
            controller=controller,
            seed=seed,
            config=config,
            predictor=self.predictor,
            initial_servers=initial_servers,
        )
        session_id = uuid.uuid4().hex[:12]
        live = LiveSession(session_id, engine, speed)
        with self.lock:
            self.sessions[session_id] = live
        self._write_session(live)
        live.thread = threading.Thread(target=self._loop, args=(live,), daemon=True)
        live.thread.start()
        return live

    def get(self, session_id: str | None) -> LiveSession:
        with self.lock:
            if session_id is None:
                if not self.sessions:
                    raise KeyError("No simulation session exists.")
                session_id = next(reversed(self.sessions))
            if session_id not in self.sessions:
                raise KeyError(session_id)
            return self.sessions[session_id]

    def _loop(self, live: LiveSession) -> None:
        while not live.stop.is_set():
            with live.lock:
                running = live.status == "running"
                if running:
                    try:
                        live.engine.step()
                        self.persist(live)
                    except Exception as exc:
                        live.status = "error"
                        live.error = f"{type(exc).__name__}: {exc}"
                speed = live.speed
            live.stop.wait(0.45 / max(speed, 0.25) if running else 0.2)

    def shutdown(self) -> None:
        with self.lock:
            sessions = list(self.sessions.values())
        for live in sessions:
            live.stop.set()
        for live in sessions:
            if live.thread is not None:
                live.thread.join(timeout=5)

    def persist(self, live: LiveSession) -> None:
        snapshot = live.engine.snapshot()
        get_engine()
        db = open_db()
        try:
            row = db.get(SimulationSessionRow, live.id)
            if row is None:
                row = SimulationSessionRow(
                    id=live.id,
                    controller_type=live.engine.controller_name,
                    simulation_time=snapshot["simulation_time_seconds"],
                    seed=live.engine.seed,
                    status=live.status,
                )
                db.add(row)
            else:
                row.controller_type = live.engine.controller_name
                row.simulation_time = snapshot["simulation_time_seconds"]
                row.status = live.status
            db.query(ServerRow).filter(ServerRow.session_id == live.id).delete()
            for server in snapshot["servers"]:
                db.add(
                    ServerRow(
                        session_id=live.id,
                        server_key=server["id"],
                        name=server["name"],
                        capacity=server["request_capacity"],
                        status=server["status"],
                        cpu=server["cpu_utilization"],
                        memory=server["memory_utilization"],
                    )
                )
                db.add(
                    TelemetryRow(
                        session_id=live.id,
                        server_id=server["id"],
                        timestamp=snapshot["simulation_time_seconds"],
                        cpu=server["cpu_utilization"],
                        memory=server["memory_utilization"],
                        latency=server["latency_ms"],
                        request_rate=server["current_load"],
                    )
                )
            forecast = snapshot.get("forecast") or {}
            if forecast.get("available") and forecast.get("cpu") is not None:
                db.add(
                    PredictionRow(
                        session_id=live.id,
                        server_id="cluster",
                        model_version=str(forecast.get("model_version") or forecast.get("source")),
                        predicted_value=forecast["cpu"],
                        forecast_horizon=forecast.get("horizon_seconds") or 0,
                        timestamp=snapshot["simulation_time_seconds"],
                    )
                )
            for incident in live.engine.incidents:
                existing = db.get(IncidentRow, f"{live.id}:{incident['id']}")
                payload = json.dumps(incident)
                if existing is None:
                    db.add(
                        IncidentRow(
                            id=f"{live.id}:{incident['id']}",
                            session_id=live.id,
                            server_id=incident["server_id"],
                            incident_type=incident["incident_type"],
                            severity=incident["severity"],
                            status=incident["status"],
                            detected_at=incident["detected_at_tick"] * live.engine.config.tick_seconds,
                            resolved_at=None
                            if incident["resolved_at_tick"] is None
                            else incident["resolved_at_tick"] * live.engine.config.tick_seconds,
                            detail_json=payload,
                        )
                    )
                else:
                    existing.status = incident["status"]
                    existing.server_id = incident["server_id"]
                    existing.resolved_at = None if incident["resolved_at_tick"] is None else incident["resolved_at_tick"] * live.engine.config.tick_seconds
                    existing.detail_json = payload
            new_actions = live.engine.actions[live.persisted_actions :]
            for action in new_actions:
                db.add(
                    RecoveryActionRow(
                        session_id=live.id,
                        incident_id=None,
                        action=action.get("action") or "NO_ACTION",
                        executed_at=action.get("tick", 0) * live.engine.config.tick_seconds,
                        outcome=str(action.get("outcome")),
                        detail=action.get("detail") or action.get("reason"),
                    )
                )
            db.commit()
            live.persisted_actions = len(live.engine.actions)
        finally:
            db.close()

    def _write_session(self, live: LiveSession) -> None:
        get_engine()
        db = open_db()
        try:
            db.add(
                SimulationSessionRow(
                    id=live.id,
                    controller_type=live.engine.controller_name,
                    simulation_time=0,
                    seed=live.engine.seed,
                    status=live.status,
                )
            )
            db.commit()
        finally:
            db.close()

    def reset(self, live: LiveSession) -> None:
        live.engine.reset()
        live.error = None
        live.persisted_actions = 0
        get_engine()
        db = open_db()
        try:
            for model in (TelemetryRow, ServerRow, PredictionRow, RecoveryActionRow):
                db.query(model).filter(model.session_id == live.id).delete()
            db.query(IncidentRow).filter(IncidentRow.session_id == live.id).delete()
            db.commit()
        finally:
            db.close()

    def save_experiment(self, experiment_id: str, scenario: str, payload: dict, status: str) -> None:
        with self.lock:
            self.experiments[experiment_id] = payload | {"id": experiment_id, "status": status}
        get_engine()
        db = open_db()
        try:
            row = db.get(ExperimentRow, experiment_id)
            encoded = json.dumps(payload)
            if row is None:
                db.add(
                    ExperimentRow(
                        id=experiment_id,
                        scenario=scenario,
                        controller=",".join(payload.get("controllers") or []),
                        metrics=encoded,
                        timestamp=time.time(),
                        status=status,
                    )
                )
            else:
                row.metrics = encoded
                row.status = status
                row.timestamp = time.time()
            db.commit()
        finally:
            db.close()


manager = SessionManager()
