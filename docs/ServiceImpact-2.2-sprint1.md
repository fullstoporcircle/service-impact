# ServiceImpact 2.2 — Sprint 1: Evidence Integrity & Identity Consistency

Base commit: `ead8ce7afdbc146411a8eb4fb38416a01e212bdd`  
Branch: `incident-replay-evidence`  
Scope: repair the two P1 findings from the 2.1.2 review. No OTel Connector, benchmark changes, product repositioning, or master changes were made.

## Root causes

### Identity consistency

`investigate` selected the first populated field in the order `incident_id`, `trace_id`, `request_id`, `correlation_id`, then scoped records on that single field. The later request/trace checks did not compare every other identity supplied on both records. As a result, a record could share one identifier with an alert and disagree on another while still participating in a candidate path.

### Evidence package validation

`verify_package` had a hand-written top-level presence/type check. It did not execute the Draft 2020-12 schema and dereferenced nested values before checking their shape. Enum and const constraints, nested arrays, and malformed graph records were therefore not consistently rejected. Some malformed objects could escape as unhandled exceptions. The verifier also returned a broad `valid` flag while reporting `source_authenticity` separately.

## Repair

### Identity comparison and data model

Added `compare_identity(alert, event)` and per-field identity checks. For each of `incident_id`, `trace_id`, `request_id`, and `correlation_id`, a field is:

- `MATCH` when both sides provide the same non-empty value
- `CONFLICT` when both provide values that differ
- `UNKNOWN` when either side omits the value

The overall pair status is `CONFLICT` if any shared field conflicts. It is `MATCH` when at least one field matches and none conflict. It is `UNKNOWN` when no field can be compared. Missing fields remain compatible with older inputs. A `MATCH` on a shared incident ID alone still does not satisfy the existing runtime trace/request-chain requirement.

Only pair status `MATCH` records enter the alert's correlation scope. Records with relevant conflicts are surfaced as `identity_conflict:<event_id>:<field>` and cannot support a candidate. `UNKNOWN` records are not considered confirmed associations. Each incident context exposes `identity_checks`, including the four per-field states for each input event.

### JSON Schema and verifier results

Added `jsonschema>=4.21,<5` and `Draft202012Validator` with date-time format checking. The complete package envelope is checked against `schemas/evidence-package-1.1.schema.json` before any nested object is dereferenced. The schema now describes the nested runtime, events, graph nodes/edges, candidates, supporting/missing/conflicting evidence, provenance, runbooks, analysis and identity-check structures. Required fields, types, enums, const values, and object boundaries are enforced. The package-level `additionalProperties: true` remains as declared by the existing 1.1 schema. The root envelope, integrity object and nested structures reject undeclared properties.

The schema is included in the Python package at `src/service_impact/schemas/evidence-package-1.1.schema.json`. A regression test checks it remains byte-identical to the repository schema under `schemas/`.

Successful verification reports four independent dimensions:

| Dimension | Success value | Meaning |
| --- | --- | --- |
| `schema_validity` | `VALID` | The complete document conforms to Draft 2020-12 schema 1.1. |
| `content_integrity` | `VALID` | The canonical outer digest, graph digest and investigation ID agree with their content. |
| `replay_consistency` | `MATCH` | Current replay and derived fields agree with the exported result. |
| `source_authenticity` | `NOT_VERIFIED` | No signature or external trust anchor authenticates who supplied the data. |

Rejected packages raise `EvidenceVerificationError`, still a `ValueError` subclass for callers that already catch `ValueError`. Its `dimensions` field distinguishes `INVALID`, `MISMATCH`, `ERROR`, and `NOT_CHECKED`. The CLI prints a JSON rejection object and exits 1 without a traceback. The broad `valid` result field was removed. The existing `replayed` boolean remains for simple client compatibility, while `replay_consistency` is authoritative.

SHA-256 only checks that the digest matches the bytes under the canonicalization rule. It does not identify or authenticate the source. `source_authenticity` remains `NOT_VERIFIED` even when all package checks pass.

## Key code changes

- `src/service_impact/investigation.py` compares all four identities, filters conflicting pairs, surfaces conflict fields, and returns per-event identity diagnostics.
- `schemas/evidence-package-1.1.schema.json` now defines the nested 1.1 shapes and constraints.
- `src/service_impact/evidence.py` runs the actual Draft 2020-12 validator before integrity and replay checks. Failures carry separate result dimensions.
- `pyproject.toml` declares the validator dependency and includes the packaged schema.
- `tests/test_investigation.py` adds adversarial identity tests.
- `tests/test_evidence.py` adds nested schema, constants, enum, digest/replay dimensions, CLI safety and schema packaging tests.

## Regression and validation

New identity tests cover shared incident with different request IDs, shared incident with different trace IDs, shared request with different correlation IDs, partially missing identities, all-field agreement, a single shared identity, and multiple simultaneous conflicting fields. They also assert that unknown fields remain `UNKNOWN` and conflicting pairs cannot create `trace_correlated` or `request_correlated` candidates.

Evidence tests cover a valid package, event mutation, missing required fields, invalid `source_authenticity`, invalid `analysis_status`, malformed graph nodes and edges, malformed events and evidence items, controlled CLI failure, separate dimension values, and normal replay.

Run in WSL from the repository root:

```bash
.venv-serviceimpact/bin/python -m pytest -q
```

Latest full Python suite result: **46 passed, 22 subtests passed**. The earlier focused identity/evidence run passed **19 tests and 17 subtests** before the final schema-package and compatibility additions. Existing project test files remain in place.

## Compatibility risks and limits

- Evidence output now adds `identity_checks` under each incident context. A 2.1.1 package that predates that diagnostic can still replay if its existing analysis is otherwise unchanged. A fixture regression covers this additive case. Historical evidence whose formerly supported path conflicts under the corrected identity rules will fail replay, which is intentional.
- Callers that depend on the old broad `valid` key need to move to the four result dimensions. `replayed` remains, but downstream status should use `replay_consistency`.
- Full nested validation tightens acceptance of malformed or previously tolerated 1.1 documents. Unknown top-level package properties remain allowed because the published package schema declares `additionalProperties: true` there.
- The verifier has no cryptographic source authentication. A digest can be recomputed by whoever edits a file.
- The analysis still treats IDs as opaque exact strings. This sprint does not add incident clustering, OTel resource mapping, span-kind modeling, retries, or clock correction.
- The report does not claim independent validation of every provenance evidence object's domain-specific vocabulary. Those opaque provenance records remain objects, while their containing graph/evidence structures and required fields are validated.

## Remaining work

This sprint resolves the two assigned P1s at the verifier and correlation layer. The separate 2.1.2 finding about general OpenTelemetry service-call semantics remains. A later, explicitly scoped task should decide whether to rename/narrow the trace label or introduce a versioned event model with resource identity and span kind. No connector work was started here.
