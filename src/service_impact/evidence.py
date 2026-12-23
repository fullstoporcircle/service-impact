"""Portable investigation evidence packages with integrity and replay checks."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import platform
from pathlib import Path
import sys

import relate

from . import __version__
from .graph_model import create_edge, create_node
from .investigation import investigate

SCHEMA_VERSION = "serviceimpact-evidence/1.1"
RULESET_VERSION = "identity-correlated-leads/1.1"
RULESET_DESCRIPTION = "Trace parent-span or shared request/correlation identity can link declared service hops. Timestamp proximity alone is temporal coincidence, not runtime-chain evidence."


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


def verify_package(document: dict) -> dict:
    if not isinstance(document, dict) or set(document) != {"package", "integrity"}:
        raise ValueError("Expected evidence package envelope with package and integrity fields.")
    content, integrity = document["package"], document["integrity"]
    if not isinstance(content, dict) or not isinstance(integrity, dict):
        raise ValueError("Malformed evidence package envelope.")
    expected = sha256(canonical_bytes(content))
    if integrity.get("algorithm") != "sha256-canonical-json-v1" or integrity.get("digest") != expected:
        raise ValueError("Evidence package integrity check failed.")
    if content.get("schema_version") != SCHEMA_VERSION or content.get("ruleset") != RULESET_VERSION:
        raise ValueError("Unsupported evidence schema or ruleset version.")
    if content.get("analysis_rules") != {"id": RULESET_VERSION, "description": RULESET_DESCRIPTION}:
        raise ValueError("Analysis rules description does not match the ruleset.")
    required = {"schema_version": str, "application_version": str, "investigation_id": str, "generated_at": str,
        "runtime": dict, "ruleset": str, "analysis_rules": dict, "graph_sha256": str, "input_events": list,
        "graph_snapshot": dict, "candidate_resources": list, "candidate_paths": list, "supporting_events": list,
        "missing_evidence": list, "conflicting_evidence": list, "configuration_provenance": list,
        "ownership": list, "runbooks": list, "analysis_status": str, "confirmed_root_cause": (str, type(None)),
        "source_authenticity": str, "analysis": dict}
    for key, kind in required.items():
        if key not in content:
            raise ValueError(f"Evidence package is missing required field: {key}.")
        if not isinstance(content[key], kind):
            raise ValueError(f"Evidence package field has invalid type: {key}.")
    snapshot = content.get("graph_snapshot")
    if not isinstance(snapshot, dict) or content.get("graph_sha256") != sha256(canonical_bytes(snapshot)):
        raise ValueError("Graph snapshot digest does not match.")
    identity={"graph":snapshot,"events":content.get("input_events"),"ruleset":RULESET_VERSION}
    if content.get("investigation_id") != "si-"+sha256(canonical_bytes(identity))[:24]:
        raise ValueError("Investigation ID does not match the exported inputs.")
    if not isinstance(snapshot.get("nodes"), list) or not isinstance(snapshot.get("edges"), list):
        raise ValueError("Graph snapshot is incomplete.")
    connection = relate.connect(":memory:")
    try:
        ids = set()
        for node in snapshot["nodes"]:
            if not isinstance(node.get("id"), str) or node["id"] in ids:
                raise ValueError("Invalid or duplicate graph entity in snapshot.")
            ids.add(node["id"])
        replay_ids=set()
        for node in snapshot["nodes"]:
            if node.get("kind") not in {"Service", "Resource"}: continue
            replay_ids.add(node["id"])
            create_node(connection, node["kind"], {"id": node["id"], "name": node.get("name", ""),
                         "namespace": "evidence-export", "description": "", "entity_type": ""})
        for edge in snapshot["edges"]:
            if edge.get("type") != "DEPENDS_ON": continue
            if edge.get("source") not in replay_ids or edge.get("target") not in replay_ids:
                raise ValueError("Invalid dependency edge in graph snapshot.")
            create_edge(connection, edge["source"], edge["target"], "DEPENDS_ON")
        replayed = investigate(connection, {"events": content.get("input_events")})
    finally:
        connection.close()
    matches = canonical_bytes(replayed) == canonical_bytes(content.get("analysis"))
    if not matches:
        raise ValueError("Replayed analysis differs from the exported result.")
    candidates=replayed.get("candidates",[])
    derived={
        "candidate_resources":sorted({c["resource"] for c in candidates}),
        "candidate_paths":[{"resource":c["resource"],"path":c["path"],"state":c["state"]} for c in candidates],
        "supporting_events":[{"resource":c["resource"],"event_ids":[e["id"] for e in c["events"]]} for c in candidates if c["state"] in {"trace_correlated","request_correlated"}],
        "analysis_status":replayed.get("status"),
        "confirmed_root_cause":replayed.get("confirmed_root_cause"),
        "missing_evidence":[{"resource":c["resource"],"items":c["missing"]} for c in candidates if c.get("missing")],
        "conflicting_evidence":[{"resource":c["resource"],"items":c.get("conflicts",[])} for c in candidates if c.get("conflicts")],
    }
    provenance=[{"source":e["source"],"target":e["target"],"evidence":e.get("evidence")} for e in snapshot["edges"] if e["type"]=="DEPENDS_ON"]
    ownership=[{"source":e["source"],"owner":e["target"],"evidence":e.get("evidence")} for e in snapshot["edges"] if e["type"]=="OWNED_BY"]
    runbooks=[{"service":n["id"],"items":n.get("runbooks",[])} for n in snapshot["nodes"] if n.get("runbooks")]
    derived.update(configuration_provenance=provenance, ownership=ownership, runbooks=runbooks)
    for key,value in derived.items():
        if canonical_bytes(content.get(key)) != canonical_bytes(value):
            raise ValueError(f"Exported {key} does not match the replayed analysis.")
    return {"valid": True, "replayed": True, "content_integrity": "VALID", "schema_validity": "VALID", "source_authenticity": "NOT_VERIFIED", "replay_consistency": "MATCH",
            "investigation_id": content["investigation_id"],
            "graph_sha256": content["graph_sha256"], "analysis_sha256": sha256(canonical_bytes(replayed))}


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
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError, relate.Error) as exc:
        print(f"Verification failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
