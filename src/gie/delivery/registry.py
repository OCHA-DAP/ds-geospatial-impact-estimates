"""The provider registry folder (ADR-0044), as the job reads and writes it.

The folder holds JSON records and nothing else. ``FolderRegistry`` keeps them in a directory on
this machine, for tests and for runs by hand. ``BlobRegistry`` is the real one: the folder
``<project>/spike/submissions/`` on development storage, reached with the folder's own key. That
key reads, lists and writes inside the folder and nowhere else, and it cannot delete.

Both answer the same three questions. A record that is not there is ``None``; a folder that
cannot be reached raises ``RegistryError``. The two never look alike.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

# The folder's key, in the environment of the parts of the job that may hold it.
KEY_VARIABLE = "GIE_REGISTRY_SAS"


class RegistryError(RuntimeError):
    """The registry folder could not be read or written. Never a way of saying "nothing there"."""


class FolderRegistry:
    """The registry as a directory on this machine."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def names(self) -> list[str]:
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*.json"))

    def get(self, rel: str) -> dict | None:
        path = self.root / rel
        return json.loads(path.read_text()) if path.exists() else None

    def put(self, rel: str, value: dict) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=1))


class BlobRegistry:
    """The registry on development storage. ``base`` is the folder's path inside the container."""

    def __init__(self, account_host: str, container: str, base: str, key: str) -> None:
        from azure.storage.blob import ContainerClient

        self._base = base.rstrip("/") + "/"
        self._container = ContainerClient(
            f"https://{account_host}", container, credential=key.lstrip("?")
        )

    def _refused(self, doing: str, error: Exception) -> RegistryError:
        status = getattr(error, "status_code", None)
        hint = " The folder's key may have expired." if status in (401, 403) else ""
        return RegistryError(f"the registry folder refused {doing} (HTTP {status}).{hint}")

    def names(self) -> list[str]:
        from azure.core.exceptions import HttpResponseError

        try:
            found = self._container.list_blobs(name_starts_with=self._base)
            return sorted(b.name[len(self._base) :] for b in found if b.name.endswith(".json"))
        except HttpResponseError as e:
            raise self._refused("a listing", e) from e

    def get(self, rel: str) -> dict | None:
        from azure.core.exceptions import HttpResponseError, ResourceNotFoundError

        try:
            return json.loads(self._container.download_blob(self._base + rel).readall())
        except ResourceNotFoundError:
            return None
        except HttpResponseError as e:
            raise self._refused(f"a read of {rel}", e) from e

    def put(self, rel: str, value: dict) -> None:
        from azure.core.exceptions import HttpResponseError

        try:
            self._container.upload_blob(
                self._base + rel, json.dumps(value, indent=1), overwrite=True
            )
        except HttpResponseError as e:
            raise self._refused(f"a write of {rel}", e) from e


def from_environment() -> BlobRegistry:
    """The real registry, with the folder's key taken from the environment. The account is the
    development one, as in every pipeline (gie.config)."""
    from gie.config import load_settings
    from gie.submissions import REGISTRY_DIR

    key = os.environ.get(KEY_VARIABLE)
    if not key:
        raise RegistryError(
            f"{KEY_VARIABLE} is not set: this part of the job needs the registry folder's key"
        )
    settings = load_settings("dev")
    return BlobRegistry(
        settings.account_host, settings.container, f"{settings.project_prefix}/{REGISTRY_DIR}", key
    )
