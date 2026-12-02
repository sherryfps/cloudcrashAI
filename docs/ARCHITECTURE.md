# Architecture

CloudPilot AI is a local loop: measure, forecast, score anomalies, choose an action, apply it, and read the next state. The workspace root is the project root. The dataset stays in `data/` and is not copied into a nested project folder.

```mermaid
flowchart LR
  subgraph ui [Next.js dashboard]
    pages[Eight operations pages]
  end
  subgraph api [FastAPI]
    routes["/api routes and SSE"]
    sessions[Session manager]
  end
  subgraph sim [Simulator]
    engine[SimulationEngine]
    fixed[Fixed controller]
    threshold[Threshold controller]
    ai[AI controller]
  end
  subgraph models [Joblib artifacts]
    vm[VM forecasters and causal resource detector]
    simodel[Simulator forecaster and Isolation Forest]
  end
  pages -->|HTTP and EventSource| routes
  routes --> sessions --> engine
  engine --> ai
  engine --> threshold
  engine --> fixed
  ai --> simodel
  routes -->|dataset predict only| vm
  engine --> sqlite[(SQLite)]
```

The VM artifacts answer `/api/ml/predict`, `/api/ml/detect-anomaly`, and the model pages. The live adapter reads only simulator artifacts from the model store. If a simulator forecast is missing, incompatible with the clock, or cannot be computed, the AI path becomes the labelled threshold fallback.

## Processes

The API is uvicorn on port 8000, importing `app.main:app` with the `backend` directory on the path. Each simulation session has a daemon thread. The thread steps only while status is `running`, then waits `0.45 / speed` seconds. Reads, steps, resets, and settings commits use the same reentrant session lock. SQLite enables foreign keys, WAL, and a busy timeout. The default database is `backend/cloudpilot.db` regardless of working directory, overridden by `DATABASE_URL`. Shutdown signals and joins the worker threads.

The dashboard is Next.js on port 3000. It calls `http://127.0.0.1:8000` directly. Server-Sent Events are not proxied through Next.js rewrites. A module-level promise reuses the session id in `sessionStorage`.

## Data flow for a trace forecast

```mermaid
flowchart TD
  csv["Mapped CSV / JSON / Parquet / XLSX / ZIP"] --> load[Mapped source loader]
  load --> feats[build_supervised_frame]
  feats --> split[Chronological per-entity split and target-boundary purge]
  split --> fit[fit candidates]
  fit --> pick[lowest validation MAE]
  pick --> joblib[resource_forecaster.joblib]
  joblib --> endpoint["POST /api/ml/predict"]
```

## Data flow for one simulator tick

```mermaid
flowchart TD
  clock[Advance tick] --> faults[Decay and apply faults]
  faults --> life[Startup and recover timers]
  life --> arrivals[Poisson arrivals]
  arrivals --> route[Largest-remainder routing]
  route --> proc[Per-server process equations]
  proc --> incidents[Open and resolve incidents]
  incidents --> current[Record current measured telemetry]
  current --> predict[Predict next tick and score anomalies]
  predict --> decide[Controller]
  decide --> apply[apply_decision]
  apply --> snap[Snapshot, SLA, request conservation]
```

## Self-healing states

```mermaid
stateDiagram-v2
  [*] --> HEALTHY
  HEALTHY --> DEGRADED: cpu at least 70 or memory at least 75
  DEGRADED --> OVERLOADED: cpu at least 85 or memory at least 90 or queue full
  OVERLOADED --> DEGRADED: pressure falls
  DEGRADED --> HEALTHY: pressure falls
  HEALTHY --> OFFLINE: crash
  DEGRADED --> OFFLINE: crash
  OVERLOADED --> OFFLINE: crash
  OFFLINE --> RESTARTING: restart accepted
  OFFLINE --> UNHEALTHY: restart fails the health check
  UNHEALTHY --> RESTARTING: retry accepted
  UNHEALTHY --> UNHEALTHY: retries exhausted
  RESTARTING --> RECOVERING: startup timer ends
  RECOVERING --> HEALTHY: recover timer ends
```

## Database

```mermaid
erDiagram
  simulation_sessions ||--o{ servers : has
  simulation_sessions ||--o{ telemetry : has
  simulation_sessions ||--o{ predictions : has
  simulation_sessions ||--o{ incidents : has
  simulation_sessions ||--o{ recovery_actions : has
  simulation_sessions {
    string id
    string controller_type
    float simulation_time
    int seed
    string status
  }
  servers {
    int id
    string session_id
    string server_key
    string status
    float cpu
    float memory
  }
  telemetry {
    int id
    string session_id
    string server_id
    float timestamp
    float cpu
    float memory
    float latency
  }
  incidents {
    string id
    string session_id
    string incident_type
    string status
    float detected_at
    float resolved_at
  }
  experiments {
    string id
    string scenario
    string status
    text metrics
  }
```

The live engine is the authority for the current tick. SQLite keeps a snapshot for sessions, servers, telemetry, predictions, incidents, recovery actions, and experiment summaries. Foreign keys are enabled.

Each arrival is accounted for as successful, failed, or still queued. Recovery transfers waiting work to peer queues; overflow and a crash's lost work are counted as failures. Billing uses replicas present during the completed tick. A controller action changes capacity for the next interval. Shared hard constraints enforce replica bounds, recurring budget, minimum serving replicas, capacity headroom, cooldown, and retry exhaustion for automatic and manual operations.

## Pages and endpoints

Pages: `/`, `/topology`, `/predictions`, `/control`, `/incidents`, `/comparison`, `/models`, `/settings`.

The API is mounted at `/api`. Groups: health and system, datasets, ML, infrastructure, simulation including `GET /api/simulation/stream`, faults, incidents, recovery, and experiments. Interactive schemas are at `http://127.0.0.1:8000/docs`.


The labeled NAB hybrid is an offline benchmark artifact. Its 39-series descriptive cross-validation metrics are exposed by the model dashboard; it is never substituted into VM or simulator inference. Real incident scoring requires independently reviewed labels via scripts/evaluate_incidents.py.
