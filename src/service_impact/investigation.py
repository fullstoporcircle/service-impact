"""Evidence-linked incident leads with identity-aware correlation."""
from datetime import datetime
from .impact import impact


class IncidentInputError(ValueError):
    """The submitted event payload is malformed or references invalid entities."""


IDENTITY_FIELDS = ("incident_id", "trace_id", "request_id", "correlation_id")


def compare_identity(alert: dict, event: dict) -> dict:
    """Compare every identity supplied by both records without imputing missing values."""
    fields = {}
    for field in IDENTITY_FIELDS:
        left, right = alert.get(field), event.get(field)
        fields[field] = "UNKNOWN" if not left or not right else "MATCH" if left == right else "CONFLICT"
    status = "CONFLICT" if "CONFLICT" in fields.values() else "MATCH" if "MATCH" in fields.values() else "UNKNOWN"
    return {"event_id": event["id"], "status": status, "fields": fields}


def _parse_time(value, event_id, field, required=False):
    if value is None and not required:
        return None
    if not isinstance(value, str):
        raise IncidentInputError(f"Event {event_id} {field} must be an ISO 8601 string.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError
        return parsed
    except (ValueError, AttributeError):
        raise IncidentInputError(f"Event {event_id} needs timezone-aware ISO 8601 {field}.") from None


def investigate(connection, payload: dict) -> dict:
    if not isinstance(payload, dict) or set(payload) != {"events"} or not isinstance(payload["events"], list):
        raise IncidentInputError("Expected a JSON object with an events array.")
    if not payload["events"] or len(payload["events"]) > 500:
        raise IncidentInputError("Provide between 1 and 500 events.")
    entities = {}
    for label in ("Service", "Resource"):
        for row in connection.execute(f"MATCH (n:{label}) RETURN n.id AS id, n.name AS name").fetchall():
            entities[row["id"]] = {"kind": label, "name": row["name"]}
    edges = {(row["source"], row["target"]) for row in connection.execute(
        "MATCH (a:Service)-[:DEPENDS_ON]->(b) RETURN a.id AS source, b.id AS target").fetchall()}
    events, seen = [], set()
    allowed = {"id", "timestamp", "event_time", "observed_time", "type", "source", "target", "source_ref", "detail",
               "trace_id", "span_id", "parent_span_id", "request_id", "correlation_id", "incident_id", "source_id"}
    for index, raw in enumerate(payload["events"]):
        if not isinstance(raw, dict):
            raise IncidentInputError(f"Event {index + 1} must be an object.")
        if set(raw) - allowed or not all(raw.get(k) for k in ("id", "type", "source")):
            raise IncidentInputError(f"Event {index + 1} has unknown fields or is missing required fields.")
        if any(not isinstance(v, str) for v in raw.values() if v is not None):
            raise IncidentInputError(f"Event {raw.get('id', index + 1)} fields must be strings.")
        ident = raw["id"]
        if ident in seen:
            raise IncidentInputError(f"Duplicate event id: {ident}.")
        seen.add(ident)
        if "event_time" in raw and "timestamp" in raw and raw["event_time"] != raw["timestamp"]:
            raise IncidentInputError(f"Event {ident} has conflicting timestamp and event_time values.")
        time_value = raw.get("event_time", raw.get("timestamp"))
        event_time = _parse_time(time_value, ident, "event_time", raw["type"] == "alert")
        observed_time = _parse_time(raw.get("observed_time"), ident, "observed_time")
        item = {k: v for k, v in raw.items() if k != "timestamp"}
        if event_time is not None:
            item["event_time"] = time_value
        item["_time"] = event_time
        item["_observed"] = observed_time
        if raw["type"] not in {"alert", "probe_failure", "dependency_error"}:
            raise IncidentInputError(f"Unsupported event type: {raw['type']}.")
        if raw["source"] not in entities:
            raise IncidentInputError(f"Unknown source entity: {raw['source']}.")
        target = raw.get("target")
        if raw["type"] == "dependency_error" and (target not in entities or (raw["source"], target) not in edges):
            raise IncidentInputError(f"Dependency error must match a declared edge: {raw['source']} -> {target}.")
        if raw["type"] == "probe_failure" and entities[raw["source"]]["kind"] != "Resource":
            raise IncidentInputError("Probe failure source must be a known resource.")
        if raw["type"] in {"alert", "dependency_error"} and entities[raw["source"]]["kind"] != "Service":
            raise IncidentInputError(f"{raw['type']} source must be a known service.")
        events.append(item)
    alerts = [e for e in events if e["type"] == "alert"]
    if not alerts:
        raise IncidentInputError("At least one alert event is required to anchor the investigation.")
    span_index = {}
    for e in events:
        if e.get("span_id"):
            key = (e.get("trace_id"), e["span_id"])
            span_index.setdefault(key, []).append(e)
    for e in events:
        if e.get("parent_span_id") and (not e.get("trace_id") or (e["trace_id"], e["parent_span_id"]) not in span_index):
            e["_conflict"] = "parent_span_missing"
        if e.get("span_id") and len(span_index[(e.get("trace_id"), e["span_id"])]) > 1:
            e["_conflict"] = "duplicate_span_id"

    # Each alert is its own investigation context. Every shared identity must agree.
    contexts, flattened = [], []
    for alert in sorted(alerts, key=lambda e: (e["_time"] or datetime.min.replace(tzinfo=__import__('datetime').timezone.utc), e["id"])):
        identity_checks = {event["id"]: compare_identity(alert, event) for event in events}
        scoped = [event for event in events if event is alert or identity_checks[event["id"]]["status"] == "MATCH"]
        symptom = alert["source"]
        candidates = []
        for resource in sorted(k for k, v in entities.items() if v["kind"] == "Resource"):
            paths = next((x["paths"] for x in impact(connection, resource, 4)["affected_services"] if x["service_id"] == symptom), [])
            for path in paths:
                required = [(a, b) for a, b in reversed(list(zip(path, path[1:]))) ]
                probes = [e for e in scoped if e["type"] == "probe_failure" and e["source"] == resource]
                hops = []
                for source, target in required:
                    hops.append(next((e for e in scoped if e["type"] == "dependency_error" and e["source"] == source and e.get("target") == target), None))
                relevant_conflicts = []
                for event in events:
                    if identity_checks[event["id"]]["status"] != "CONFLICT":
                        continue
                    is_probe = event["type"] == "probe_failure" and event["source"] == resource
                    is_hop = event["type"] == "dependency_error" and (event["source"], event.get("target")) in required
                    if is_probe or is_hop:
                        fields = [field for field, status_value in identity_checks[event["id"]]["fields"].items()
                                  if status_value == "CONFLICT"]
                        relevant_conflicts.extend(f"identity_conflict:{event['id']}:{field}" for field in fields)
                trace_valid = bool(alert.get("trace_id")) and bool(probes) and all(hops)
                request_key = "request_id" if alert.get("request_id") else "correlation_id" if alert.get("correlation_id") else None
                request_valid = bool(request_key) and bool(probes) and all(hops)
                conflicts = [e.get("_conflict") for e in [*probes, *(x for x in hops if x), alert] if e.get("_conflict")]
                conflicts.extend(relevant_conflicts)
                if trace_valid:
                    chain = [*probes[:1], *hops]
                    trace_valid = all(e.get("trace_id") == alert.get("trace_id") and e.get("span_id") for e in chain)
                    # Parent-child direction follows the declared path from resource toward symptom.
                    if trace_valid:
                        for child, parent in zip(chain[1:], chain[:-1]):
                            if child.get("parent_span_id") != parent.get("span_id"):
                                trace_valid = False
                                conflicts.append("span_parent_mismatch")
                    trace_valid = trace_valid and (not alert.get("span_id") or alert.get("trace_id") == chain[-1].get("trace_id"))
                if request_valid:
                    request_valid = all(e.get(request_key) == alert.get(request_key) for e in [*probes[:1], *hops])
                state = "trace_correlated" if trace_valid and not conflicts else "request_correlated" if request_valid and not conflicts else "conflicting_evidence" if conflicts else "temporal_coincidence" if any(e.get("_time") for e in scoped) else "insufficient_evidence"
                supporting = [*probes[:1], *hops, alert] if state in {"trace_correlated", "request_correlated"} else []
                candidates.append({"resource": resource, "path": path, "state": state,
                    "correlation": "trace_parent_span" if state == "trace_correlated" else request_key if state == "request_correlated" else None,
                    "events": [{k: v for k, v in e.items() if not k.startswith("_")} for e in supporting],
                    "missing": [f"probe_failure at {resource}"] * (0 if probes else 1) +
                        [f"dependency_error {a} -> {b}" for (a,b), h in zip(required,hops) if h is None] +
                        (["valid trace parent-child span chain"] if state == "temporal_coincidence" else []),
                    "conflicts": conflicts})
        supported = {c["resource"] for c in candidates if c["state"] in {"trace_correlated", "request_correlated"}}
        status = "prioritize_investigation" if len(supported) == 1 else "multiple_supported_candidates" if supported else "insufficient_or_conflicting_evidence"
        context = {"context_id": alert.get("incident_id") or alert.get("trace_id") or alert.get("request_id") or alert.get("correlation_id") or f"unassigned:{alert['id']}",
            "incident_id": alert.get("incident_id"), "symptom": symptom, "alert_id": alert["id"], "status": status,
            "identity_checks": list(identity_checks.values()), "candidates": candidates}
        for candidate in candidates:
            candidate["context_id"] = context["context_id"]
        contexts.append(context)
        flattened.extend(candidates)
    status = "multiple_incidents" if len(contexts) > 1 else contexts[0]["status"]
    return {"symptom": contexts[0]["symptom"], "status": status,
        "events": [{k:v for k,v in e.items() if not k.startswith("_")} for e in events],
        "candidates": flattened, "incident_contexts": contexts,
        "next_steps": [{"action":"Review the declared dependency path and obtain missing identity-linked runtime records.","evidence":"catalog and event identity"}],
        "confirmed_root_cause": None,
        "method_limit":"Trace or request correlation supports an investigation path only. Time proximity alone is temporal coincidence and never runtime-chain support."}
