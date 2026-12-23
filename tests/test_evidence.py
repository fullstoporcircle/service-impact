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


class EvidencePackageTests(unittest.TestCase):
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
        self.assertTrue(verified["valid"]);self.assertTrue(verified["replayed"])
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
            with self.subTest(field=field), self.assertRaisesRegex(ValueError,f"missing required field: {field}"):
                verify_package(altered)

