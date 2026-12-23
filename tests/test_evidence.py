import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from service_impact.astronomy import initialize
from service_impact.evidence import canonical_bytes, make_package, sha256, verify_package
from service_impact.investigation import investigate
from service_impact.web_app import graph
import relate

ROOT=Path(__file__).resolve().parents[1]


def sample_package():
    with tempfile.TemporaryDirectory() as temp:
        path=Path(temp)/"db";initialize(path);connection=relate.connect(str(path))
        try:
            fixture=json.loads((ROOT/"fixtures"/"incident-replay.json").read_text())
            times={"pg-probe":"2026-12-22T03:00:05Z","catalog-db-error":"2026-12-22T03:00:10Z",
                   "frontend-catalog-error":"2026-12-22T03:00:15Z","alert-1":"2026-12-22T03:00:20Z"}
            payload={"events":[{("type" if k=="kind" else k):v for k,v in event.items() if k!="second"}
                     |{"timestamp":times[event["id"]],"request_id":"req-demo"} for event in fixture["events"][:4]]}
            return make_package(graph(connection),payload,investigate(connection,payload))
        finally:
            connection.close()


class EvidencePackageTests(unittest.TestCase):
    def test_source_and_packaged_schema_copies_match(self):
        self.assertEqual((ROOT/"schemas"/"evidence-package-1.1.schema.json").read_bytes(),
                         (ROOT/"src"/"service_impact"/"schemas"/"evidence-package-1.1.schema.json").read_bytes())

    def test_export_replays_without_original_store_and_tampering_is_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"db";initialize(path);c=relate.connect(str(path))
            try:
                fixture=json.loads((ROOT/"fixtures"/"incident-replay.json").read_text())
                times={"pg-probe":"2026-12-22T03:00:05Z","catalog-db-error":"2026-12-22T03:00:10Z",
                       "frontend-catalog-error":"2026-12-22T03:00:15Z","alert-1":"2026-12-22T03:00:20Z"}
                payload={"events":[{("type" if k=="kind" else k):v for k,v in e.items() if k!="second"}|{"timestamp":times[e["id"]],"request_id":"req-demo"} for e in fixture["events"][:4]]}
                result=investigate(c,payload);package=make_package(graph(c),payload,result)
            finally:c.close()
        verified=verify_package(package)
        self.assertEqual(verified["verification_status"],"CHECKS_PASSED")
        self.assertEqual(verified["replay_consistency"],"MATCH")
        self.assertEqual(package["package"]["analysis_status"],"prioritize_investigation")
        self.assertTrue(any(candidate["state"] == "request_correlated"
                            for candidate in package["package"]["analysis"]["candidates"]))
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"case.json";path.write_text(json.dumps(package),encoding="utf-8")
            cli=subprocess.run([sys.executable,"-m","service_impact.evidence","--verify",str(path)],capture_output=True,text=True)
            self.assertEqual(cli.returncode,0,cli.stderr);self.assertIn('"replayed": true',cli.stdout)
        altered=copy.deepcopy(package);altered["package"]["input_events"][0]["detail"]="tampered"
        with self.assertRaisesRegex(ValueError,"integrity check failed"):verify_package(altered)
        altered["integrity"]["digest"]=sha256(canonical_bytes(altered["package"]))
        with self.assertRaisesRegex(ValueError,"Investigation ID"):verify_package(altered)
        altered=copy.deepcopy(package);altered["package"]["analysis"]["symptom"]="component:default/forged"
        altered["integrity"]["digest"]=sha256(canonical_bytes(altered["package"]))
        with self.assertRaisesRegex(ValueError,"Replayed analysis differs"):verify_package(altered)
        for field in ("configuration_provenance", "supporting_events", "candidate_paths", "graph_snapshot"):
            altered=copy.deepcopy(package);del altered["package"][field]
            altered["integrity"]["digest"]=sha256(canonical_bytes(altered["package"]))
            with self.subTest(field=field), self.assertRaisesRegex(ValueError,field):
                verify_package(altered)

    def test_verification_reports_independent_dimensions(self):
        verified=verify_package(sample_package())
        self.assertEqual(verified["schema_validity"],"VALID")
        self.assertEqual(verified["content_integrity"],"VALID")
        self.assertEqual(verified["replay_consistency"],"MATCH")
        self.assertEqual(verified["source_authenticity"],"NOT_VERIFIED")

    def test_2_1_1_package_without_additive_identity_diagnostics_still_replays(self):
        document=sample_package()
        for context in document["package"]["analysis"]["incident_contexts"]:
            context.pop("identity_checks",None)
        document["integrity"]["digest"]=sha256(canonical_bytes(document["package"]))
        verified=verify_package(document)
        self.assertEqual(verified["replay_consistency"],"MATCH")
        self.assertEqual(verified["source_authenticity"],"NOT_VERIFIED")

    def test_rejected_packages_keep_integrity_and_replay_results_separate(self):
        document=sample_package()
        document["package"]["input_events"][0]["detail"]="changed"
        with self.assertRaises(ValueError) as caught:
            verify_package(document)
        self.assertEqual(caught.exception.dimensions["schema_validity"],"VALID")
        self.assertEqual(caught.exception.dimensions["content_integrity"],"INVALID")
        self.assertEqual(caught.exception.dimensions["replay_consistency"],"NOT_CHECKED")
        self.assertEqual(caught.exception.dimensions["source_authenticity"],"NOT_VERIFIED")
        document=sample_package()
        document["package"]["analysis"]["symptom"]="forged"
        document["integrity"]["digest"]=sha256(canonical_bytes(document["package"]))
        with self.assertRaises(ValueError) as caught:
            verify_package(document)
        self.assertEqual(caught.exception.dimensions["content_integrity"],"VALID")
        self.assertEqual(caught.exception.dimensions["replay_consistency"],"MISMATCH")

    def test_schema_rejects_constants_enums_and_malformed_nested_values(self):
        mutations = [
            (lambda p:p["package"].update(source_authenticity="AUTHENTICATED"), "source_authenticity"),
            (lambda p:p["package"].update(analysis_status="magic"), "analysis_status"),
            (lambda p:p["package"]["graph_snapshot"]["nodes"].__setitem__(0,{"id":2}), "graph_snapshot.nodes"),
            (lambda p:p["package"]["graph_snapshot"]["edges"].append({"source":2}), "graph_snapshot.edges"),
            (lambda p:p["package"]["input_events"].__setitem__(0,{"id":2}), "input_events"),
            (lambda p:p["package"]["supporting_events"].append({"resource":2}), "supporting_events"),
            (lambda p:p["package"].pop("configuration_provenance"), "configuration_provenance"),
        ]
        for mutate, field in mutations:
            document=sample_package()
            mutate(document)
            document["integrity"]["digest"]=sha256(canonical_bytes(document["package"]))
            with self.subTest(field=field), self.assertRaisesRegex(ValueError,field):
                verify_package(document)

    def test_cli_returns_controlled_error_for_malformed_nested_graph(self):
        document=sample_package()
        document["package"]["graph_snapshot"]["nodes"]=[None]
        document["integrity"]["digest"]=sha256(canonical_bytes(document["package"]))
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"malformed.json"
            path.write_text(json.dumps(document),encoding="utf-8")
            cli=subprocess.run([sys.executable,"-m","service_impact.evidence","--verify",str(path)],
                               capture_output=True,text=True)
        self.assertEqual(cli.returncode,1)
        self.assertIn('"verification_status": "REJECTED"',cli.stderr)
        self.assertIn('"schema_validity": "INVALID"',cli.stderr)
        self.assertNotIn("Traceback",cli.stderr)

