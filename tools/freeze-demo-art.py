"""Update the original, versioned demo vectors. Not called by the renderer."""

import json
import sys
from pathlib import Path

repo = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo / "telegram-native-renderer-hd" / "tlottie-experiment"))
from make_scenes import variant  # noqa: E402


def rounded(value):
    if isinstance(value, float):
        return round(value, 7)
    if isinstance(value, dict):
        return {key: rounded(v) for key, v in value.items()}
    if isinstance(value, list):
        return [rounded(v) for v in value]
    return value


out = repo / "studio" / "resources"
out.mkdir(exist_ok=True)
for slug in ("06-moon", "05-star"):
    data = json.dumps(rounded(variant(slug)), separators=(",", ":"), sort_keys=True)
    (out / (slug + ".json")).write_bytes(data.encode() + b"\n")
