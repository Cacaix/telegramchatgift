from dataclasses import dataclass
from typing import Protocol

from studio.wire import Snapshot

from .domain import compile_plan, freeze_scenario, references


class Catalog(Protocol):
    def resolve(self, refs: dict[str, str], purpose: str) -> Snapshot: ...


@dataclass(frozen=True)
class Prepared:
    scene: Snapshot
    plan: Snapshot


def prepare(document: dict, catalog: Catalog) -> Prepared:
    scene = freeze_scenario(document)
    bundle = catalog.resolve(references(document), document["purpose"])
    return Prepared(scene, compile_plan(scene, bundle))
