"""SQLite tables for sessions, telemetry, incidents, and experiments."""

from sqlalchemy import Column, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class SimulationSessionRow(Base):
    __tablename__ = "simulation_sessions"
    id = Column(String, primary_key=True)
    controller_type = Column(String, nullable=False)
    simulation_time = Column(Float, nullable=False, default=0)
    seed = Column(Integer, nullable=False)
    status = Column(String, nullable=False)


class ServerRow(Base):
    __tablename__ = "servers"
    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String, ForeignKey("simulation_sessions.id"), nullable=False, index=True)
    server_key = Column(String, nullable=False)
    name = Column(String, nullable=False)
    capacity = Column(Float, nullable=False)
    status = Column(String, nullable=False)
    cpu = Column(Float, nullable=False, default=0)
    memory = Column(Float, nullable=False, default=0)


class TelemetryRow(Base):
    __tablename__ = "telemetry"
    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String, ForeignKey("simulation_sessions.id"), nullable=False, index=True)
    server_id = Column(String, nullable=False, index=True)
    timestamp = Column(Float, nullable=False, index=True)
    cpu = Column(Float)
    memory = Column(Float)
    latency = Column(Float)
    request_rate = Column(Float)


class PredictionRow(Base):
    __tablename__ = "predictions"
    id = Column(Integer, primary_key=True, autoincrement=True)
    server_id = Column(String, nullable=False)
    session_id = Column(String, ForeignKey("simulation_sessions.id"), nullable=False, index=True)
    model_version = Column(String)
    predicted_value = Column(Float)
    forecast_horizon = Column(Float)
    timestamp = Column(Float, nullable=False)


class IncidentRow(Base):
    __tablename__ = "incidents"
    id = Column(String, primary_key=True)
    session_id = Column(String, ForeignKey("simulation_sessions.id"), nullable=False, index=True)
    server_id = Column(String, nullable=False)
    incident_type = Column(String, nullable=False)
    severity = Column(String, nullable=False)
    status = Column(String, nullable=False, index=True)
    detected_at = Column(Float)
    resolved_at = Column(Float)
    detail_json = Column(Text, nullable=False)


class RecoveryActionRow(Base):
    __tablename__ = "recovery_actions"
    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String, ForeignKey("simulation_sessions.id"), nullable=False, index=True)
    incident_id = Column(String)
    action = Column(String, nullable=False)
    executed_at = Column(Float, nullable=False)
    outcome = Column(String, nullable=False)
    detail = Column(Text)


class ExperimentRow(Base):
    __tablename__ = "experiments"
    id = Column(String, primary_key=True)
    scenario = Column(String, nullable=False)
    controller = Column(String, nullable=False)
    metrics = Column(Text, nullable=False)
    timestamp = Column(Float, nullable=False)
    status = Column(String, nullable=False)
