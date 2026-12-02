"""Three controllers. The AI policy scores a discrete action set with the forecast.

If the forecast is missing, the AI controller returns the threshold policy and
labels the decision as a fallback. It does not call that result AI.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .constraints import removal_guard


ACTIONS = (
    "NO_ACTION",
    "SCALE_UP",
    "SCALE_DOWN",
    "RESTART_SERVER",
    "REPLACE_SERVER",
    "REROUTE_TRAFFIC",
    "ROLLBACK",
)


@dataclass
class Decision:
    action: str
    server_id: str | None
    reason: str
    objective: float
    used_ml: bool
    controller: str
    scores: dict = field(default_factory=dict)
    forecast_cpu: float | None = None
    forecast_source: str = "none"

    def as_dict(self) -> dict:
        return {
            "action": self.action,
            "server_id": self.server_id,
            "reason": self.reason,
            "objective": None if self.objective == float("inf") else round(self.objective, 4),
            "used_ml": self.used_ml,
            "controller": self.controller,
            "scores": {k: (None if v == float("inf") else round(v, 4)) for k, v in self.scores.items()},
            "forecast_cpu": None if self.forecast_cpu is None else round(self.forecast_cpu, 4),
            "forecast_source": self.forecast_source,
        }


def _sustained(history: list[float], ticks: int, threshold: float, above: bool) -> bool:
    if len(history) < ticks:
        return False
    window = history[-ticks:]
    if above:
        return all(value >= threshold for value in window)
    return all(value <= threshold for value in window)


def _view(server) -> dict:
    if isinstance(server, dict):
        return server
    return {
        "id": server.id,
        "status": server.status.value if hasattr(server.status, "value") else str(server.status),
        "cpu": server.cpu_utilization,
        "memory": server.memory_utilization,
        "queue": server.queue_length,
        "latency": server.latency_ms,
        "health_ok": server.health_ok,
        "accepts": server.accepts_traffic(),
        "restart_count": server.restart_count,
        "last_restart_tick": server.last_restart_tick,
        "recovery_exhausted": server.recovery_exhausted,
        "drain": server.drain,
        "request_capacity": server.request_capacity,
        "effective_capacity": server.effective_capacity(),
        "overloaded_ticks": server.overloaded_ticks,
        "cpu_pressure_ticks": server.cpu_pressure_ticks,
        "memory_pressure_ticks": server.memory_pressure_ticks,
        "cpu_fault_extra": server.cpu_fault_extra,
        "leak_recoverable": server.leak_recoverable,
        "leak_per_tick": server.leak_per_tick,
    }


@dataclass
class Observation:
    tick: int
    servers: list
    cluster_cpu: float
    cluster_memory: float
    mean_queue: float
    mean_latency: float
    arrivals: int
    n_replicas: int
    n_accepting: int
    forecast_cpu: float | None
    forecast_source: str
    forecast_available: bool
    anomaly_by_server: dict
    anomaly_flag_by_server: dict
    cpu_history: list
    mem_history: list
    last_scale_action: str | None
    scale_cooldown_until: int
    constraints: dict
    last_scaled_server_id: str | None = None

    def server_views(self) -> list[dict]:
        return [_view(server) for server in self.servers]


class FixedController:
    name = "fixed"

    def decide(self, obs: Observation) -> Decision:
        return Decision(
            action="NO_ACTION",
            server_id=None,
            reason="Fixed infrastructure does not scale or restart servers.",
            objective=0.0,
            used_ml=False,
            controller=self.name,
            forecast_cpu=obs.forecast_cpu,
            forecast_source=obs.forecast_source,
        )


class ThresholdController:
    name = "threshold"

    def decide(self, obs: Observation) -> Decision:
        limits = obs.constraints
        views = obs.server_views()
        down = [
            server for server in views
            if server["status"] in ("OFFLINE", "UNHEALTHY") and not server["recovery_exhausted"]
            and obs.tick - server["last_restart_tick"] >= limits["scale_cooldown"]
        ]
        if down:
            target = down[0]
            action = "RESTART_SERVER" if target["restart_count"] < limits["max_restarts"] else "REPLACE_SERVER"
            return Decision(
                action=action,
                server_id=target["id"],
                reason=f"Health check failed on {target['id']}.",
                objective=0.0,
                used_ml=False,
                controller=self.name,
                forecast_cpu=obs.forecast_cpu,
                forecast_source=obs.forecast_source,
            )
        cooled = obs.tick < obs.scale_cooldown_until
        for server in sorted(views, key=lambda item: (-item["memory"], item["id"])):
            if server["accepts"] and server["memory"] >= limits["mem_scale_up"] and server.get("memory_pressure_ticks", 0) >= limits["sustain_ticks"]:
                safe, _ = removal_guard(views, server["id"], limits, obs.arrivals)
                if safe:
                    action = "RESTART_SERVER" if server.get("leak_recoverable", True) and server["restart_count"] < limits["max_restarts"] else "REPLACE_SERVER"
                    return Decision(action, server["id"], "Per-server memory pressure requires recovery.", 0.0, False, self.name,
                                    forecast_cpu=obs.forecast_cpu, forecast_source=obs.forecast_source)
        high_cpu = _sustained(obs.cpu_history, limits["sustain_ticks"], limits["cpu_scale_up"], True)
        high_mem = _sustained(obs.mem_history, limits["sustain_ticks"], limits["mem_scale_up"], True)
        local_pressure = any(server["accepts"] and (
            server.get("cpu_pressure_ticks", 0) >= limits["sustain_ticks"]
            or server.get("memory_pressure_ticks", 0) >= limits["sustain_ticks"]
        ) for server in views)
        low_cpu = _sustained(obs.cpu_history, limits["sustain_ticks"], limits["cpu_scale_down"], False)
        low_mem = _sustained(obs.mem_history, limits["sustain_ticks"], limits["cpu_scale_down"], False)
        if (high_cpu or high_mem or local_pressure) and not cooled and obs.n_replicas < limits["max_replicas"] and (obs.n_replicas + 1) * limits["cost_per_server_tick"] <= limits["cost_budget_per_tick"]:
            return Decision(
                action="SCALE_UP",
                server_id=None,
                reason="Observed utilization stayed above the threshold.",
                objective=0.0,
                used_ml=False,
                controller=self.name,
                forecast_cpu=obs.forecast_cpu,
                forecast_source=obs.forecast_source,
            )
        if low_cpu and low_mem and not cooled and obs.n_replicas > limits["min_replicas"]:
            target = _lowest_cpu(views)
            safe = target is not None and removal_guard(views, target["id"], limits, obs.arrivals)[0]
            if not safe:
                return Decision("NO_ACTION", None, "Scale-down would violate availability or headroom.", 0.0, False, self.name,
                                forecast_cpu=obs.forecast_cpu, forecast_source=obs.forecast_source)
            return Decision(
                action="SCALE_DOWN",
                server_id=None if target is None else target["id"],
                reason="Observed utilization stayed below the scale-down threshold.",
                objective=0.0,
                used_ml=False,
                controller=self.name,
                forecast_cpu=obs.forecast_cpu,
                forecast_source=obs.forecast_source,
            )
        return Decision(
            action="NO_ACTION",
            server_id=None,
            reason="Utilization is inside the threshold band.",
            objective=0.0,
            used_ml=False,
            controller=self.name,
            forecast_cpu=obs.forecast_cpu,
            forecast_source=obs.forecast_source,
        )


class AIController:
    name = "ai"

    def decide(self, obs: Observation) -> Decision:
        if not obs.forecast_available or obs.forecast_cpu is None:
            fallback = ThresholdController().decide(obs)
            fallback.controller = "threshold_fallback"
            fallback.used_ml = False
            fallback.reason = "ML forecast unavailable. " + fallback.reason
            return fallback
        limits = obs.constraints
        views = obs.server_views()
        candidates: list[tuple[str, str | None, str]] = [("NO_ACTION", None, "Leave the cluster unchanged.")]
        if obs.tick >= obs.scale_cooldown_until and obs.n_replicas < limits["max_replicas"]:
            candidates.append(("SCALE_UP", None, "Add a replica before forecast pressure hits the SLA band."))
        if obs.tick >= obs.scale_cooldown_until and obs.n_replicas > limits["min_replicas"]:
            quiet = _lowest_cpu(views)
            candidates.append(("SCALE_DOWN", None if quiet is None else quiet["id"], "Remove spare capacity."))
        if obs.last_scale_action == "SCALE_UP" and obs.n_replicas > limits["min_replicas"] and obs.tick >= obs.scale_cooldown_until and obs.last_scaled_server_id:
            candidates.append(("ROLLBACK", obs.last_scaled_server_id, "Undo the most recent scale-up."))
        for server in views:
            if server["recovery_exhausted"]:
                continue
            down = server["status"] in ("OFFLINE", "UNHEALTHY")
            memory_fault = server["accepts"] and server["memory"] >= limits["mem_scale_up"] and server.get("memory_pressure_ticks", 0) >= limits["sustain_ticks"]
            if down or memory_fault:
                if server["restart_count"] < limits["max_restarts"] and (down or server.get("leak_recoverable", True)):
                    candidates.append(("RESTART_SERVER", server["id"], f"Restart {server['id']}."))
                candidates.append(("REPLACE_SERVER", server["id"], f"Replace {server['id']}."))
            if server["accepts"] and server["cpu"] >= limits["cpu_scale_up"] and server.get("cpu_pressure_ticks", 0) >= limits["sustain_ticks"]:
                candidates.append(("REROUTE_TRAFFIC", server["id"], f"Drain {server['id']}."))

        scores: dict[str, float] = {}
        best_key = None
        best_score = float("inf")
        best: tuple[str, str | None, str] | None = None
        for action, server_id, reason in candidates:
            target = next((server for server in views if server["id"] == server_id), None)
            score = _score(obs, action, target)
            label = action if server_id is None else f"{action}:{server_id}"
            scores[label] = score
            if score < best_score - 1e-9:
                best_score = score
                best = (action, server_id, reason)
                best_key = label
        assert best is not None and best_key is not None
        return Decision(
            action=best[0],
            server_id=best[1],
            reason=best[2] + f" Objective {best_score:.2f} via {best_key}.",
            objective=best_score,
            used_ml=True,
            controller=self.name,
            scores=scores,
            forecast_cpu=obs.forecast_cpu,
            forecast_source=obs.forecast_source,
        )


def _lowest_cpu(views: list[dict]) -> dict | None:
    accepting = [server for server in views if server["accepts"]]
    if not accepting:
        return None
    return min(accepting, key=lambda server: (server["cpu"], server["id"]))


def _expected_cpu(obs: Observation, accepting_effective: float) -> float:
    predicted = float(obs.forecast_cpu if obs.forecast_cpu is not None else obs.cluster_cpu)
    base = max(1.0, obs.n_accepting)
    return predicted * (base / max(0.5, accepting_effective))


def _score(obs: Observation, action: str, target: dict | None) -> float:
    limits = obs.constraints
    accepting = float(max(1, obs.n_accepting))
    replicas_after = obs.n_replicas
    effective = accepting
    if action == "SCALE_UP":
        replicas_after += 1
        effective = accepting + float(limits["scale_up_startup_credit"])
    elif action in ("SCALE_DOWN", "ROLLBACK"):
        replicas_after -= 1
        effective = max(1.0, accepting - 1.0)
    elif action == "REROUTE_TRAFFIC":
        effective = max(1.0, accepting - 1.0)
    elif action in ("RESTART_SERVER", "REPLACE_SERVER") and target is not None and not target["accepts"]:
        effective = accepting + float(limits["scale_up_startup_credit"])
    elif action in ("RESTART_SERVER", "REPLACE_SERVER") and target is not None and target["accepts"]:
        # Account for the immediate loss of throughput during recovery.
        effective = max(0.0, accepting - 1.0)

    if replicas_after < limits["min_replicas"] or replicas_after > limits["max_replicas"]:
        return float("inf")
    if replicas_after * limits["cost_per_server_tick"] > limits["cost_budget_per_tick"]:
        return float("inf")
    if action in ("SCALE_DOWN", "ROLLBACK", "RESTART_SERVER", "REPLACE_SERVER", "REROUTE_TRAFFIC"):
        if target is None or not removal_guard(obs.server_views(), target["id"], limits, obs.arrivals, obs.forecast_cpu)[0]:
            return float("inf")
    if target is not None and action == "RESTART_SERVER" and target["restart_count"] >= limits["max_restarts"]:
        return float("inf")
    if target is not None and action == "RESTART_SERVER" and obs.tick - target["last_restart_tick"] < limits["scale_cooldown"]:
        return float("inf")

    expected = _expected_cpu(obs, effective)
    capacity_ratio = accepting / max(0.5, effective)
    expected_queue = obs.mean_queue * capacity_ratio
    expected_latency = obs.mean_latency * capacity_ratio

    sla = 0.0
    if expected > limits["sla_cpu_threshold"]:
        sla += (expected - limits["sla_cpu_threshold"]) * limits["sla_cpu_weight"]
    if expected > limits["sla_cpu_critical"]:
        sla += (expected - limits["sla_cpu_critical"]) * limits["sla_cpu_critical_weight"]
    if expected_latency > limits["sla_latency_ms"]:
        sla += (expected_latency - limits["sla_latency_ms"]) * limits["latency_weight"]
    sla += expected_queue * limits["queue_weight"]
    # Local pressure is retained when the cluster mean looks calm. A real
    # memory-recovery action removes that risk; scaling alone does not cure a leak.
    for server in obs.server_views():
        if server["accepts"] and server.get("cpu_pressure_ticks", 0) >= limits["sustain_ticks"]:
            fault_cpu = server.get("cpu_fault_extra", 0.0)
            local_cpu = fault_cpu + max(0.0, server["cpu"] - fault_cpu) * capacity_ratio
            if target is not None and target["id"] == server["id"] and action in ("REROUTE_TRAFFIC", "RESTART_SERVER", "REPLACE_SERVER", "SCALE_DOWN", "ROLLBACK"):
                local_cpu = fault_cpu if action == "REROUTE_TRAFFIC" else 0.0
            sla += max(0.0, local_cpu - limits["cpu_scale_up"]) * limits["sla_cpu_weight"]
        memory_risk = max(0.0, server["memory"] - limits["mem_scale_up"]) * 4.0
        cures_memory = target is not None and target["id"] == server["id"] and (
            action == "REPLACE_SERVER" or action == "RESTART_SERVER" and server.get("leak_recoverable", True)
        )
        if not cures_memory:
            sla += memory_risk
    if action in ("SCALE_DOWN", "ROLLBACK") and expected > 60:
        sla += (expected - 60) * 2.5

    cost = replicas_after * limits["cost_per_server_tick"]
    penalties = {
        "NO_ACTION": 0.0,
        "SCALE_UP": limits["scale_up_penalty"],
        "SCALE_DOWN": limits["scale_down_penalty"],
        "RESTART_SERVER": limits["restart_penalty"],
        "REPLACE_SERVER": limits["replace_penalty"],
        "REROUTE_TRAFFIC": limits["reroute_penalty"],
        "ROLLBACK": limits["scale_down_penalty"],
    }
    disruption = 0.0
    if action == "RESTART_SERVER":
        disruption += limits["restart_disruption"]
    elif action == "REPLACE_SERVER":
        disruption += limits["replace_disruption"]
    elif action == "REROUTE_TRAFFIC":
        disruption += limits["reroute_disruption"]

    down = [server for server in obs.server_views() if server["status"] in ("OFFLINE", "UNHEALTHY")]
    if action == "NO_ACTION" and down:
        sla += limits["offline_no_action_penalty"]
    if target is not None and target["status"] in ("OFFLINE", "UNHEALTHY") and action in ("RESTART_SERVER", "REPLACE_SERVER"):
        sla -= limits["recover_offline_bonus"]
    if target is not None and obs.anomaly_flag_by_server.get(target["id"]) and action in (
        "RESTART_SERVER",
        "REPLACE_SERVER",
        "REROUTE_TRAFFIC",
    ):
        sla -= limits["anomaly_action_bonus"]
    if (
        action == "RESTART_SERVER"
        and target is not None
        and obs.tick - target["last_restart_tick"] < 8
        and target["memory"] >= 80
    ):
        disruption += limits["recent_restart_memory_penalty"]
    return sla + cost + disruption + penalties[action]


def build_controller(name: str):
    key = name.lower().strip()
    if key in ("fixed", "a"):
        return FixedController()
    if key in ("threshold", "b", "traditional"):
        return ThresholdController()
    if key in ("ai", "c", "cloudpilot"):
        return AIController()
    raise ValueError(f"Unknown controller '{name}'. Use fixed, threshold, or ai.")
