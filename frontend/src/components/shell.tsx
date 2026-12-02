"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { SimulationProvider, useSimulation } from "@/hooks/use-simulation";

const links = [
  ["/", "Overview"],
  ["/topology", "Topology"],
  ["/predictions", "Predictions"],
  ["/control", "Self-healing"],
  ["/incidents", "Incidents"],
  ["/comparison", "Comparison"],
  ["/models", "Models"],
  ["/settings", "Settings"],
];

function Frame({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const { snapshot, connected, error, sessionId } = useSimulation();
  return (
    <div className="min-h-screen">
      <header className="border-b border-line bg-[#0b1622]">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3">
          <div>
            <div className="text-sm font-semibold tracking-wide text-foam">CloudPilot AI</div>
            <div className="text-[11px] text-mist">Local simulator · dataset models stay off the control loop</div>
          </div>
          <div className="text-right font-mono text-[11px] text-mist">
            <div>{connected ? "stream open" : "stream down"} · {snapshot?.status || "no session"}</div>
            <div>{sessionId || "connecting"}</div>
          </div>
        </div>
        <nav className="mx-auto flex max-w-7xl gap-1 overflow-x-auto px-3 pb-2">
          {links.map(([href, label]) => {
            const active = pathname === href;
            return (
              <Link
                key={href}
                href={href}
                className={`whitespace-nowrap rounded px-3 py-1.5 text-sm ${
                  active ? "bg-cyan/15 text-cyan" : "text-mist hover:text-foam"
                }`}
              >
                {label}
              </Link>
            );
          })}
        </nav>
      </header>
      {error ? (
        <div className="border-b border-rose-400/30 bg-rose-500/10 px-4 py-2 text-sm text-rose-100">{error}</div>
      ) : null}
      <main className="mx-auto max-w-7xl px-4 py-5">{children}</main>
    </div>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  return (
    <SimulationProvider>
      <Frame>{children}</Frame>
    </SimulationProvider>
  );
}
