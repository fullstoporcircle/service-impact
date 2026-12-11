"""Bounded reverse traversal; paths describe declared dependencies, never causation."""
from .config import MAX_DEPTH

class ImpactError(ValueError):
    pass

def impact(connection, resource_id: str, max_depth: int = 4) -> dict:
    if not isinstance(resource_id, str) or not resource_id.strip():
        raise ImpactError('A resource ID is required')
    if isinstance(max_depth, bool) or not isinstance(max_depth, int) or not 1 <= max_depth <= MAX_DEPTH:
        raise ImpactError(f'max_depth must be between 1 and {MAX_DEPTH}')
    resource = connection.execute('MATCH (r:Resource {id: $id}) RETURN r.id AS id, r.name AS name, r.description AS description', {'id': resource_id}).fetchall()
    if len(resource) != 1:
        raise ImpactError(f'Resource not found or not unique: {resource_id}')
    # The bound is an application-validated integer; IDs are always parameters.
    cypher = f'MATCH (s:Service)-[:DEPENDS_ON*1..{max_depth}]->(r:Resource {{id: $id}}) RETURN DISTINCT s.id AS id ORDER BY id'
    candidates = {row['id'] for row in connection.execute(cypher, {'id': resource_id}).fetchall()}
    edges = connection.execute('MATCH (s:Service)-[:DEPENDS_ON]->(target) RETURN s.id AS source, target.id AS target').fetchall()
    reverse: dict[str, set[str]] = {}
    for edge in edges:
        reverse.setdefault(edge['target'], set()).add(edge['source'])
    paths: dict[str, set[tuple[str, ...]]] = {}
    stack = [(resource_id,)]
    while stack:
        path = stack.pop()
        if len(path) - 1 == max_depth:
            continue
        for service in sorted(reverse.get(path[0], ())):
            if service in path:  # Simple paths prevent cycle inflation.
                continue
            extended = (service,) + path
            if service in candidates:
                paths.setdefault(service, set()).add(extended)
            stack.append(extended)
    result = []
    for service in sorted(paths):
        owners = connection.execute('MATCH (s:Service {id: $id})-[:OWNED_BY]->(t:Team) RETURN DISTINCT t.id AS id ORDER BY id', {'id': service}).fetchall()
        runbooks = connection.execute('MATCH (s:Service {id: $id})-[:HAS_RUNBOOK]->(r:Runbook) RETURN DISTINCT r.id AS id ORDER BY id', {'id': service}).fetchall()
        deployments = connection.execute('MATCH (d:Deployment)-[:DEPLOYED_TO]->(s:Service {id: $id}) RETURN DISTINCT d.id AS id ORDER BY id', {'id': service}).fetchall()
        evidence = sorted(paths[service], key=lambda p: (len(p), p))
        result.append({'service_id': service, 'depth': len(evidence[0])-1, 'paths': [list(p) for p in evidence],
                       'owners': [r['id'] for r in owners], 'runbooks': [r['id'] for r in runbooks],
                       'deployments': [r['id'] for r in deployments]})
    return {'incident_resource': resource[0], 'max_depth': max_depth,
            'interpretation': 'Potentially affected services; declared dependencies do not establish causation.',
            'affected_services': result}
