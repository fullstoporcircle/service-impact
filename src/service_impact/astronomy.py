"""Create a new Astronomy Shop demonstration store, without replacing data."""
import argparse
from pathlib import Path
import relate
from .config import ROOT
from .db import connect
from .graph_model import create_edge, create_node
from .importer import CatalogError, import_catalog, load_catalog

CATALOG = ROOT / 'data' / 'otel-catalog'
RUNBOOKS = (
    ('component:default/product-catalog', 'runbook:default/postgresql-triage', 'PostgreSQL triage', 'SIMULATED: Check database connectivity and product catalog health; escalate to the simulated platform team.'),
    ('component:default/cart', 'runbook:default/valkey-triage', 'Valkey triage', 'SIMULATED: Check Valkey connectivity and cart health; escalate to the simulated platform team.'),
)

def initialize(path: str | Path) -> None:
    """Create a fresh store. A failed initialization is retained for inspection."""
    path = Path(path)
    if path.exists() or path.is_symlink():
        raise FileExistsError(f'Refusing to overwrite existing database: {path}')
    load_catalog(CATALOG)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Atomic directory creation prevents a second initializer from claiming it.
    path.mkdir(exist_ok=False)
    with connect(path, create=True) as c:
        import_catalog(c, CATALOG)
        c.autocommit = False
        try:
            for service, ident, name, description in RUNBOOKS:
                target = c.execute('MATCH (s:Service {id:$id}) RETURN s.id AS id', {'id': service}).fetchall()
                if len(target) != 1:
                    raise CatalogError(f'Runbook service missing or duplicated: {service}')
                create_node(c, 'Runbook', {'id': ident, 'name': name, 'namespace': 'default', 'description': description, 'entity_type': 'runbook'})
                create_edge(c, service, ident, 'HAS_RUNBOOK')
            c.autocommit = True
        except BaseException:
            c.rollback()
            c.autocommit = True
            raise
    c = relate.connect(str(path), read_only=True)
    try:
        for service, ident, name, description in RUNBOOKS:
            rows = c.execute('MATCH (s:Service {id:$service})-[:HAS_RUNBOOK]->(r:Runbook {id:$id}) RETURN r.name AS name, r.description AS description', {'service': service, 'id': ident}).fetchall()
            if rows != [{'name': name, 'description': description}]:
                raise RuntimeError(f'Reopen check failed for {ident}')
        if c.execute('MATCH (n) RETURN count(n) AS count').fetchall() != [{'count': 16}]:
            raise RuntimeError('Reopen check failed: unexpected node count')
    finally:
        c.close()

def main() -> int:
    parser = argparse.ArgumentParser(description='Initialize a new Astronomy Shop Relate store')
    parser.add_argument('--db', required=True, help='New database path; existing paths are never overwritten')
    args = parser.parse_args()
    try:
        initialize(args.db)
    except (OSError, ValueError, RuntimeError, relate.Error) as exc:
        parser.exit(1, f'Initialization failed: {exc}\nIf a new directory was created it is retained for inspection.\n')
    print(f'Astronomy Shop initialized and reopened successfully: {args.db}')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
