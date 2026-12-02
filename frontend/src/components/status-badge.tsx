import { statusTone } from "@/lib/format";

const tones = {
  ok: "bg-emerald-400/15 text-emerald-300",
  warn: "bg-amber-300/15 text-amber-200",
  hot: "bg-orange-400/15 text-orange-200",
  bad: "bg-rose-400/15 text-rose-200",
  idle: "bg-white/5 text-mist",
};

export function StatusBadge({ status }: { status: string }) {
  return (
    <span className={`rounded px-1.5 py-0.5 font-mono text-[11px] ${tones[statusTone(status)]}`}>
      {status}
    </span>
  );
}
