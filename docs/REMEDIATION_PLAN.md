# CloudPilot remediation plan

17 November 2026. Scope: resolve every confirmed issue in PROGRESS_AUDIT.md and verify the integrated application against the supplied capstone prompt.

## Implementation order and acceptance

1. **Reproducible setup.** Select a working Python 3.12 (with an official project-local bootstrap option), detect copied/broken environments, preserve the old environment, recreate dependencies, and stop setup on any failed external command. Acceptance: documented `.venv` commands execute without the temporary audit runtime.
2. **Simulator correctness and constraints.** Account for every arrival as successful, failed, or queued through every action; predict from the current tick into the future; make memory pressure affect service; count all active incidents; enforce budget, capacity, replica, cooldown, and recovery limits. Acceptance: targeted deterministic regression tests and all scenario runs conserve requests.
3. **Dataset and ML correctness.** Honor configured discovery, formats, mappings, timestamps, and units; independently disable unsupported targets; purge labels crossing split boundaries; publish model version and input/target times; reject incompatible horizons. Acceptance: data/training/lifecycle regression tests and actual retraining/evaluation of saved artifacts.
4. **Atomic API and lifecycle.** Validate candidate settings before commit, load configured defaults, expose initial replicas and supported forecast horizon, guard concurrent session state, and persist valid updates. Acceptance: rejected changes leave all state untouched; concurrent requests and independent sessions remain consistent.
5. **Dashboard completion.** Render topology connections and server inspection, comparison charts, useful model evaluations/limitations, settings controls and errors. Acceptance: production build, frontend tests, automated browser flows at desktop and mobile sizes.
6. **Integrated evidence and write-up.** Rerun all six controller scenarios over disclosed seeds, evaluate artifacts from fresh training, exercise the live application, and update README/status/academic results. Acceptance: commands and results recorded, no unsupported superiority or failure-classification claims.

Independent simulator, ML, and frontend changes run in parallel; API/setup integration stays coordinated. Original datasets remain read-only. Sampling and the real-trace versus simulator-model boundary remain explicit. Weak accuracy or a baseline winner is a valid measured outcome, not a reason to manufacture a better result.

## Verification record

Completed 17 November 2026. All six stages were implemented and verified. Final outcomes, executed checks, and remaining scientific/deployment limits are recorded in IMPLEMENTATION_STATUS.md and docs/REMEDIATION_RESULTS.md.
