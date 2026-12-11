import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import HTTPServer
from urllib.parse import urlencode
from urllib.request import urlopen
import json
import relate

from service_impact.astronomy import initialize
from service_impact.web_app import read_connection, analyze, handler_for
from service_impact.db import connect

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / 'data/otel-catalog'

def input_hashes():
    return {str(p.relative_to(CATALOG)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in CATALOG.rglob('*') if p.is_file() and '__pycache__' not in p.parts}

class AstronomyTests(unittest.TestCase):
    def test_initialize_verify_inputs_and_reopen(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / 'astronomy'
            before = input_hashes()
            initialize(db)
            with self.assertRaises(FileExistsError): initialize(db)
            c = read_connection(db)
            try:
                self.assertTrue(c._db is not None)
                result = analyze(c, 'resource:default/astronomy-db', 4)
                self.assertTrue(result['graph']['evidence_status'].startswith('matched:'))
                edge = next(e for e in result['graph']['edges'] if e['source']=='component:default/product-catalog' and e['target']=='resource:default/astronomy-db')
                self.assertEqual(edge['evidence']['evidence_location'], 'compose.yaml:product-catalog.environment.DB_CONNECTION_STRING; .env:POSTGRES_HOST')
                self.assertEqual({x['service_id'] for x in result['affected_services']}, {
                    'component:default/product-catalog', 'component:default/checkout',
                    'component:default/frontend', 'component:default/recommendation'})
                self.assertEqual([r['id'] for x in result['affected_services'] for r in x['runbook_details']], ['runbook:default/postgresql-triage'])
                with self.assertRaises(relate.OperationalError): c.execute("CREATE (:Service {id:'should-fail'})")
            finally: c.close()
            server = HTTPServer(('127.0.0.1', 0), handler_for(db))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                query = urlencode({'resource': 'resource:default/valkey-cart', 'depth': 4})
                with urlopen(f'http://127.0.0.1:{server.server_port}/api/analyze?{query}') as response:
                    data = json.load(response)
                self.assertEqual({item['service_id'] for item in data['affected_services']}, {
                    'component:default/cart', 'component:default/checkout', 'component:default/frontend'})
            finally:
                server.shutdown()
                thread.join()
                server.server_close()
            env = {**os.environ, 'PYTHONPATH': str(ROOT / 'src'), 'PYTHONDONTWRITEBYTECODE': '1'}
            run = subprocess.run([sys.executable, str(CATALOG / 'verify_dataset.py'), '--db', str(db)], env=env, text=True, capture_output=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn('PASS resource:default/astronomy-db', run.stdout)
            self.assertIn('PASS resource:default/valkey-cart', run.stdout)
            self.assertEqual(before, input_hashes())
            with connect(db) as c:
                c.execute("CREATE (:Service {id:'unexpected'})")
                altered = analyze(c, 'resource:default/astronomy-db', 4)
                self.assertTrue(altered['graph']['evidence_status'].startswith('unavailable:'))
                self.assertTrue(all('evidence' not in edge for edge in altered['graph']['edges']))
            run = subprocess.run([sys.executable, str(CATALOG / 'verify_dataset.py'), '--db', str(db)], env=env, text=True, capture_output=True)
            self.assertNotEqual(run.returncode, 0)
            self.assertIn('Node IDs differ', run.stderr)
            self.assertEqual(before, input_hashes())

    def test_existing_path_and_symlink_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'existing'; path.mkdir()
            marker = path / 'keep'; marker.write_text('unchanged')
            with self.assertRaises(FileExistsError): initialize(path)
            self.assertEqual(marker.read_text(), 'unchanged')
            link = Path(d) / 'link'; link.symlink_to(Path(d) / 'missing')
            with self.assertRaises(FileExistsError): initialize(link)
            self.assertFalse((Path(d) / 'missing').exists())
