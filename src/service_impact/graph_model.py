"""Typed graph primitives. Edges describe evidence, not causation."""
LABELS = {'component': 'Service', 'resource': 'Resource', 'group': 'Team',
          'incident': 'Incident', 'runbook': 'Runbook', 'deployment': 'Deployment'}
# DEPENDS_ON: Service -> Service/Resource; OWNED_BY: Service -> Team;
# AFFECTS: Incident -> Resource; HAS_RUNBOOK: Service -> Runbook;
# DEPLOYED_TO: Deployment -> Service; RELATED_TO_DEPLOYMENT: Incident -> Deployment.
EDGE_TYPES = {'DEPENDS_ON', 'OWNED_BY', 'AFFECTS', 'HAS_RUNBOOK', 'DEPLOYED_TO', 'RELATED_TO_DEPLOYMENT'}

def create_node(connection, label: str, properties: dict) -> None:
    if label not in LABELS.values():
        raise ValueError(f'Unsupported node label: {label}')
    connection.execute(f'CREATE (n:{label} {{id: $id, name: $name, namespace: $namespace, description: $description, entity_type: $entity_type}})', properties)

def create_edge(connection, source: str, target: str, relation: str) -> None:
    if relation not in EDGE_TYPES:
        raise ValueError(f'Unsupported relation: {relation}')
    connection.execute(f'MATCH (a {{id: $source}}), (b {{id: $target}}) CREATE (a)-[:{relation}]->(b)', {'source': source, 'target': target})
