# ServiceImpact 2.1.2 review

## Part A — independent review of 2.1.1

Review base: `8b40388b7ee71ab52bf8d59dcd3e60068905832d`. The worktree was clean and the remote branch matched this commit at review start. The review covers the complete diff from the PR base `9dee97951d9f87788f00a0b8ecc6ad0890e4353c`.

### Findings

#### P1 — identity scope can combine records from different requests

`investigation.py` chooses only the first available identity field in this order: `incident_id`, `trace_id`, `request_id`, `correlation_id`. It then scopes events only by that one field. When an alert has `incident_id=I` and `request_id=R1`, events with the same incident ID but `request_id=R2` are still searched for candidate hops. The chosen events are not rechecked against the alert's other explicit identity fields. This permits cross-request evidence mixing under one incident label. The same issue applies to trace IDs when incident ID takes precedence.

Impact: a candidate could combine spans or request events that disagree on an explicit identity. The current tests cover separate incident IDs and different request IDs without a shared incident ID, so they do not expose this case.

Recommended correction: define an explicit identity-consistency rule across every identity field present on the alert and candidate events. Conflicts should be surfaced and excluded from support. Add an adversarial test with a shared incident ID and different request IDs/traces.

#### P1 — the formal JSON Schema is not executed by the verifier

`schemas/evidence-package-1.1.schema.json` exists, but `verify_package` manually checks a limited set of top-level field types. It does not validate nested event, graph node, edge, candidate, or evidence-item structures against the schema. `analysis_status` is only checked as a string, and `source_authenticity` is not checked against the schema's `NOT_VERIFIED` constant. A package can change `source_authenticity`, recompute its outer digest, and pass the current replay/derived checks. Malformed nested graph objects can also raise `AttributeError`, which the CLI does not catch as a clean verification rejection.

Impact: the returned `schema_validity: VALID` overstates what was checked and field-level integrity claims are incomplete.

Recommended correction: execute a Draft 2020-12 validator or implement complete equivalent structural validation, test nested malformed data, validate enum/constants, and ensure malformed inputs return a controlled failure. Preserve digest, replay, and source-authenticity results as separate dimensions.

#### P1 — Trace correlation lacks service identity and Span-kind semantics

Trace matching checks exact event `source`/`target` catalog edges and a parent-span chain between the selected event records. It does not associate the spans with OTel Resource attributes such as `service.name`/`service.namespace`, and it has no `SpanKind` field. A caller Client span and remote callee Server span commonly form a parent-child relation, while each service may also emit internal spans. Requiring one dependency-error record per direct adjacent parent-child span is consequently not a general interpretation of OTel service calls. Conversely, event IDs do not prove that the span's emitting service matches the event's claimed source/target. An alert with a trace ID but no span ID is not required to be parent/child-connected to the last hop.

Impact: `trace_correlated` / `TRACE LINKED` should be treated as a constrained synthetic event-chain result, not validated OTel service-call evidence. Do not use it to claim general Trace integration.

Recommended correction: before OTel ingestion, add a distinct span data model with resource identity mapping, span kind, interval, status, links, and explicit handling of missing/partial traces. Keep unknown service identities unresolved.

#### P2 — per-alert contexts overstate incident separation

Each alert produces a context, even when multiple alerts belong to one request or incident. Conversely, no-identity events are not assigned into context candidates, though they appear in the global timeline. This is safe against temporal splicing but is not incident clustering. The UI should continue describing this as alert-context isolation.

#### P2 — OTel Trace completeness cannot be inferred from missing spans

The current `missing_evidence` output can say a hop is absent from the submitted event set. It cannot distinguish an uninstrumented service, unsampled span, late export, dropped telemetry, or a genuinely absent call. The wording should remain “not present in supplied records.”

### Existing safeguards verified by code inspection

- `event_time` is the only event timestamp considered for temporal display; `observed_time` is separately preserved. No clock correction is attempted.
- Timestamp proximity alone does not create a supported path.
- Duplicate event IDs are rejected. Duplicate span IDs are retained as conflicts, but legitimate retries are not modeled separately.
- Digests are checked before replay and source authenticity is documented as unverified, though the verifier's mutable source-authenticity field issue is covered by P1 above.
- Historical 2.1 benchmark output is separate from 2.1.1 output.

### Triage

These findings do not justify treating the 2.1.1 outputs as production-grade RCA. They do justify continuing the requested browser download acceptance and OTel feasibility research. This review records the risks before any core-module remediation. A scoped follow-up should fix the P1 issues before promoting `TRACE LINKED` as an OpenTelemetry claim.

## Part B — browser evidence-package download acceptance

Pending. This section will record an actual browser-triggered download, its path/hash/size, verifier and tamper results, or a concrete browser failure after diagnostics.

## Part C — OpenTelemetry feasibility research

Pending. Official specification version, data model mapping, identity resolution, and a real synthetic trace experiment will be recorded after the browser export acceptance.

## Part D — competitive assessment and recommendation

Pending the results of Parts B and C.
