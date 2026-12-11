"""Validate a bounded subset of Backstage Catalog before atomic import."""
from pathlib import Path
import re
import yaml
from .schemas import Entity
from .graph_model import LABELS, create_node, create_edge

class CatalogError(ValueError):
    pass

class UniqueKeyLoader(yaml.SafeLoader):
    pass

def _mapping(loader, node):
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node)
        try:
            duplicate = key in result
        except TypeError as exc:
            raise CatalogError('YAML mapping keys must be scalar') from exc
        if duplicate:
            raise CatalogError(f'Duplicate YAML key: {key!r}')
        result[key] = loader.construct_object(value_node)
    return result

UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)

NAME = re.compile(r'^[a-z0-9](?:[a-z0-9_.-]*[a-z0-9])?$', re.IGNORECASE)
SUPPORTED_API_VERSIONS = {'backstage.io/v1alpha1'}

def reference(value: object, default_kind: str | None, namespace: str) -> str:
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise CatalogError(f'Invalid entity reference: {value!r}')
    if value.count(':') > 1 or value.count('/') > 1:
        raise CatalogError(f'Invalid entity reference: {value!r}')
    if ':' in value:
        kind, rest = value.split(':', 1)
    elif default_kind:
        kind, rest = default_kind, value
    else:
        raise CatalogError(f'Ambiguous dependency reference {value!r}: specify kind')
    if '/' in rest:
        ns, name = rest.split('/', 1)
    else:
        ns, name = namespace, rest
    kind, ns, name = kind.lower(), ns.lower(), name.lower()
    if kind not in ('component', 'resource', 'group') or not NAME.fullmatch(ns) or not NAME.fullmatch(name):
        raise CatalogError(f'Invalid entity reference: {value!r}')
    return f'{kind}:{ns}/{name}'

def load_catalog(path: str | Path) -> list[Entity]:
    path = Path(path)
    files = sorted(p for p in path.iterdir() if p.is_file() and p.suffix.lower() in {'.yaml', '.yml'}) if path.is_dir() else [path]
    if not files:
        raise CatalogError(f'No YAML files found in {path}')
    result = []
    for file in files:
        try:
            with file.open(encoding='utf-8') as stream:
                documents = list(yaml.load_all(stream, Loader=UniqueKeyLoader))
        except (yaml.YAMLError, OSError, UnicodeError) as exc:
            raise CatalogError(f'{file}: invalid YAML or unreadable file: {exc}') from exc
        if not documents:
            raise CatalogError(f'{file}: empty YAML file')
        for document in documents:
            if not isinstance(document, dict):
                raise CatalogError(f'{file}: document must be a mapping')
            kind = document.get('kind')
            if not isinstance(kind, str) or kind.lower() not in ('component', 'resource', 'group'):
                raise CatalogError(f'{file}: unsupported kind {kind!r}')
            kind = kind.lower()
            meta, spec = document.get('metadata'), document.get('spec')
            if not isinstance(document.get('apiVersion'), str) or not document['apiVersion'].strip() or not isinstance(meta, dict) or not isinstance(spec, dict):
                raise CatalogError(f'{file}: apiVersion, metadata and spec are required')
            if document['apiVersion'] not in SUPPORTED_API_VERSIONS:
                raise CatalogError(f"{file}: unsupported apiVersion {document['apiVersion']!r}")
            name, ns = meta.get('name'), meta.get('namespace', 'default')
            if not isinstance(name, str) or not NAME.fullmatch(name) or not isinstance(ns, str) or not NAME.fullmatch(ns):
                raise CatalogError(f'{file}: invalid or missing metadata.name/namespace')
            name, ns = name.lower(), ns.lower()
            etype = spec.get('type')
            if not isinstance(etype, str) or not etype.strip():
                raise CatalogError(f'{file}: spec.type is required')
            desc = meta.get('description', '')
            if not isinstance(desc, str): raise CatalogError(f'{file}: description must be text')
            owner = spec.get('owner')
            if kind == 'component' and owner is None: raise CatalogError(f'{file}: component spec.owner is required')
            owner_id = reference(owner, 'group', ns) if owner is not None and kind == 'component' else None
            if owner_id and not owner_id.startswith('group:'): raise CatalogError(f'{file}: owner must refer to a Group')
            deps = spec.get('dependsOn', [])
            if not isinstance(deps, list): raise CatalogError(f'{file}: spec.dependsOn must be a list')
            if kind != 'component' and deps: raise CatalogError(f'{file}: only Component dependencies supported')
            dep_ids = tuple(reference(item, None, ns) for item in deps)
            if any(not dep.startswith(('component:', 'resource:')) for dep in dep_ids): raise CatalogError(f'{file}: unsupported dependency kind')
            result.append(Entity(f'{kind}:{ns}/{name}', kind, name, ns, desc, etype, owner_id, dep_ids))
    if not result:
        raise CatalogError('Catalog must contain at least one entity')
    ids = [entity.id for entity in result]
    if len(ids) != len(set(ids)): raise CatalogError('Duplicate entity in catalog')
    for entity in result:
        for ref in (*entity.dependencies, *((entity.owner,) if entity.owner else ())):
            if ref not in ids: raise CatalogError(f'Dangling reference {ref} from {entity.id}')
    return result

def import_catalog(connection, path: str | Path) -> dict:
    """Import a complete snapshot using a transaction owned by this function.

    Only an idle autocommit Relate 1.6.0 connection is accepted. Other graph
    labels are outside the catalog snapshot and are left untouched.
    """
    entities = load_catalog(path)
    # The fixed Relate version exposes transaction state through this method;
    # autocommit alone does not prove there is no explicitly opened transaction.
    if not connection.autocommit or connection._transaction_open():
        raise CatalogError('Catalog import requires an idle autocommit connection')
    connection.autocommit = False
    try:
        existing_catalog = []
        for label in ('Service', 'Resource', 'Team'):
            existing_catalog.extend(connection.execute(f'MATCH (n:{label}) RETURN n.id AS id').fetchall())
        existing_ids = [row['id'] for row in existing_catalog]
        wanted_ids = {e.id for e in entities}
        if existing_ids:
            missing = set(existing_ids) - wanted_ids
            added = wanted_ids - set(existing_ids)
            if missing:
                raise CatalogError(f'Catalog conflict: missing entity in input: {sorted(missing, key=str)!r}')
            if added:
                raise CatalogError(f'Catalog conflict: new entity in input: {sorted(added)!r}')
            if len(existing_ids) != len(set(existing_ids)):
                raise CatalogError('Catalog conflict: duplicate entity IDs in database')
        for e in entities:
            existing = connection.execute('MATCH (n {id: $id}) RETURN n.name AS name, n.namespace AS namespace, n.description AS description, n.entity_type AS entity_type', {'id': e.id}).fetchall()
            if existing:
                expected = {'name': e.name, 'namespace': e.namespace, 'description': e.description, 'entity_type': e.entity_type}
                if len(existing) != 1 or existing[0] != expected:
                    raise CatalogError(f'Conflicting entity attributes or duplicate ID: {e.id}')
                if e.kind == 'component':
                    for rel, wanted in [('DEPENDS_ON', set(e.dependencies)), ('OWNED_BY', {e.owner} if e.owner else set())]:
                        rows = connection.execute(f'MATCH (n {{id: $id}})-[:{rel}]->(target) RETURN target.id AS id', {'id': e.id}).fetchall()
                        if {row['id'] for row in rows} != wanted or len(rows) != len(wanted):
                            raise CatalogError(f'Conflicting {rel} relationships for {e.id}')
        for e in entities:
            found = connection.execute(f'MATCH (n:{LABELS[e.kind]} {{id: $id}}) RETURN n.id AS id', {'id': e.id}).fetchall()
            if not found:
                if connection.execute('MATCH (n {id: $id}) RETURN n.id AS id', {'id': e.id}).fetchall():
                    raise CatalogError(f'Incorrect node label for {e.id}')
                create_node(connection, LABELS[e.kind], {'id': e.id, 'name': e.name, 'namespace': e.namespace, 'description': e.description, 'entity_type': e.entity_type})
        edges = set()
        for e in entities:
            if e.owner: edges.add((e.id, e.owner, 'OWNED_BY'))
            edges.update((e.id, d, 'DEPENDS_ON') for d in e.dependencies)
        for source, target, relation in sorted(edges):
            found = connection.execute(f'MATCH (a {{id: $source}})-[:{relation}]->(b {{id: $target}}) RETURN a.id AS id', {'source': source, 'target': target}).fetchall()
            if not found: create_edge(connection, source, target, relation)
        # Relate's setter commits first, then changes the flag. This is the
        # sole commit point, not a second operation after a successful commit.
        connection.autocommit = True
    except BaseException:
        # If rollback fails, do not invoke the setter: it could commit a still
        # active transaction. Propagate that failure rather than hide it.
        connection.rollback()
        connection.autocommit = True
        raise
    return {'entities': len(entities), 'relationships': len(edges)}
