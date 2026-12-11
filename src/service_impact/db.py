from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
import relate

@contextmanager
def connect(path: str | Path, *, create: bool = False) -> Iterator:
    path = Path(path)
    if not create and not path.exists():
        raise FileNotFoundError(f'Database does not exist: {path}; import a catalog first')
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
    connection = relate.connect(str(path))
    try:
        yield connection
    finally:
        connection.close()
