export type ServerSnapshot = {
  id: string;
  name: string;
  status: string;
  cpu_utilization: number;
  memory_utilization: number;
  queue_length: number;
  latency_ms: number;
  current_load: number;
  request_capacity: number;
  failed_requests: number;
  successful_requests: number;
  health_ok: boolean;
  restart_count: number;
  uptime_ticks: number;
  accepts_traffic: boolean;
};

export type Snapshot = {
  session_id: string;
  snapshot_sequence: number;
  telemetry: unknown;
  status: string;
  tick: number;
  simulation_time_seconds: number;
  controller: string;
  speed: number;
  seed: number;
  servers: ServerSnapshot[];
  cluster: {
    cpu: number;
    memory: number;
    latency_ms: number | null;
    arrivals: number | null;
    failed_this_tick: number;
    success_this_tick: number;
    queue: number;
    replicas: number;
    healthy: number;
    failed_servers: number;
    accepting: number;
  };
  forecast: {
    cpu: number | null;
    available: boolean;
    source: string;
    model_name: string | null;
    horizon_seconds: number | null;
    note?: string;
    input_tick?: number;
    target_tick?: number;
    model_version?: string;
  };
  anomalies: {
    scores?: Record<string, number>;
    flags?: Record<string, boolean>;
    source?: string;
  };
  last_decision: {
    action?: string;
    controller?: string;
    used_ml?: boolean;
    reason?: string;
    forecast_cpu?: number | null;
    outcome?: string;
  } | null;
  incidents_open: number;
  recovery_success_rate: number | null;
  totals: {
    failed_requests: number;
    successful_requests: number;
    sla_violation_ticks: number;
    estimated_cost: number;
  };
};

export type MetricPoint = {
  tick: number;
  cpu: number | null;
  memory: number | null;
  latency_ms: number | null;
  arrivals: number | null;
  queue: number | null;
  allocated_replicas: number | null;
  active_replicas: number | null;
  forecast_cpu: number | null;
  forecast_target_tick: number | null;
  scaling_actions: ScalingAction[];
};

export type ScalingAction = "SCALE_UP" | "SCALE_DOWN" | "ROLLBACK";

export type Incident = {
  id: string;
  server_id: string;
  incident_type: string;
  severity: string;
  status: string;
  detected_at_tick: number;
  resolved_at_tick: number | null;
  recovery_action: string | null;
  recovery_status: string;
  events: { tick: number; type: string; detail: string }[];
};
