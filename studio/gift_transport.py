"""Private Mini App → renderer transport. Contains only verified, compressed visuals."""

import hashlib
import hmac
import json
import re

GIFT_REF = re.compile(r"tg-[a-f0-9]{40}@1")
MAX_IMPORTS = 8
MAX_ENVELOPE = 7 * 1024 * 1024
INTERNAL_PATH = "/internal/render"
SIGNATURE = "X-Studio-Signature"


def encode(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def asset_ref(manifest):
    # The manifest includes both uncompressed and compressed SHA-256 digests.
    return "tg-" + hashlib.sha256(encode(manifest)).hexdigest()[:40] + "@1"


def signature(key, body):
    if not re.fullmatch(r"[a-f0-9]{64}", key):
        raise ValueError("Invalid STUDIO_BRIDGE_KEY")
    return hmac.digest(bytes.fromhex(key), b"studio.gifts.v1\0" + body, "sha256").hex()


def selected(scene):
    return {
        row["asset"]
        for row in scene["events"]
        if isinstance(row, dict) and isinstance(row.get("asset"), str) and GIFT_REF.fullmatch(row["asset"])
    }
