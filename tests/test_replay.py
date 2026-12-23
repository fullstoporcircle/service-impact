"""Integration tests for the synthetic replay and its evidence threshold."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

import relate

from service_impact.replay import compare

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "incident-replay.json"
POSTGRES = "resource:default/astronomy-db"
VALKEY = "resource:default/valkey-cart"


class ReplayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.db = Path(folder.name)
        with zipfile.ZipFile(ROOT / "demo" / "astronomy-relate-store.zip") as archive:
            archive.extractall(cls.db)
        cls.connection = relate.connect(str(cls.db), read_only=True)
        cls.addClassCleanup(cls.connection.close)

    def setUp(self):
        self.fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_same_alerts_different_evidence(self):
        supported = compare(self.connection, self.fixture, [])
        missing = compare(self.connection, self.fixture, self.fixture["cases"]["topology-only"])
        self.assertEqual(supported["alert_volume_baseline"], missing["alert_volume_baseline"])
        self.assertEqual(supported["alert_volume_baseline"][0], {
            "source": "component:default/frontend", "count": 4,
        })
        self.assertEqual(supported["potential_impact"], missing["potential_impact"])
        self.assertEqual([row["resource"] for row in missing["potential_impact"]], [POSTGRES, VALKEY])
        self.assertEqual(supported["status"], "investigate_upstream")
        self.assertEqual(supported["first_check"], POSTGRES)
        self.assertEqual(len(supported["supported_paths"]), 1)
        self.assertEqual(
            [event["id"] for event in supported["supported_paths"][0]["events"]],
            ["pg-probe", "catalog-db-error", "frontend-catalog-error", "alert-1"],
        )
        self.assertEqual(missing["status"], "insufficient_runtime_evidence")
        self.assertEqual(missing["supported_paths"], [])
        self.assertIsNone(missing["first_check"])
        for result in (supported, missing):
            self.assertIsNone(result["confirmed_root_cause"])

    def test_missing_middle_hop_or_wrong_time_abstains(self):
        for event_id, second in [("catalog-db-error", 4), ("frontend-catalog-error", 21)]:
            with self.subTest(event=event_id):
                replay = copy.deepcopy(self.fixture)
                next(event for event in replay["events"] if event["id"] == event_id)["second"] = second
                result = compare(self.connection, replay, [])
                self.assertEqual(result["status"], "insufficient_runtime_evidence")
                self.assertIsNone(result["first_check"])
        result = compare(self.connection, self.fixture, ["catalog-db-error"])
        self.assertEqual(result["status"], "insufficient_runtime_evidence")

    def test_two_supported_resources_leave_priority_unresolved(self):
        cart = "component:default/cart"
        self.fixture["events"].extend([
            {"id": "valkey-probe", "second": 5, "kind": "probe_failure", "source": VALKEY},
            {"id": "cart-valkey", "second": 10, "kind": "dependency_error", "source": cart, "target": VALKEY},
            {"id": "frontend-cart", "second": 15, "kind": "dependency_error",
             "source": self.fixture["symptom"], "target": cart},
        ])
        result = compare(self.connection, self.fixture, [])
        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual({lead["resource"] for lead in result["supported_paths"]}, {POSTGRES, VALKEY})
        self.assertIsNone(result["first_check"])
        self.assertIsNone(result["confirmed_root_cause"])

    def test_cli_replays_read_only_snapshot(self):
        run = subprocess.run(
            [sys.executable, "-m", "service_impact.replay", "--db", str(self.db),
             "--fixture", str(FIXTURE), "--case", "topology-only"],
            check=True, capture_output=True, text=True,
        )
        self.assertEqual(json.loads(run.stdout)["status"], "insufficient_runtime_evidence")
