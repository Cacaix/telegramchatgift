import json
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from typing import Protocol

from studio.wire import Snapshot

from .domain import compile_plan, freeze_scenario, references


class Catalog(Protocol):
    def resolve(self, refs: dict[str, str], purpose: str) -> Snapshot: ...


@dataclass(frozen=True)
class Prepared:
    scene: Snapshot
    plan: Snapshot


@cache
def emoji_keys() -> frozenset[str]:
    """The editor and the planner share the Unicode keys from FlorisBoard's root.txt."""
    groups = json.loads(files("studio").joinpath("resources/emoji.json").read_bytes())
    keys = {key for rows in groups.values() for row in rows for key in row.split()}
    return frozenset(keys | {key.replace("\ufe0f", "") for key in keys})


@cache
def gift_actions() -> dict:
    """The same service templates are served to the editor as gift-actions.json."""
    return json.loads(files("studio").joinpath("resources/gift-actions.json").read_bytes())


def prepare(document: dict, catalog: Catalog) -> Prepared:
    scene = freeze_scenario(document)
    bundle = catalog.resolve(references(document), document["purpose"])
    emoji = emoji_keys() if document["keyboard"]["mode"] == "live" else frozenset()
    return Prepared(scene, compile_plan(scene, bundle, emoji, gift_actions()))
