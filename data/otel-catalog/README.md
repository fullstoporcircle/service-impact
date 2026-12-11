# Astronomy Shop — ServiceImpact controlled dataset

Derived from selected configured endpoints in [OpenTelemetry Astronomy Shop](https://github.com/open-telemetry/opentelemetry-demo) at commit `d5e2bd7d51a042c279bc3dd50389de20ce92f140`, Apache-2.0. The complete upstream Apache-2.0 license text is retained in [LICENSE](LICENSE); a request for the root NOTICE at the pinned commit returned HTTP 404. Subdirectory and third-party notices have not been verified. This is a curated projection, not the complete upstream architecture or a record of an observed outage. See [provenance/manifest.md](provenance/manifest.md) for exact evidence, limitations and notices. No trace was collected.

- `components/`, `resources/`, `groups/`: one Backstage YAML per entity. Owners are **simulated**, not OpenTelemetry teams.
- `catalog.yaml`: equivalent multi-document snapshot for the existing nonrecursive importer. `generate_catalog.py` derives both forms and the evidence list from a reviewed local mapping.
- `provenance/edges.json`: source and evidence for every imported `DEPENDS_ON`, synthetic `OWNED_BY`, and synthetic `HAS_RUNBOOK` edge. It is a companion file, not Relate data.
- `provenance/scenarios.json`: ground truth computed from the stored graph, independently checked against stored edges; non-reached means not reached within four hops, not proven healthy.
- `verify_dataset.py`: reads an existing database, `edges.json` and `scenarios.json`, and compares actual graph and query results against the checked-in evidence and Ground Truth. It does not generate or overwrite Ground Truth. From the project root, run `PYTHONPATH=src .venv-relate/bin/python data/otel-catalog/verify_dataset.py --db <existing-database>` after creating a new store with `PYTHONPATH=src .venv-relate/bin/python -m service_impact.astronomy --db <new-database>`.

## Simulated runbooks

Both are authored by ServiceImpact solely for demonstration, not upstream materials:

- `runbook:default/postgresql-triage`: check database connectivity and product-catalog health; escalate to the simulated platform team. Linked to product-catalog.
- `runbook:default/valkey-triage`: check Valkey connectivity and cart health; escalate to the simulated platform team. Linked to cart.

Kafka is excluded from the main graph and its scenario is not accepted automatically: the full overlay config includes broker connections, but producer/consumer event semantics cannot be represented without loss by the present model. No Kafka owner, incident propagation or runbook is asserted.
