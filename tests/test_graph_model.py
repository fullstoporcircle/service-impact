import unittest
import relate
from service_impact.graph_model import create_node, create_edge

class GraphTests(unittest.TestCase):
    def test_nodes_and_directed_edges(self):
        c=relate.connect(':memory:')
        try:
            for label, id in [('Service','s'),('Resource','r'),('Team','t')]:
                create_node(c,label,dict(id=id,name=id,namespace='default',description='',entity_type='test'))
            create_edge(c,'s','r','DEPENDS_ON'); create_edge(c,'s','t','OWNED_BY')
            self.assertEqual(c.execute("MATCH (s:Service)-[:DEPENDS_ON]->(r:Resource) RETURN s.id AS service, r.id AS resource").fetchall(),[{'service':'s','resource':'r'}])
            self.assertEqual(c.execute("MATCH (s:Service)-[:OWNED_BY]->(t:Team) RETURN t.id AS owner").fetchall(),[{'owner':'t'}])
            self.assertEqual(c.execute("MATCH (:Resource)-[:DEPENDS_ON]->(:Service) RETURN count(*) AS count").fetchall(),[{'count':0}])
        finally: c.close()
