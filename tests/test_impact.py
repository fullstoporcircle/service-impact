import tempfile
import unittest
from pathlib import Path
from service_impact.db import connect
from service_impact.importer import import_catalog
from service_impact.impact import impact, ImpactError
from service_impact.graph_model import create_node, create_edge

FIX = Path(__file__).resolve().parents[1]/'fixtures/backstage'
DB='resource:default/postgres'
class ImpactTests(unittest.TestCase):
    def test_reopen_and_depth(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'graph'
            with connect(p,create=True) as c:
                import_catalog(c,FIX)
                first=impact(c,DB)
                self.assertEqual([x['service_id'] for x in first['affected_services']], ['component:default/service-a','component:default/service-b'])
                self.assertEqual(first['affected_services'][1]['paths'], [['component:default/service-b','component:default/service-a',DB]])
                self.assertEqual(first['affected_services'][0]['owners'], ['group:default/platform-team'])
                self.assertEqual(len(impact(c,DB,1)['affected_services']),1)
                self.assertEqual(impact(c,'resource:default/unrelated-cache')['affected_services'][0]['service_id'],'component:default/service-c')
                with self.assertRaises(ImpactError): impact(c,'missing')
                with self.assertRaises(ImpactError): impact(c,DB,5)
            with connect(p) as c: self.assertEqual(impact(c,DB),first)
    def test_cycle_multiple_paths_and_four_hops(self):
        with tempfile.TemporaryDirectory() as d, connect(Path(d)/'graph',create=True) as c:
            import_catalog(c,FIX)
            for name in ['d','e','f']:
                create_node(c,'Service',dict(id=name,name=name,namespace='default',description='',entity_type='service'))
            create_edge(c,'component:default/service-b',DB,'DEPENDS_ON')
            create_edge(c,'component:default/service-a','component:default/service-b','DEPENDS_ON')
            create_edge(c,'d','component:default/service-b','DEPENDS_ON')
            create_edge(c,'e','d','DEPENDS_ON')
            create_edge(c,'f','e','DEPENDS_ON')
            found={x['service_id']:x for x in impact(c,DB,4)['affected_services']}
            self.assertEqual(len(found['component:default/service-b']['paths']),2)
            self.assertEqual(found['e']['depth'],3)
            self.assertEqual(found['f']['depth'],4)
            self.assertNotIn('f',{x['service_id'] for x in impact(c,DB,3)['affected_services']})
    def test_empty(self):
        with tempfile.TemporaryDirectory() as d, connect(Path(d)/'graph',create=True) as c:
            create_node(c,'Resource',dict(id='empty',name='empty',namespace='default',description='',entity_type='database'))
            self.assertEqual(impact(c,'empty')['affected_services'],[])
    def test_runbook_and_deployment_leads(self):
        with tempfile.TemporaryDirectory() as d, connect(Path(d)/'graph',create=True) as c:
            import_catalog(c,FIX)
            for label, name in [('Runbook', 'runbook:ops'), ('Deployment', 'deploy:123')]:
                create_node(c,label,dict(id=name,name=name,namespace='default',description='',entity_type='test'))
            create_edge(c,'component:default/service-a','runbook:ops','HAS_RUNBOOK')
            create_edge(c,'deploy:123','component:default/service-a','DEPLOYED_TO')
            entry=impact(c,DB)['affected_services'][0]
            self.assertEqual(entry['runbooks'],['runbook:ops'])
            self.assertEqual(entry['deployments'],['deploy:123'])
