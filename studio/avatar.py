"""One image contract for the editor's private photos and the scene renderer."""

import base64
import io

from PIL import Image

MAX_AVATAR_BYTES = 128 * 1024
FORMATS = {"data:image/jpeg;base64": "JPEG", "data:image/png;base64": "PNG"}


def decode_avatar(value: str) -> bytes:
    if not isinstance(value, str) or len(value) > 174787:
        raise ValueError("Invalid avatar")
    header, _, encoded = value.partition(",")
    if header not in FORMATS:
        raise ValueError("Invalid avatar type")
    raw = base64.b64decode(encoded, validate=True)
    if len(raw) > MAX_AVATAR_BYTES:
        raise ValueError("Avatar too large")
    try:
        with Image.open(io.BytesIO(raw), formats=[FORMATS[header]]) as image:
            if image.width != image.height or image.width > 512 or getattr(image, "n_frames", 1) != 1:
                raise ValueError("Invalid avatar dimensions")
            image.load()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid avatar image") from exc
    return raw
