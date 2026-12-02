"""Request bodies validated by Pydantic."""

from pydantic import BaseModel, Field


class CreateSimulation(BaseModel):
    controller: str = "ai"
    seed: int | None = None
    initial_servers: int | None = Field(default=None, ge=1, le=12)
    speed: float | None = Field(default=None, gt=0, le=20)


class SessionRef(BaseModel):
    session_id: str | None = None


class FaultRequest(BaseModel):
    session_id: str | None = None
    server_id: str | None = None
    duration: int = Field(default=12, ge=1, le=200)
    magnitude: float | None = Field(default=None, ge=0, le=1000, allow_inf_nan=False)
    recoverable: bool = False


class ActionRequest(BaseModel):
    session_id: str | None = None
    action: str
    server_id: str | None = None


class WorkloadRequest(BaseModel):
    session_id: str | None = None
    multiplier: float = Field(ge=0, le=20)


class ControllerRequest(BaseModel):
    session_id: str | None = None
    controller: str


class SettingsRequest(BaseModel):
    session_id: str | None = None
    playback_speed: float | None = Field(default=None, gt=0, le=20)
    initial_servers: int | None = Field(default=None, ge=1, le=12)
    min_replicas: int | None = Field(default=None, ge=1, le=12)
    max_replicas: int | None = Field(default=None, ge=1, le=12)
    cpu_scale_up_threshold: float | None = Field(default=None, ge=1, le=100)
    cpu_scale_down_threshold: float | None = Field(default=None, ge=0, le=100)
    memory_scale_up_threshold: float | None = Field(default=None, ge=1, le=100)
    scale_cooldown_ticks: int | None = Field(default=None, ge=0, le=50)
    cost_per_server_tick: float | None = Field(default=None, ge=0, le=100)
    cost_budget_per_tick: float | None = Field(default=None, ge=0, le=1200)
    min_serving_replicas: int | None = Field(default=None, ge=1, le=12)
    capacity_headroom: float | None = Field(default=None, ge=0, lt=1)
    forecast_horizon_steps: int | None = Field(default=None, ge=1, le=12)
    controller: str | None = None


class PredictRequest(BaseModel):
    vm_id: str
    target: str = "cpu"
    limit: int = Field(default=160, ge=10, le=1000)
    horizon_steps: int | None = Field(default=None, ge=1, le=12)


class AnomalyRequest(BaseModel):
    vm_id: str | None = None
    session_id: str | None = None
    limit: int = Field(default=160, ge=10, le=1000)


class ExperimentRequest(BaseModel):
    scenario: str = "traffic_spike"
    seeds: list[int] = Field(default_factory=lambda: [7, 11, 21], min_length=1, max_length=20)
    controllers: list[str] = Field(default_factory=lambda: ["fixed", "threshold", "ai"], min_length=1, max_length=3)
    ticks: int | None = Field(default=None, ge=5, le=200)
