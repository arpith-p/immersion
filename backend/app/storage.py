"""Storage abstraction. Keys are generated server-side; clients never supply paths."""

import re
from pathlib import Path
from typing import Protocol

_KEY_RE = re.compile(r"^[0-9a-f\-]{36}/[0-9a-f\-]{36}\.[a-z0-9]{2,5}$")


class Storage(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...


class LocalStorage:
    def __init__(self, root: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        if not _KEY_RE.match(key):
            raise ValueError("invalid storage key")
        p = (self.root / key).resolve()
        if self.root not in p.parents:
            raise ValueError("storage key escapes root")
        return p

    def put(self, key: str, data: bytes) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():
            raise FileExistsError("refusing to overwrite stored object")  # originals immutable
        p.write_bytes(data)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).exists()


_storage: Storage | None = None


def get_storage() -> Storage:
    global _storage
    if _storage is None:
        from .config import get_settings

        _storage = LocalStorage(get_settings().storage_dir)
    return _storage


def set_storage(s: Storage | None) -> None:
    global _storage
    _storage = s
