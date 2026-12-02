"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { API, api } from "@/lib/api";
import { acceptSnapshot, normalizeTelemetry } from "@/lib/telemetry";
import type { MetricPoint, Snapshot } from "@/lib/types";

type SimulationContextValue = {
  snapshot: Snapshot | null;
  history: MetricPoint[];
  error: string | null;
  connected: boolean;
  busy: boolean;
  sessionId: string | null;
  command: (path: string, body?: Record<string, unknown>) => Promise<void>;
};

const SimulationContext = createContext<SimulationContextValue | null>(null);

let bootPromise: Promise<string> | null = null;

async function ensureSession(): Promise<string> {
  if (!bootPromise) {
    bootPromise = (async () => {
      const key = "cloudpilot-session";
      const saved = window.sessionStorage.getItem(key);
      if (saved) {
        const probe = await fetch(`${API}/api/simulation/status?session_id=${encodeURIComponent(saved)}`);
        if (probe.ok) return saved;
      }
      const created = await api<Snapshot>("/api/simulation/create", {
        method: "POST",
        body: JSON.stringify({ controller: "ai", seed: 42, initial_servers: 3, speed: 1 }),
      });
      window.sessionStorage.setItem(key, created.session_id);
      return created.session_id;
    })().catch((error: unknown) => {
      bootPromise = null;
      throw error;
    });
  }
  return bootPromise;
}

export function SimulationProvider({ children }: { children: React.ReactNode }) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const history = useMemo(() => normalizeTelemetry(snapshot?.telemetry), [snapshot]);
  const [error, setError] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const [busy, setBusy] = useState(false);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const activeSessionId = useRef<string | null>(null);

  const accept = useCallback((next: Snapshot) => {
    setSnapshot((current) => activeSessionId.current ? acceptSnapshot(current, next, activeSessionId.current) : current);
  }, []);

  useEffect(() => {
    let source: EventSource | null = null;
    let cancelled = false;
    ensureSession()
      .then((id) => {
        if (cancelled) return;
        activeSessionId.current = id;
        setSessionId(id);
        source = new EventSource(`${API}/api/simulation/stream?session_id=${encodeURIComponent(id)}`);
        source.onopen = () => {
          setConnected(true);
          setError(null);
        };
        source.onerror = () => setConnected(false);
        source.onmessage = (event) => {
          if (!cancelled) accept(JSON.parse(event.data) as Snapshot);
        };
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "The API did not create a session.");
      });
    return () => {
      cancelled = true;
      source?.close();
    };
  }, [accept]);

  const command = useCallback(
    async (path: string, body: Record<string, unknown> = {}) => {
      setBusy(true);
      try {
        const id = sessionId || (await ensureSession());
        const next = await api<Snapshot | Record<string, unknown>>(path, {
          method: "POST",
          body: JSON.stringify({ session_id: id, ...body }),
        });
        if (next && typeof next === "object" && "tick" in next) {
          accept(next as Snapshot);
        } else {
          accept(await api<Snapshot>(`/api/simulation/status?session_id=${encodeURIComponent(id)}`));
        }
        setError(null);
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Request failed");
      } finally {
        setBusy(false);
      }
    },
    [accept, sessionId],
  );

  const value = useMemo(
    () => ({ snapshot, history, error, connected, busy, sessionId, command }),
    [snapshot, history, error, connected, busy, sessionId, command],
  );

  return <SimulationContext.Provider value={value}>{children}</SimulationContext.Provider>;
}

export function useSimulation() {
  const value = useContext(SimulationContext);
  if (!value) {
    throw new Error("useSimulation must be used inside SimulationProvider");
  }
  return value;
}
