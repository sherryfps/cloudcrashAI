"""Simulator, recovery, and controller tests. No dataset and no saved model required."""

import pytest

from app.simulation.controllers import AIController, Observation
from app.simulation.engine import SimulationEngine
from app.simulation.server import Status


class HighForecast:
    def forecast(self, history):
        return {"cpu": 94.0, "available": True, "source": "test_double", "model_name": "high", "horizon_seconds": 5}

    def anomaly(self, servers, history):
        return {"scores": {}, "flags": {}, "source": "test_double"}


class LowForecast:
    def forecast(self, history):
        return {"cpu": 18.0, "available": True, "source": "test_double", "model_name": "low", "horizon_seconds": 5}

    def anomaly(self, servers, history):
        return {"scores": {}, "flags": {}, "source": "test_double"}


class Silent:
    calls = 0

    def forecast(self, history):
        self.calls += 1
        return {"cpu": None, "available": False, "source": "unavailable", "model_name": None}

    def anomaly(self, servers, history):
        return {"scores": {}, "flags": {}, "source": "unavailable"}


def _obs(forecast, cpu, n, history, available=True, servers=None):
    if servers is None:
        servers = []
        for index in range(n):
            servers.append(
                {
                    "id": f"app-{index+1}",
                    "status": "HEALTHY",
                    "cpu": cpu,
                    "memory": 40,
                    "queue": 2,
                    "latency": 30,
                    "health_ok": True,
                    "accepts": True,
                    "restart_count": 0,
                    "last_restart_tick": -100,
                    "recovery_exhausted": False,
                    "drain": False,
                }
            )
    from app.simulation.engine import default_config

    limits = default_config().constraint_dict()
    return Observation(
        tick=10,
        servers=servers,
        cluster_cpu=cpu,
        cluster_memory=40,
        mean_queue=2,
        mean_latency=30,
        arrivals=50,
        n_replicas=n,
        n_accepting=n,
        forecast_cpu=forecast,
        forecast_source="test_double",
        forecast_available=available,
        anomaly_by_server={},
        anomaly_flag_by_server={},
        cpu_history=history,
        mem_history=[40] * len(history),
        last_scale_action=None,
        scale_cooldown_until=0,
        constraints=limits,
    )


def test_three_servers_start_healthy():
    engine = SimulationEngine(controller="fixed", seed=3)
    assert len(engine.servers) == 3
    assert all(server.status == Status.HEALTHY for server in engine.servers)


def test_same_seed_matches():
    left = SimulationEngine(controller="fixed", seed=9)
    right = SimulationEngine(controller="fixed", seed=9)
    for _ in range(12):
        left.step()
        right.step()
    assert [server.cpu_utilization for server in left.servers] == [server.cpu_utilization for server in right.servers]
    assert left.total_success == right.total_success


def test_offline_server_does_not_process():
    engine = SimulationEngine(controller="fixed", seed=1)
    engine.step()
    engine.inject("server_crash", server_id="app-1")
    engine.step()
    crashed = engine.get("app-1")
    assert crashed.status == Status.OFFLINE
    done = crashed.successful_requests
    engine.step()
    assert engine.get("app-1").status == Status.OFFLINE
    assert engine.get("app-1").successful_requests == done
    assert engine.get("app-1").current_load == 0
    assert engine.total_success > 0


def test_cpu_fault_raises_utilization_and_queue():
    calm = SimulationEngine(controller="fixed", seed=4)
    hot = SimulationEngine(controller="fixed", seed=4)
    for _ in range(5):
        calm.step()
        hot.step()
    hot.inject("cpu_spike", server_id="app-1", duration=6, magnitude=60)
    for _ in range(4):
        calm.step()
        hot.step()
    assert hot.get("app-1").cpu_utilization > calm.get("app-1").cpu_utilization
    assert hot.get("app-1").queue_length >= calm.get("app-1").queue_length


def test_threshold_restarts_crashed_server():
    engine = SimulationEngine(controller="threshold", seed=2)
    engine.inject("server_crash", server_id="app-2")
    engine.step()
    assert engine.get("app-2").status == Status.RESTARTING
    assert any(item["incident_type"] == "server_crash" for item in engine.incidents)
    for _ in range(6):
        engine.step()
    assert engine.get("app-2").status in (Status.HEALTHY, Status.DEGRADED, Status.OVERLOADED)
    assert any(item["status"] == "resolved" for item in engine.incidents)


def test_scale_up_increases_capacity_after_startup():
    engine = SimulationEngine(controller="fixed", seed=1)
    before = sum(server.request_capacity for server in engine.servers)
    outcome = engine.apply_manual("SCALE_UP")
    assert outcome["applied"] is True
    for _ in range(4):
        engine.step()
    accepting = [server for server in engine.servers if server.accepts_traffic()]
    assert len(accepting) == 4
    assert sum(server.request_capacity for server in accepting) > before


def test_scale_down_respects_minimum():
    engine = SimulationEngine(controller="fixed", seed=1, initial_servers=2)
    engine.config.min_replicas = 2
    outcome = engine.apply_manual("SCALE_DOWN")
    assert outcome["applied"] is False
    assert len(engine.servers) == 2


def test_scale_cooldown_blocks_second_scale():
    engine = SimulationEngine(controller="fixed", seed=1)
    assert engine.apply_manual("SCALE_UP")["applied"] is True
    assert engine.apply_manual("SCALE_UP")["applied"] is False


def test_failed_recovery_stays_unresolved():
    engine = SimulationEngine(controller="threshold", seed=1)
    engine.inject("recovery_failure", server_id="app-1", magnitude=5)
    engine.inject("server_crash", server_id="app-1")
    for _ in range(8):
        engine.step()
    assert any(item["status"] == "unresolved" for item in engine.incidents)
    assert any(item["outcome"] == "failed" for item in engine.actions)
    down = [server for server in engine.servers if server.status in (Status.UNHEALTHY, Status.OFFLINE)]
    assert down
    assert all(server.recovery_exhausted for server in down)


def test_ai_high_forecast_scales_up():
    decision = AIController().decide(_obs(94, 55, 3, [40, 45, 50, 55]))
    assert decision.action == "SCALE_UP"
    assert decision.used_ml is True
    assert decision.controller == "ai"


def test_ai_calm_forecast_does_not_scale():
    decision = AIController().decide(_obs(48, 45, 3, [44, 45, 46, 45]))
    assert decision.action == "NO_ACTION"
    assert decision.used_ml is True


def test_ai_falls_back_when_model_missing():
    decision = AIController().decide(_obs(None, 96, 3, [90, 95, 97, 96], available=False))
    assert decision.used_ml is False
    assert decision.controller == "threshold_fallback"
    assert decision.action == "SCALE_UP"


def test_ai_low_forecast_scales_down_extra_replicas():
    decision = AIController().decide(_obs(18, 20, 5, [22, 20, 19, 18]))
    assert decision.action == "SCALE_DOWN"
    assert decision.used_ml is True


def test_live_ai_uses_predictor_value():
    engine = SimulationEngine(controller="ai", seed=1, predictor=HighForecast())
    for _ in range(3):
        engine.step()
    assert any(item["action"] == "SCALE_UP" and item["applied"] and item["used_ml"] for item in engine.actions)


def test_missing_model_is_not_labelled_ai():
    predictor = Silent()
    engine = SimulationEngine(controller="ai", seed=1, predictor=predictor)
    engine.workload.multiplier = 3.5
    for _ in range(6):
        engine.step()
    assert predictor.calls > 0
    assert all(item["controller"] != "ai" or item["action"] == "NO_ACTION" for item in engine.actions)
    assert any(item["controller"] == "threshold_fallback" for item in engine.actions)


def test_restart_limit_stops_loop():
    engine = SimulationEngine(controller="threshold", seed=1)
    engine.inject("recovery_failure", server_id="app-1", magnitude=9)
    engine.inject("server_crash", server_id="app-1")
    for _ in range(10):
        engine.step()
    restarts = [item for item in engine.actions if item["action"] in ("RESTART_SERVER", "REPLACE_SERVER")]
    assert len(restarts) <= 4
    assert any(item["status"] == "unresolved" for item in engine.incidents)


@pytest.mark.parametrize("action", ["RESTART_SERVER", "REPLACE_SERVER", "SCALE_DOWN", "REROUTE_TRAFFIC"])
def test_disruptive_actions_preserve_waiting_requests(action):
    engine = SimulationEngine(controller="fixed", seed=7)
    engine.workload.sample = lambda tick: 200 if tick <= 5 else 0
    for _ in range(7):
        engine.step()
    waiting = sum(server.queue_length for server in engine.servers)
    assert waiting > 0
    before_failed = engine.total_failed
    result = engine.apply_manual(action, "app-1")
    assert result["applied"], result
    assert engine.total_failed == before_failed
    assert sum(server.queue_length for server in engine.servers) == waiting
    engine.assert_request_conservation()
    for _ in range(6):
        engine.step()
    assert engine.metrics()["request_conservation_error"] == 0


def test_rollback_preserves_queued_requests():
    engine = SimulationEngine(controller="fixed", seed=7)
    assert engine.apply_manual("SCALE_UP")["applied"]
    engine.workload.sample = lambda tick: 0 if tick <= 5 or tick > 11 else 200
    for _ in range(12):
        engine.step()
    assert engine.get("app-4").queue_length > 0
    waiting = sum(server.queue_length for server in engine.servers)
    result = engine.apply_manual("ROLLBACK")
    assert result["applied"], result
    assert sum(server.queue_length for server in engine.servers) == waiting
    engine.assert_request_conservation()


def test_crash_counts_queued_work_as_failed_in_same_tick():
    engine = SimulationEngine(controller="fixed", seed=7)
    engine.workload.multiplier = 4
    for _ in range(10):
        engine.step()
    queued = engine.get("app-1").queue_length
    assert queued > 0
    failures = engine.total_failed
    engine.inject("server_crash", server_id="app-1")
    snapshot = engine.step()
    assert engine.total_failed >= failures + queued
    assert snapshot["cluster"]["failed_this_tick"] == engine.total_failed - failures
    assert snapshot["totals"]["request_conservation_error"] == 0


def test_current_observation_forecasts_the_next_tick():
    class Spy(HighForecast):
        def forecast(self, history):
            self.input_tick = history[-1]["tick"]
            return super().forecast(history)

    spy = Spy()
    engine = SimulationEngine(controller="fixed", predictor=spy)
    for _ in range(6):
        snapshot = engine.step()
        assert spy.input_tick == engine.tick
        assert snapshot["forecast"]["input_tick"] == engine.tick
        assert snapshot["forecast"]["target_tick"] == engine.tick + 1
        assert snapshot["forecast"]["target_time_seconds"] - snapshot["forecast"]["input_time_seconds"] == engine.config.tick_seconds


def test_memory_exhaustion_reduces_throughput_and_increases_latency():
    calm = SimulationEngine(controller="fixed", seed=7)
    leaky = SimulationEngine(controller="fixed", seed=7)
    leaky.inject("memory_pressure", server_id="app-2", duration=30, magnitude=7)
    for _ in range(30):
        calm.step()
        leaky.step()
    assert leaky.get("app-2").memory_utilization == 100
    # Spare peers can absorb the shifted arrivals at this load. The affected
    # server still has lower throughput and paging latency on actual requests.
    assert leaky.get("app-2").successful_requests < calm.get("app-2").successful_requests
    assert leaky.metrics()["mean_latency_ms"] > calm.metrics()["mean_latency_ms"]
    assert leaky.get("app-2").effective_capacity() < calm.get("app-2").effective_capacity()
    assert leaky.metrics()["open_incidents"] > 0
    assert leaky.metrics()["unresolved_incidents"] == leaky.metrics()["active_incidents"]


def test_replacement_does_not_move_hardware_fault_to_another_server():
    engine = SimulationEngine(controller="threshold", seed=7)
    engine.inject("memory_pressure", server_id="app-2", duration=30, magnitude=7, recoverable=False)
    for _ in range(30):
        engine.step()
    assert engine.get("app-2") is None
    assert engine.get("app-1").memory_leak == 0
    assert all(server.memory_utilization < 80 for server in engine.servers)
    assert any(item["status"] == "resolved" for item in engine.incidents)


@pytest.mark.parametrize("action", ["RESTART_SERVER", "REPLACE_SERVER", "SCALE_DOWN", "REROUTE_TRAFFIC"])
def test_actions_cannot_remove_last_serving_replica(action):
    engine = SimulationEngine(controller="fixed", seed=7, initial_servers=2)
    engine.config.min_replicas = 1
    engine.inject("server_crash", server_id="app-2")
    engine.step()
    result = engine.apply_manual(action, "app-1")
    assert not result["applied"]
    assert "minimum serving" in result["detail"]
    engine.assert_request_conservation()


def test_headroom_blocks_disruption_under_load():
    engine = SimulationEngine(controller="fixed", seed=7)
    engine.workload.multiplier = 4
    for _ in range(10):
        engine.step()
    result = engine.apply_manual("RESTART_SERVER", "app-1")
    assert not result["applied"]
    assert "headroom" in result["detail"]
    engine.assert_request_conservation()


def test_manual_and_ai_scale_up_respect_hard_budget():
    from app.simulation.engine import SimConfig

    engine = SimulationEngine(controller="ai", config=SimConfig(cost_budget_per_tick=12), predictor=HighForecast())
    assert not engine.apply_manual("SCALE_UP")["applied"]
    for _ in range(10):
        engine.step()
    assert len(engine.servers) == 3
    assert engine.cost_total == 120
    assert not any(item["action"] == "SCALE_UP" and item["applied"] for item in engine.actions)


def test_yaml_settings_are_loaded_and_validated(tmp_path):
    from app.simulation.engine import default_config

    settings = tmp_path / "settings.yaml"
    settings.write_text("simulation:\n  initial_servers: 4\n  cost_budget_per_tick: 20\n  cpu_scale_up_threshold: 81\nobjective:\n  restart_penalty: 11\n")
    config = default_config(settings)
    assert config.initial_servers == 4
    assert config.cpu_scale_up == 81
    assert config.restart_penalty == 11
    settings.write_text("simulation:\n  min_replicas: 9\n")
    with pytest.raises(ValueError):
        default_config(settings)


def test_fixed_crash_reports_open_incident_as_active():
    engine = SimulationEngine(controller="fixed")
    engine.inject("server_crash", server_id="app-1")
    engine.step()
    metrics = engine.metrics()
    assert metrics["open_incidents"] == 1
    assert metrics["exhausted_incidents"] == 0
    assert metrics["unresolved_incidents"] == metrics["active_incidents"] == 1


def test_completed_tick_is_billed_before_end_of_tick_scaling():
    engine = SimulationEngine(controller="ai", seed=7, predictor=HighForecast())
    snapshot = engine.step()
    assert len(engine.servers) == 4
    assert snapshot["totals"]["estimated_cost"] == 3 * engine.config.cost_per_server_tick


def test_public_snapshot_keeps_the_latest_arrivals():
    engine = SimulationEngine(controller="fixed", seed=7)
    stepped = engine.step()
    assert engine.snapshot()["cluster"]["arrivals"] == stepped["cluster"]["arrivals"]


def test_forecast_with_incompatible_clock_is_unavailable():
    class WrongHorizon(HighForecast):
        def forecast(self, history):
            return super().forecast(history) | {"horizon_seconds": 300}

    engine = SimulationEngine(controller="ai", predictor=WrongHorizon())
    snapshot = engine.step()
    assert not snapshot["forecast"]["available"]
    assert snapshot["forecast"]["source"] == "incompatible_horizon"
    assert snapshot["last_decision"]["controller"] == "threshold_fallback"


@pytest.mark.parametrize("action", ["RESTART_SERVER", "REPLACE_SERVER", "SCALE_DOWN"])
def test_explicit_unknown_action_target_is_rejected(action):
    engine = SimulationEngine(controller="fixed")
    engine.inject("server_crash", server_id="app-1")
    engine.step()
    result = engine.apply_manual(action, "does-not-exist")
    assert result["outcome"] == "rejected"
    assert engine.get("app-1").status == Status.OFFLINE


@pytest.mark.parametrize("fault", ["server_crash", "recovery_failure", "cpu_spike", "memory_pressure"])
def test_pending_fault_does_not_jump_to_peer_after_replacement(fault):
    engine = SimulationEngine(controller="fixed")
    engine.inject(fault, server_id="app-2", magnitude=7)
    assert engine.apply_manual("REPLACE_SERVER", "app-2")["applied"]
    engine.step()
    peer = engine.get("app-1")
    assert peer.status not in (Status.OFFLINE, Status.UNHEALTHY)
    assert peer.fail_restarts_remaining == 0
    assert peer.memory_leak == 0
    assert peer.cpu_fault_extra == 0


def test_cluster_outage_incident_resolves_when_capacity_returns():
    engine = SimulationEngine(controller="threshold")
    for server in engine.servers:
        engine.inject("server_crash", server_id=server.id)
    for _ in range(12):
        engine.step()
    outage = next(item for item in engine.incidents if item["incident_type"] == "no_capacity")
    assert outage["status"] == "resolved"
    assert engine.metrics()["active_incidents"] == 0


def test_safe_decommissioning_resolves_its_open_alert():
    engine = SimulationEngine(controller="fixed")
    engine._ensure_incident("app-1", "overload", "medium")
    result = engine.apply_manual("SCALE_DOWN", "app-1")
    assert result["applied"]
    assert engine.incidents[0]["status"] == "resolved"
    assert engine.incidents[0]["recovery_status"] == "decommissioned"


def test_threshold_policy_is_independent_of_attached_forecast():
    unavailable = SimulationEngine(controller="threshold", seed=7)
    high = SimulationEngine(controller="threshold", seed=7, predictor=HighForecast())
    for engine in (unavailable, high):
        engine.workload.multiplier = 0.25
    for _ in range(20):
        unavailable.step()
        high.step()
    assert [(item["action"], item["applied"]) for item in unavailable.actions] == [(item["action"], item["applied"]) for item in high.actions]
    assert unavailable.metrics() == high.metrics()


def test_single_server_cpu_pressure_uses_configured_threshold():
    from app.simulation.engine import SimConfig

    above = SimulationEngine(controller="threshold", config=SimConfig(cpu_scale_up=79.5))
    below = SimulationEngine(controller="threshold", config=SimConfig(cpu_scale_up=82))
    for engine in (above, below):
        engine.workload.sample = lambda tick: 54
        engine.inject("cpu_spike", server_id="app-1", duration=10, magnitude=55)
    for _ in range(3):
        above.step()
        below.step()
    assert above.history[-1]["cpu"] < above.config.cpu_scale_up
    assert above.actions[-1]["action"] == "SCALE_UP"
    assert above.actions[-1]["applied"]
    assert below.get("app-1").cpu_pressure_ticks == 0
    assert below.actions[-1]["action"] == "NO_ACTION"


def test_ai_retains_local_cpu_risk_when_cluster_forecast_is_calm():
    engine = SimulationEngine(controller="ai", predictor=LowForecast())
    engine.workload.sample = lambda tick: 54
    engine.inject("cpu_spike", server_id="app-1", duration=10, magnitude=55)
    for _ in range(3):
        engine.step()
    assert engine.history[-1]["cpu"] < engine.config.cpu_scale_up
    assert engine.last_decision["used_ml"]
    assert engine.actions[-1]["action"] in ("REROUTE_TRAFFIC", "SCALE_UP")
    assert engine.actions[-1]["applied"]


def test_anomaly_flag_alone_does_not_authorize_disruptive_recovery():
    class Flagged(LowForecast):
        def anomaly(self, servers, history):
            return {"scores": {server["id"]: 1.0 for server in servers}, "flags": {server["id"]: True for server in servers}, "source": "test_double"}

    engine = SimulationEngine(controller="ai", predictor=Flagged())
    for _ in range(10):
        engine.step()
    assert not any(item["action"] in ("RESTART_SERVER", "REPLACE_SERVER", "REROUTE_TRAFFIC") for item in engine.actions)
