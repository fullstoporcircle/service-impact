"""Read-only, loopback-only HTTP interface over the existing impact engine."""
import argparse
from collections import Counter
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
import relate
from .config import DEFAULT_DB, ROOT
from .impact import impact, ImpactError
from .importer import load_catalog
from .investigation import IncidentInputError, investigate
from .evidence import make_package

ASSETS = Path(__file__).parent / 'web'
CATALOG = ROOT / 'data' / 'otel-catalog'

def attach_evidence(data):
    """Match companion evidence only when the entire catalog graph matches.

    Relate does not store provenance identity: matching confirms topology and
    catalog properties, not that this particular database was imported from it.
    """
    try:
        entities = load_catalog(CATALOG)
        records = json.loads((CATALOG / 'provenance' / 'edges.json').read_text(encoding='utf-8'))
        labels = {'component':'Service', 'resource':'Resource', 'group':'Team'}
        expected_nodes = Counter((e.id, labels[e.kind], e.name, e.namespace, e.description, e.entity_type) for e in entities)
        actual_nodes = Counter((n['id'], n['kind'], n['name'], n['namespace'], n['description'], n['entity_type']) for n in data['nodes'])
        expected_edges = Counter((r['source_entity'], r['target_entity'], r['relation_type']) for r in records if r['relation_type'] in ('DEPENDS_ON', 'OWNED_BY'))
        actual_edges = Counter((e['source'], e['target'], e['type']) for e in data['edges'])
        if actual_nodes != expected_nodes or actual_edges != expected_edges:
            return 'unavailable: database does not match the curated catalog topology and properties'
        index = {(r['source_entity'], r['target_entity'], r['relation_type']): r for r in records}
        for edge in data['edges']:
            edge['evidence'] = index[(edge['source'], edge['target'], edge['type'])]
        return 'matched: companion evidence, not stored in Relate; source identity is not independently verified'
    except (OSError, ValueError, KeyError, TypeError):
        return 'unavailable: companion catalog or evidence could not be read'

def read_connection(path: str | Path):
    if not Path(path).exists():
        raise FileNotFoundError(f'Database not found: {path}. Run the demo initializer first.')
    return relate.connect(str(path), read_only=True)

def graph(c):
    nodes = []
    for label in ('Service', 'Resource', 'Team'):
        for row in c.execute(f'MATCH (n:{label}) RETURN n.id AS id, n.name AS name, n.namespace AS namespace, n.description AS description, n.entity_type AS entity_type ORDER BY id').fetchall():
            nodes.append({**row, 'kind': label})
    edges = []
    for relation in ('DEPENDS_ON', 'OWNED_BY'):
        for row in c.execute(f'MATCH (a)-[:{relation}]->(b) RETURN a.id AS source, b.id AS target ORDER BY source, target').fetchall():
            edges.append({**row, 'type': relation})
    runbooks = c.execute('MATCH (s:Service)-[:HAS_RUNBOOK]->(r:Runbook) RETURN s.id AS service, r.id AS id, r.name AS name, r.description AS description ORDER BY service, id').fetchall()
    for node in nodes:
        node['runbooks'] = [{'id': row['id'], 'name': row['name'], 'description': row['description']} for row in runbooks if row['service'] == node['id']]
    result = {'nodes': nodes, 'edges': edges}
    result['evidence_status'] = attach_evidence(result)
    return result

def resources(c):
    return c.execute('MATCH (r:Resource) RETURN r.id AS id, r.name AS name ORDER BY id').fetchall()

def analyze(c, resource: str, depth: int):
    result = impact(c, resource, depth)
    result['graph'] = graph(c)
    for item in result['affected_services']:
        item['runbook_details'] = c.execute('MATCH (s:Service {id:$id})-[:HAS_RUNBOOK]->(r:Runbook) RETURN DISTINCT r.id AS id, r.name AS name, r.description AS description ORDER BY id', {'id': item['service_id']}).fetchall()
    return result

def handler_for(db: str | Path):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            try:
                if url.path in ('/', '/app.js', '/style.css'):
                    filename = {'/':'index.html', '/app.js':'app.js', '/style.css':'style.css'}[url.path]
                    data = (ASSETS / filename).read_bytes()
                    mime = {'index.html':'text/html', 'app.js':'text/javascript', 'style.css':'text/css'}[filename]
                elif url.path in ('/api/resources', '/api/analyze'):
                    c = read_connection(db)
                    try:
                        if url.path == '/api/resources': result = {'resources': resources(c)}
                        else:
                            params = parse_qs(url.query)
                            result = analyze(c, params.get('resource', [''])[0], int(params.get('depth', ['4'])[0]))
                    finally: c.close()
                    data = json.dumps(result, ensure_ascii=False).encode()
                    mime = 'application/json'
                else:
                    self.send_error(404); return
                self.send_response(200)
                self.send_header('Content-Type', f'{mime}; charset=utf-8')
                self.send_header('Cache-Control', 'no-store')
                self.end_headers(); self.wfile.write(data)
            except (ImpactError, ValueError, OSError, relate.Error) as exc:
                data = json.dumps({'error': str(exc)}, ensure_ascii=False).encode()
                self.send_response(400 if isinstance(exc, (ImpactError, ValueError)) else 500)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.end_headers(); self.wfile.write(data)
        def do_POST(self):
            endpoint = urlsplit(self.path).path
            if endpoint not in ('/api/investigate', '/api/evidence'):
                self.send_error(404); return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 256_000:
                    raise IncidentInputError('Request body must be between 1 byte and 256 KB.')
                payload = json.loads(self.rfile.read(length))
                c = read_connection(db)
                try:
                    result = investigate(c, payload)
                    catalog_graph = graph(c)
                finally: c.close()
                if endpoint == '/api/evidence':
                    result = make_package(catalog_graph, payload, result)
                else:
                    result['graph'] = catalog_graph
                data = json.dumps(result, ensure_ascii=False).encode()
                self.send_response(200)
            except (IncidentInputError, json.JSONDecodeError, ValueError) as exc:
                data = json.dumps({'error': str(exc)}, ensure_ascii=False).encode()
                self.send_response(400)
            except (OSError, relate.Error) as exc:
                data = json.dumps({'error': str(exc)}, ensure_ascii=False).encode()
                self.send_response(500)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers(); self.wfile.write(data)
        def log_message(self, format, *args):
            pass
    return Handler

def main():
    p = argparse.ArgumentParser(description='Serve ServiceImpact locally')
    p.add_argument('--db', default=str(DEFAULT_DB))
    p.add_argument('--port', type=int, default=8501)
    args = p.parse_args()
    c = read_connection(args.db)
    c.close()
    server = HTTPServer(('127.0.0.1', args.port), handler_for(args.db))
    print(f'ServiceImpact: http://127.0.0.1:{args.port} (read-only database: {args.db})', flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__ == '__main__': main()
