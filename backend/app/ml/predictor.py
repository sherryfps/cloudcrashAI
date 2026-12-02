"""Adapter from saved simulator models to the simulation engine."""

from __future__ import annotations

from app.config import ROOT
from ml.inference.service import ModelStore, forecast_simulator, score_simulator_anomaly


class SimulatorPredictor:
    def __init__(self, store: ModelStore | None = None):
        self.store = store or ModelStore(ROOT)

    def forecast(self, history: list[dict]) -> dict:
        return forecast_simulator(self.store, history)

    def anomaly(self, servers: list[dict], history: list[dict]) -> dict:
        return score_simulator_anomaly(self.store, servers)
