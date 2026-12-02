import json

from fastapi.testclient import TestClient

from app.main import app
from app.services.sessions import manager


def test_health_and_openapi_include_required_routes():
    with TestClient(app) as client:
        response = client.get("/api/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"
        paths = client.get("/openapi.json").json()["paths"]
        for path in (
            "/api/datasets/schema",
            "/api/ml/predict",
            "/api/simulation/stream",
            "/api/faults/server-crash",
            "/api/incidents/timeline",
            "/api/recovery/evaluate",
            "/api/experiments/run",
        ):
            assert path in paths


def test_sessions_are_isolated_and_crash_stops_the_server():
    with TestClient(app) as client:
        first = client.post("/api/simulation/create", json={"controller": "fixed", "seed": 1}).json()
        second = client.post("/api/simulation/create", json={"controller": "fixed", "seed": 1}).json()
        stepped = client.post("/api/simulation/step", json={"session_id": first["session_id"]}).json()
        other = client.get("/api/simulation/status", params={"session_id": second["session_id"]}).json()
        assert stepped["tick"] == 1
        assert other["tick"] == 0
        crashed = client.post(
            "/api/faults/server-crash",
            json={"session_id": first["session_id"], "server_id": "app-1"},
        )
        assert crashed.status_code == 200
        after = client.post("/api/simulation/step", json={"session_id": first["session_id"]}).json()
        server = next(item for item in after["servers"] if item["id"] == "app-1")
        assert server["status"] == "OFFLINE"
        assert server["current_load"] == 0
        missing = client.get("/api/incidents/does-not-exist", params={"session_id": first["session_id"]})
        assert missing.status_code == 404


def test_stream_sends_a_snapshot_and_bad_controller_is_rejected():
    with TestClient(app) as client:
        created = client.post("/api/simulation/create", json={"controller": "threshold", "seed": 3}).json()
        rejected = client.post("/api/simulation/create", json={"controller": "magic"})
        assert rejected.status_code == 400
        response = client.get(
            "/api/simulation/stream",
            params={"session_id": created["session_id"], "max_events": 1},
        )
        assert response.status_code == 200
        line = response.text.strip().splitlines()[0]
        payload = json.loads(line.removeprefix("data:").strip())
        assert payload["session_id"] == created["session_id"]
        assert len(payload["servers"]) == 3
    for live in manager.sessions.values():
        live.stop.set()


def test_stream_contains_completed_ticks_and_applied_scaling_for_its_session():
    with TestClient(app) as client:
        session = client.post("/api/simulation/create", json={"controller": "fixed", "seed": 42}).json()
        other = client.post("/api/simulation/create", json={"controller": "fixed", "seed": 11}).json()
        body = {"session_id": session["session_id"]}
        params = {**body, "max_events": 1}
        for _ in range(3):
            step = client.post("/api/simulation/step", json=body).json()
        assert step["tick"] == 3
        applied = client.post("/api/recovery/execute", json={**body, "action": "SCALE_UP"}).json()
        assert applied["result"]["applied"]
        rejected = client.post("/api/recovery/execute", json={**body, "action": "SCALE_UP"}).json()
        assert not rejected["result"]["applied"]

        def stream_snapshot():
            response = client.get("/api/simulation/stream", params=params)
            return json.loads(response.text.splitlines()[0].removeprefix("data: "))

        payload = stream_snapshot()
        assert payload["session_id"] == body["session_id"]
        assert payload["snapshot_sequence"] > step["snapshot_sequence"]
        assert [point["tick"] for point in payload["telemetry"]] == [1, 2, 3]
        point = payload["telemetry"][-1]
        for field in ("cpu", "memory", "arrivals", "queue", "latency_ms", "replicas"):
            assert point[field] == step["cluster"][field]
        assert point["allocated_replicas"] == 4
        assert point["active_replicas"] == 3
        assert point["scaling_actions"] == ["SCALE_UP"]
        assert client.get("/api/simulation/status", params={"session_id": other["session_id"]}).json()["telemetry"] == []

        reset = client.post("/api/simulation/reset", json=body).json()
        assert reset["tick"] == 0 and reset["telemetry"] == []
        after_reset = stream_snapshot()
        assert after_reset["snapshot_sequence"] > reset["snapshot_sequence"] > payload["snapshot_sequence"]
        assert after_reset["telemetry"] == []
