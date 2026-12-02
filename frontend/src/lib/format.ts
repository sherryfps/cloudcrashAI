export function statusTone(status: string): "ok" | "warn" | "hot" | "bad" | "idle" {
  if (status === "HEALTHY" || status === "resolved") return "ok";
  if (status === "DEGRADED" || status === "RECOVERING" || status === "RESTARTING" || status === "open") return "warn";
  if (status === "OVERLOADED") return "hot";
  if (status === "OFFLINE" || status === "UNHEALTHY" || status === "unresolved") return "bad";
  return "idle";
}

export function formatNumber(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return value.toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: digits });
}

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return `${value.toFixed(1)}%`;
}
