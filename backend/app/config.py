"""Paths and runtime settings."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))


def database_url() -> str:
    return os.environ.get("DATABASE_URL", "sqlite:///" + (ROOT / "backend" / "cloudpilot.db").as_posix())


def api_cors_origins() -> list[str]:
    raw = os.environ.get("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    return [item.strip() for item in raw.split(",") if item.strip()]


def session_defaults() -> dict:
    path = ROOT / "config" / "settings.yaml"
    content = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    simulation = (content or {}).get("simulation") or {}
    seed = int(simulation.get("seed", 42))
    speed = float(simulation.get("playback_speed", 1))
    if not 0 < speed <= 20:
        raise ValueError("Configured playback_speed must be greater than zero and at most 20.")
    return {"seed": seed, "speed": speed}
