"""HTTP API. Simulation state and ML inference stay in separate code paths."""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import replace
from copy import deepcopy

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse

from app.config import ROOT
from app.schemas.dto import (
    ActionRequest,
    AnomalyRequest,
    ControllerRequest,
    CreateSimulation,
    ExperimentRequest,
    FaultRequest,
    PredictRequest,
    SessionRef,
    SettingsRequest,
    WorkloadRequest,
)
from app.services.sessions import manager
from app.simulation.controllers import build_controller
from app.simulation.experiment import SCENARIOS, run_comparison
from ml.inference.service import detect_vm_anomaly, list_sample_vms, predict_vm_series
from ml.preprocessing.dataset import discover_dataset_files, inspect_source, load_mapping

router = APIRouter()


def _live(session_id: str | None):
    try:
        return manager.get(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Unknown session: {exc}") from exc


def _locked_snapshot(session_id: str | None):
    live = _live(session_id)
    with live.lock:
        return live.public_snapshot()


@router.get("/health")
def health():
    return {"status": "ok", "service": "cloudpilot-ai"}


@router.get("/system/info")
def system_info():
    with manager.lock:
        session_ids = list(manager.sessions)
    return {
        "name": "CloudPilot AI",
        "simulation": "local stateful simulator",
        "database": "sqlite",
        "models": manager.store.available(),
        "dataset": str(ROOT / load_mapping(ROOT)["primary_dataset"]["path"]),
        "sessions": session_ids,
    }


@router.get("/system/settings")
def get_settings(session_id: str | None = None):
    live = _live(session_id)
    with live.lock:
        return _settings_payload(live)


def _settings_payload(live):
    config = live.engine.config
    bundle = manager.store.forecaster or {}
    horizon = bundle.get("horizon_steps")
    horizon_seconds = bundle.get("horizon_seconds")
    return {
        "session_id": live.id,
        "controller": live.engine.controller_name,
        "playback_speed": live.speed,
        "initial_servers": config.initial_servers,
        "min_replicas": config.min_replicas,
        "max_replicas": config.max_replicas,
        "cpu_scale_up_threshold": config.cpu_scale_up,
        "cpu_scale_down_threshold": config.cpu_scale_down,
        "memory_scale_up_threshold": config.mem_scale_up,
        "scale_cooldown_ticks": config.scale_cooldown,
        "cost_per_server_tick": config.cost_per_server_tick,
        "cost_budget_per_tick": config.cost_budget_per_tick,
        "min_serving_replicas": config.min_serving_replicas,
        "capacity_headroom": config.capacity_headroom,
        "forecast_horizon_steps": horizon,
        "supported_forecast_horizon_steps": [horizon] if horizon else [],
        "forecast_horizon_note": "The trace horizon is fixed by the saved model. Change the mapping and retrain to use another horizon.",
        "forecast_horizon_seconds_dataset": horizon_seconds,
        "forecast_horizon_seconds_simulator": config.tick_seconds,
    }


@router.put("/system/settings")
def put_settings(body: SettingsRequest):
    live = _live(body.session_id)
    with live.lock:
        aliases = {
            "cpu_scale_up_threshold": "cpu_scale_up", "cpu_scale_down_threshold": "cpu_scale_down",
            "memory_scale_up_threshold": "mem_scale_up", "scale_cooldown_ticks": "scale_cooldown",
        }
        changes = body.model_dump(exclude_none=True, exclude={"session_id", "controller", "playback_speed", "forecast_horizon_steps"})
        candidate = replace(live.engine.config, **{aliases.get(key, key): value for key, value in changes.items()})
        try:
            candidate.validate()
            controller = build_controller(body.controller) if body.controller is not None else None
            if body.forecast_horizon_steps is not None:
                trained = (manager.store.forecaster or {}).get("horizon_steps")
                if trained != body.forecast_horizon_steps:
                    raise ValueError("Forecast horizon is incompatible with the saved trace model. Change config/dataset_mapping.yaml and retrain first.")
            initial_changed = candidate.initial_servers != live.engine.config.initial_servers
            if initial_changed and (live.engine.tick != 0 or live.status != "paused"):
                raise ValueError("Reset and pause the simulation before changing initial server count.")
            replicas = candidate.initial_servers if initial_changed else len(live.engine.servers)
            if not candidate.min_replicas <= replicas <= candidate.max_replicas:
                raise ValueError("Current replicas must fit the proposed bounds. Reset with a compatible initial count or scale first.")
            if replicas * candidate.cost_per_server_tick > candidate.cost_budget_per_tick:
                raise ValueError("Current replicas exceed the proposed per-tick cost budget.")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        # All potentially failing validation precedes every mutation.
        live.engine.config = candidate
        if body.playback_speed is not None:
            live.speed = body.playback_speed
        if controller is not None:
            live.engine.controller_name = body.controller
            live.engine.controller = controller
        if initial_changed:
            manager.reset(live)
        manager.persist(live)
        return _settings_payload(live)


@router.get("/datasets/info")
def datasets_info():
    mapping = load_mapping(ROOT)
    primary = ROOT / mapping["primary_dataset"]["path"]
    files = discover_dataset_files(ROOT, mapping)
    nab = ROOT / mapping.get("anomaly_benchmark", {}).get("path", "data/NAB-master/data")
    nab_files = list(nab.rglob("*.csv")) if nab.exists() else []
    return {
        "primary": {
            "path": str(primary),
            "files": len(files),
            "format": mapping["primary_dataset"].get("format", "auto"),
            "layout": mapping["primary_dataset"].get("layout", "configured telemetry"),
        },
        "anomaly_benchmark": {
            "path": str(nab),
            "files": len(nab_files),
            "role": "labelled anomaly evaluation only",
        },
        "original_files_modified": False,
    }


@router.get("/datasets/schema")
def datasets_schema():
    mapping = load_mapping(ROOT)
    files = discover_dataset_files(ROOT, mapping)
    if not files:
        raise HTTPException(status_code=404, detail="No configured telemetry files were found.")
    try:
        return inspect_source(files[0], mapping)
    except (ValueError, OSError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/datasets/summary")
def datasets_summary():
    profile = ROOT / "data" / "processed" / "dataset_profile.json"
    if profile.exists():
        return json.loads(profile.read_text(encoding="utf-8"))
    info = datasets_info()
    return {
        "status": "partial",
        "detail": "Run python scripts/inspect_dataset.py for the full profile.",
        "info": info,
    }


@router.get("/datasets/validation")
def datasets_validation():
    mapping = load_mapping(ROOT)
    files = discover_dataset_files(ROOT, mapping)
    if not files:
        return {"valid": False, "errors": ["Configured telemetry directory is empty."]}
    try:
        inspection = inspect_source(files[0], mapping)
        tasks = inspection["supported_tasks"]
    except (ValueError, OSError, KeyError) as exc:
        return {"valid": False, "files": len(files), "errors": [str(exc)]}
    return {
        "valid": any(tasks.values()),
        "files": len(files),
        "files_checked": 1,
        "missing_mapped_columns": inspection["missing_mapped_columns"],
        "failure_labels_present": False,
        "supported_tasks": tasks,
    }


@router.get("/ml/models")
def ml_models():
    return {"available": manager.store.available(), "metadata": manager.store.metadata, "load_errors": manager.store.load_errors}


MODEL_PLOTS = {
    "cpu_actual_vs_predicted.png": "CPU: actual versus predicted",
    "memory_actual_vs_predicted.png": "Memory: actual versus predicted",
}


@router.get("/ml/plots")
def ml_plots():
    return {"plots": [
        {"name": title, "url": f"/api/ml/plots/{name}"}
        for name, title in MODEL_PLOTS.items() if (ROOT / "docs" / "figures" / name).is_file()
    ]}


@router.get("/ml/plots/{name}")
def ml_plot(name: str):
    path = ROOT / "docs" / "figures" / name
    if name not in MODEL_PLOTS or not path.is_file():
        raise HTTPException(status_code=404, detail="Model evaluation plot not found.")
    return FileResponse(path, media_type="image/png")


@router.get("/ml/performance")
def ml_performance():
    if manager.store.metrics is None:
        return {
            "available": False,
            "reason": "No evaluation_metrics.json yet. Train with python scripts/train_models.py.",
        }
    return {"available": True, "metrics": manager.store.metrics}


@router.get("/ml/feature-importance")
def feature_importance():
    metrics = manager.store.metrics or {}
    cpu = metrics.get("cpu") or {}
    memory = metrics.get("memory") or {}
    if not cpu and not memory:
        return {"available": False, "reason": "Feature importance is written when models are trained."}
    return {
        "available": True,
        "selected_cpu_model": cpu.get("winner"),
        "selected_memory_model": memory.get("winner"),
        "cpu": cpu.get("importance") or {},
        "memory": memory.get("importance") or {},
        "tree_importance": {
            "cpu": cpu.get("tree_importance") or {},
            "memory": memory.get("tree_importance") or {},
        },
        "method": "Gain or Gini importance for tree models. A baseline winner has no importance vector.",
        "shap": None,
        "shap_note": "SHAP is not installed. Tree importance is reported instead.",
    }


@router.post("/ml/predict")
def ml_predict(body: PredictRequest):
    if body.target not in ("cpu", "memory"):
        raise HTTPException(status_code=400, detail="target must be cpu or memory.")
    result = predict_vm_series(manager.store, body.vm_id, body.target, body.limit, horizon_steps=body.horizon_steps)
    if not result.get("available"):
        raise HTTPException(status_code=409, detail=result.get("reason"))
    return result


@router.post("/ml/detect-anomaly")
def ml_anomaly(body: AnomalyRequest):
    if body.vm_id:
        result = detect_vm_anomaly(manager.store, body.vm_id, body.limit)
        if not result.get("available"):
            raise HTTPException(status_code=409, detail=result.get("reason"))
        return result
    live = _live(body.session_id)
    with live.lock:
        return {
            "available": True,
            "source": (live.engine.last_anomaly or {}).get("source", "unavailable"),
            "session_id": live.id,
            "anomaly": live.engine.last_anomaly,
            "note": "Live flags come from the simulator-trained Isolation Forest when that model exists.",
        }


@router.get("/ml/vms")
def ml_vms():
    return {"vm_ids": list_sample_vms(manager.store)}


@router.get("/infrastructure")
def infrastructure(session_id: str | None = None):
    snapshot = _locked_snapshot(session_id)
    return {
        "session_id": snapshot["session_id"],
        "replicas": snapshot["cluster"]["replicas"],
        "healthy": snapshot["cluster"]["healthy"],
        "failed_servers": snapshot["cluster"]["failed_servers"],
        "controller": snapshot["controller"],
    }


@router.get("/infrastructure/servers")
def infrastructure_servers(session_id: str | None = None):
    snapshot = _locked_snapshot(session_id)
    return {"session_id": snapshot["session_id"], "servers": snapshot["servers"]}


@router.get("/infrastructure/topology")
def topology(session_id: str | None = None):
    snapshot = _locked_snapshot(session_id)
    nodes = [
        {"id": "lb", "kind": "load_balancer", "label": "Load balancer", "status": "HEALTHY", "logical": True},
    ]
    edges = []
    for server in snapshot["servers"]:
        nodes.append({"id": server["id"], "kind": "app_server", "label": server["name"], "status": server["status"], "metrics": server, "logical": False})
        edges.append({"source": "lb", "target": server["id"]})
        edges.append({"source": server["id"], "target": "db"})
    nodes.extend(
        [
            {"id": "db", "kind": "database", "label": "Database", "status": "HEALTHY", "logical": True},
            {"id": "monitor", "kind": "monitoring", "label": "Monitoring", "status": "HEALTHY", "logical": True},
            {
                "id": "controller",
                "kind": "ml_controller",
                "label": "CloudPilot controller",
                "status": snapshot["controller"],
                "logical": True,
                "decision": snapshot["last_decision"],
            },
        ]
    )
    edges.append({"source": "monitor", "target": "controller"})
    edges.append({"source": "controller", "target": "lb"})
    return {"session_id": snapshot["session_id"], "nodes": nodes, "edges": edges}


@router.get("/infrastructure/metrics")
def infrastructure_metrics(session_id: str | None = None, limit: int = Query(default=120, ge=1, le=2000)):
    live = _live(session_id)
    with live.lock:
        rows = deepcopy(live.engine.history[-limit:])
    return {"session_id": live.id, "points": rows}


@router.post("/simulation/create")
def simulation_create(body: CreateSimulation):
    try:
        build_controller(body.controller)
        live = manager.create(body.controller, body.seed, body.initial_servers, body.speed)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _locked_snapshot(live.id)


@router.post("/simulation/start")
def simulation_start(body: SessionRef):
    live = _live(body.session_id)
    with live.lock:
        if live.error is not None:
            raise HTTPException(status_code=409, detail="Reset the simulation to clear its processing error before starting.")
        live.status = "running"
        manager.persist(live)
        return live.public_snapshot()


@router.post("/simulation/pause")
def simulation_pause(body: SessionRef):
    live = _live(body.session_id)
    with live.lock:
        live.status = "paused"
        manager.persist(live)
        return live.public_snapshot()


@router.post("/simulation/resume")
def simulation_resume(body: SessionRef):
    return simulation_start(body)


@router.post("/simulation/step")
def simulation_step(body: SessionRef):
    live = _live(body.session_id)
    with live.lock:
        live.engine.step()
        manager.persist(live)
        return live.public_snapshot()


@router.post("/simulation/reset")
def simulation_reset(body: SessionRef):
    live = _live(body.session_id)
    with live.lock:
        live.status = "paused"
        manager.reset(live)
        manager.persist(live)
        return live.public_snapshot()


@router.get("/simulation/status")
def simulation_status(session_id: str | None = None):
    return _locked_snapshot(session_id)


@router.get("/simulation/stream")
def simulation_stream(session_id: str | None = None, max_events: int | None = Query(default=None, ge=1, le=20)):
    live = _live(session_id)

    def generate():
        sent = 0
        while not live.stop.is_set():
            with live.lock:
                payload = live.public_snapshot()
            yield f"data: {json.dumps(payload)}\n\n"
            sent += 1
            if max_events is not None and sent >= max_events:
                break
            time.sleep(0.5)

    return StreamingResponse(generate(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.post("/simulation/workload")
def simulation_workload(body: WorkloadRequest):
    live = _live(body.session_id)
    with live.lock:
        live.engine.workload.multiplier = body.multiplier
    return {"session_id": live.id, "multiplier": body.multiplier}


@router.post("/simulation/controller")
def simulation_controller(body: ControllerRequest):
    live = _live(body.session_id)
    try:
        controller = build_controller(body.controller)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    with live.lock:
        live.engine.controller_name = body.controller
        live.engine.controller = controller
        manager.persist(live)
    return {"session_id": live.id, "controller": body.controller}


def _inject(kind: str, body: FaultRequest, magnitude: float):
    live = _live(body.session_id)
    magnitude = body.magnitude if body.magnitude is not None else magnitude
    upper = 20 if kind == "traffic_spike" else 100
    if magnitude > upper:
        raise HTTPException(status_code=400, detail=f"{kind} magnitude must be between 0 and {upper}.")
    with live.lock:
        if body.server_id and live.engine.get(body.server_id) is None:
            raise HTTPException(status_code=404, detail=f"Server {body.server_id} is not in this session.")
        fault = live.engine.inject(
            kind,
            server_id=body.server_id,
            duration=body.duration,
            magnitude=magnitude,
            recoverable=body.recoverable,
        )
    return {"session_id": live.id, "fault": kind, "server_id": fault.server_id, "magnitude": fault.magnitude, "duration": body.duration}


@router.post("/faults/cpu-spike")
def fault_cpu(body: FaultRequest):
    return _inject("cpu_spike", body, 55)


@router.post("/faults/memory-pressure")
def fault_memory(body: FaultRequest):
    return _inject("memory_pressure", body, 7)


@router.post("/faults/server-crash")
def fault_crash(body: FaultRequest):
    return _inject("server_crash", body, 1)


@router.post("/faults/traffic-spike")
def fault_traffic(body: FaultRequest):
    return _inject("traffic_spike", body, 2.8)


@router.post("/faults/recovery-failure")
def fault_recovery(body: FaultRequest):
    return _inject("recovery_failure", body, 5)


@router.get("/incidents")
def incidents(session_id: str | None = None):
    live = _live(session_id)
    with live.lock:
        return {"session_id": live.id, "incidents": deepcopy(live.engine.incidents)}


@router.get("/incidents/timeline")
def incident_timeline(session_id: str | None = None):
    live = _live(session_id)
    with live.lock:
        events = []
        for incident in live.engine.incidents:
            for event in incident["events"]:
                events.append({"incident_id": incident["id"], "server_id": incident["server_id"], **event})
    return {"session_id": live.id, "events": events}


@router.get("/incidents/{incident_id}")
def incident_detail(incident_id: str, session_id: str | None = None):
    live = _live(session_id)
    with live.lock:
        for incident in live.engine.incidents:
            if incident["id"] == incident_id:
                return deepcopy(incident)
    raise HTTPException(status_code=404, detail="Incident not found.")


@router.get("/recovery/actions")
def recovery_actions():
    return {
        "actions": [
            "NO_ACTION",
            "SCALE_UP",
            "SCALE_DOWN",
            "RESTART_SERVER",
            "REPLACE_SERVER",
            "REROUTE_TRAFFIC",
            "ROLLBACK",
        ],
        "constraints": ["min_replicas", "max_replicas", "cost_budget_per_tick", "min_serving_replicas", "capacity_headroom", "scale_cooldown", "max_restarts", "health_check"],
    }


@router.get("/recovery/history")
def recovery_history(session_id: str | None = None):
    live = _live(session_id)
    with live.lock:
        return {"session_id": live.id, "actions": deepcopy(live.engine.actions)}


@router.post("/recovery/evaluate")
def recovery_evaluate(body: SessionRef):
    live = _live(body.session_id)
    with live.lock:
        forecast, anomaly = live.engine._predict()
        arrivals = live.engine.history[-1]["arrivals"] if live.engine.history else live.engine.config.base_arrivals * live.engine.workload.multiplier
        observation = live.engine._observation(arrivals, forecast, anomaly)
        decision = live.engine.controller.decide(observation)
        return {"session_id": live.id, "decision": decision.as_dict(), "forecast": forecast, "anomaly": anomaly}


@router.post("/recovery/execute")
def recovery_execute(body: ActionRequest):
    live = _live(body.session_id)
    with live.lock:
        outcome = live.engine.apply_manual(body.action, body.server_id)
        manager.persist(live)
        return {"session_id": live.id, "result": outcome}


@router.post("/experiments/run")
def experiments_run(body: ExperimentRequest):
    if body.scenario not in SCENARIOS:
        raise HTTPException(status_code=400, detail=f"Unknown scenario. Choose one of {sorted(SCENARIOS)}.")
    experiment_id = f"exp-{uuid.uuid4().hex[:12]}-{body.scenario}"
    try:
        result = run_comparison(
            scenario=body.scenario,
            seeds=body.seeds,
            controllers=body.controllers,
            predictor=manager.predictor,
            ticks=body.ticks,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    result["id"] = experiment_id
    result["ml_models"] = manager.store.available()
    manager.save_experiment(experiment_id, body.scenario, result, "completed")
    return result


@router.get("/experiments/{experiment_id}")
def experiment_get(experiment_id: str):
    payload = manager.experiments.get(experiment_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="Experiment not found.")
    return payload


@router.get("/experiments/{experiment_id}/results")
def experiment_results(experiment_id: str):
    payload = manager.experiments.get(experiment_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="Experiment not found.")
    return {"id": experiment_id, "summary": payload.get("summary"), "scenario": payload.get("scenario")}


@router.get("/experiments/{experiment_id}/export")
def experiment_export(experiment_id: str):
    payload = manager.experiments.get(experiment_id)
    if payload is None:
        raise HTTPException(status_code=404, detail="Experiment not found.")
    lines = ["controller,metric,mean,stdev"]
    for controller, metrics in (payload.get("summary") or {}).items():
        for metric, stats in metrics.items():
            lines.append(f"{controller},{metric},{stats.get('mean')},{stats.get('stdev')}")
    return PlainTextResponse("\n".join(lines) + "\n", media_type="text/csv")
