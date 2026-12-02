# Controller comparison results

The controller experiments below retain their original measured model version and unchanged weights. The 18 November 2026 anomaly release is evaluated separately in [ANOMALY_RECALL_RESULTS.md](ANOMALY_RECALL_RESULTS.md).

Verified 17 November 2026, Asia/Calcutta. Model version `cloudpilot-20261116T185532652015Z`. Source: `data/synthetic/controller_comparison.json`, produced by `scripts/run_experiments.py` after the simulator, timing, accounting, and safety fixes.

Every scenario uses seeds 7, 11, and 21 under fixed, threshold, and AI policies: 54 runs. The seeds are disjoint from the simulator training seeds. Each policy receives the same seeded arrivals, initial infrastructure, and fault schedule. The future workload schedule is unavailable to the controller. The threshold policy and its execution safety checks do not use ML; AI uses the separately trained simulator models.

Cells are mean ± population standard deviation across the three seeds. Latency p95 is a percentile of per-tick aggregates, not individual requests. Recovery is averaged over resolved incidents only; “none resolved” is not zero recovery time. Open and exhausted incidents both count as active/unresolved. Safe decommissioning and natural fault expiry can close an incident without restoring the original hardware. Cost bills the replicas present during the completed interval. It is an internal simulation score.

## Traffic Spike

80 ticks; arrivals ramp from 1× to 3× and return. Fixed capacity drops requests. Both active policies avoid those drops; the AI policy costs less than threshold on these seeds. This is an observed scenario result, not a universal guarantee.

| Metric | Fixed | Threshold | AI |
| --- | ---: | ---: | ---: |
| mean_latency_ms | 70.299 ± 0.939 | 25.442 ± 0.603 | 25.002 ± 0.003 |
| p95_latency_ms | 125.000 ± 0.000 | 28.094 ± 4.376 | 25.000 ± 0.000 |
| failed_requests | 836.333 ± 67.727 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| queued_requests | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| sla_violation_ticks | 35.333 ± 1.247 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| estimated_cost | 960.000 ± 0.000 | 1650.667 ± 100.151 | 1434.667 ± 30.346 |
| scaling_actions | 0.000 ± 0.000 | 3.333 ± 0.471 | 7.333 ± 0.943 |
| final_replicas | 3.000 ± 0.000 | 6.333 ± 0.471 | 3.000 ± 0.000 |
| mean_recovery_ticks | 46.278 ± 6.418 | 6.366 ± 2.118 | 4.111 ± 2.230 |
| open_incidents | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| exhausted_incidents | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| active_incidents | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| request_conservation_error | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |

Applied threshold actions across all three seeds: SCALE_UP 10.
Applied ai actions across all three seeds: SCALE_DOWN 11, SCALE_UP 11.

## Cpu Overload

50 ticks; app-1 receives a CPU fault of 55 for 18 ticks starting at tick 8. Per-server configured pressure checks now trigger actions even when cluster mean CPU is low. Spare capacity prevents request loss under every policy. Extra replicas cost more than leaving fixed capacity alone, so mitigation is not a free improvement.

| Metric | Fixed | Threshold | AI |
| --- | ---: | ---: | ---: |
| mean_latency_ms | 25.000 ± 0.000 | 25.000 ± 0.000 | 25.000 ± 0.000 |
| p95_latency_ms | 25.000 ± 0.000 | 25.000 ± 0.000 | 25.000 ± 0.000 |
| failed_requests | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| queued_requests | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| sla_violation_ticks | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| estimated_cost | 600.000 ± 0.000 | 798.667 ± 54.683 | 636.000 ± 8.641 |
| scaling_actions | 0.000 ± 0.000 | 1.333 ± 0.471 | 3.333 ± 0.943 |
| final_replicas | 3.000 ± 0.000 | 4.333 ± 0.471 | 3.000 ± 0.000 |
| mean_recovery_ticks | 9.333 ± 4.732 | 3.333 ± 0.943 | 3.056 ± 0.342 |
| open_incidents | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| exhausted_incidents | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| active_incidents | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| request_conservation_error | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |

Applied threshold actions across all three seeds: SCALE_UP 4.
Applied ai actions across all three seeds: REROUTE_TRAFFIC 2, SCALE_DOWN 5, SCALE_UP 5.

## Memory Pressure

40 ticks; app-2 leaks 7 units per tick for 24 ticks starting at tick 6. The leak is not restart-recoverable. Paging degrades throughput and latency; peers absorb the low offered load, so zero failed requests is consistent with real pressure. The active policies replace the affected process and verify its health. Fixed infrastructure retains an active incident.

| Metric | Fixed | Threshold | AI |
| --- | ---: | ---: | ---: |
| mean_latency_ms | 32.764 ± 0.068 | 25.455 ± 0.018 | 25.455 ± 0.018 |
| p95_latency_ms | 38.214 ± 0.429 | 28.188 ± 0.362 | 28.188 ± 0.362 |
| failed_requests | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| queued_requests | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| sla_violation_ticks | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| estimated_cost | 480.000 ± 0.000 | 480.000 ± 0.000 | 480.000 ± 0.000 |
| scaling_actions | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| final_replicas | 3.000 ± 0.000 | 3.000 ± 0.000 | 3.000 ± 0.000 |
| mean_recovery_ticks | none resolved | 5.333 ± 0.471 | 5.333 ± 0.471 |
| open_incidents | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| exhausted_incidents | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| active_incidents | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| request_conservation_error | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |

Applied threshold actions across all three seeds: REPLACE_SERVER 3.
Applied ai actions across all three seeds: REPLACE_SERVER 3.

## Server Crash

36 ticks; app-2 crashes at tick 10. Fixed infrastructure leaves it offline and reports an active incident. Threshold and AI restart and verify recovery in five ticks. The remaining servers absorb the load without failed requests.

| Metric | Fixed | Threshold | AI |
| --- | ---: | ---: | ---: |
| mean_latency_ms | 25.000 ± 0.000 | 25.000 ± 0.000 | 25.000 ± 0.000 |
| p95_latency_ms | 25.000 ± 0.000 | 25.000 ± 0.000 | 25.000 ± 0.000 |
| failed_requests | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| queued_requests | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| sla_violation_ticks | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| estimated_cost | 432.000 ± 0.000 | 432.000 ± 0.000 | 432.000 ± 0.000 |
| scaling_actions | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| final_replicas | 3.000 ± 0.000 | 3.000 ± 0.000 | 3.000 ± 0.000 |
| mean_recovery_ticks | none resolved | 5.000 ± 0.000 | 5.000 ± 0.000 |
| open_incidents | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| exhausted_incidents | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| active_incidents | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| request_conservation_error | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |

Applied threshold actions across all three seeds: RESTART_SERVER 3.
Applied ai actions across all three seeds: RESTART_SERVER 3.

## Low Demand

40 ticks; five initial replicas, demand falls to 0.25× after tick 8. Both active policies safely reach the two-replica minimum. The AI policy has lower cost on these seeds, with equal latency and request loss.

| Metric | Fixed | Threshold | AI |
| --- | ---: | ---: | ---: |
| mean_latency_ms | 25.000 ± 0.000 | 25.000 ± 0.000 | 25.000 ± 0.000 |
| p95_latency_ms | 25.000 ± 0.000 | 25.000 ± 0.000 | 25.000 ± 0.000 |
| failed_requests | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| queued_requests | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| sla_violation_ticks | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| estimated_cost | 800.000 ± 0.000 | 493.333 ± 7.542 | 416.000 ± 0.000 |
| scaling_actions | 0.000 ± 0.000 | 3.000 ± 0.000 | 3.000 ± 0.000 |
| final_replicas | 5.000 ± 0.000 | 2.000 ± 0.000 | 2.000 ± 0.000 |
| mean_recovery_ticks | none resolved | none resolved | none resolved |
| open_incidents | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| exhausted_incidents | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| active_incidents | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| request_conservation_error | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |

Applied threshold actions across all three seeds: SCALE_DOWN 9.
Applied ai actions across all three seeds: SCALE_DOWN 9.

## Failed Recovery

24 ticks; app-1 crashes at tick 8 with five forced recovery-failure tokens. Retries terminate, fallback replacement can fail, and exhausted incidents remain active. Safety guards avoid the earlier disruptive cascade and request loss. The AI policy still spends more than threshold without resolving the forced fault. This is a visible limitation, not successful recovery.

| Metric | Fixed | Threshold | AI |
| --- | ---: | ---: | ---: |
| mean_latency_ms | 25.000 ± 0.000 | 25.000 ± 0.000 | 25.000 ± 0.000 |
| p95_latency_ms | 25.000 ± 0.000 | 25.000 ± 0.000 | 25.000 ± 0.000 |
| failed_requests | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| queued_requests | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| sla_violation_ticks | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| estimated_cost | 288.000 ± 0.000 | 288.000 ± 0.000 | 320.000 ± 0.000 |
| scaling_actions | 0.000 ± 0.000 | 0.000 ± 0.000 | 4.000 ± 0.000 |
| final_replicas | 3.000 ± 0.000 | 3.000 ± 0.000 | 3.000 ± 0.000 |
| mean_recovery_ticks | none resolved | none resolved | none resolved |
| open_incidents | 1.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |
| exhausted_incidents | 0.000 ± 0.000 | 2.000 ± 0.000 | 2.000 ± 0.000 |
| active_incidents | 1.000 ± 0.000 | 2.000 ± 0.000 | 2.000 ± 0.000 |
| request_conservation_error | 0.000 ± 0.000 | 0.000 ± 0.000 | 0.000 ± 0.000 |

Applied threshold actions across all three seeds: none.
Applied ai actions across all three seeds: SCALE_DOWN 6, SCALE_UP 6.

## Interpretation

Every run satisfies arrivals = successes + failures + queued requests, with zero conservation error. Per-server CPU and memory scenarios now produce different controller behavior. A baseline can remain cheaper while leaving an incident active. The AI forecast improves selected cost/latency tradeoffs on these seeds, matches threshold on crash and memory recovery, and adds cost under forced failed recovery. These finite experiments do not establish production SLA guarantees or universal AI superiority.

The hand-designed objective was corrected for feasibility, baseline isolation, and per-server risk; it was not fitted to the evaluation seeds. See `ALGORITHMS.md` for policy definitions and `LIMITATIONS.md` for modeling assumptions. Recreate these tables with `.\.venv\Scripts\python.exe scripts\write_results.py` after rerunning experiments.
