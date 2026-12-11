"""Explicit, non-destructive setup of the demo catalog and runbook."""
import argparse
from pathlib import Path
from .config import DEFAULT_DB, ROOT
from .db import connect
from .graph_model import create_node, create_edge
from .importer import import_catalog, CatalogError

RUNBOOK = 'runbook:default/postgres-triage'
SERVICE = 'component:default/service-a'
DESCRIPTION = 'Check database availability and connections; inspect service health and escalate to the platform team.'

def initialize(path: str | Path) -> None:
    with connect(path, create=True) as c:
        import_catalog(c, ROOT / 'fixtures/backstage')
        if not c.autocommit or c._transaction_open():
            raise CatalogError('Demo setup requires an idle connection')
        c.autocommit = False
        try:
            rows = c.execute('MATCH (r:Runbook {id: $id}) RETURN r.name AS name, r.description AS description', {'id': RUNBOOK}).fetchall()
            if not rows:
                create_node(c, 'Runbook', {'id': RUNBOOK, 'name': 'PostgreSQL triage', 'namespace': 'default', 'description': DESCRIPTION, 'entity_type': 'runbook'})
            elif len(rows) != 1 or rows[0] != {'name': 'PostgreSQL triage', 'description': DESCRIPTION}:
                raise CatalogError(f'Conflicting demo runbook: {RUNBOOK}')
            edges = c.execute('MATCH (s:Service {id:$service})-[:HAS_RUNBOOK]->(r:Runbook {id:$runbook}) RETURN count(*) AS count', {'service': SERVICE, 'runbook': RUNBOOK}).fetchall()[0]['count']
            if edges > 1:
                raise CatalogError(f'Duplicate demo runbook relationship: {RUNBOOK}')
            if not edges:
                create_edge(c, SERVICE, RUNBOOK, 'HAS_RUNBOOK')
            c.autocommit = True
        except BaseException:
            c.rollback()
            c.autocommit = True
            raise

def main() -> None:
    p = argparse.ArgumentParser(description='Create or verify the non-destructive demo data')
    p.add_argument('--db', default=str(DEFAULT_DB))
    args = p.parse_args()
    initialize(args.db)
    print(f'Demo data ready: {args.db}')

if __name__ == '__main__': main()
