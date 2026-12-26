from typing import Protocol

from studio.wire import Snapshot

from .domain import authorize, validate_ref


class Repository(Protocol):
    def get(self, ref: str) -> tuple[dict, list[str]]: ...


class Catalog:
    def __init__(self, repository: Repository):
        self.repository = repository

    def resolve(self, refs: dict[str, str], purpose: str) -> Snapshot:
        assets = []
        for ref, usage in sorted(refs.items()):
            validate_ref(ref)
            revision, allowed = self.repository.get(ref)
            authorize(revision, usage, purpose, allowed)
            assets.append(revision)
        return Snapshot.freeze({"schema": "asset-bundle.v1", "assets": assets})
