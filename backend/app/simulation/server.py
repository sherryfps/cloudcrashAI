"""Simulated application server. Utilization is derived from the queue, not sampled independently."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math


class Status(str, Enum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    OVERLOADED = "OVERLOADED"
    UNHEALTHY = "UNHEALTHY"
    RESTARTING = "RESTARTING"
    OFFLINE = "OFFLINE"
    RECOVERING = "RECOVERING"


ACCEPTING = {Status.HEALTHY, Status.DEGRADED, Status.OVERLOADED, Status.RECOVERING}


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


@dataclass
class Server:
    id: str
    name: str
    status: Status = Status.HEALTHY
    cpu_capacity_mhz: float = 2600.0
    memory_capacity_mb: float = 4096.0
    cpu_utilization: float = 0.0
    memory_utilization: float = 32.0
    request_capacity: float = 40.0
    current_load: int = 0
    queue_length: int = 0
    latency_ms: float = 25.0
    failed_requests: int = 0
    successful_requests: int = 0
    uptime_ticks: int = 0
    restart_count: int = 0
    health_ok: bool = True
    startup_remaining: int = 0
    recover_remaining: int = 0
    cpu_fault_extra: float = 0.0
    memory_leak: float = 0.0
    leak_per_tick: float = 0.0
    leak_recoverable: bool = True
    fail_restarts_remaining: int = 0
    overloaded_ticks: int = 0
    cpu_pressure_ticks: int = 0
    memory_pressure_ticks: int = 0
    tick_failed: int = 0
    tick_success: int = 0
    created_tick: int = 0
    last_restart_tick: int = -10_000
    drain: bool = False
    drain_remaining: int = 0
    recovery_exhausted: bool = False
    cpu_cores: int = 2

    def accepts_traffic(self) -> bool:
        return (
            self.health_ok
            and self.status in ACCEPTING
            and not self.drain
            and self.startup_remaining <= 0
        )

    def weight(self) -> float:
        return max(1.0, self.effective_capacity() - self.queue_length)

    def memory_capacity_factor(self, config=None, demand_cpu: float | None = None) -> float:
        """Paging above 75% memory reduces throughput to 10% at exhaustion.

        This is a simulation assumption, not a fitted VM-trace relationship.
        Leaked memory survives an unsuccessful/non-recoverable restart.
        """
        memory = max(self.memory_utilization, 32.0 + 0.2 * (demand_cpu or 0.0) + self.memory_leak)
        pressure = clamp((memory - 75.0) / 25.0, 0.0, 1.0)
        return max(0.1, 1.0 - 0.9 * pressure)

    def effective_capacity(self) -> float:
        capacity = self.request_capacity * (1.0 - clamp(self.cpu_fault_extra, 0, 90) / 100.0)
        capacity *= self.memory_capacity_factor()
        if self.status == Status.RECOVERING:
            capacity *= 0.7
        return max(0.0, capacity)

    def process(self, assigned: int, config) -> None:
        """Advance one tick. CPU, memory, and latency all come from this same step."""
        self.current_load = int(assigned)
        self.tick_failed = 0
        self.tick_success = 0
        running = self.status not in (Status.OFFLINE, Status.RESTARTING, Status.UNHEALTHY)
        if running:
            self.uptime_ticks += 1

        if not running:
            self.cpu_pressure_ticks = 0
            self.memory_pressure_ticks = 0
            lost = int(assigned) + self.queue_length
            self.tick_failed += lost
            self.failed_requests += lost
            self.queue_length = 0
            self.cpu_utilization = 0.0
            self.latency_ms = 0.0
            self.health_ok = False
            if self.status == Status.UNHEALTHY:
                self.memory_leak += self.leak_per_tick
                self.memory_utilization = clamp(self.memory_utilization + self.leak_per_tick, 0, 100)
            return

        self.memory_leak += self.leak_per_tick
        nominal = max(1.0, self.request_capacity)
        fault = clamp(self.cpu_fault_extra, 0, 90)
        demand_cpu = min(100.0, 100.0 * (self.queue_length + int(assigned)) / nominal + fault)
        memory_factor = self.memory_capacity_factor(demand_cpu=demand_cpu)
        effective = nominal * (1.0 - fault / 100.0) * memory_factor
        if self.status == Status.RECOVERING:
            effective *= 0.7
        self.queue_length += int(assigned)
        processed = int(min(self.queue_length, math.floor(effective)))
        self.queue_length -= processed
        max_queue = int(nominal * config.max_queue_factor)
        overflow = max(0, self.queue_length - max_queue)
        if overflow:
            self.queue_length -= overflow
            self.tick_failed += overflow
            self.failed_requests += overflow
        self.tick_success += processed
        self.successful_requests += processed
        self.cpu_utilization = clamp(100.0 * (processed / nominal) + fault + 25.0 * (1.0 - memory_factor), 0, 100)
        self.memory_utilization = clamp(32.0 + 0.2 * self.cpu_utilization + self.memory_leak, 0, 100)
        self.cpu_pressure_ticks = self.cpu_pressure_ticks + 1 if self.cpu_utilization >= config.cpu_scale_up else 0
        self.memory_pressure_ticks = self.memory_pressure_ticks + 1 if self.memory_utilization >= config.mem_scale_up else 0
        service = config.base_service_ms
        self.latency_ms = service / memory_factor + service * (self.queue_length / nominal)
        self._derive_status(nominal)

    def _derive_status(self, nominal: float) -> None:
        if self.status in (Status.OFFLINE, Status.RESTARTING, Status.UNHEALTHY):
            return
        hot = (
            self.cpu_utilization >= 85
            or self.memory_utilization >= 90
            or self.queue_length >= nominal
        )
        warm = self.cpu_utilization >= 70 or self.memory_utilization >= 75
        if hot:
            self.overloaded_ticks += 1
            if self.status != Status.RECOVERING:
                self.status = Status.OVERLOADED
        elif warm:
            self.overloaded_ticks = 0
            if self.status != Status.RECOVERING:
                self.status = Status.DEGRADED
        else:
            self.overloaded_ticks = 0
            if self.status != Status.RECOVERING:
                self.status = Status.HEALTHY

    def snapshot(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "status": self.status.value,
            "cpu_capacity_mhz": self.cpu_capacity_mhz,
            "memory_capacity_mb": self.memory_capacity_mb,
            "cpu_utilization": round(self.cpu_utilization, 3),
            "memory_utilization": round(self.memory_utilization, 3),
            "request_capacity": self.request_capacity,
            "effective_capacity": round(self.effective_capacity(), 3),
            "current_load": self.current_load,
            "queue_length": self.queue_length,
            "latency_ms": round(self.latency_ms, 3),
            "failed_requests": self.failed_requests,
            "successful_requests": self.successful_requests,
            "uptime_ticks": self.uptime_ticks,
            "restart_count": self.restart_count,
            "health_ok": self.health_ok,
            "drain": self.drain,
            "accepts_traffic": self.accepts_traffic(),
            "recovery_exhausted": self.recovery_exhausted,
            "cpu_pressure_ticks": self.cpu_pressure_ticks,
            "memory_pressure_ticks": self.memory_pressure_ticks,
            "cpu_cores": self.cpu_cores,
        }


def make_server(index: int, config, tick: int = 0, status: Status = Status.HEALTHY) -> Server:
    server = Server(
        id=f"app-{index}",
        name=f"app-{index}",
        status=status,
        request_capacity=config.request_capacity,
        cpu_capacity_mhz=2600.0,
        memory_capacity_mb=4096.0,
        cpu_cores=2,
        created_tick=tick,
        health_ok=status in ACCEPTING,
    )
    if status == Status.RESTARTING:
        server.startup_remaining = config.startup_ticks
        server.health_ok = False
        server.cpu_utilization = 0.0
        server.memory_utilization = 20.0
    return server
