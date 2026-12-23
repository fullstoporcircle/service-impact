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
        self.assertTrue(all(check["status"] == "UNKNOWN"
                            for check in result["incident_contexts"][0]["identity_checks"]
                            if check["event_id"] != data["events"][-1]["id"]))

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

    def test_shared_incident_does_not_override_conflicting_request_or_trace(self):
        for field, bad_value in (("request_id", "req-other"), ("trace_id", "trace-other")):
            data = json.loads(json.dumps(self.payload))
            for event in data["events"]:
                event.update(incident_id="incident-shared", trace_id="trace-1", request_id="req-1")
            data["events"][1][field] = bad_value
            with self.subTest(field=field):
                result = investigate(self.connection, data)
                self.assertFalse(any(c["state"] in {"trace_correlated", "request_correlated"}
                                     for c in result["candidates"]))
                self.assertTrue(any("identity_conflict" in conflict for c in result["candidates"]
                                    for conflict in c["conflicts"]))

    def test_shared_request_does_not_override_conflicting_correlation(self):
        data = json.loads(json.dumps(self.payload))
        for event in data["events"]:
            event.update(request_id="req-1", correlation_id="corr-1")
        data["events"][2]["correlation_id"] = "corr-other"
        result = investigate(self.connection, data)
        self.assertFalse(any(c["state"] == "request_correlated" for c in result["candidates"]))

    def test_partial_identity_fields_are_unknown_and_single_identity_can_match(self):
        data = json.loads(json.dumps(self.payload))
        for event in data["events"]:
            event.pop("request_id", None)
            event["incident_id"] = "incident-1"
        data["events"][0].pop("incident_id")
        result = investigate(self.connection, data)
        checks = result["incident_contexts"][0]["identity_checks"]
        probe = next(check for check in checks if check["event_id"] == data["events"][0]["id"])
        self.assertEqual(probe["status"], "UNKNOWN")
        self.assertEqual(result["status"], "insufficient_or_conflicting_evidence")
        # A single shared request identifier is sufficient for the legacy request path.
        data["events"] = json.loads(json.dumps(self.payload["events"]))
        for event in data["events"]:
            event["request_id"] = "only-id"
        data["events"][-1]["correlation_id"] = "alert-only"
        result = investigate(self.connection, data)
        self.assertIn("request_correlated", {c["state"] for c in result["candidates"]})
        checks = result["incident_contexts"][0]["identity_checks"]
        alert_check = next(check for check in checks if check["event_id"] == data["events"][-1]["id"])
        self.assertEqual(alert_check["status"], "MATCH")
        hop_check = next(check for check in checks if check["event_id"] == data["events"][1]["id"])
        self.assertEqual(hop_check["fields"]["correlation_id"], "UNKNOWN")

    def test_all_identity_fields_match_and_multiple_conflicts_are_reported(self):
        data = json.loads(json.dumps(self.payload))
        for event in data["events"]:
            event.update(incident_id="i-1", trace_id="t-1", request_id="r-1", correlation_id="c-1")
        result = investigate(self.connection, data)
        self.assertIn("request_correlated", {c["state"] for c in result["candidates"]})
        data["events"][1].update(trace_id="t-x", correlation_id="c-x")
        result = investigate(self.connection, data)
        self.assertFalse(any(c["state"] in {"trace_correlated", "request_correlated"}
                             for c in result["candidates"]))
        reported = [value for c in result["candidates"] for value in c["conflicts"]]
        self.assertTrue(any("trace_id" in item for item in reported))
        self.assertTrue(any("correlation_id" in item for item in reported))
