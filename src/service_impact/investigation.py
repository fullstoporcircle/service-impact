"""Validate imported incident events and derive bounded, evidence-linked leads."""
from datetime import datetime
from .impact import impact


class IncidentInputError(ValueError):
    pass


def investigate(connection, payload: dict) -> dict:
    if not isinstance(payload, dict) or set(payload) != {"events"} or not isinstance(payload["events"], list):
        raise IncidentInputError("Expected a JSON object with an events array.")
    if not payload["events"] or len(payload["events"]) > 500:
        raise IncidentInputError("Provide between 1 and 500 events.")
    entities = {}
    for label in ("Service", "Resource"):
        for row in connection.execute(f"MATCH (n:{label}) RETURN n.id AS id, n.name AS name").fetchall():
            entities[row["id"]] = {"kind": label, "name": row["name"]}
    edges = {
        (row["source"], row["target"])
        for row in connection.execute(
            "MATCH (a:Service)-[:DEPENDS_ON]->(b) RETURN a.id AS source, b.id AS target"
        ).fetchall()
    }
    events = []
    seen = set()
    for index, event in enumerate(payload["events"]):
        if not isinstance(event, dict):
            raise IncidentInputError(f"Event {index + 1} must be an object.")
        allowed = {"id", "timestamp", "type", "source", "target", "source_ref", "detail"}
        if set(event) - allowed or not all(event.get(key) for key in ("id", "timestamp", "type", "source")):
            raise IncidentInputError(f"Event {index + 1} has unknown fields or is missing required fields.")
        if not all(isinstance(event[key], str) for key in ("id", "timestamp", "type", "source")):
            raise IncidentInputError(f"Event {index + 1} id, timestamp, type and source must be strings.")
        if any(key in event and not isinstance(event[key], str) for key in ("target", "source_ref", "detail")):
            raise IncidentInputError(f"Event {event['id']} target, source_ref and detail must be strings.")
        if event["id"] in seen:
            raise IncidentInputError(f"Duplicate event id: {event['id']}.")
        seen.add(event["id"])
        try:
            timestamp = datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00"))
            if timestamp.tzinfo is None or timestamp.utcoffset() is None:
                raise ValueError
        except (ValueError, AttributeError):
            raise IncidentInputError(f"Event {event['id']} needs an ISO 8601 timestamp with timezone.") from None
        kind = event["type"]
        if kind not in {"alert", "probe_failure", "dependency_error"}:
            raise IncidentInputError(f"Unsupported event type: {kind}.")
        if event["source"] not in entities:
            raise IncidentInputError(f"Unknown source entity: {event['source']}.")
        target = event.get("target")
        if kind == "dependency_error" and (target not in entities or (event["source"], target) not in edges):
            raise IncidentInputError(f"Dependency error must match a declared edge: {event['source']} -> {target}.")
        if kind == "probe_failure" and entities[event["source"]]["kind"] != "Resource":
            raise IncidentInputError("Probe failure source must be a known resource.")
        if kind in {"alert", "dependency_error"} and entities[event["source"]]["kind"] != "Service":
            raise IncidentInputError(f"{kind} source must be a known service.")
        events.append({**event, "_parsed_time": timestamp})
    events.sort(key=lambda event: (event["_parsed_time"], event["id"]))
    alerts = [event for event in events if event["type"] == "alert"]
    if not alerts:
        raise IncidentInputError("At least one alert event is required to anchor the investigation.")
    symptom = alerts[0]["source"]
    candidates = []
    for resource in sorted(key for key, value in entities.items() if value["kind"] == "Resource"):
        result = impact(connection, resource, 4)
        service_paths = next((item["paths"] for item in result["affected_services"] if item["service_id"] == symptom), [])
        for path in service_paths:
            required = []
            for upstream, downstream in reversed(list(zip(path, path[1:]))):
                required.append(("dependency_error", upstream, downstream))
            probe = [event for event in events if event["type"] == "probe_failure" and event["source"] == resource]
            matched = []
            prior = None
            for kind, source, target in required:
                match = next((event for event in events if event["type"] == kind and event["source"] == source
                              and event.get("target") == target and (prior is None or event["_parsed_time"] > prior["_parsed_time"])), None)
                if match:
                    matched.append(match)
                    prior = match
            end = alerts[0]
            ordered = bool(probe and len(matched) == len(required) and
                           probe[0]["_parsed_time"] < (matched[0]["_parsed_time"] if matched else end["_parsed_time"]) and
                           (not matched or matched[-1]["_parsed_time"] < end["_parsed_time"]))
            candidates.append({
                "resource": resource, "path": path,
                "state": "supported" if ordered else "insufficient_or_conflicting",
                "events": [{key: value for key, value in event.items() if key != "_parsed_time"}
                           for event in [*([probe[0]] if ordered else []), *(matched if ordered else []), *([end] if ordered else [])]],
                "missing": [f"probe_failure at {resource}"] * (0 if probe else 1)
                           + [f"dependency_error {a} -> {b}" for (kind, a, b), match in zip(required, matched)
                              if not any(e["type"] == kind and e["source"] == a and e.get("target") == b for e in events)]
                           + ([] if not required or len(matched) == len(required) else ["ordered timestamps before symptom alert"]),
            })
    supported = {item["resource"] for item in candidates if item["state"] == "supported"}
    status = "prioritize_investigation" if len(supported) == 1 else "multiple_supported_candidates" if supported else "insufficient_or_conflicting_evidence"
    return {
        "symptom": symptom, "status": status,
        "events": [{key: value for key, value in event.items() if key != "_parsed_time"} for event in events],
        "candidates": candidates,
        "next_steps": [
            {"action": "Review the selected declared dependency path and its source configuration.", "evidence": "catalog"},
            {"action": "Obtain missing or contradictory hop-level runtime records before prioritizing a resource.", "evidence": "events"},
        ],
        "confirmed_root_cause": None,
        "method_limit": "A timestamp-ordered evidence chain is an investigation lead, not causal proof.",
    }

