# Contributing

1. Keep the benchmark protocol frozen once a run has been recorded. Add a new config
   version instead of changing a config that already produced evidence.
2. Do not commit `runs/` or `*.jsonl` outputs; attach summaries and hashes to the issue.
3. Add a unit test for any change to trace timing, SLO/cohorts, goodput or planning.
4. `make test` must pass on CPU; no NPU or model download is needed for tests.
5. For a real result, report the backend, the runtime commit/tree, the model snapshot,
   the config hash and the fault status of every excluded window.
6. Never describe mock output as measured evidence.
