import json
import tempfile
import threading
import unittest
from pathlib import Path
from http.server import HTTPServer
from urllib.request import urlopen
from urllib.parse import urlencode
from service_impact.demo import initialize
from service_impact.web_app import handler_for, read_connection, analyze
from service_impact.impact import impact
from service_impact.graph_model import create_node
from service_impact.db import connect

class WebTests(unittest.TestCase):
    def test_rebuild_query_and_cli_consistency(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'db'; initialize(path); initialize(path)
            c=read_connection(path)
            try:
                full=analyze(c,'resource:default/postgres',4)
                self.assertTrue(full['graph']['evidence_status'].startswith('unavailable:'))
                self.assertTrue(all('evidence' not in edge for edge in full['graph']['edges']))
                cli=impact(c,'resource:default/postgres',4)
                self.assertEqual([x['paths'] for x in full['affected_services']], [x['paths'] for x in cli['affected_services']])
                self.assertEqual(len(full['affected_services']),2)
                self.assertEqual(full['affected_services'][0]['owners'],['group:default/platform-team'])
                self.assertEqual(full['affected_services'][0]['runbook_details'][0]['id'],'runbook:default/postgres-triage')
                service = next(node for node in full['graph']['nodes'] if node['id']=='component:default/service-a')
                self.assertEqual(service['runbooks'][0]['id'],'runbook:default/postgres-triage')
                self.assertEqual(c.execute('MATCH (s:Service)-[:HAS_RUNBOOK]->(r:Runbook) RETURN s.id AS service, r.id AS id').fetchall(), [{'service':'component:default/service-a','id':'runbook:default/postgres-triage'}])
                self.assertEqual(len(analyze(c,'resource:default/postgres',1)['affected_services']),1)
                self.assertEqual(analyze(c,'resource:default/unrelated-cache',4)['affected_services'][0]['service_id'],'component:default/service-c')
                self.assertTrue(any(e['type']=='OWNED_BY' for e in full['graph']['edges']))
                self.assertEqual({(e['source'],e['target']) for e in full['graph']['edges'] if e['type']=='DEPENDS_ON'}, {(r['source'],r['target']) for r in c.execute('MATCH (a)-[:DEPENDS_ON]->(b) RETURN a.id AS source,b.id AS target').fetchall()})
            finally: c.close()
            with connect(path) as c:
                create_node(c,'Resource',dict(id='resource:default/isolated',name='isolated',namespace='default',description='',entity_type='database'))
            c=read_connection(path)
            try: self.assertEqual(analyze(c,'resource:default/isolated',4)['affected_services'],[])
            finally: c.close()
    def test_http(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'db'; initialize(path)
            server=HTTPServer(('127.0.0.1',0),handler_for(path))
            thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
            try:
                base='http://127.0.0.1:'+str(server.server_port)
                self.assertIn(b'ServiceImpact',urlopen(base+'/').read())
                self.assertEqual(len(json.load(urlopen(base+'/api/resources'))['resources']),2)
                query=urlencode({'resource':'resource:default/postgres','depth':4})
                self.assertEqual(len(json.load(urlopen(base+'/api/analyze?'+query))['affected_services']),2)
            finally: server.shutdown(); thread.join(); server.server_close()
