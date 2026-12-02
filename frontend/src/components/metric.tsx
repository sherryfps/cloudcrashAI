export function Metric({
  label,
  value,
  hint,
}: {
  label: string;
  value: string;
  hint?: string;
}) {
  return (
    <div className="rounded-lg border border-line bg-panel px-3 py-2">
      <div className="text-[11px] uppercase tracking-wide text-mist">{label}</div>
      <div className="mt-1 font-mono text-xl text-foam">{value}</div>
      {hint ? <div className="mt-1 text-[11px] text-mist">{hint}</div> : null}
    </div>
  );
}
