"""Shared hard availability checks for automatic and manual actions."""

from __future__ import annotations


def removal_guard(views: list[dict], target_id: str, limits: dict, arrivals: int,
                  forecast_cpu: float | None = None) -> tuple[bool, str]:
    target = next((server for server in views if server["id"] == target_id), None)
    if target is None:
        return False, "Selected server does not exist."
    # Restarting/replacing an already unavailable node does not remove serving
    # capacity and must remain possible during a complete outage.
    if not target["accepts"]:
        return True, "No serving capacity is removed."
    accepting = [server for server in views if server["accepts"]]
    remaining = [server for server in accepting if server["id"] != target_id]
    if len(remaining) < limits["min_serving_replicas"]:
        return False, "Action would violate minimum serving replicas."
    nominal = sum(server.get("request_capacity", limits["request_capacity"]) for server in accepting)
    forecast_demand = max(0.0, forecast_cpu or 0.0) * nominal / 100.0
    # Queued requests must have enough spare throughput to drain in a startup
    # interval. The controller never receives the future workload schedule.
    queued = sum(server.get("queue", 0) for server in views)
    demand = max(float(arrivals), forecast_demand) + queued / max(1, limits.get("startup_ticks", 3))
    capacity = sum(server.get("effective_capacity", server.get("request_capacity", limits["request_capacity"])) for server in remaining)
    usable = capacity * (1.0 - limits["capacity_headroom"])
    if demand > usable + 1e-9:
        return False, f"Insufficient headroom: demand {demand:.1f} exceeds remaining safe capacity {usable:.1f}."
    return True, "Availability and capacity headroom are preserved."
