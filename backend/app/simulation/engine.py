"""Simulation clock, routing, faults, incidents, and controller hook.

Resource equations for one tick
-------------------------------
effective_capacity = request_capacity * (1 - cpu_fault/100) * memory_factor * recovering_factor
processed = min(queue + arrivals, floor(effective_capacity))
cpu_percent = 100 * processed / request_capacity + cpu_fault
memory_percent = 32 + 0.2 * cpu_percent + accumulated_leak
latency_ms = base_service / memory_factor + base_service * queue / request_capacity

Memory paging starts above 75% and reduces throughput to 10% at 100%.
Disruptive actions transfer queued work to peers up to their queue bounds;
unplaceable requests and work on a crashed server count as failures.

An offline, restarting, or unhealthy server processes nothing. Arrivals that
cannot be routed are counted as failures.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path

import yaml

from .controllers import Observation, build_controller
from .recovery import apply_decision
from .server import Status, make_server
from .workload import Workload


@dataclass
class Fault:
    kind: str
    server_id: str | None = None
    remaining: int = 1
    magnitude: float = 0.0
    recoverable: bool = True


@dataclass
class NullPredictor:
    def forecast(self, history: list[dict]) -> dict:
        return {
            "cpu": None,
            "available": False,
            "source": "unavailable",
            "model_name": None,
            "horizon_seconds": None,
            "note": "No predictor is attached.",
        }

    def anomaly(self, servers: list[dict], history: list[dict]) -> dict:
        return {"scores": {}, "flags": {}, "source": "unavailable"}


class SimulationEngine:
    def __init__(
        self,
        controller: str = "ai",
        seed: int = 42,
        config=None,
        predictor=None,
        initial_servers: int | None = None,
    ):
        self.config = config or default_config()
        if initial_servers is not None:
            self.config.initial_servers = initial_servers
        self.config.validate()
        self.seed = seed
        self.controller_name = controller
        self.controller = build_controller(controller)
        self.predictor = predictor or NullPredictor()
        self.workload = Workload(seed, self.config.base_arrivals)
        self.servers: list = []
        self.next_index = 0
        self.tick = 0
        self.pending_faults: list[Fault] = []
        self.incidents: list[dict] = []
        self.actions: list[dict] = []
        self.history: list[dict] = []
        self.initial_scaling_point: dict | None = None
        self.cpu_history: list[float] = []
        self.mem_history: list[float] = []
        self.scale_cooldown_until = 0
        self.last_scale_action: str | None = None
        self.last_scaled_server_id: str | None = None
        self.next_incident = 1
        self.total_failed = 0
        self.total_success = 0
        self.total_arrivals = 0
        self._tick_success = 0
        self._tick_latency = None
        self._tick_arrivals = 0
        self._failed_before_tick = 0
        self.sla_violation_ticks = 0
        self.cost_total = 0.0
        self.last_decision: dict | None = None
        self.last_forecast: dict = {}
        self.last_anomaly: dict = {}
        self._reset_servers()

    def _reset_servers(self) -> None:
        self.servers = []
        self.next_index = 0
        for _ in range(self.config.initial_servers):
            self.next_index += 1
            self.servers.append(make_server(self.next_index, self.config, 0, Status.HEALTHY))

    def reset(self) -> None:
        self.tick = 0
        self.pending_faults = []
        self.incidents = []
        self.actions = []
        self.history = []
        self.initial_scaling_point = None
        self.cpu_history = []
        self.mem_history = []
        self.scale_cooldown_until = 0
        self.last_scale_action = None
        self.last_scaled_server_id = None
        self.next_incident = 1
        self.total_failed = 0
        self.total_success = 0
        self.total_arrivals = 0
        self._tick_success = 0
        self._tick_latency = None
        self._tick_arrivals = 0
        self._failed_before_tick = 0
        self.sla_violation_ticks = 0
        self.cost_total = 0.0
        self.last_decision = None
        self.last_forecast = {}
        self.last_anomaly = {}
        self.workload.reset(self.seed)
        self._reset_servers()

    def get(self, server_id: str | None):
        if server_id is None:
            return None
        for server in self.servers:
            if server.id == server_id:
                return server
        return None

    def inject(
        self,
        kind: str,
        server_id: str | None = None,
        duration: int = 12,
        magnitude: float = 40.0,
        recoverable: bool = False,
    ) -> Fault:
        fault = Fault(
            kind=kind,
            server_id=server_id,
            remaining=duration,
            magnitude=magnitude,
            recoverable=recoverable,
        )
        self.pending_faults.append(fault)
        return fault

    def clear_recoverable_memory_fault(self, server_id: str) -> None:
        self.pending_faults = [
            fault
            for fault in self.pending_faults
            if not (fault.kind == "memory_pressure" and fault.server_id == server_id and fault.recoverable)
        ]

    def step(self) -> dict:
        self.tick += 1
        self._failed_before_tick = self.total_failed
        self._tick_success = 0
        self._tick_latency = None
        self._decay_faults_and_apply()
        self._advance_lifecycle()
        arrivals = self.workload.sample(self.tick)
        self._tick_arrivals = arrivals
        self.total_arrivals += arrivals
        accepting = [server for server in self.servers if server.accepts_traffic()]
        assignment = _distribute(arrivals, accepting)
        for server in self.servers:
            server.process(assignment.get(server.id, 0), self.config)
        routed = sum(assignment.values())
        dropped = max(0, arrivals - routed)
        self.total_failed += dropped
        self._tick_success = sum(server.tick_success for server in self.servers)
        if self._tick_success:
            self._tick_latency = sum(server.latency_ms * server.tick_success for server in self.servers) / self._tick_success
        self.total_success += self._tick_success
        self.total_failed += sum(server.tick_failed for server in self.servers)
        self._open_incidents(dropped)
        self._resolve_incidents()
        # The forecast at decision tick t observes t and predicts t+1. Store
        # measured telemetry before any controller mutation of the cluster.
        measured = self.snapshot(arrivals=arrivals, dropped=dropped)
        self.history.append({
            "tick": self.tick,
            "cpu": measured["cluster"]["cpu"],
            "memory": measured["cluster"]["memory"],
            "latency_ms": measured["cluster"]["latency_ms"],
            "arrivals": arrivals,
            "failed": measured["cluster"]["failed_this_tick"],
            "queue": measured["cluster"]["queue"],
            "replicas": measured["cluster"]["replicas"],
            "forecast_cpu": None,
        })
        forecast, anomaly = self._predict()
        self.history[-1]["forecast_cpu"] = forecast.get("cpu")
        self.history[-1]["forecast_target_tick"] = forecast.get("target_tick") if forecast.get("available") else None
        observation = self._observation(arrivals, forecast, anomaly)
        decision = self.controller.decide(observation)
        # Bill the nodes that existed during the completed interval. A decision
        # at its end changes the next interval's capacity and recurring charge.
        self.cost_total += len(self.servers) * self.config.cost_per_server_tick
        outcome = apply_decision(self, decision)
        record = {
            "tick": self.tick,
            **{key: outcome[key] for key in ("applied", "outcome", "detail", "action", "server_id")},
            "used_ml": decision.used_ml,
            "controller": decision.controller,
            "reason": decision.reason,
            "forecast_cpu": decision.forecast_cpu,
            "objective": decision.objective if decision.objective != float("inf") else None,
        }
        self.actions.append(record)
        self.last_decision = decision.as_dict() | {"outcome": outcome["outcome"], "detail": outcome["detail"]}
        self._attach_action_to_incident(record)
        snapshot = self.snapshot(arrivals=arrivals, dropped=dropped)
        self.history[-1]["failed"] = snapshot["cluster"]["failed_this_tick"]
        self._record_chart_capacity(self.history[-1], record)
        if len(self.history) > 2000:
            self.history = self.history[-2000:]
        self.cpu_history.append(measured["cluster"]["cpu"])
        self.mem_history.append(measured["cluster"]["memory"])
        latency = snapshot["cluster"]["latency_ms"]
        if dropped > 0 or snapshot["cluster"]["failed_this_tick"] > 0 or (
            latency is not None and latency > self.config.sla_latency_ms
        ):
            self.sla_violation_ticks += 1
        snapshot["totals"]["sla_violation_ticks"] = self.sla_violation_ticks
        self.assert_request_conservation()
        return snapshot

    def apply_manual(self, action: str, server_id: str | None = None) -> dict:
        from .controllers import Decision

        decision = Decision(
            action=action,
            server_id=server_id,
            reason="Manual action.",
            objective=0.0,
            used_ml=False,
            controller="manual",
        )
        outcome = apply_decision(self, decision)
        self.actions.append({**outcome, "tick": self.tick, "reason": decision.reason})
        outcome["tick"] = self.tick
        if outcome["applied"]:
            if self.history:
                self._record_chart_capacity(self.history[-1], outcome)
            elif self.initial_scaling_point is not None or action in ("SCALE_UP", "SCALE_DOWN", "ROLLBACK"):
                if self.initial_scaling_point is None:
                    self.initial_scaling_point = {"tick": self.tick}
                self._record_chart_capacity(self.initial_scaling_point, outcome)
        self.assert_request_conservation()
        return outcome

    def _record_chart_capacity(self, point: dict, outcome: dict) -> None:
        # Keep the measured replica count used by the forecaster. The chart
        # also needs the capacity actually present after the tick's action.
        point["allocated_replicas"] = len(self.servers)
        point["active_replicas"] = sum(server.accepts_traffic() for server in self.servers)
        if outcome["applied"] and outcome["action"] in ("SCALE_UP", "SCALE_DOWN", "ROLLBACK"):
            point.setdefault("scaling_actions", []).append(outcome["action"])

    def chart_history(self, limit: int = 180) -> list[dict]:
        """Recent measurements in tick order, with applied capacity changes."""
        points = self.history[-limit:]
        if self.initial_scaling_point is not None and len(points) < limit:
            return [self.initial_scaling_point, *points]
        return points

    def assert_request_conservation(self) -> None:
        accounted = self.total_success + self.total_failed + sum(server.queue_length for server in self.servers)
        if self.total_arrivals != accounted:
            raise AssertionError(f"Request conservation failed: arrivals={self.total_arrivals}, accounted={accounted}")

    def transfer_queue(self, server) -> tuple[int, int]:
        """Move waiting work before removal/restart/drain; count any overflow."""
        waiting = server.queue_length
        server.queue_length = 0
        remaining = waiting
        peers = sorted(
            (peer for peer in self.servers if peer.id != server.id and peer.accepts_traffic()),
            key=lambda peer: (peer.queue_length, peer.id),
        )
        for peer in peers:
            room = max(0, int(peer.request_capacity * self.config.max_queue_factor) - peer.queue_length)
            moved = min(room, remaining)
            peer.queue_length += moved
            remaining -= moved
        if remaining:
            self.discard_queue(server, remaining)
        return waiting - remaining, remaining

    def discard_queue(self, server, count: int | None = None) -> int:
        lost = server.queue_length if count is None else count
        if count is None:
            server.queue_length = 0
        server.failed_requests += lost
        self.total_failed += lost
        return lost

    def snapshot(self, arrivals: int | None = None, dropped: int = 0) -> dict:
        arrivals = self._tick_arrivals if arrivals is None else arrivals
        servers = [server.snapshot() for server in self.servers]
        live = [server for server in self.servers if server.status not in (Status.OFFLINE, Status.RESTARTING)]
        success = self._tick_success
        failed = self.total_failed - self._failed_before_tick
        latency = self._tick_latency
        cpu_values = [server.cpu_utilization for server in live]
        mem_values = [server.memory_utilization for server in live]
        cluster_cpu = sum(cpu_values) / len(cpu_values) if cpu_values else 0.0
        cluster_mem = sum(mem_values) / len(mem_values) if mem_values else 0.0
        finished = [item for item in self.incidents if item["status"] in ("resolved", "unresolved")]
        resolved = sum(1 for item in finished if item["status"] == "resolved")
        success_rate = None if not finished else resolved / len(finished)
        return {
            "tick": self.tick,
            "simulation_time_seconds": self.tick * self.config.tick_seconds,
            "controller": self.controller_name,
            "seed": self.seed,
            "servers": servers,
            "cluster": {
                "cpu": round(cluster_cpu, 3),
                "memory": round(cluster_mem, 3),
                "latency_ms": None if latency is None else round(latency, 3),
                "arrivals": arrivals,
                "failed_this_tick": failed,
                "success_this_tick": success,
                "queue": sum(server.queue_length for server in self.servers),
                "replicas": len(self.servers),
                "healthy": sum(1 for server in self.servers if server.status == Status.HEALTHY),
                "failed_servers": sum(
                    1 for server in self.servers if server.status in (Status.OFFLINE, Status.UNHEALTHY)
                ),
                "accepting": sum(1 for server in self.servers if server.accepts_traffic()),
            },
            "forecast": self.last_forecast,
            "anomalies": self.last_anomaly,
            "last_decision": self.last_decision,
            "incidents_open": sum(1 for item in self.incidents if item["status"] in ("open", "unresolved")),
            "recovery_success_rate": success_rate,
            "totals": {
                "arrived_requests": self.total_arrivals,
                "failed_requests": self.total_failed,
                "successful_requests": self.total_success,
                "queued_requests": sum(server.queue_length for server in self.servers),
                "request_conservation_error": self.total_arrivals - self.total_success - self.total_failed - sum(server.queue_length for server in self.servers),
                "sla_violation_ticks": self.sla_violation_ticks,
                "estimated_cost": round(self.cost_total, 3),
            },
        }

    def metrics(self) -> dict:
        latencies = [row["latency_ms"] for row in self.history if row["latency_ms"] is not None]
        ordered = sorted(latencies)
        p95 = ordered[min(len(ordered) - 1, int(0.95 * (len(ordered) - 1)))] if ordered else None
        durations = []
        for incident in self.incidents:
            if incident["resolved_at_tick"] is not None:
                durations.append(incident["resolved_at_tick"] - incident["detected_at_tick"])
        return {
            "ticks": self.tick,
            "mean_latency_ms": None if not latencies else sum(latencies) / len(latencies),
            "p95_latency_ms": p95,
            "failed_requests": self.total_failed,
            "successful_requests": self.total_success,
            "sla_violation_ticks": self.sla_violation_ticks,
            "mean_recovery_ticks": None if not durations else sum(durations) / len(durations),
            "estimated_cost": self.cost_total,
            "scaling_actions": sum(1 for item in self.actions if item["action"] in ("SCALE_UP", "SCALE_DOWN") and item.get("applied")),
            "restart_actions": sum(1 for item in self.actions if item["action"] in ("RESTART_SERVER", "REPLACE_SERVER") and item.get("outcome") not in ("rejected", "no_action")),
            "mean_cpu": None if not self.cpu_history else sum(self.cpu_history) / len(self.cpu_history),
            "final_replicas": len(self.servers),
            "resolved_incidents": sum(1 for item in self.incidents if item["status"] == "resolved"),
            "open_incidents": sum(1 for item in self.incidents if item["status"] == "open"),
            "exhausted_incidents": sum(1 for item in self.incidents if item["status"] == "unresolved"),
            "active_incidents": sum(1 for item in self.incidents if item["status"] in ("open", "unresolved")),
            "unresolved_incidents": sum(1 for item in self.incidents if item["status"] in ("open", "unresolved")),
            "arrived_requests": self.total_arrivals,
            "queued_requests": sum(server.queue_length for server in self.servers),
            "request_conservation_error": self.total_arrivals - self.total_success - self.total_failed - sum(server.queue_length for server in self.servers),
        }

    def _decay_faults_and_apply(self) -> None:
        for server in self.servers:
            server.cpu_fault_extra = 0.0
        self.workload.fault_multiplier = 1.0
        still = []
        for fault in self.pending_faults:
            if fault.remaining <= 0:
                continue
            self._apply_fault(fault)
            fault.remaining -= 1
            if fault.remaining > 0:
                still.append(fault)
            elif fault.kind == "memory_pressure" and fault.server_id:
                server = self.get(fault.server_id)
                if server is not None:
                    server.leak_per_tick = 0.0
        self.pending_faults = still

    def _apply_fault(self, fault: Fault) -> None:
        if fault.kind == "traffic_spike":
            self.workload.fault_multiplier = fault.magnitude
            return
        if fault.kind == "cpu_spike":
            server = self.get(fault.server_id) if fault.server_id else self.servers[0]
            if server is None:
                return
            if server.status not in (Status.OFFLINE, Status.RESTARTING):
                server.cpu_fault_extra = fault.magnitude
            return
        if fault.kind == "memory_pressure":
            server = self.get(fault.server_id) if fault.server_id else self.servers[0]
            if server is None:
                return
            server.leak_per_tick = fault.magnitude
            server.leak_recoverable = fault.recoverable
            return
        if fault.kind == "server_crash":
            server = self.get(fault.server_id) if fault.server_id else self.servers[0]
            if server is None:
                return
            self._crash(server)
            fault.remaining = 1
            return
        if fault.kind == "recovery_failure":
            server = self.get(fault.server_id) if fault.server_id else self.servers[0]
            if server is None:
                return
            server.fail_restarts_remaining = max(server.fail_restarts_remaining, int(fault.magnitude))
            fault.remaining = 1
            return

    def _crash(self, server) -> None:
        self.discard_queue(server)
        server.status = Status.OFFLINE
        server.health_ok = False
        server.cpu_utilization = 0.0
        server.latency_ms = 0.0
        server.drain = False

    def _advance_lifecycle(self) -> None:
        for server in self.servers:
            if server.drain and server.drain_remaining > 0:
                server.drain_remaining -= 1
                if server.drain_remaining <= 0:
                    server.drain = False
            if server.status == Status.RESTARTING:
                server.startup_remaining -= 1
                server.health_ok = False
                if server.startup_remaining <= 0:
                    server.status = Status.RECOVERING
                    server.recover_remaining = self.config.recover_ticks
                    server.health_ok = True
                    server.cpu_utilization = 15.0
                    if server.leak_per_tick == 0:
                        server.memory_utilization = 32.0
            elif server.status == Status.RECOVERING:
                server.recover_remaining -= 1
                if server.recover_remaining <= 0:
                    server.status = Status.HEALTHY

    def _open_incidents(self, dropped: int) -> None:
        for server in self.servers:
            if server.status == Status.OFFLINE:
                self._ensure_incident(server.id, "server_crash", "critical")
            elif server.status == Status.UNHEALTHY:
                self._ensure_incident(server.id, "health_check", "high")
            elif server.memory_utilization >= 90 or server.memory_pressure_ticks >= self.config.sustain_ticks:
                self._ensure_incident(server.id, "memory_pressure", "high")
            elif server.overloaded_ticks >= self.config.sustain_ticks or server.cpu_pressure_ticks >= self.config.sustain_ticks:
                self._ensure_incident(server.id, "overload", "medium")
        if dropped > 0 and not any(server.accepts_traffic() for server in self.servers):
            self._ensure_incident("cluster", "no_capacity", "critical")

    def _ensure_incident(self, server_id: str, incident_type: str, severity: str) -> None:
        for incident in self.incidents:
            if incident["server_id"] == server_id and incident["incident_type"] == incident_type and incident["status"] in (
                "open",
                "unresolved",
            ):
                return
        self.incidents.append(
            {
                "id": f"inc-{self.next_incident}",
                "server_id": server_id,
                "original_server_id": server_id,
                "incident_type": incident_type,
                "severity": severity,
                "status": "open",
                "detected_at_tick": self.tick,
                "resolved_at_tick": None,
                "recovery_action": None,
                "recovery_status": "pending",
                "events": [
                    {
                        "tick": self.tick,
                        "type": "detected",
                        "detail": f"{incident_type} on {server_id}. Health check failed."
                        if incident_type in ("server_crash", "health_check")
                        else f"{incident_type} on {server_id}.",
                    }
                ],
            }
        )
        self.next_incident += 1

    def _resolve_incidents(self) -> None:
        healthy_ids = {
            server.id
            for server in self.servers
            if server.health_ok and server.status in (Status.HEALTHY, Status.DEGRADED, Status.RECOVERING)
        }
        for incident in self.incidents:
            if incident["status"] != "open":
                continue
            if incident["server_id"] == "cluster" and incident["incident_type"] == "no_capacity":
                if sum(server.accepts_traffic() for server in self.servers) >= self.config.min_serving_replicas:
                    incident["status"] = "resolved"
                    incident["resolved_at_tick"] = self.tick
                    incident["recovery_status"] = "succeeded"
                    incident["events"].append({"tick": self.tick, "type": "resolved", "detail": "Serving capacity restored."})
                continue
            server = self.get(incident["server_id"])
            healthy = server is not None and server.health_ok and server.status in (Status.HEALTHY, Status.DEGRADED)
            if healthy and incident["incident_type"] == "memory_pressure":
                healthy = server.memory_utilization < self.config.mem_scale_up
            if healthy and incident["incident_type"] == "overload":
                healthy = server.cpu_utilization < self.config.cpu_scale_up and server.queue_length < server.request_capacity
            if incident["server_id"] in healthy_ids and healthy and incident["recovery_status"] != "failed":
                incident["status"] = "resolved"
                incident["resolved_at_tick"] = self.tick
                incident["recovery_status"] = "succeeded"
                incident["events"].append({"tick": self.tick, "type": "resolved", "detail": "Health check passed."})

    def retire_incidents(self, server_id: str) -> None:
        """A safely decommissioned server cannot leave an orphaned alert."""
        for incident in self.incidents:
            if incident["server_id"] == server_id and incident["status"] in ("open", "unresolved"):
                incident["status"] = "resolved"
                incident["resolved_at_tick"] = self.tick
                incident["recovery_status"] = "decommissioned"
                incident["events"].append({"tick": self.tick, "type": "resolved", "detail": "Server safely decommissioned; queued work transferred or accounted as failed."})

    def _attach_action_to_incident(self, record: dict) -> None:
        if record["action"] == "NO_ACTION":
            return
        server_id = record.get("server_id")
        for incident in reversed(self.incidents):
            if incident["status"] not in ("open", "unresolved"):
                continue
            same_server = server_id and incident["server_id"] in (server_id, incident["original_server_id"])
            cluster_action = record["action"] in ("SCALE_UP", "SCALE_DOWN", "ROLLBACK")
            if server_id and not same_server and not cluster_action:
                continue
            incident["recovery_action"] = record["action"]
            incident["recovery_status"] = record["outcome"]
            incident["events"].append(
                {
                    "tick": self.tick,
                    "type": "action",
                    "detail": f"{record['action']} -> {record['outcome']}. {record['detail']}",
                }
            )
            break

    def _retarget_incident(self, old_id: str, new_id: str) -> None:
        for incident in self.incidents:
            if incident["server_id"] == old_id and incident["status"] in ("open", "unresolved"):
                incident["server_id"] = new_id
                incident["events"].append(
                    {"tick": self.tick, "type": "replaced", "detail": f"{old_id} replaced by {new_id}."}
                )

    def _predict(self) -> tuple[dict, dict]:
        history = [
            {
                "tick": row["tick"],
                "cpu": row["cpu"],
                "memory": row["memory"],
                "queue": row["queue"],
                "latency": row["latency_ms"] or 0.0,
                "arrivals": row["arrivals"] or 0,
                "replicas": row["replicas"],
            }
            for row in self.history
        ]
        servers = [server.snapshot() for server in self.servers]
        try:
            forecast = self.predictor.forecast(history)
        except Exception as exc:  # inference must not take the simulator down
            forecast = {"cpu": None, "available": False, "source": "error", "model_name": None, "note": str(exc)}
        try:
            anomaly = self.predictor.anomaly(servers, history)
        except Exception as exc:
            anomaly = {"scores": {}, "flags": {}, "source": "error", "note": str(exc)}
        self.last_forecast = forecast
        # Metadata describes the actual feature window, even for unavailable
        # forecasts. A model horizon incompatible with the clock is rejected.
        model_horizon = forecast.get("horizon_seconds")
        if forecast.get("available") and model_horizon not in (None, self.config.tick_seconds):
            forecast = dict(forecast, cpu=None, available=False, source="incompatible_horizon",
                            note="Simulator model must forecast exactly one simulation tick.")
        forecast.update({
            "input_tick": history[-1]["tick"] if history else None,
            "target_tick": self.tick + 1,
            "input_time_seconds": self.tick * self.config.tick_seconds,
            "target_time_seconds": (self.tick + 1) * self.config.tick_seconds,
            "horizon_seconds": self.config.tick_seconds,
        })
        self.last_forecast = forecast
        self.last_anomaly = anomaly
        return forecast, anomaly

    def _observation(self, arrivals: int, forecast: dict, anomaly: dict) -> Observation:
        live = [server for server in self.servers if server.status not in (Status.OFFLINE, Status.RESTARTING)]
        cluster_cpu = sum(server.cpu_utilization for server in live) / len(live) if live else 0.0
        cluster_mem = sum(server.memory_utilization for server in live) / len(live) if live else 0.0
        accepting = [server for server in self.servers if server.accepts_traffic()]
        success = sum(server.tick_success for server in self.servers)
        if success:
            latency = sum(server.latency_ms * server.tick_success for server in self.servers) / success
        else:
            latency = 0.0
        limits = self.config.constraint_dict()
        return Observation(
            tick=self.tick,
            servers=list(self.servers),
            cluster_cpu=cluster_cpu,
            cluster_memory=cluster_mem,
            mean_queue=sum(server.queue_length for server in self.servers) / max(1, len(self.servers)),
            mean_latency=latency,
            arrivals=arrivals,
            n_replicas=len(self.servers),
            n_accepting=len(accepting),
            forecast_cpu=forecast.get("cpu"),
            forecast_source=str(forecast.get("source") or "none"),
            forecast_available=bool(forecast.get("available")) and forecast.get("cpu") is not None,
            anomaly_by_server=dict(anomaly.get("scores") or {}),
            anomaly_flag_by_server=dict(anomaly.get("flags") or {}),
            cpu_history=list(self.cpu_history) + [cluster_cpu],
            mem_history=list(self.mem_history) + [cluster_mem],
            last_scale_action=self.last_scale_action,
            scale_cooldown_until=self.scale_cooldown_until,
            constraints=limits,
            last_scaled_server_id=self.last_scaled_server_id,
        )


def _distribute(total: int, servers: list) -> dict[str, int]:
    if total <= 0 or not servers:
        return {}
    weights = [server.weight() for server in servers]
    weight_sum = sum(weights)
    raw = [total * weight / weight_sum for weight in weights]
    floors = [int(value) for value in raw]
    remainder = total - sum(floors)
    order = sorted(range(len(servers)), key=lambda index: (raw[index] - floors[index], -index), reverse=True)
    for index in range(remainder):
        floors[order[index]] += 1
    return {servers[index].id: floors[index] for index in range(len(servers))}


@dataclass
class SimConfig:
    tick_seconds: float = 5.0
    startup_ticks: int = 3
    recover_ticks: int = 2
    base_arrivals: float = 54.0
    request_capacity: float = 40.0
    max_queue_factor: float = 4.0
    min_replicas: int = 2
    max_replicas: int = 8
    initial_servers: int = 3
    cpu_scale_up: float = 75.0
    cpu_scale_down: float = 35.0
    mem_scale_up: float = 80.0
    sustain_ticks: int = 3
    scale_cooldown: int = 4
    max_restarts: int = 2
    sla_latency_ms: float = 80.0
    cost_per_server_tick: float = 4.0
    cost_budget_per_tick: float = 32.0
    min_serving_replicas: int = 1
    capacity_headroom: float = 0.15
    base_service_ms: float = 25.0
    sla_cpu_threshold: float = 78.0
    sla_cpu_weight: float = 5.0
    sla_cpu_critical: float = 90.0
    sla_cpu_critical_weight: float = 8.0
    scale_up_penalty: float = 3.0
    scale_down_penalty: float = 2.0
    restart_penalty: float = 6.0
    replace_penalty: float = 9.0
    reroute_penalty: float = 3.0
    restart_disruption: float = 8.0
    replace_disruption: float = 12.0
    reroute_disruption: float = 4.0
    offline_no_action_penalty: float = 40.0
    recover_offline_bonus: float = 28.0
    anomaly_action_bonus: float = 7.0
    recent_restart_memory_penalty: float = 22.0
    latency_weight: float = 0.12
    queue_weight: float = 0.15
    scale_up_startup_credit: float = 0.35

    def validate(self) -> None:
        """Validate a complete candidate before a live settings commit."""
        if not 1 <= self.min_replicas <= self.initial_servers <= self.max_replicas:
            raise ValueError("Replica bounds must satisfy 1 <= minimum <= initial <= maximum.")
        if not 1 <= self.min_serving_replicas <= self.min_replicas:
            raise ValueError("Minimum serving replicas must be between 1 and minimum replicas.")
        if not 0 <= self.capacity_headroom < 1:
            raise ValueError("Capacity headroom must be a fraction from 0 (inclusive) to 1 (exclusive).")
        if not 0 <= self.cpu_scale_down < self.cpu_scale_up <= 100 or not 0 < self.mem_scale_up <= 100:
            raise ValueError("Resource thresholds must be ordered and within 0 to 100 percent.")
        if self.cost_per_server_tick < 0 or self.cost_budget_per_tick < 0:
            raise ValueError("Cost and recurring budget cannot be negative.")
        if self.initial_servers * self.cost_per_server_tick > self.cost_budget_per_tick:
            raise ValueError("Initial replicas exceed the per-tick cost budget.")
        if any(value <= 0 for value in (self.tick_seconds, self.request_capacity, self.max_queue_factor, self.sla_latency_ms, self.base_service_ms)):
            raise ValueError("Clock, capacity, queue bound, and latency values must be positive.")
        if any(value < 1 for value in (self.startup_ticks, self.recover_ticks, self.sustain_ticks, self.max_restarts)):
            raise ValueError("Lifecycle durations, sustain ticks, and restart limit must be positive.")
        if self.scale_cooldown < 0 or self.base_arrivals < 0:
            raise ValueError("Cooldown and arrivals cannot be negative.")

    def constraint_dict(self) -> dict:
        return {
            "min_replicas": self.min_replicas,
            "max_replicas": self.max_replicas,
            "max_restarts": self.max_restarts,
            "cpu_scale_up": self.cpu_scale_up,
            "cpu_scale_down": self.cpu_scale_down,
            "mem_scale_up": self.mem_scale_up,
            "sustain_ticks": self.sustain_ticks,
            "sla_latency_ms": self.sla_latency_ms,
            "cost_per_server_tick": self.cost_per_server_tick,
            "cost_budget_per_tick": self.cost_budget_per_tick,
            "min_serving_replicas": self.min_serving_replicas,
            "capacity_headroom": self.capacity_headroom,
            "request_capacity": self.request_capacity,
            "startup_ticks": self.startup_ticks,
            "scale_cooldown": self.scale_cooldown,
            "sla_cpu_threshold": self.sla_cpu_threshold,
            "sla_cpu_weight": self.sla_cpu_weight,
            "sla_cpu_critical": self.sla_cpu_critical,
            "sla_cpu_critical_weight": self.sla_cpu_critical_weight,
            "scale_up_penalty": self.scale_up_penalty,
            "scale_down_penalty": self.scale_down_penalty,
            "restart_penalty": self.restart_penalty,
            "replace_penalty": self.replace_penalty,
            "reroute_penalty": self.reroute_penalty,
            "restart_disruption": self.restart_disruption,
            "replace_disruption": self.replace_disruption,
            "reroute_disruption": self.reroute_disruption,
            "offline_no_action_penalty": self.offline_no_action_penalty,
            "recover_offline_bonus": self.recover_offline_bonus,
            "anomaly_action_bonus": self.anomaly_action_bonus,
            "recent_restart_memory_penalty": self.recent_restart_memory_penalty,
            "latency_weight": self.latency_weight,
            "queue_weight": self.queue_weight,
            "scale_up_startup_credit": self.scale_up_startup_credit,
        }


def default_config(path: str | Path | None = None) -> SimConfig:
    """Load checked project YAML; reject unknown keys instead of ignoring typos."""
    settings_path = Path(path) if path else Path(__file__).resolve().parents[3] / "config" / "settings.yaml"
    if not settings_path.exists():
        if path is not None:
            raise FileNotFoundError(settings_path)
        return SimConfig()
    content = yaml.safe_load(settings_path.read_text(encoding="utf-8")) or {}
    aliases = {
        "base_arrivals_per_tick": "base_arrivals",
        "server_request_capacity": "request_capacity",
        "cpu_scale_up_threshold": "cpu_scale_up",
        "cpu_scale_down_threshold": "cpu_scale_down",
        "memory_scale_up_threshold": "mem_scale_up",
        "scale_cooldown_ticks": "scale_cooldown",
        "max_restarts_per_server": "max_restarts",
    }
    allowed = {field.name for field in fields(SimConfig)}
    values = {}
    for section in ("simulation", "objective"):
        for key, value in (content.get(section) or {}).items():
            if key in ("seed", "playback_speed"):
                continue  # Session settings, not physics/controller constraints.
            name = aliases.get(key, key)
            if name not in allowed:
                raise ValueError(f"Unknown {section} setting: {key}")
            values[name] = value
    config = SimConfig(**values)
    config.validate()
    return config


