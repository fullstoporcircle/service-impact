# ServiceImpact — Evidence-driven Incident Impact Analysis

ServiceImpact investigates **potential** service impact using an embedded Relate graph. It imports a controlled Backstage Catalog snapshot and shows the declared dependency paths, simulated owners and runbooks associated with a selected resource. A graph path is evidence of a configured dependency, not proof that a service failed or that an incident was caused by the selected resource.

[Watch the 1:50 demo](demo/serviceimpact-demo-final.mp4).

## Problem

When a database or other infrastructure resource may be unavailable, an engineer needs to identify connected services and find the evidence and ownership needed to investigate. A static list of components does not show which dependency paths connect a service to that resource.

## Solution and key features

Select a resource and a bounded hop count; inspect direct and indirect potential impact, the directed dependency paths, their companion configuration evidence, and recorded ownership and runbooks. The included sample uses simulated owners and runbooks and never establishes an actual outage or its cause. The [demo video](demo/serviceimpact-demo-final.mp4) and [recording script](docs/demo-script.md) show the workflow; the video has no audio.

## Quick start: inspect the persistent demo store

The official demo uses the included persistent Relate store. This clone → install → extract → verify → launch sequence opens the supplied graph; you do not need to initialize or rebuild it.

```bash
git clone https://github.com/fullstoporcircle/service-impact.git
cd service-impact
python3 -m venv .venv-relate
.venv-relate/bin/python -m pip install 'relate-db==1.6.0' 'PyYAML==6.0.2' 'jsonschema>=4.21,<5'
export PYTHONPATH="$PWD/src"
mkdir -p demo/astronomy-relate-store
python3 -m zipfile -e demo/astronomy-relate-store.zip demo/astronomy-relate-store
.venv-relate/bin/python data/otel-catalog/verify_dataset.py --db "$PWD/demo/astronomy-relate-store"
.venv-relate/bin/python -m service_impact.web_app --db "$PWD/demo/astronomy-relate-store" --port 8501
```

Open `http://127.0.0.1:8501` and stop the server with Ctrl-C. Requirements are Linux/WSL, Python 3.11, and a browser. The app has no LLM or external database-server requirement. The Web UI uses Python's standard-library HTTP server and serves a local HTML/SVG interface.

## How are you using Relate, and why?

ServiceImpact uses Relate as an embedded graph database for the demo's persistent, inspectable service catalog. Its official snapshot is a **persistent directory-based store**: the extracted directory contains Relate's schema, manifest, node and relationship Parquet segments, and WAL/lock metadata. This differs from the in-memory `:memory:` connection used by a unit test, which is gone when the process exits. Relate 1.6.0 also supports a single-file `.rl` store; this project uses the directory layout instead. The directory-backed store remains available after the app exits and can be reopened. We chose this mode so judges can restart the app and inspect the underlying graph directly with Relate's Python API.

The application graph has four node kinds: `Component` entities are stored as `Service` nodes; `Resource` represents infrastructure such as PostgreSQL or Valkey; `Group` entities are stored as `Team` nodes; and `Runbook` nodes contain the simulated investigation guidance. Relations are directed:

- `Service -[:DEPENDS_ON]-> Resource` means the service declares a dependency on that resource. In the curated graph, dependency chains can also connect one service to another.
- `Service -[:OWNED_BY]-> Team` records the catalog ownership association; the demo teams and owners are simulated.
- `Service -[:HAS_RUNBOOK]-> Runbook` associates the service with a runbook; both included runbooks are simulated demo material.

Relate provides graph persistence, Cypher relationship queries and bounded multi-hop traversal. Python validates and imports the catalog, reconstructs cycle-safe simple paths, matches companion evidence, and classifies returned services as direct or indirect. The Web interface supports investigation interactions, renders the graph, and presents matching evidence in the Evidence Inspector. Path reconstruction, impact classification, evidence matching and the Inspector are application features, not native Relate features.

## Persistent Store: open and inspect it directly

The checked-in archive `demo/astronomy-relate-store.zip` is a 4,229-byte ZIP containing the persistent directory store. The Quick Start extracts it to `demo/astronomy-relate-store/`. The app opens that directory read-only; it does not initialize or overwrite the snapshot.

Use Relate's Python API to open the extracted store and inspect its nodes and directed relationships:

```bash
.venv-relate/bin/python - <<'PY'
import relate

connection = relate.connect("demo/astronomy-relate-store", read_only=True)
try:
    for label in ("Service", "Resource", "Team", "Runbook"):
        rows = connection.execute(
            f"MATCH (n:{label}) RETURN n.id AS id, n.name AS name ORDER BY id"
        ).fetchall()
        print(label, rows)
    for relation in ("DEPENDS_ON", "OWNED_BY", "HAS_RUNBOOK"):
        rows = connection.execute(
            f"MATCH (a)-[:{relation}]->(b) "
            "RETURN a.id AS source, b.id AS target ORDER BY source, target"
        ).fetchall()
        print(relation, rows)
finally:
    connection.close()
PY
```

The API calls and read-only mode above match Relate 1.6.0 and the application's `relate.connect(str(path), read_only=True)` usage. For reproducibility and graph checks, run `verify_dataset.py` as shown in Quick Start. The extracted snapshot contains simulated demo information, not production data.

## Demo scenarios

Choose four hops and analyze each resource. PostgreSQL (`astronomy-db`) returns **1 direct** service (`product-catalog`) and **3 indirect** services (`checkout`, `frontend`, `recommendation`). Valkey (`valkey-cart`) returns **1 direct** service (`cart`) and **2 indirect** services (`checkout`, `frontend`). These results describe potential impact in the declared dependency graph; they are not real-time failure detection, evidence of an actual outage, or proof of real failure propagation. Services not reached within the selected graph and depth are not thereby proven healthy.

The resource preset buttons select the resource and run the four-hop query when available. Selecting a service shows its paths; selecting a path or edge opens the related `edges.json` evidence and pinned source references. Evidence is a companion file, not stored in Relate. The application matches it only when catalog nodes, properties and relationships match the curated snapshot; that match does not independently prove the store's origin. Evidence describes configured endpoints, not observed traffic. For the timed walkthrough and recording cues, see the [demo script](docs/demo-script.md).

## Incident replay experiment

Replay the same synthetic alert burst against the checked-in Astronomy Shop graph.
From the repository root, use the extracted store and environment from Quick Start:

```bash
.venv-relate/bin/python -m service_impact.replay --db demo/astronomy-relate-store --fixture fixtures/incident-replay.json --case with-evidence
.venv-relate/bin/python -m service_impact.replay --db demo/astronomy-relate-store --fixture fixtures/incident-replay.json --case topology-only
```

Both cases reuse the same graph and the same five alert records from the
[synthetic fixture](fixtures/incident-replay.json). The only change in
`topology-only` is removal of the three runtime records. No telemetry was
collected from a running Astronomy Shop instance.

| Case | Alert-volume baseline, first check | Graph and timeline, first check |
| --- | --- | --- |
| `with-evidence` | Frontend (4 alerts, versus 1 for product-catalog) | PostgreSQL (`astronomy-db`) |
| `topology-only` | Frontend (same alerts) | No upstream priority. PostgreSQL and Valkey still have declared paths to the frontend. |

The baseline counts alert records in the same inclusive replay window (seconds
0–60) and sorts by decreasing count, then by component ID. The graph method
uses the first frontend alert as the symptom timestamp. It reuses the Relate
impact query (up to four hops), requires a failed resource probe and a
matching caller-to-dependency error on every hop, and checks that those
events occur in strictly increasing order before the symptom. The positive
case exposes `pg-probe` (5 s), `catalog-db-error` (10 s),
`frontend-catalog-error` (15 s), and `alert-1` (20 s) alongside the declared
path. The catalog edges can be checked independently against
[the configuration evidence](data/otel-catalog/provenance/edges.json).

`potential_impact` lists declared paths to the symptom service for each
resource. `supported_paths` lists paths with matching timeline records and
their event IDs. `first_check` names an upstream resource only when exactly
one resource has a supported path. Missing, misordered or competing evidence
can leave this field empty. `confirmed_root_cause` stays null in every case:
a time-ordered chain can prioritize investigation while leaving other causes
open (for example, a shared network fault). This controlled comparison tests
the output and its abstention rule. It supplies no production accuracy,
latency, or improvement estimate and does not isolate each input's contribution.
The replay assumes aligned timestamps and exact catalog IDs.

## Incident investigation workspace

Use **Investigate events** in the local Web app to start from an alerting
service. The JSON editor accepts one event array containing alert,
resource-probe-failure and declared service-to-dependency error records. Each
event has an ID, ISO 8601 timestamp with timezone, type, and exact catalog
source ID. Dependency errors also require a target ID matching an imported
`DEPENDS_ON` edge. Optional `source_ref` and `detail` fields remain visible in
the timeline. This input is validated and analyzed in memory for the request.
It is not persisted or exported.

The analysis lists every catalog path from the first alerting service to each
resource within four hops. A path becomes an investigation lead only when a
probe failure and each matching hop error appear in strictly increasing time
order before that alert. Missing events and an incomplete chain remain
potential-impact paths. More than one supported resource is surfaced as
multiple candidates. The UI links candidate paths to the graph and shows
matched events, source configuration, owners and available runbooks.

This rule is a transparent demo heuristic. Clock skew, missing telemetry,
retries, asynchronous work, shared faults and unrelated coincident failures
can all produce misleading or incomplete timelines. The application does not
infer causality or confirm a root cause. Entity IDs must be unambiguous and
match the selected catalog snapshot. Events over 256 KB, more than 500
records, unknown IDs, duplicate IDs, malformed timestamps and unsupported
event types are rejected.

The included editor sample is synthetic and can be replaced with other exact
IDs from the catalog. No agent or LLM is involved. The workbench does not yet
connect to Grafana, Jaeger, SigNoz or an OpenTelemetry collector. Teams with
those systems can use this page to reconcile imported incident events with
the separately sourced static catalog relationships, ownership and runbooks.
That bridge is the current product hypothesis. It has not been evaluated with
production telemetry or users.

## Backstage Smoke Test

The original small fixture remains separate from the official demo. Choose another fresh path:

```bash
export SMOKE_DB="$PWD/data/backstage-smoke-demo"
.venv-relate/bin/python -m service_impact.demo --db "$SMOKE_DB"
.venv-relate/bin/python -m service_impact.cli analyze --db "$SMOKE_DB" --resource resource:default/postgres --max-depth 4
.venv-relate/bin/python -m service_impact.web_app --db "$SMOKE_DB" --port 8502
```

The existing `./scripts/start-demo.sh` is also the **small Backstage Smoke Test** entry point; it does not initialize Astronomy Shop. Do not point it at the official demo database. The Smoke Test initializer is idempotent for its own identical fixture, whereas the Astronomy Shop initializer requires a new path. For a fresh Astronomy Shop store instead of the supplied snapshot, the initializer requires a **new, nonexistent** path and refuses to overwrite existing files, directories or symlinks:

```bash
.venv-relate/bin/python -m service_impact.astronomy --db "$PWD/demo/astronomy-shop-new-store"
```

The CLI can query the supplied snapshot extracted in Quick Start:

```bash
.venv-relate/bin/python -m service_impact.cli analyze --db "$PWD/demo/astronomy-relate-store" --resource resource:default/astronomy-db --max-depth 4 --json
.venv-relate/bin/python -m service_impact.cli analyze --db "$PWD/demo/astronomy-relate-store" --resource resource:default/valkey-cart --max-depth 4 --json
```

## Dataset provenance and license

ServiceImpact itself is licensed under the MIT License, Copyright (c) 2026 Yu Ding; see the root [LICENSE](LICENSE). Third-party source material in `data/otel-catalog/` is derived from connection configuration in [OpenTelemetry Astronomy Shop at commit `d5e2bd7d51a042c279bc3dd50389de20ce92f140`](https://github.com/open-telemetry/opentelemetry-demo/tree/d5e2bd7d51a042c279bc3dd50389de20ce92f140) and remains under Apache-2.0. The full upstream license is retained at [data/otel-catalog/LICENSE](data/otel-catalog/LICENSE); it applies to that third-party material and does not replace the MIT license for ServiceImpact-authored project material. See [dataset README](data/otel-catalog/README.md), [edge evidence](data/otel-catalog/provenance/edges.json), [provenance manifest](data/otel-catalog/provenance/manifest.md) and [Ground Truth](data/otel-catalog/provenance/scenarios.json). The 10 services, 2 resources and selected configured dependencies are a deliberately incomplete projection; no runtime traces were collected. The 2 owners and 2 runbooks are simulated ServiceImpact demo material, not OpenTelemetry teams or operational instructions. Kafka's asynchronous scenario is excluded from automated acceptance.

## Capabilities and boundaries

- **Implemented:** controlled Component/Resource/Group YAML import with reference validation and snapshot conflict detection; durable Relate graph; bounded 1–4 hop potential-impact queries; simple paths, owners and runbooks; CLI; local read-only Web interface with selectable graph paths and optional ownership overlay; request-scoped JSON incident events with schema, entity and declared-edge validation; path-level timeline checks and explicit multiple-candidate or evidence-gap states.
- **Not implemented or verified:** live incident detection, actual failure propagation or causality, telemetry-platform connectors, production event schemas, deployment/change correlation, clock-skew compensation, full Backstage schema, Kafka event semantics, agent/LLM integration, authentication, production deployment, concurrent writers and large-graph performance. The time-order rule is a demo heuristic.
- **Relate versus application:** Relate provides graph persistence, Cypher relationship queries and bounded traversal. Catalog validation, path extraction, evidence matching, impact classification, evidence presentation, demo initialization and simulated metadata are application code.

## Architecture

```mermaid
flowchart LR
  Catalog[Astronomy Shop Catalog] --> Importer[Snapshot importer]
  Importer --> Relate[(Relate graph)]
  Init[New database initializer] --> Relate
  Browser[Local browser] --> Web[Read-only Web interface]
  Web --> Engine[Bounded impact engine]
  Engine --> Relate
```

## Data model and investigation boundary

Backstage `Component` entities are imported as `Service` nodes, `Group` entities as `Team` nodes, alongside `Resource` and `Runbook` nodes. A service points to a dependency through `DEPENDS_ON`, to its team through `OWNED_BY`, and to a runbook through `HAS_RUNBOOK`. The initializer adds two simulated runbooks; owners are also simulated demo metadata. In the Astronomy scenario, product-catalog has the PostgreSQL runbook and cart has the Valkey runbook. Other affected services have no runbook recorded.

The impact engine uses a parameterized Relate Cypher query to obtain services that can reach the selected resource within the validated 1–4 hop bound. Python reads dependency edges and enumerates cycle-safe simple paths, classifies direct and indirect results, and queries owner/runbook context. `web_app.py` matches companion evidence against the complete catalog graph and serves the read-only local interface. Evidence is not stored in Relate. This demo does not benchmark or claim that graph queries are inherently faster.

## Third-party dependencies

The application uses `relate-db==1.6.0` (Relate, Apache-2.0) and `PyYAML==6.0.2` (MIT). ServiceImpact itself uses MIT; the curated Astronomy Shop source material in `data/otel-catalog/` retains its Apache-2.0 terms as described above. No LLM or paid service is needed to run the demo.

## Tests

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src .venv-relate/bin/python -m unittest discover -s tests -v
.venv-relate/bin/python -m pip check
```

The Python tests use isolated temporary databases; the HTTP test binds to loopback. The JavaScript geometry and interaction-state tests are separate scripts in `tests/` and require Node.js plus graph data supplied on standard input. Browser screenshots from local reviews are not part of the application. Original `experiments/` remain independent from the contest application code.

## ServiceImpact 2.1 benchmark and evidence export

The benchmark command deterministically generates ten synthetic topologies and event sets from seed `2107`, evaluates them, and writes the full input, separate scoring ground truth, method outputs, and per-scenario metrics to `benchmarks/results-2.1.json`.

```bash
PYTHONPATH=src .venv-relate/bin/python -m service_impact.benchmark --output benchmarks/results-2.1.json
```

The four methods share each scenario's catalog graph and events. Alert Count scores alert volume along graph paths. Earliest Anomaly ranks by the earliest non-alert event on each path. Static Dependency ranks paths by hop count and entity ID, without using runtime events. ServiceImpact applies the current strict probe/error/alert ordering rule. None receives ground truth. `Recall@k` and MRR are averaged across the nine scenarios with at least one acceptable object. False Lead Rate and incident-group coverage use all ten. Abstention Quality is reported only for ServiceImpact and only where the ground truth says no unique root should be asserted. Baseline ranking methods do not make evidence-support assertions, so that metric is not applicable to them.

| Method | Recall@1 | Recall@3 | MRR | False Lead Rate | Unsupported assertion | Incident-group coverage | Evidence traceability | Abstention quality |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Alert Count | 0.7778 | 0.8889 | 0.8333 | 0.20 | n/a | 0.80 | 0.00 | n/a |
| Earliest Anomaly | 0.8889 | 0.8889 | 0.8889 | 0.20 | n/a | 0.80 | 0.00 | n/a |
| Static Dependency | 0.7778 | 0.8889 | 0.8333 | 0.15 | n/a | 0.75 | 0.00 | n/a |
| ServiceImpact | 0.7778 | 0.7778 | 0.7778 | 0.15 | 0.00 | 0.65 | 0.35 | 0.875 |

The current result does **not** show a ranking advantage for ServiceImpact. Earliest Anomaly ranks first more often in this small synthetic set. ServiceImpact's measurable difference here is evidence-linked ordering and abstention. It gets 0.875 abstention quality on the eight designated no-unique-root cases and 0.35 evidence traceability, defined as the number of evidence-supported resources divided by the number of candidate resources per scenario, averaged across ten scenarios. Its unsupported-assertion count is zero because it never marks a ground-truth-ineligible resource as evidence-supported in this dataset. Ranking methods do not make that support claim, so the metric is not applicable to them. On S04, two disconnected incidents are supplied, but the current API anchors to the earliest alert and covers only one incident group. Duplicate events and unresolved aliases are rejected. Strict timestamps reject delayed or out-of-order chains, including cases where clock skew could make true order unknowable. These results are synthetic and are not production estimates.

Scenario definitions, including topology and raw events, and their ground-truth notes are included side-by-side in each report row. The benchmark method functions receive only the scenario object. Ground truth is joined after all method outputs are computed. `benchmarks/results-2.1.json` is the complete replayable run record.

### Download and verify an investigation

After running **Investigate events** in the Web application, choose **Download replayable evidence JSON**. The package preserves input events and IDs, the full catalog graph snapshot, candidate paths and states, supporting and missing event references, relationship provenance, ownership and runbooks, ruleset and runtime versions, the analysis output, and canonical SHA-256 digests.

```bash
PYTHONPATH=src .venv-relate/bin/python -m service_impact.evidence --verify downloaded-investigation.json
```

Verification checks package and graph digests, rebuilds a temporary in-memory Relate graph from the included snapshot, reruns the exported events with the recorded ruleset, and compares the result. The digest detects accidental changes when the digest is left intact. It is not a digital signature and does not authenticate who created the file. Event source references are preserved as supplied, not independently authenticated. A ruleset mismatch is rejected rather than silently replayed.

Current benchmark and export limits include exact catalog IDs only, a four-hop candidate search, no alias resolution, no deduplication, no clock-skew tolerance, and no incident splitting. S04 demonstrates that independently valid event chains can be collapsed by the current earliest-alert anchor. A replayable evidence package makes this limitation inspectable but does not fix it.
# ServiceImpact 2.1.1 evidence-correlation revision

The 2.1.1 investigation output treats catalog reachability as potential impact. Runtime path evidence is considered linked only when declared service edges match and the records share an explicit request/correlation ID, or when a trace has unique span IDs and a valid parent chain. Event timestamps are retained as event-time metadata. `observed_time` records collection time and is never used to claim causal order. Timestamp-only records are labeled `temporal_coincidence` and cannot support a runtime path.

Each alert creates its own investigation context. Contexts with explicit identities are scoped to matching records. An unassigned alert remains an isolated context. This is bounded alert-context isolation and does not claim general incident clustering or root-cause analysis. A shared request/correlation ID is a grouping signal and does not prove causality.

Run the revised synthetic benchmark with `python -m service_impact.benchmark --output benchmarks/results-2.1.1.json`. Historical `benchmarks/results-2.1.json` is retained. Ground-truth labels are stored per scenario and are never passed to the methods. Metrics use per-scenario denominators in the JSON report. The synthetic 10-scenario set is deterministic and too small to support population-level statistical claims.

Evidence packages use schema `serviceimpact-evidence/1.1`, defined in `schemas/evidence-package-1.1.schema.json`. The verifier validates required fields, replays the analysis, and checks derived candidate/evidence/provenance fields. SHA-256 detects content changes relative to the included digest. It does not authenticate the producer. Verification reports source authenticity as `NOT_VERIFIED`.

The project remains an evidence-driven incident investigation and audit workspace. It separates static dependency impact from identity-linked runtime records, exposes missing/conflicting evidence, and exports replayable evidence. OpenTelemetry ingestion, general multi-incident clustering, and confirmed root-cause attribution remain outside the implemented scope.
