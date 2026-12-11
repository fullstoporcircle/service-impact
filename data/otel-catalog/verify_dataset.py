"""Verify an existing Relate store against the checked-in Astronomy Shop evidence."""
import argparse
from collections import Counter
from pathlib import Path
import json
import relate
from service_impact.importer import load_catalog
from service_impact.impact import impact, ImpactError
from service_impact.web_app import analyze, read_connection
from service_impact.graph_model import LABELS
from service_impact.astronomy import RUNBOOKS

ROOT = Path(__file__).resolve().parent

class VerificationError(ValueError):
    pass

def require(condition: bool, message: str) -> None:
    if not condition:
        raise VerificationError(message)

def verify(path: str | Path) -> None:
    records = json.loads((ROOT / 'provenance/edges.json').read_text(encoding='utf-8'))
    scenarios = json.loads((ROOT / 'provenance/scenarios.json').read_text(encoding='utf-8'))
    entities = load_catalog(ROOT)
    services = {e.id for e in entities if e.kind == 'component'}
    expected_edges = Counter((r['source_entity'], r['target_entity'], r['relation_type']) for r in records)
    expected_nodes = {e.id for e in entities} | {r['target_entity'] for r in records if r['relation_type'] == 'HAS_RUNBOOK'}
    require(len(expected_edges) == len(records), 'Duplicate edges in evidence')
    expected_resources = {'resource:default/astronomy-db', 'resource:default/valkey-cart'}
    active_scenarios = [s for s in scenarios if s.get('resource') in expected_resources]
    require(len(active_scenarios) == 2 and {s['resource'] for s in active_scenarios} == expected_resources, 'Ground Truth must contain both distinct scenarios')
    c = read_connection(path)
    try:
        rows = c.execute('MATCH (n) RETURN n.id AS id').fetchall()
        require(Counter(r['id'] for r in rows) == Counter(expected_nodes), 'Node IDs differ from the catalog and evidence')
        for entity in entities:
            label = LABELS[entity.kind]
            rows = c.execute(f'MATCH (n:{label} {{id:$id}}) RETURN n.name AS name, n.namespace AS namespace, n.description AS description, n.entity_type AS entity_type', {'id':entity.id}).fetchall()
            expected = {'name':entity.name, 'namespace':entity.namespace, 'description':entity.description, 'entity_type':entity.entity_type}
            require(rows == [expected], f'Catalog properties or label differ for {entity.id}')
        for _, ident, name, description in RUNBOOKS:
            rows = c.execute('MATCH (r:Runbook {id:$id}) RETURN r.name AS name,r.description AS description', {'id':ident}).fetchall()
            require(rows == [{'name':name, 'description':description}], f'Runbook details differ for {ident}')
        actual = []
        for typ in ('DEPENDS_ON', 'OWNED_BY', 'HAS_RUNBOOK'):
            actual.extend((r['source'], r['target'], typ) for r in c.execute(f'MATCH (a)-[:{typ}]->(b) RETURN a.id AS source,b.id AS target').fetchall())
        total = c.execute('MATCH ()-[r]->() RETURN count(r) AS count').fetchall()[0]['count']
        require(Counter(actual) == expected_edges and total == len(records), 'Stored relationships differ from edges.json')
        for scenario in active_scenarios:
            resource = scenario['resource']
            depth = scenario['max_depth']
            require(depth == 4, f'Unexpected Ground Truth depth for {resource}')
            result = impact(c, resource, depth)
            found = result['affected_services']
            direct = sorted(item['service_id'] for item in found if item['depth'] == 1)
            indirect = sorted(item['service_id'] for item in found if item['depth'] > 1)
            missing = sorted(services - {item['service_id'] for item in found})
            require(direct == sorted(scenario['direct']), f'{resource}: direct impact differs')
            require(indirect == sorted(scenario['indirect']), f'{resource}: indirect impact differs')
            require(missing == sorted(scenario['not_reached_within_4_hops']), f'{resource}: outside-result services differ')
            expected_paths = {p['service']: p for p in scenario['paths']}
            require(len(expected_paths) == len(scenario['paths']) and set(expected_paths) == {item['service_id'] for item in found}, f'{resource}: path service IDs differ')
            for item in found:
                expected = expected_paths[item['service_id']]
                require(item['depth'] == expected['minimum_depth'] and item['paths'] == expected['paths'], f"{resource}: paths differ for {item['service_id']}")
                require([len(p)-1 for p in item['paths']] == expected['path_depths'], f"{resource}: path depths differ for {item['service_id']}")
                require(all((a,b,'DEPENDS_ON') in expected_edges for p in item['paths'] for a,b in zip(p,p[1:])), f'{resource}: a path lacks supporting evidence')
            web = analyze(c, resource, depth)
            require([{k:v for k,v in item.items() if k != 'runbook_details'} for item in web['affected_services']] == found, f'{resource}: Web and engine differ')
            print(f"PASS {resource}: direct={len(direct)}, indirect={len(indirect)}, outside={len(missing)}, paths={sum(len(x['paths']) for x in found)}")
        try:
            impact(c, 'resource:default/astronomy-db', 5)
        except ImpactError:
            pass
        else:
            raise VerificationError('Depth greater than four was accepted')
    finally:
        c.close()
    print(f'PASS: {len(expected_nodes)} nodes and {len(records)} relationships match catalog and evidence; Web matches engine; depth limit enforced.')

def main() -> int:
    parser = argparse.ArgumentParser(description='Read-only verification against existing Astronomy Shop Ground Truth')
    parser.add_argument('--db', required=True, help='Existing Relate database to verify')
    args = parser.parse_args()
    try:
        verify(args.db)
    except (OSError, ValueError, RuntimeError, KeyError, relate.Error) as exc:
        parser.exit(1, f'FAIL: {exc}\n')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
