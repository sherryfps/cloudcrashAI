"""Apply a controller decision to simulator state. Failed restarts stay failed."""

from __future__ import annotations

from .server import Status, make_server
from .constraints import removal_guard


def apply_decision(engine, decision) -> dict:
    action = decision.action
    if action == "NO_ACTION":
        return _result(False, "no_action", "No state change.", decision)
    if action == "SCALE_UP":
        return _scale_up(engine, decision)
    if action == "SCALE_DOWN":
        return _scale_down(engine, decision)
    if action == "ROLLBACK":
        return _rollback(engine, decision)
    if action == "RESTART_SERVER":
        return _restart(engine, decision)
    if action == "REPLACE_SERVER":
        return _replace(engine, decision)
    if action == "REROUTE_TRAFFIC":
        return _reroute(engine, decision)
    return _result(False, "rejected", f"Unknown action {action}.", decision)


def _result(applied: bool, outcome: str, detail: str, decision, server_id: str | None = None) -> dict:
    return {
        "applied": applied,
        "outcome": outcome,
        "detail": detail,
        "action": decision.action,
        "server_id": server_id if server_id is not None else decision.server_id,
        "used_ml": decision.used_ml,
        "controller": decision.controller,
        "tick": engine_tick(decision),
    }


def engine_tick(decision) -> int | None:
    return None


def _scale_up(engine, decision) -> dict:
    if engine.tick < engine.scale_cooldown_until:
        return _result(False, "rejected", "Scaling cooldown is active.", decision)
    if len(engine.servers) >= engine.config.max_replicas:
        return _result(False, "rejected", "Maximum replicas reached.", decision)
    if (len(engine.servers) + 1) * engine.config.cost_per_server_tick > engine.config.cost_budget_per_tick:
        return _result(False, "rejected", "Per-tick cost budget would be exceeded.", decision)
    engine.next_index += 1
    server = make_server(engine.next_index, engine.config, engine.tick, Status.RESTARTING)
    engine.servers.append(server)
    engine.scale_cooldown_until = engine.tick + engine.config.scale_cooldown
    engine.last_scale_action = "SCALE_UP"
    engine.last_scaled_server_id = server.id
    return _result(True, "started", f"{server.id} is starting.", decision, server.id)


def _scale_down(engine, decision) -> dict:
    if engine.tick < engine.scale_cooldown_until:
        return _result(False, "rejected", "Scaling cooldown is active.", decision)
    if len(engine.servers) <= engine.config.min_replicas:
        return _result(False, "rejected", "Minimum replicas reached.", decision)
    if decision.server_id and engine.get(decision.server_id) is None:
        return _result(False, "rejected", "Selected server does not exist.", decision)
    target = _pick_scale_down_target(engine, decision.server_id)
    if target is None:
        return _result(False, "rejected", "No server can be removed.", decision)
    safe, reason = _can_disrupt(engine, target, decision)
    if not safe:
        return _result(False, "rejected", reason, decision, target.id)
    moved, lost = engine.transfer_queue(target)
    engine.servers = [server for server in engine.servers if server.id != target.id]
    engine.retire_incidents(target.id)
    engine.scale_cooldown_until = engine.tick + engine.config.scale_cooldown
    engine.last_scale_action = "SCALE_DOWN"
    return _result(True, "removed", f"{target.id} was removed; rerouted {moved}, failed {lost} queued requests.", decision, target.id)


def _rollback(engine, decision) -> dict:
    if engine.tick < engine.scale_cooldown_until:
        return _result(False, "rejected", "Scaling cooldown is active.", decision)
    if engine.last_scale_action != "SCALE_UP" or not engine.last_scaled_server_id:
        return _result(False, "rejected", "There is no scale-up to roll back.", decision)
    if len(engine.servers) <= engine.config.min_replicas:
        return _result(False, "rejected", "Rollback would pass the minimum replica count.", decision)
    target_id = engine.last_scaled_server_id
    target = engine.get(target_id)
    if target is None:
        return _result(False, "rejected", "The scaled server is already gone.", decision)
    safe, reason = _can_disrupt(engine, target, decision)
    if not safe:
        return _result(False, "rejected", reason, decision, target.id)
    engine.transfer_queue(target)
    engine.servers = [server for server in engine.servers if server.id != target_id]
    engine.retire_incidents(target_id)
    engine.last_scale_action = "ROLLBACK"
    engine.scale_cooldown_until = engine.tick + engine.config.scale_cooldown
    return _result(True, "rolled_back", f"Removed {target_id}.", decision, target_id)


def _restart(engine, decision) -> dict:
    server = engine.get(decision.server_id) if decision.server_id else None
    if server is None and not decision.server_id:
        server = _first_down(engine)
    if server is None:
        return _result(False, "rejected", "No server was selected to restart.", decision)
    if server.recovery_exhausted:
        return _result(False, "rejected", f"Recovery for {server.id} is exhausted.", decision, server.id)
    if server.restart_count >= engine.config.max_restarts:
        return _result(False, "rejected", "Maximum restart attempts reached; replacement is required.", decision, server.id)
    if server.status in (Status.RESTARTING, Status.RECOVERING):
        return _result(False, "rejected", "Server recovery is already in progress.", decision, server.id)
    if engine.tick - server.last_restart_tick < engine.config.scale_cooldown:
        return _result(False, "rejected", "Server recovery cooldown is active.", decision, server.id)
    safe, reason = _can_disrupt(engine, server, decision)
    if not safe:
        return _result(False, "rejected", reason, decision, server.id)
    return _perform_restart(engine, server, decision)


def _perform_restart(engine, server, decision) -> dict:
    server.restart_count += 1
    server.last_restart_tick = engine.tick
    server.drain = False
    server.drain_remaining = 0
    engine.transfer_queue(server)
    if server.fail_restarts_remaining > 0:
        server.fail_restarts_remaining -= 1
        server.status = Status.UNHEALTHY
        server.health_ok = False
        server.cpu_utilization = 0.0
        if server.restart_count >= engine.config.max_restarts:
            server.recovery_exhausted = True
            _mark_incident_unresolved(engine, server.id, "Restart retries were exhausted.")
            fallback = _fallback_replace(engine, server, decision)
            if fallback is not None:
                return fallback
        return _result(False, "failed", f"Restart of {server.id} failed the health check.", decision, server.id)
    server.status = Status.RESTARTING
    server.startup_remaining = engine.config.startup_ticks
    server.health_ok = False
    server.cpu_utilization = 0.0
    server.cpu_fault_extra = 0.0
    if server.leak_recoverable:
        server.memory_leak = 0.0
        server.leak_per_tick = 0.0
        engine.clear_recoverable_memory_fault(server.id)
    return _result(True, "started", f"Restart of {server.id} started.", decision, server.id)


def _replace(engine, decision) -> dict:
    server = engine.get(decision.server_id) if decision.server_id else _first_down(engine)
    if server is None:
        return _result(False, "rejected", "No server was selected to replace.", decision)
    if server.recovery_exhausted:
        return _result(False, "rejected", f"Recovery for {server.id} is exhausted.", decision, server.id)
    if server.status in (Status.RESTARTING, Status.RECOVERING):
        return _result(False, "rejected", "Server recovery is already in progress.", decision, server.id)
    safe, reason = _can_disrupt(engine, server, decision)
    if not safe:
        return _result(False, "rejected", reason, decision, server.id)
    return _perform_replace(engine, server, decision, fallback=False)


def _perform_replace(engine, server, decision, fallback: bool) -> dict:
    engine.transfer_queue(server)
    failed = server.fail_restarts_remaining > 0
    if failed:
        server.fail_restarts_remaining -= 1
    old_id = server.id
    engine.next_index += 1
    replacement = make_server(engine.next_index, engine.config, engine.tick, Status.RESTARTING)
    if failed:
        replacement.status = Status.UNHEALTHY
        replacement.health_ok = False
        replacement.startup_remaining = 0
        replacement.fail_restarts_remaining = server.fail_restarts_remaining
        replacement.recovery_exhausted = True
    engine.servers = [item for item in engine.servers if item.id != old_id] + [replacement]
    engine._retarget_incident(old_id, replacement.id)
    if failed:
        _mark_incident_unresolved(engine, replacement.id, f"Replacement of {old_id} failed.")
        return _result(False, "failed", f"Replacement {replacement.id} failed its health check.", decision, replacement.id)
    detail = f"Replaced {old_id} with {replacement.id}."
    if fallback:
        detail = "Fallback replacement. " + detail
    return _result(True, "started", detail, decision, replacement.id)


def _fallback_replace(engine, server, decision) -> dict | None:
    if server.fail_restarts_remaining <= 0:
        return None
    return _perform_replace(engine, server, decision, fallback=True)


def _reroute(engine, decision) -> dict:
    server = engine.get(decision.server_id) if decision.server_id else None
    if server is None or not server.accepts_traffic():
        return _result(False, "rejected", "No accepting server was selected to drain.", decision)
    safe, reason = _can_disrupt(engine, server, decision)
    if not safe:
        return _result(False, "rejected", reason, decision, server.id)
    engine.transfer_queue(server)
    server.drain = True
    server.drain_remaining = 4
    return _result(True, "draining", f"Traffic is diverted from {server.id}.", decision, server.id)


def _pick_scale_down_target(engine, preferred: str | None):
    if preferred:
        server = engine.get(preferred)
        if server is not None and server.accepts_traffic():
            return server
    accepting = [server for server in engine.servers if server.accepts_traffic()]
    if not accepting:
        return None
    return min(accepting, key=lambda server: (server.cpu_utilization, server.id))


def _can_disrupt(engine, server, decision) -> tuple[bool, str]:
    from .controllers import _view

    arrivals = engine.history[-1]["arrivals"] if engine.history else engine.config.base_arrivals
    return removal_guard([_view(item) for item in engine.servers], server.id,
                         engine.config.constraint_dict(), arrivals,
                         engine.last_forecast.get("cpu") if decision.used_ml and engine.last_forecast.get("available") else None)


def _first_down(engine):
    for server in engine.servers:
        if server.status in (Status.OFFLINE, Status.UNHEALTHY) and not server.recovery_exhausted:
            return server
    return None


def _mark_incident_unresolved(engine, server_id: str, detail: str) -> None:
    for incident in engine.incidents:
        if incident["server_id"] == server_id and incident["status"] == "open":
            incident["status"] = "unresolved"
            incident["recovery_status"] = "failed"
            incident["events"].append({"tick": engine.tick, "type": "recovery_failed", "detail": detail})
