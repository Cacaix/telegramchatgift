import base64
import io
import json
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator
from PIL import Image

from studio.errors import Problem
from studio.wire import parse, pointer


@lru_cache(maxsize=1)
def scene_schema():
    base = Path(__file__).resolve().parents[1]
    path = base / "schema" / "scene.v1.schema.json"
    if not path.is_file():
        path = base.parent / "docs" / "contracts" / path.name
    return json.loads(path.read_bytes())


@lru_cache(maxsize=1)
def _validator():
    # The model accepts integers only, including their lexical representation.
    return Draft202012Validator(scene_schema())


def _require_integers(value, path=()):
    if isinstance(value, float):
        raise Problem("BAD_INPUT", "Ожидается целое число.", stage="read", field=pointer(path))
    if isinstance(value, (list, dict)):
        for k, item in enumerate(value) if isinstance(value, list) else value.items():
            _require_integers(item, path + (k,))


def _check_avatar(value, index):
    try:
        header, encoded = value.split(",", 1)
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > 128 * 1024:
            raise ValueError
        expected = "JPEG" if header == "data:image/jpeg;base64" else "PNG"
        with Image.open(io.BytesIO(raw), formats=[expected]) as image:
            if image.width != image.height or image.width > 512 or getattr(image, "n_frames", 1) != 1:
                raise ValueError
            image.load()
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise Problem(
            "BAD_INPUT",
            "Нужен квадратный JPEG или PNG до 512×512 и 128 КиБ.",
            stage="read",
            field=f"/participants/{index}/avatar",
        ) from exc


def decode_scene(raw: bytes) -> dict:
    doc = parse(raw)
    if "schema" in doc and doc["schema"] != "scene.v1":
        raise Problem("UNSUPPORTED_VERSION", "Поддерживается scene.v1.", stage="read", field="/schema")
    _require_integers(doc)
    error = next(_validator().iter_errors(doc), None)
    if error is not None:
        path = list(error.absolute_path)
        if error.validator == "required":
            path.append(next(k for k in error.validator_value if k not in error.instance))
        if error.validator == "oneOf" and isinstance(error.instance, dict):
            if path == ["keyboard"]:
                mode = error.instance.get("mode")
                modes = ("off", "static", "replay", "live")
                if mode not in modes:
                    path.append("mode")
                else:
                    branch = modes.index(mode)
                    inner = next((e for e in error.context if e.schema_path[0] == branch), None)
                    if inner:
                        path = list(inner.absolute_path)
                        if inner.validator == "required":
                            path.append(next(k for k in inner.validator_value if k not in inner.instance))
            elif path and path[0] == "events":
                field = "text" if error.instance.get("kind") == "message" else "asset"
                if field == "text" and "caption" in error.instance:
                    path.append("caption")
                else:
                    path.append(
                        field if field not in error.instance else ("asset" if field == "text" else "text")
                    )
        reason = {
            "required": "Пропущено обязательное поле.",
            "additionalProperties": "Неизвестное поле.",
            "uniqueItems": "Повтор ссылки.",
            "pattern": "Недопустимый формат поля.",
        }
        raise Problem(
            "BAD_INPUT",
            reason.get(error.validator, "Поле не соответствует scene.v1."),
            stage="read",
            field=pointer(path),
        )
    for index, person in enumerate(doc["participants"]):
        if "avatar" in person:
            _check_avatar(person["avatar"], index)
    return doc


def read_scene(path: Path) -> dict:
    try:
        return decode_scene(path.read_bytes())
    except OSError as exc:
        raise Problem("BAD_INPUT", "Не удалось открыть файл сцены.", stage="read") from exc
