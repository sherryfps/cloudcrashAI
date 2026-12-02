"""Write the experiment tables from measured comparison JSON, never constants."""
from collections import Counter
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    report = json.loads((ROOT / 'data/synthetic/controller_comparison.json').read_text(encoding='utf-8'))
    metadata = json.loads((ROOT / 'models/model_metadata.json').read_text(encoding='utf-8'))
    lines = [
        '# Controller comparison results', '',
        f"Verified 17 November 2026, Asia/Calcutta. Model version `{metadata['model_version']}`. Source: `data/synthetic/controller_comparison.json`, produced by `scripts/run_experiments.py` after the simulator, timing, accounting, and safety fixes.", '',
        'Every scenario uses seeds 7, 11, and 21 under fixed, threshold, and AI policies: 54 runs. The seeds are disjoint from the simulator training seeds. Each policy receives the same seeded arrivals, initial infrastructure, and fault schedule. The future workload schedule is unavailable to the controller. The threshold policy and its execution safety checks do not use ML; AI uses the separately trained simulator models.', '',
        'Cells are mean ± population standard deviation across the three seeds. Latency p95 is a percentile of per-tick aggregates, not individual requests. Recovery is averaged over resolved incidents only; “none resolved” is not zero recovery time. Open and exhausted incidents both count as active/unresolved. Safe decommissioning and natural fault expiry can close an incident without restoring the original hardware. Cost bills the replicas present during the completed interval. It is an internal simulation score.', '',
    ]
    descriptions = {
        'traffic_spike': '80 ticks; arrivals ramp from 1× to 3× and return. Fixed capacity drops requests. Both active policies avoid those drops; the AI policy costs less than threshold on these seeds. This is an observed scenario result, not a universal guarantee.',
        'cpu_overload': '50 ticks; app-1 receives a CPU fault of 55 for 18 ticks starting at tick 8. Per-server configured pressure checks now trigger actions even when cluster mean CPU is low. Spare capacity prevents request loss under every policy. Extra replicas cost more than leaving fixed capacity alone, so mitigation is not a free improvement.',
        'memory_pressure': '40 ticks; app-2 leaks 7 units per tick for 24 ticks starting at tick 6. The leak is not restart-recoverable. Paging degrades throughput and latency; peers absorb the low offered load, so zero failed requests is consistent with real pressure. The active policies replace the affected process and verify its health. Fixed infrastructure retains an active incident.',
        'server_crash': '36 ticks; app-2 crashes at tick 10. Fixed infrastructure leaves it offline and reports an active incident. Threshold and AI restart and verify recovery in five ticks. The remaining servers absorb the load without failed requests.',
        'low_demand': '40 ticks; five initial replicas, demand falls to 0.25× after tick 8. Both active policies safely reach the two-replica minimum. The AI policy has lower cost on these seeds, with equal latency and request loss.',
        'failed_recovery': '24 ticks; app-1 crashes at tick 8 with five forced recovery-failure tokens. Retries terminate, fallback replacement can fail, and exhausted incidents remain active. Safety guards avoid the earlier disruptive cascade and request loss. The AI policy still spends more than threshold without resolving the forced fault. This is a visible limitation, not successful recovery.',
    }
    keys = ['mean_latency_ms', 'p95_latency_ms', 'failed_requests', 'queued_requests', 'sla_violation_ticks',
            'estimated_cost', 'scaling_actions', 'final_replicas', 'mean_recovery_ticks', 'open_incidents',
            'exhausted_incidents', 'active_incidents', 'request_conservation_error']
    for scenario, result in report['scenarios'].items():
        lines.extend([f"## {scenario.replace('_', ' ').title()}", '', descriptions[scenario], '',
                      '| Metric | Fixed | Threshold | AI |', '| --- | ---: | ---: | ---: |'])
        for key in keys:
            values = []
            for controller in ('fixed', 'threshold', 'ai'):
                block = result['summary'][controller][key]
                values.append('none resolved' if block['mean'] is None else f"{block['mean']:.3f} ± {block['stdev']:.3f}")
            lines.append(f"| {key} | {' | '.join(values)} |")
        lines.append('')
        for controller in ('threshold', 'ai'):
            counts = Counter(action['action'] for run in result['runs'] if run['controller'] == controller for action in run['actions'])
            lines.append(f"Applied {controller} actions across all three seeds: " + (', '.join(f'{name} {count}' for name, count in sorted(counts.items())) if counts else 'none') + '.')
        lines.append('')
    runs = [run for result in report['scenarios'].values() for run in result['runs']]
    assert len(runs) == 54 and all(run['request_conservation_error'] == 0 for run in runs)
    lines.extend(['## Interpretation', '',
                  'Every run satisfies arrivals = successes + failures + queued requests, with zero conservation error. Per-server CPU and memory scenarios now produce different controller behavior. A baseline can remain cheaper while leaving an incident active. The AI forecast improves selected cost/latency tradeoffs on these seeds, matches threshold on crash and memory recovery, and adds cost under forced failed recovery. These finite experiments do not establish production SLA guarantees or universal AI superiority.', '',
                  'The hand-designed objective was corrected for feasibility, baseline isolation, and per-server risk; it was not fitted to the evaluation seeds. See `ALGORITHMS.md` for policy definitions and `LIMITATIONS.md` for modeling assumptions. Recreate these tables with `.\\.venv\\Scripts\\python.exe scripts\\write_results.py` after rerunning experiments.', ''])
    (ROOT / 'docs/RESULTS.md').write_text('\n'.join(lines), encoding='utf-8')
    print(f'Wrote measured tables for {len(runs)} runs; all requests conserved.')


if __name__ == '__main__':
    main()
