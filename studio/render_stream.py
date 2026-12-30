"""Progress and errors for private Mini App exports.

A failed stream is never terminated as successful. The record uses the same
size/type prefix as an MP4 box, so it can only be read at a fragment boundary.
No scene text, upstream exception or arbitrary diagnostic is sent to the client.
"""

import re
import struct

EXPORT_TYPE = "application/vnd.telegramchat.export-v1"
PROGRESS_TYPE = b"prog"
PROGRESS = struct.Struct(">IQ")
ERROR_HEADER = "X-Studio-Error-Frame"
ERROR_TYPE = b"fail"
MAX_ERROR = 64 + 1 + 64
CODE = re.compile(r"[A-Z][A-Z_0-9]{0,63}")
EVENT = re.compile(r"[a-z][a-z0-9_-]{0,63}")


def progress_frame(frames, size):
    return (8 + PROGRESS.size).to_bytes(4, "big") + PROGRESS_TYPE + PROGRESS.pack(frames, size)


def error_fields(code, event):
    if not isinstance(code, str) or not CODE.fullmatch(code):
        return None, None
    return code, event if isinstance(event, str) and EVENT.fullmatch(event) else None


def error_frame(problem):
    code, event = error_fields(problem.code, problem.event)
    payload = ((code or "INTERNAL_ERROR") + (" " + event if event else "")).encode("ascii")
    return (len(payload) + 8).to_bytes(4, "big") + ERROR_TYPE + payload
