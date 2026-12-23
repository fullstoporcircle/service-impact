# ServiceImpact 2.1.1 implementation audit

## Scope and reproducibility

The revision was implemented on `incident-replay-evidence` from the previously verified PR head. Synthetic fixtures are used. No production incident data was introduced. The previous 2.1 report remains unchanged at `benchmarks/results-2.1.json`. Revised output is `benchmarks/results-2.1.1.json`.

## Findings addressed

- Event-time proximity no longer supports a runtime chain. `observed_time` is parsed and preserved separately.
- Trace correlation requires matching declared edges, a shared trace ID, span IDs, and a parent chain. Duplicate span IDs and missing parents become conflicts.
- Request/correlation evidence is surfaced with its weaker correlation mode. A shared identity is not described as causal proof.
- Every alert has its own output context. Contexts do not splice evidence across different explicit IDs. This is alert-context isolation, not automatic incident discovery.
- Benchmark truth is separated into root cause, acceptable candidates, preferred targets, affected resources, confirmability, insufficiency, and incident groups. Truth stays outside method inputs.
- `Evidence Traceability` was removed. The report records named, denominator-counted ranking and abstention indicators. Invalid-input rejection is excluded from insufficiency abstention.
- The package has a versioned JSON Schema, required-field checks, replay checks, and derived checks for candidates, evidence, graph provenance, ownership, and runbooks. Source authenticity remains `NOT_VERIFIED`.

## Limitations

Request/correlation IDs are supplied by the event producer and are not authenticated. No clock correction or uncertainty-window algorithm is implemented. A repeated span with different event IDs is retained and surfaced as a conflict. The benchmark has ten handcrafted synthetic scenarios and does not support statistical generalization. OpenTelemetry ingestion and production-grade incident grouping are not implemented.

## Environment record

The Windows host Python 3.14 test run is not a clean acceptance because Windows sandbox policy blocks symlink creation in an existing test. In the clone, WSL Ubuntu Python 3.12.3 was provisioned with the project-declared `relate-db==1.6.0`, `PyYAML==6.0.2`, and pytest. The final WSL Python run passed 36 tests and 13 subtests. All four Node geometry, routing, layout, and UI-state scripts passed with project-generated synthetic inputs. Python 3.11 was unavailable in this workspace.

The browser was opened against this checkout on WSL port 8519. A request-ID-linked synthetic path was displayed as `REQUEST LINKED`, with observed time shown separately. A timestamp-only path was displayed as `TIME COINCIDENCE` and `NO LEAD`. The temporary server was stopped after inspection. Evidence-package generation, replay verification, and tamper rejection were covered by the Python/CLI test suite. Browser download completion was not recorded because the browser download wait stalled, so the export button itself is not claimed as browser-verified in this revision.
