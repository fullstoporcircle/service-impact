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
- Input timestamps must be timezone-aware ISO 8601 strings. Naive timestamps and conflicting legacy `timestamp` / `event_time` values are rejected. Python `datetime.fromisoformat` limits parsed precision to microseconds, so an OTel nanosecond timestamp needs preservation in a separate raw field if exact precision matters.
- Timestamp proximity alone does not create a supported path.
- The code does not estimate clock skew. `observed_time` is separate, while delayed export and clock uncertainty are not modeled as causal evidence.
- Duplicate event IDs are rejected. Duplicate span IDs are retained as conflicts, but legitimate retries are not modeled separately.
- Digests are checked before replay and source authenticity is documented as unverified, though the verifier's mutable source-authenticity field issue is covered by P1 above.
- Historical 2.1 benchmark output is separate from 2.1.1 output.

### Triage

These findings do not justify treating the 2.1.1 outputs as production-grade RCA. They do justify continuing the requested browser download acceptance and OTel feasibility research. This review records the risks before any core-module remediation. A scoped follow-up should fix the P1 issues before promoting `TRACE LINKED` as an OpenTelemetry claim.

## Part B — browser evidence-package download acceptance

I ran the existing web application on loopback using a fresh temporary database and performed the export through the visible browser UI. The investigation page rendered a request-linked candidate and showed `event_time` and `observed_time` separately. Clicking **Download replayable evidence JSON** triggered an actual browser download.

- Download: `C:\Users\galaxy\Downloads\si-10c6e41213e66eaa22749aec.json`
- Size: 12,785 bytes
- SHA-256: `2E2C907297772C3AC993215A8562A3223A930F99F492BC249ABF2308E957CFBD`
- Independent CLI verification: `valid=true`, `replayed=true`, `content_integrity=VALID`, `schema_validity=VALID`, `source_authenticity=NOT_VERIFIED`, `replay_consistency=MATCH`.

The download is a JSON blob produced by the frontend after `POST /api/evidence`; the server response itself is not an attachment and does not set `Content-Disposition`. The real browser acceptance confirms the current object-URL download works in this environment. A screenshot of the rendered investigation and download control was captured in the browser session, but the CUA tool did not expose a filesystem save path, so no screenshot image is attached to this repository. The displayed session image is the visual record available for this run.

Tamper checks were performed on copies of the downloaded JSON. Changing a supporting event and recomputing the package digest was rejected due to investigation-ID mismatch. Deleting required `configuration_provenance` and recomputing the digest was rejected as a missing field. A third check changed `source_authenticity` to `AUTHENTICATED` and recomputed the digest. The verifier returned `valid=true`. This reproduces the second P1 finding: the declared source-authenticity value is not constrained by the verifier even though the schema declares a constant. The positive verifier result should therefore be read with the code-review limitation above.

## Part C — OpenTelemetry feasibility research

### Standards and model implications

The current [OTLP specification](https://opentelemetry.io/docs/specs/otlp/) is version 1.12.0. OTLP/HTTP supports protobuf and JSON encodings. The Python exporter installed for this lab exposes the protobuf HTTP exporter, so the experiment used that standard path and decoded received protobuf requests to JSON for readable checked-in artifacts. This keeps the trace generated and serialized by the real SDK instead of constructing hand-written trace JSON.

OTLP/HTTP protobuf was chosen because the official SDK exporter was available and emitted standards-based requests directly. JSON decoding happens only at the local inspection receiver and does not convert the experiment into an OTLP JSON input test. Jaeger JSON and Tempo APIs were not exercised. A future adapter should start with one OTLP path and add other formats only when a concrete user source requires them.

The [Trace API](https://opentelemetry.io/docs/specs/otel/trace/api/) defines Client, Server, Producer, Consumer and Internal span kinds. A client span can be parent of a remote server span, and one service may add internal spans. The [trace data model](https://opentelemetry.io/docs/specs/otel/trace/data-model/) treats parent-child relationships and span links separately. It also allows out-of-order spans and explains that incomplete data may result from sampling, filtering, loss, delay or query boundaries. Therefore a missing span cannot establish the absence of a call.

The [service resource conventions](https://opentelemetry.io/docs/specs/semconv/resource/service/) identify `service.name` as required and `service.namespace` as optional. These are resource attributes, not catalog IDs. A production adapter needs an explicit, reviewed mapping such as `(service.namespace, service.name, environment)` to a stable catalog entity. `service.instance.id` is instance-level and should not be used as the logical service key. Unknown names must stay unresolved instead of being joined by string similarity.

| OTel content | Current ServiceImpact model | Mapping decision / gap |
| --- | --- | --- |
| Trace ID, span ID, parent span ID | Some IDs are represented in event fields | Preserve exact IDs and validate all explicit identities consistently. The current P1 identity-scope bug blocks trusted correlation. |
| Resource `service.name` and namespace | No first-class resource identity | Resolve using explicit catalog mapping. Do not infer catalog identity from a name string. |
| Span kind, start/end time, status | No complete span model | Needed to distinguish client/server boundaries, duration and error evidence. |
| Attributes, events and links | Partial event fields only | Preserve as source evidence or explicitly report omitted data. Links cannot be flattened into parent-child edges. |
| Unsampled or absent spans | Not distinguishable from uninstrumented or delayed calls | Report only that a record was absent from the submitted trace set. |

Official reference pages used for semantics include the [OTLP specification](https://opentelemetry.io/docs/specs/otlp/), [Tracing API](https://opentelemetry.io/docs/specs/otel/trace/api/), [Trace data model](https://opentelemetry.io/docs/specs/otel/trace/data-model/), [Tracing SDK sampling](https://opentelemetry.io/docs/specs/otel/trace/sdk/), and [service resource conventions](https://opentelemetry.io/docs/specs/semconv/resource/service/). These pages are living specifications and were consulted on 2026-12-22.

### Reproducible local trace experiment

`experiments/otel_local_services.py` starts five loopback-only HTTP services with real OTel SDK providers and explicit W3C trace-context propagation. The SDK exports through OTLP/HTTP protobuf to a local receiver. No Docker, hosted collector, or production telemetry is involved. Exact lab dependencies are in `experiments/requirements-otel-lab.txt`. The run recipe and limitations are in `experiments/README.md`.

The completed run recorded five outcomes: service-a returned 200, payment returned synthetic 503, slow-service exceeded the client timeout, service-a and service-c returned 200 on parallel branches, and a deliberately sampled-out service-a server span left an incomplete trace while its caller still received 200. The receiver collected 16 export requests containing 16 spans in this run. Those counts describe this single synthetic run, not an accuracy or improvement benchmark. Raw decoded trace payloads and run summary are in `experiments/artifacts/otlp-http-decoded-traces.json` and `experiments/artifacts/otel-local-run-summary.json`.

The summary maps three lab service names to example catalog IDs using an explicit table. `payment` and `slow-service` remain unmapped. No adapter was added to the ServiceImpact core. The experiment validates SDK instrumentation, W3C context propagation, span kinds, resources, error status, export and incomplete-trace handling. It does not validate ServiceImpact's investigation engine against general OTel topology. The reviewed P1 findings make a core adapter premature.

## Part D — competitive assessment and recommendation

### What the adjacent projects demonstrate

- [Jaeger](https://www.jaegertracing.io/docs/2.dev/features/) already accepts OTLP, displays traces as DAGs including links, and provides service and trace exploration. A trace waterfall or service graph by itself is not a distinctive ServiceImpact contribution.
- [Backstage's catalog graph](https://github.com/backstage/backstage/blob/master/docs/features/software-catalog/creating-the-catalog-graph.md) displays declared catalog relationships and ownership. It is useful as a source for explicit service identity mapping, while runtime telemetry remains a separate evidence source.
- Karto's hackathon story centered on checking agent/tool evidence and showing how an evidence graph changed a particular test outcome. OpsVault focused on relating alerts, deployments and dependencies to investigate a suspect change. Their demos make an old-method failure visible. ServiceImpact's promising overlap is cross-checking declared dependencies and operational evidence with provenance, while preserving a replayable audit trail. The current project has not yet demonstrated a controlled comparison against a baseline.
- Vine Context demonstrated offline multi-agent shared memory and conflict retention. MyHealthCoach/Klarbefund demonstrated local health-document provenance and a no-install walkthrough. Their strengths are product-specific. They are not a reason to add agents or health features to ServiceImpact.

### Recommendation

Keep the project positioned as an evidence-linked incident triage companion that can connect declared dependency/configuration data with supplied runtime evidence. It should complement existing observability products. The OTel experiment is a feasibility lab, not an integration claim. The potential differentiator needs a controlled replay where the static alert-volume baseline recommends one investigation order and explicit dependency plus runtime evidence changes that order, with a no-runtime-evidence case that refuses to claim root cause. That experiment should use fixed, inspectable synthetic records and define the decision criteria before measuring anything.

The 2.1.1 evidence-export direction withstands the browser acceptance at a basic usability level. Its integrity and schema guarantees do not withstand the reproduced source-authenticity mutation, and its trace-correlation label exceeds what the data model proves. Do not promote those claims until the P1 findings are fixed and adversarial tests pass.

### Suggested 2.2 order

1. Fix identity consistency and validate the complete evidence package against the declared JSON Schema. Add tests for conflicting alert/event identities, nested malformed values, enum constants and controlled CLI rejection.
2. Narrow trace semantics and labels. Add first-class OTel resource identity and span kind only with explicit catalog mapping and fixtures covering client/server pairs, links, parallel branches and missing spans. Keep missing telemetry distinct from a negative runtime assertion.
3. Build the baseline-vs-evidence replay with a predeclared expected decision and a refusal case. Report the scenario and observed output. Avoid generalized accuracy or improvement percentages until there is a representative test set and an appropriate repeated-measures design.

## Scope and unperformed work

This review did not modify the investigation, verifier or schema implementation. It records the P1s before remediation as requested. It did not merge the Draft PR. Browser acceptance exercised the current UI and did not certify browser compatibility beyond the tested desktop session. The synthetic lab does not claim production trace completeness or root-cause accuracy.

## Validation record

- Existing project suite, run in WSL with `.venv-serviceimpact/bin/python -m pytest -q`: **36 passed, 13 subtests passed** in 9.45 seconds.
- OTel lab, run in WSL with `.venv-serviceimpact/bin/python experiments/otel_local_services.py`: completed with all built-in assertions passing, 5 scenario outcomes, 16 OTLP export requests and 16 exported spans.
- `git diff --check`: passed before final commit.
- Browser download verifier and tamper outcomes are recorded in Part B. The changed source-authenticity declaration passing verification is an expected reproduced defect, not a passing integrity test.
