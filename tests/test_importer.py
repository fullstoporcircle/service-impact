import tempfile
import unittest
import shutil
from pathlib import Path
from unittest.mock import patch
from service_impact.db import connect
from service_impact.importer import CatalogError, import_catalog, load_catalog, reference
from service_impact import importer

FIX = Path(__file__).resolve().parents[1] / 'fixtures/backstage'

class ImporterTests(unittest.TestCase):
    def test_import_repeat_and_multifile(self):
        with tempfile.TemporaryDirectory() as d, connect(Path(d)/'db', create=True) as c:
            self.assertEqual(import_catalog(c, FIX), {'entities':6,'relationships':6})
            self.assertEqual(import_catalog(c, FIX), {'entities':6,'relationships':6})
            self.assertEqual(c.execute('MATCH (n) RETURN count(n) AS count').fetchall(), [{'count':6}])
            self.assertEqual(c.execute('MATCH ()-[r]->() RETURN count(r) AS count').fetchall(), [{'count':6}])
    def test_invalid_inputs(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad.yaml'
            for content in ['[invalid', 'kind: User\nmetadata: {name: a}\nspec: {type: team}\napiVersion: v1', 'kind: Group\nmetadata: {}\nspec: {type: team}\napiVersion: v1']:
                p.write_text(content)
                with self.assertRaises(CatalogError): load_catalog(p)
    def test_missing_reference_duplicate_and_ambiguous(self):
        self.assertEqual(reference('platform', 'group', 'default'), 'group:default/platform')
        with self.assertRaises(CatalogError): reference('db', None, 'default')
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.yaml'
            body='apiVersion: backstage.io/v1alpha1\nkind: Component\nmetadata: {name: a}\nspec: {type: service, owner: missing}\n'
            p.write_text(body)
            with self.assertRaisesRegex(CatalogError, 'Dangling'): load_catalog(p)
            p.write_text(body+'---\n'+body)
            with self.assertRaisesRegex(CatalogError, 'Duplicate'): load_catalog(p)
    def test_duplicate_yaml_key(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'bad.yaml'
            p.write_text('kind: Group\nkind: Component\n')
            with self.assertRaisesRegex(CatalogError, 'Duplicate YAML key'): load_catalog(p)

    def test_empty_input_does_not_change_database(self):
        with tempfile.TemporaryDirectory() as d, connect(Path(d)/'db', create=True) as c:
            c.execute("CREATE (:Runbook {id:'existing'})")
            empty = Path(d)/'empty.yaml'
            for content in ('', '  \n', '# comment only\n'):
                empty.write_text(content)
                with self.subTest(content=content), self.assertRaises(CatalogError): import_catalog(c, empty)
            directory = Path(d)/'empty-dir'; directory.mkdir()
            with self.assertRaises(CatalogError): import_catalog(c, directory)
            self.assertEqual(c.execute('MATCH (n) RETURN count(n) AS count').fetchall(), [{'count':1}])
            self.assertTrue(c.autocommit)

    def test_unknown_version_rejected_without_writes(self):
        with tempfile.TemporaryDirectory() as d, connect(Path(d)/'db', create=True) as c:
            path = Path(d)/'invalid.yaml'
            path.write_text('apiVersion: backstage.io/v999\nkind: Group\nmetadata: {name: a}\nspec: {type: team}\n')
            with self.assertRaisesRegex(CatalogError, 'unsupported apiVersion'): import_catalog(c, path)
            self.assertEqual(c.execute('MATCH (n) RETURN count(n) AS count').fetchall(), [{'count':0}])

    def test_changed_snapshots_conflict_without_writes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); catalog=root/'catalog'; shutil.copytree(FIX,catalog)
            with connect(root/'db', create=True) as c:
                import_catalog(c,catalog)
                def snapshot():
                    nodes=c.execute('MATCH (n) RETURN n.id AS id, n.description AS description ORDER BY id').fetchall()
                    edges=c.execute('MATCH (a)-[r]->(b) RETURN a.id AS source, type(r) AS relation, b.id AS target ORDER BY source, relation, target').fetchall()
                    return nodes, edges
                before=snapshot()
                component=catalog/'components.yaml'; original=component.read_text()
                component.write_text(original.rsplit('---',1)[0])
                with self.assertRaisesRegex(CatalogError, 'missing entity.*service-c'): import_catalog(c,catalog)
                self.assertEqual(snapshot(),before)
                self.assertTrue(any(x['source']=='component:default/service-c' for x in before[1]))
                component.write_text(original.replace('component:default/service-a', 'resource:default/postgres'))
                with self.assertRaisesRegex(CatalogError, 'DEPENDS_ON.*service-b'): import_catalog(c,catalog)
                self.assertEqual(snapshot(),before)
                component.write_text(original)
                resource=catalog/'resources.yaml'; original_resource=resource.read_text()
                resource.write_text(original_resource.replace('Primary database', 'Changed database'))
                with self.assertRaisesRegex(CatalogError, 'Conflicting entity.*postgres'): import_catalog(c,catalog)
                self.assertEqual(snapshot(),before)
                self.assertTrue(c.autocommit)

    def test_transaction_restore_and_subsequent_write(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'db'
            with connect(p, create=True) as c:
                self.assertTrue(c.autocommit)
                import_catalog(c,FIX)
                self.assertTrue(c.autocommit)
                c.execute("CREATE (:Runbook {id:'after-import'})")
            with connect(p) as c:
                self.assertEqual(c.execute("MATCH (:Runbook {id:'after-import'}) RETURN count(*) AS count").fetchall(), [{'count':1}])

    def test_write_failure_rolls_back_and_restores_mode(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'db'
            with connect(p, create=True) as c:
                c.execute("CREATE (:Runbook {id:'keep'})")
                real=importer.create_edge
                def fail(*args):
                    real(*args)
                    raise RuntimeError('injected failure after write')
                with patch.object(importer,'create_edge',side_effect=fail), self.assertRaisesRegex(RuntimeError,'injected'):
                    import_catalog(c,FIX)
                self.assertTrue(c.autocommit)
                self.assertEqual(c.execute('MATCH (n) RETURN count(n) AS count').fetchall(), [{'count':1}])
            with connect(p) as c:
                self.assertEqual(c.execute("MATCH (:Runbook {id:'keep'}) RETURN count(*) AS count").fetchall(), [{'count':1}])
                self.assertEqual(c.execute('MATCH (n) RETURN count(n) AS count').fetchall(), [{'count':1}])

    def test_reject_caller_transaction_without_committing(self):
        with tempfile.TemporaryDirectory() as d, connect(Path(d)/'db', create=True) as c:
            c.autocommit=False
            c.execute("CREATE (:Runbook {id:'uncommitted'})")
            with self.assertRaisesRegex(CatalogError, 'idle autocommit'): import_catalog(c,FIX)
            self.assertFalse(c.autocommit)
            c.rollback()
            self.assertEqual(c.execute('MATCH (n) RETURN count(n) AS count').fetchall(), [{'count':0}])
            c.rollback()

    def test_rollback_failure_never_restores_by_committing(self):
        with tempfile.TemporaryDirectory() as d, connect(Path(d)/'db', create=True) as c:
            original_rollback = c.rollback
            with patch.object(importer, 'create_edge', side_effect=RuntimeError('write failure')), patch.object(c, 'rollback', side_effect=RuntimeError('rollback failure')):
                with self.assertRaisesRegex(RuntimeError, 'rollback failure'):
                    import_catalog(c, FIX)
            self.assertFalse(c.autocommit)
            original_rollback()
            c.autocommit = True
            self.assertEqual(c.execute('MATCH (n) RETURN count(n) AS count').fetchall(), [{'count':0}])
