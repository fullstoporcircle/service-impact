"""Portable investigation evidence packages with integrity and replay checks."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import platform
from pathlib import Path
import sys

import relate
from jsonschema import Draft202012Validator, FormatChecker

from . import __version__
from .graph_model import create_edge, create_node
from .investigation import investigate

SCHEMA_VERSION = "serviceimpact-evidence/1.1"
RULESET_VERSION = "identity-correlated-leads/1.1"
RULESET_DESCRIPTION = "Trace parent-span or shared request/correlation identity can link declared service hops. Timestamp proximity alone is temporal coincidence, not runtime-chain evidence."
SCHEMA_PATH = Path(__file__).resolve().parent / "schemas" / "evidence-package-1.1.schema.json"


class EvidenceVerificationError(ValueError):
    """Controlled verification failure with independent dimension results."""

    def __init__(self, message: str, dimensions: dict):
        super().__init__(message)
        self.dimensions = dimensions


def canonical_bytes(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def graph_snapshot(graph: dict) -> dict:
    nodes = sorted(graph["nodes"], key=lambda n: (n["kind"], n["id"]))
    edges = sorted(graph["edges"], key=lambda e: (e["type"], e["source"], e["target"]))
    return {"nodes": nodes, "edges": edges, "evidence_status": graph.get("evidence_status", "unavailable")}


def make_package(graph: dict, payload: dict, result: dict) -> dict:
    snapshot = graph_snapshot(graph)
    input_data = {"graph": snapshot, "events": payload["events"], "ruleset": RULESET_VERSION}
    investigation_id = "si-" + sha256(canonical_bytes(input_data))[:24]
    candidates = result.get("candidates", [])
    content = {
        "schema_version": SCHEMA_VERSION,
        "application_version": __version__,
        "investigation_id": investigation_id,
        "generated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "runtime": {"python": platform.python_version(), "relate": getattr(relate, "__version__", "unknown")},
        "ruleset": RULESET_VERSION,
        "analysis_rules": {"id": RULESET_VERSION, "description": RULESET_DESCRIPTION},
        "graph_sha256": sha256(canonical_bytes(snapshot)),
        "input_events": payload["events"],
        "graph_snapshot": snapshot,
        "candidate_resources": sorted({c["resource"] for c in candidates}),
        "candidate_paths": [{"resource": c["resource"], "path": c["path"], "state": c["state"]} for c in candidates],
        "supporting_events": [{"resource": c["resource"], "event_ids": [e["id"] for e in c["events"]]} for c in candidates if c["state"] in {"trace_correlated", "request_correlated"}],
        "missing_evidence": [{"resource": c["resource"], "items": c["missing"]} for c in candidates if c.get("missing")],
        "conflicting_evidence": [{"resource": c["resource"], "items": c.get("conflicts", [])} for c in candidates if c.get("conflicts")],
        "configuration_provenance": [{"source": e["source"], "target": e["target"], "evidence": e.get("evidence")} for e in snapshot["edges"] if e["type"] == "DEPENDS_ON"],
        "ownership": [{"source": e["source"], "owner": e["target"], "evidence": e.get("evidence")} for e in snapshot["edges"] if e["type"] == "OWNED_BY"],
        "runbooks": [{"service": n["id"], "items": n.get("runbooks", [])} for n in snapshot["nodes"] if n.get("runbooks")],
        "analysis_status": result.get("status"),
        "confirmed_root_cause": result.get("confirmed_root_cause"),
        "event_origin_note": "Event source_ref and detail values are preserved as supplied and are not independently authenticated.",
        "source_authenticity": "NOT_VERIFIED",
        "analysis": result,
    }
    return {"package": content, "integrity": {"algorithm": "sha256-canonical-json-v1", "digest": sha256(canonical_bytes(content))}}


def _dimensions() -> dict:
    return {"schema_validity": "NOT_CHECKED", "content_integrity": "NOT_CHECKED",
            "replay_consistency": "NOT_CHECKED", "source_authenticity": "NOT_VERIFIED"}


def _fail(message: str, dimensions: dict):
    raise EvidenceVerificationError(message, dimensions)


def verify_package(document: dict) -> dict:
    dimensions = _dimensions()
    try:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        validator = Draft202012Validator(schema, format_checker=FormatChecker())
        errors = sorted(validator.iter_errors(document), key=lambda error: tuple(str(p) for p in error.absolute_path))
        if errors:
            first = errors[0]
            location = ".".join(str(part) for part in first.absolute_path) or "$"
            dimensions["schema_validity"] = "INVALID"
            _fail(f"Evidence package schema validation failed at {location}: {first.message}", dimensions)
        dimensions["schema_validity"] = "VALID"

        content, integrity = document["package"], document["integrity"]
        expected = sha256(canonical_bytes(content))
        if integrity["digest"] != expected:
            dimensions["content_integrity"] = "INVALID"
            _fail("Evidence package integrity check failed.", dimensions)
        dimensions["content_integrity"] = "VALID"
        if content["analysis_rules"] != {"id": RULESET_VERSION, "description": RULESET_DESCRIPTION}:
            dimensions["content_integrity"] = "INVALID"
            _fail("Analysis rules description does not match the ruleset.", dimensions)
        snapshot = content["graph_snapshot"]
        if content["graph_sha256"] != sha256(canonical_bytes(snapshot)):
            dimensions["content_integrity"] = "INVALID"
            _fail("Graph snapshot digest does not match.", dimensions)
        identity = {"graph": snapshot, "events": content["input_events"], "ruleset": RULESET_VERSION}
        if content["investigation_id"] != "si-" + sha256(canonical_bytes(identity))[:24]:
            dimensions["content_integrity"] = "INVALID"
            _fail("Investigation ID does not match the exported inputs.", dimensions)

        connection = relate.connect(":memory:")
        try:
            ids = set()
            for node in snapshot["nodes"]:
                if node["id"] in ids:
                    dimensions["replay_consistency"] = "MISMATCH"
                    _fail("Invalid or duplicate graph entity in snapshot.", dimensions)
                ids.add(node["id"])
            replay_ids = set()
            for node in snapshot["nodes"]:
                if node["kind"] not in {"Service", "Resource"}:
                    continue
                replay_ids.add(node["id"])
                create_node(connection, node["kind"], {"id": node["id"], "name": node["name"],
                             "namespace": "evidence-export", "description": "", "entity_type": ""})
            for edge in snapshot["edges"]:
                if edge["type"] != "DEPENDS_ON":
                    continue
                if edge["source"] not in replay_ids or edge["target"] not in replay_ids:
                    dimensions["replay_consistency"] = "MISMATCH"
                    _fail("Invalid dependency edge in graph snapshot.", dimensions)
                create_edge(connection, edge["source"], edge["target"], "DEPENDS_ON")
            replayed = investigate(connection, {"events": content["input_events"]})
        finally:
            connection.close()
        replayed_comparison = replayed
        # 2.1.1 packages predate the additive per-field identity diagnostics.
        # Keep them replayable when their investigation result is otherwise unchanged.
        stored_contexts = content["analysis"].get("incident_contexts", [])
        if stored_contexts and all("identity_checks" not in context for context in stored_contexts):
            replayed_comparison = json.loads(canonical_bytes(replayed).decode("utf-8"))
            for context in replayed_comparison.get("incident_contexts", []):
                context.pop("identity_checks", None)
        if canonical_bytes(replayed_comparison) != canonical_bytes(content["analysis"]):
            dimensions["replay_consistency"] = "MISMATCH"
            _fail("Replayed analysis differs from the exported result.", dimensions)
        candidates = replayed.get("candidates", [])
        derived = {
            "candidate_resources": sorted({c["resource"] for c in candidates}),
            "candidate_paths": [{"resource": c["resource"], "path": c["path"], "state": c["state"]} for c in candidates],
            "supporting_events": [{"resource": c["resource"], "event_ids": [e["id"] for e in c["events"]]} for c in candidates if c["state"] in {"trace_correlated", "request_correlated"}],
            "analysis_status": replayed.get("status"), "confirmed_root_cause": replayed.get("confirmed_root_cause"),
            "missing_evidence": [{"resource": c["resource"], "items": c["missing"]} for c in candidates if c.get("missing")],
            "conflicting_evidence": [{"resource": c["resource"], "items": c.get("conflicts", [])} for c in candidates if c.get("conflicts")],
        }
        derived["configuration_provenance"] = [{"source": e["source"], "target": e["target"], "evidence": e.get("evidence")} for e in snapshot["edges"] if e["type"] == "DEPENDS_ON"]
        derived["ownership"] = [{"source": e["source"], "owner": e["target"], "evidence": e.get("evidence")} for e in snapshot["edges"] if e["type"] == "OWNED_BY"]
        derived["runbooks"] = [{"service": n["id"], "items": n.get("runbooks", [])} for n in snapshot["nodes"] if n.get("runbooks")]
        for key, value in derived.items():
            if canonical_bytes(content.get(key)) != canonical_bytes(value):
                dimensions["replay_consistency"] = "MISMATCH"
                _fail(f"Exported {key} does not match the replayed analysis.", dimensions)
        dimensions["replay_consistency"] = "MATCH"
        return {"verification_status": "CHECKS_PASSED", **dimensions,
                "replayed": True,
                "investigation_id": content["investigation_id"], "graph_sha256": content["graph_sha256"],
                "analysis_sha256": sha256(canonical_bytes(replayed)),
                "source_authenticity_note": "SHA-256 checks content consistency and does not authenticate the source."}
    except EvidenceVerificationError:
        raise
    except Exception as exc:
        dimensions["replay_consistency"] = "ERROR" if dimensions["content_integrity"] == "VALID" else dimensions["replay_consistency"]
        _fail(f"Verification failed safely ({type(exc).__name__}): {exc}", dimensions)


def write_package(path: str | Path, document: dict) -> None:
    Path(path).write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(prog="service-impact-evidence")
    parser.add_argument("--verify", required=True, help="verify and replay an exported evidence JSON package")
    args = parser.parse_args(argv)
    try:
        document = json.loads(Path(args.verify).read_text(encoding="utf-8"))
        print(json.dumps(verify_package(document), ensure_ascii=False, indent=2))
        return 0
    except EvidenceVerificationError as exc:
        print(json.dumps({"verification_status": "REJECTED", **exc.dimensions, "message": str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"verification_status": "REJECTED", **_dimensions(), "message": f"Verification failed safely: {exc}"}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
