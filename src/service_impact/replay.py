"""Replay a bounded synthetic incident against a read-only catalog snapshot."""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path

import relate

from .config import MAX_DEPTH
from .impact import impact


def path_evidence(path: list[str], events: list[dict], cutoff: int) -> list[dict]:
    """Find a strictly ordered probe and one dependency error for each hop."""
    chain = []
    for source, target in [(path[-1], None), *reversed(list(zip(path, path[1:])))]:
        kind = "probe_failure" if target is None else "dependency_error"
        event = next(
            (
                event for event in events
                if event["kind"] == kind
                and event["source"] == source
                and event.get("target") == target
                and (not chain or chain[-1]["second"] < event["second"])
                and event["second"] < cutoff
            ),
            None,
        )
        if event is None:
            return []
        chain.append(event)
    return chain


def compare(connection, replay: dict, omitted_ids: list[str]) -> dict:
    window_end = replay["window_end_second"]
    events = sorted(
        (
            event for event in replay["events"]
            if event["id"] not in omitted_ids and 0 <= event["second"] <= window_end
        ),
        key=lambda event: (event["second"], event["id"]),
    )
    alerts = [event for event in events if event["kind"] == "alert"]
    counts = Counter(alert["source"] for alert in alerts)
    baseline = [
        {"source": source, "count": count}
        for source, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]
    anchor = next((alert for alert in alerts if alert["source"] == replay["symptom"]), None)
    potential_impact = []
    leads = []
    resources = connection.execute("MATCH (r:Resource) RETURN r.id AS id ORDER BY id").fetchall()
    for resource in resources:
        resource_id = resource["id"]
        affected = impact(connection, resource_id, MAX_DEPTH)["affected_services"]
        paths = next(
            (item["paths"] for item in affected if item["service_id"] == replay["symptom"]),
            [],
        )
        if not paths:
            continue
        potential_impact.append({"resource": resource_id, "declared_paths": paths})
        if anchor:
            for path in paths:
                evidence = path_evidence(path, events, anchor["second"])
                if evidence:
                    leads.append({"resource": resource_id, "path": path, "events": [*evidence, anchor]})
    supported_resources = sorted({lead["resource"] for lead in leads})
    if len(supported_resources) == 1:
        status = "investigate_upstream"
        first_check = supported_resources[0]
    else:
        status = "ambiguous" if supported_resources else "insufficient_runtime_evidence"
        first_check = None
    return {
        "synthetic": True,
        "window_end_second": window_end,
        "symptom": replay["symptom"],
        "omitted_event_ids": omitted_ids,
        "alert_volume_baseline": baseline,
        "potential_impact": potential_impact,
        "supported_paths": leads,
        "status": status,
        "first_check": first_check,
        "confirmed_root_cause": None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True, help="Extracted Astronomy Shop Relate store")
    parser.add_argument("--fixture", type=Path, required=True, help="Synthetic incident JSON")
    parser.add_argument("--case", required=True, help="Case name from the fixture")
    args = parser.parse_args(argv)
    try:
        replay = json.loads(args.fixture.read_text(encoding="utf-8"))
        omitted_ids = replay["cases"][args.case]
        with closing(relate.connect(str(args.db), read_only=True)) as connection:
            result = compare(connection, replay, omitted_ids)
    except (KeyError, TypeError, ValueError, OSError, RuntimeError, relate.Error) as exc:
        parser.exit(1, f"Replay failed: {exc}\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
