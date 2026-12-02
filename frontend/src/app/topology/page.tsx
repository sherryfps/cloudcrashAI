"use client";

import { Background, Controls, Handle, MarkerType, Position, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useEffect, useMemo, useState } from "react";
import { StatusBadge } from "@/components/status-badge";
import { useSimulation } from "@/hooks/use-simulation";
import { api } from "@/lib/api";
import { formatNumber } from "@/lib/format";

type TopologyNode = {
  id: string;
  kind: string;
  label: string;
  status: string;
};

type Topology = {
  nodes: TopologyNode[];
  edges: { source: string; target: string }[];
};

function place(kind: string, index: number): { x: number; y: number } {
  if (kind === "load_balancer") return { x: 280, y: 0 };
  if (kind === "app_server") return { x: 40 + index * 170, y: 150 };
  if (kind === "database") return { x: 40, y: 340 };
  if (kind === "monitoring") return { x: 280, y: 340 };
  return { x: 520, y: 340 };
}

function InfraNode({ data }: { data: { label: string; status: string; kind: string } }) {
  const border = ["OFFLINE", "FAILED", "CRASHED", "UNHEALTHY"].includes(data.status) ? "border-rose-400/80" : ["OVERLOADED", "RESTARTING", "STARTING", "DRAINING"].includes(data.status) ? "border-amber-300/80" : "border-line";
  return (
    <div className={`w-36 rounded-md border ${border} bg-[#101c2c] px-2 py-2 text-foam shadow-none`}>
      <Handle type="target" position={Position.Top} className="!bg-cyan" />
      <div className="text-[10px] uppercase tracking-wide text-mist">{data.kind.replaceAll("_", " ")}</div>
      <div className="text-sm">{data.label}</div>
      <div className="mt-1">
        <StatusBadge status={data.status} />
      </div>
      <Handle type="source" position={Position.Bottom} className="!bg-cyan" />
    </div>
  );
}

const nodeTypes = { infra: InfraNode };

export default function TopologyPage() {
  const { sessionId, snapshot } = useSimulation();
  const [graph, setGraph] = useState<Topology | null>(null);
  const [mounted, setMounted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selected = snapshot?.servers.find((server) => server.id === selectedId);

  useEffect(() => setMounted(true), []);

  useEffect(() => {
    if (!sessionId) return;
    api<Topology>(`/api/infrastructure/topology?session_id=${encodeURIComponent(sessionId)}`)
      .then((payload) => {
        setGraph(payload);
        setError(null);
      })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "Topology request failed"));
  }, [sessionId, snapshot?.tick]);

  const nodes = useMemo<Node[]>(() => {
    let apps = 0;
    return (graph?.nodes || []).map((node) => {
      const index = node.kind === "app_server" ? apps++ : 0;
      return {
        id: node.id,
        type: "infra",
        position: place(node.kind, index),
        data: { label: node.label, status: node.status, kind: node.kind },
        draggable: false,
      };
    });
  }, [graph]);

  const edges = useMemo<Edge[]>(
    () =>
      (graph?.edges || []).map((edge, index) => ({
        id: `${edge.source}-${edge.target}-${index}`,
        source: edge.source,
        target: edge.target,
        markerEnd: { type: MarkerType.ArrowClosed, color: "#3dd6f5" },
        animated: true,
        style: { stroke: "#3dd6f5", strokeWidth: 2 },
      })),
    [graph],
  );

  return (
    <div className="space-y-3">
      <div>
        <h1 className="text-lg font-semibold">Topology</h1>
        <p className="text-sm text-mist">
          Load balancer, application servers, logical database, monitoring, and the controller. Offline servers stay on the graph and stop taking traffic.
        </p>
      </div>
      {error ? <p className="text-sm text-rose-200">{error}</p> : null}
      <div className="h-[460px] overflow-hidden rounded-lg border border-line sm:h-[560px]" data-testid="topology-graph">
        {mounted ? (
          <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.2 }} onNodeClick={(_, node) => setSelectedId(node.id)} proOptions={{ hideAttribution: false }} colorMode="dark">
            <Background color="#24384c" />
            <Controls />
          </ReactFlow>
        ) : null}
      </div>
      <section className="rounded-lg border border-line bg-panel p-3" aria-label="Server inspector" aria-live="polite">
        <h2 className="text-sm font-medium">{selected ? selected.name : "Server inspector"}</h2>
        {selected ? (
          <>
            <div className="mt-2"><StatusBadge status={selected.status} /></div>
            <dl className="mt-3 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
              {[
                ["CPU", `${formatNumber(selected.cpu_utilization)}%`],
                ["Memory", `${formatNumber(selected.memory_utilization)}%`],
                ["Queued requests", selected.queue_length],
                ["Latency", `${formatNumber(selected.latency_ms)} ms`],
                ["Capacity / tick", selected.request_capacity],
                ["Successful requests", selected.successful_requests],
                ["Failed requests", selected.failed_requests],
                ["Accepting traffic", selected.accepts_traffic ? "yes" : "no"],
              ].map(([label, value]) => <div key={label}><dt className="text-xs text-mist">{label}</dt><dd className="font-mono">{value}</dd></div>)}
            </dl>
          </>
        ) : <p className="mt-1 text-sm text-mist">Select an application server to inspect its live resource use and request counters.</p>}
      </section>
    </div>
  );
}
