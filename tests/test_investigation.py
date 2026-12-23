import json
import unittest
from pathlib import Path
import tempfile

from service_impact.astronomy import initialize
from service_impact.db import connect
from service_impact.investigation import IncidentInputError, investigate
import relate

ROOT = Path(__file__).resolve().parents[1]


class InvestigationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "db"
        initialize(self.db)
        self.connection = relate.connect(str(self.db))
        self.addCleanup(self.connection.close)
        fixture = json.loads((ROOT / "fixtures" / "incident-replay.json").read_text())
        timestamps = {
            "pg-probe": "2026-12-22T03:00:05Z",
            "catalog-db-error": "2026-12-22T03:00:10Z",
            "frontend-catalog-error": "2026-12-22T03:00:15Z",
            "alert-1": "2026-12-22T03:00:20Z",
        }
        self.payload = {"events": [
            {("type" if key == "kind" else key): value for key, value in event.items() if key != "second"}
            | {"timestamp": timestamps[event["id"]]}
            | {"request_id": "req-demo"}
            for event in fixture["events"][:4]
        ]}

    def test_generic_json_creates_one_evidence_lead(self):
        result = investigate(self.connection, self.payload)
        self.assertEqual(result["symptom"], "component:default/frontend")
        self.assertEqual(result["status"], "prioritize_investigation")
        self.assertEqual({row["resource"] for row in result["candidates"] if row["state"] == "request_correlated"},
                         {"resource:default/astronomy-db"})
        self.assertIsNone(result["confirmed_root_cause"])

    def test_no_runtime_chain_and_bad_order_do_not_prioritize(self):
        self.payload["events"] = [self.payload["events"][-1]]
        self.assertEqual(investigate(self.connection, self.payload)["status"],
                         "insufficient_or_conflicting_evidence")
        self.payload["events"].extend([
            {"id": "probe", "timestamp": "2026-12-22T03:00:30Z", "type": "probe_failure",
             "source": "resource:default/astronomy-db"},
            {"id": "db-error", "timestamp": "2026-12-22T03:00:10Z", "type": "dependency_error",
             "source": "component:default/product-catalog", "target": "resource:default/astronomy-db"},
            {"id": "front-error", "timestamp": "2026-12-22T03:00:15Z", "type": "dependency_error",
             "source": "component:default/frontend", "target": "component:default/product-catalog"},
        ])
        self.assertNotEqual(investigate(self.connection, self.payload)["status"], "prioritize_investigation")

    def test_validation_covers_duplicates_unknown_and_timezone(self):
        for mutate, message in [
            (lambda data: data["events"].append(data["events"][0].copy()), "Duplicate event id"),
            (lambda data: data["events"][0].update(source="component:default/ghost"), "Unknown source entity"),
            (lambda data: data["events"][0].update(timestamp="2026-12-22T03:00:05"), "timezone-aware"),
            (lambda data: data["events"][0].update(type="log_line"), "Unsupported event type"),
        ]:
            payload = json.loads(json.dumps(self.payload))
            mutate(payload)
            with self.subTest(message=message), self.assertRaisesRegex(IncidentInputError, message):
                investigate(self.connection, payload)

    def test_time_only_events_are_temporal_coincidence(self):
        data = json.loads(json.dumps(self.payload))
        for event in data["events"]:
            event.pop("request_id", None)
        result = investigate(self.connection, data)
        self.assertTrue(all(item["state"] == "temporal_coincidence" for item in result["candidates"]))
        self.assertEqual(result["status"], "insufficient_or_conflicting_evidence")

    def test_different_request_ids_do_not_join_by_time(self):
        data = json.loads(json.dumps(self.payload))
        for index, event in enumerate(data["events"]):
            event["request_id"] = f"req-{index}"
        result = investigate(self.connection, data)
        self.assertFalse(any(item["state"] == "request_correlated" for item in result["candidates"]))

    def test_two_alerts_remain_separate_incident_contexts(self):
        data = json.loads(json.dumps(self.payload))
        for event in data["events"]:
            event.pop("request_id", None)
            event["incident_id"] = "incident-a"
        second = [{**event, "id": "second-" + event["id"], "incident_id": "incident-b"} for event in data["events"]]
        data["events"].extend(second)
        result = investigate(self.connection, data)
        self.assertEqual(result["status"], "multiple_incidents")
        self.assertEqual({context["incident_id"] for context in result["incident_contexts"]}, {"incident-a", "incident-b"})
        self.assertTrue(all(candidate["context_id"] in {"incident-a", "incident-b"} for candidate in result["candidates"]))

    def test_trace_requires_exact_parent_span_chain(self):
        data = json.loads(json.dumps(self.payload))
        for event in data["events"]:
            event.pop("request_id", None)
            event["trace_id"] = "trace-ok"
        data["events"][0].update(span_id="span-probe")
        data["events"][1].update(span_id="span-db", parent_span_id="span-probe")
        data["events"][2].update(span_id="span-service", parent_span_id="span-db")
        result = investigate(self.connection, data)
        self.assertIn("trace_correlated", {item["state"] for item in result["candidates"]})
        data["events"][2]["parent_span_id"] = "missing-parent"
        result = investigate(self.connection, data)
        self.assertIn("conflicting_evidence", {item["state"] for item in result["candidates"]})

    def test_duplicate_span_ids_are_preserved_as_conflicts(self):
        data = json.loads(json.dumps(self.payload))
        for event in data["events"]:
            event.pop("request_id", None)
            event["trace_id"] = "trace-duplicate"
            event["span_id"] = "same-span"
        result = investigate(self.connection, data)
        self.assertTrue(all(item["state"] == "conflicting_evidence" for item in result["candidates"]))

    def test_two_independent_supported_resources_are_ambiguous(self):
        events = self.payload["events"]
        events.extend([
            {"id": "valkey-probe", "timestamp": "2026-12-22T03:00:04Z",
             "type": "probe_failure", "source": "resource:default/valkey-cart", "request_id": "req-demo"},
            {"id": "cart-error", "timestamp": "2026-12-22T03:00:08Z",
             "type": "dependency_error", "source": "component:default/cart", "request_id": "req-demo",
             "target": "resource:default/valkey-cart"},
            {"id": "front-cart", "timestamp": "2026-12-22T03:00:12Z",
             "type": "dependency_error", "source": "component:default/frontend", "request_id": "req-demo",
             "target": "component:default/cart"},
        ])
        result = investigate(self.connection, self.payload)
        self.assertEqual(result["status"], "multiple_supported_candidates")
        self.assertEqual({row["resource"] for row in result["candidates"] if row["state"] == "request_correlated"},
                         {"resource:default/astronomy-db", "resource:default/valkey-cart"})
