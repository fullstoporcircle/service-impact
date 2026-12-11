from dataclasses import dataclass

@dataclass(frozen=True)
class Entity:
    id: str
    kind: str
    name: str
    namespace: str
    description: str
    entity_type: str
    owner: str | None
    dependencies: tuple[str, ...]
