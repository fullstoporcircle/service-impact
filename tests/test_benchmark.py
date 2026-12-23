import unittest

from service_impact.benchmark import run_benchmark


class BenchmarkTests(unittest.TestCase):
    def test_ten_seeded_scenarios_are_repeatable_and_expose_boundaries(self):
        first=run_benchmark();second=run_benchmark()
        self.assertEqual(first,second)
        self.assertEqual(first["scenario_count"],10)
        rows={row["scenario"]["id"]:row for row in first["scenarios"]}
        self.assertEqual(rows["S03"]["methods"]["service_impact"]["status"],"multiple_supported_candidates")
        self.assertIn("incident_group_coverage",rows["S04"]["methods"]["service_impact"]["metrics"])
        self.assertEqual(rows["S04"]["methods"]["service_impact"]["status"],"multiple_incidents")
        self.assertEqual(rows["S04"]["methods"]["service_impact"]["metrics"]["incident_group_coverage"],1.0)
        self.assertEqual(rows["S05"]["methods"]["service_impact"]["status"],"insufficient_or_conflicting_evidence")
        self.assertEqual(rows["S07"]["methods"]["service_impact"]["status"],"input_rejected")
        self.assertEqual(rows["S08"]["methods"]["service_impact"]["status"],"input_rejected")
        self.assertEqual(rows["S09"]["methods"]["service_impact"]["status"],"insufficient_or_conflicting_evidence")
        self.assertEqual(rows["S02"]["methods"]["alert_count"]["ranking"][0],"resource:bench/cache-b")
        self.assertEqual(rows["S02"]["methods"]["earliest_anomaly"]["ranking"][0],"resource:bench/db-b")
        self.assertEqual(rows["S02"]["methods"]["service_impact"]["ranking"][0],"resource:bench/db-b")

