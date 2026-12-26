"""Stable JSON at application boundaries. Only integers in plans and reports."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from .errors import Problem


def canonical(value: object) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class _Pairs(list):
    pass


def pointer(path) -> str:
    return "".join("/" + str(k).replace("~", "~0").replace("/", "~1") for k in path) or "/"


def _object(node, path=()):
    if isinstance(node, _Pairs):
        result = {}
        for key, value in node:
            key.encode()
            if key in result:
                raise Problem("BAD_INPUT", "Повтор ключа JSON.", stage="read", field=pointer(path + (key,)))
            result[key] = _object(value, path + (key,))
        return result
    if isinstance(node, list):
        return [_object(x, path + (i,)) for i, x in enumerate(node)]
    if isinstance(node, str):
        node.encode()  # reject unpaired surrogate escapes
    return node


def _reject(value):
    raise ValueError("Non-finite number")


def parse(raw: bytes) -> dict:
    try:
        value = _object(json.loads(raw.decode("utf-8"), object_pairs_hook=_Pairs, parse_constant=_reject))
        if not isinstance(value, dict):
            raise TypeError("Expected object")
        return value
    except (ValueError, TypeError, RecursionError) as exc:
        raise Problem("BAD_INPUT", "Ожидается объект JSON в UTF-8 без BOM.", stage="read") from exc


@dataclass(frozen=True, slots=True)
class Snapshot:
    data: bytes

    @classmethod
    def freeze(cls, document: dict) -> Snapshot:
        return cls(canonical(document))

    @property
    def sha(self) -> str:
        return digest(self.data)

    def read(self) -> dict:
        return json.loads(self.data)
