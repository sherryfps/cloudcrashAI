"""Deterministic request arrivals. The schedule is visible only to the workload, not the controller."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np


class Workload:
    def __init__(self, seed: int, base_arrivals: float):
        self.base_arrivals = float(base_arrivals)
        self.user_multiplier = 1.0
        self.fault_multiplier = 1.0
        self.schedule: Callable[[int], float] | None = None
        self.rng = np.random.default_rng(seed)

    @property
    def multiplier(self) -> float:
        return self.user_multiplier

    @multiplier.setter
    def multiplier(self, value: float) -> None:
        self.user_multiplier = float(value)

    def reset(self, seed: int) -> None:
        self.user_multiplier = 1.0
        self.fault_multiplier = 1.0
        self.schedule = None
        self.rng = np.random.default_rng(seed)

    def sample(self, tick: int) -> int:
        factor = self.user_multiplier * self.fault_multiplier
        if self.schedule is not None:
            factor *= float(self.schedule(tick))
        lam = max(0.0, self.base_arrivals * factor)
        return int(self.rng.poisson(lam))
