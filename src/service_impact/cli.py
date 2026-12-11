"""ServiceImpact command line."""
import argparse
import json
import sys
import relate
from .config import DEFAULT_DB
from .db import connect
from .importer import CatalogError, import_catalog, load_catalog
from .impact import impact, ImpactError

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='service-impact')
    commands = parser.add_subparsers(dest='command', required=True)
    for name in ('import-catalog', 'analyze', 'inspect'):
        sub = commands.add_parser(name)
        sub.add_argument('--db', default=str(DEFAULT_DB))
        sub.add_argument('--json', action='store_true')
        if name == 'import-catalog': sub.add_argument('--input', required=True)
        else:
            sub.add_argument('--resource', required=True)
            sub.add_argument('--max-depth', type=int, default=4)
    args = parser.parse_args(argv)
    try:
        if args.command == 'import-catalog':
            # Validate before creating a database.
            load_catalog(args.input)
            with connect(args.db, create=True) as c: result = import_catalog(c, args.input)
            if args.json: print(json.dumps(result, ensure_ascii=False, indent=2))
            else: print(f"Catalog imported: {result['entities']} entities, {result['relationships']} declared relationships (database: {args.db})")
        else:
            with connect(args.db) as c: result = impact(c, args.resource, args.max_depth)
            if args.json: print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print(f"Resource: {result['incident_resource']['id']} | max depth: {result['max_depth']}")
                print(f"Potentially Affected Services: {len(result['affected_services'])}")
                print(result['interpretation'])
                for item in result['affected_services']:
                    print(f"\n{item['service_id']} (minimum depth {item['depth']})")
                    print('  Owner: ' + (', '.join(item['owners']) or 'unknown'))
                    for path in item['paths']: print('  Declared dependency path: ' + ' -> '.join(path))
                    if item['runbooks']: print('  Runbooks: ' + ', '.join(item['runbooks']))
                    if item['deployments']: print('  Deployments (investigation leads): ' + ', '.join(item['deployments']))
        return 0
    except (CatalogError, ImpactError, OSError, RuntimeError, relate.Error) as exc:
        print(f'Error: {exc}', file=sys.stderr)
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
