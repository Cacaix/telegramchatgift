"""Account-scoped storage for compact scene files. Codes are not download links."""

import base64
import hashlib
import re
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path

from studio.avatar import decode_avatar

CODE = re.compile(r"av_[A-Za-z0-9_-]{16}")
MAX_PER_USER = 128
MAX_PHOTOS = 4096
MAX_BYTES = 32 * 1024 * 1024


class AvatarError(Exception):
    def __init__(self, code, status=400):
        self.code, self.status = code, status


class Avatars:
    def __init__(self, directory):
        root = Path(directory)
        root.mkdir(parents=True, mode=0o700, exist_ok=True)
        self.path = root / "avatars.sqlite3"
        with closing(sqlite3.connect(self.path)) as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS photos (
                       owner TEXT NOT NULL, code TEXT NOT NULL, digest BLOB NOT NULL,
                       photo BLOB NOT NULL, PRIMARY KEY (owner, code), UNIQUE (owner, digest)
                   )"""
            )
        self.path.chmod(0o600)

    def exchange(self, uid, payload):
        if set(payload) not in ({"photos"}, {"codes"}):
            raise AvatarError("AVATAR_INVALID")
        values = next(iter(payload.values()))
        if not isinstance(values, list) or not 1 <= len(values) <= 2:
            raise AvatarError("AVATAR_INVALID")
        try:
            if "codes" in payload:
                if not all(isinstance(value, str) and CODE.fullmatch(value) for value in values):
                    raise AvatarError("AVATAR_INVALID")
                with closing(sqlite3.connect(self.path)) as db:
                    photos = [self._read(db, uid, code) for code in values]
                    if not any(photos):
                        raise AvatarError("AVATAR_MISSING", 404)
                    return {"photos": photos}
            try:
                photos = [decode_avatar(value) for value in values]
            except ValueError as exc:
                raise AvatarError("AVATAR_INVALID") from exc
            # Reserve quota and save both participants atomically, even across concurrent saves.
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                return {"codes": [self._save(db, uid, photo) for photo in photos]}
        except sqlite3.Error as exc:
            raise AvatarError("AVATAR_UNAVAILABLE", 503) from exc

    @staticmethod
    def _save(db, uid, photo):
        digest = hashlib.sha256(photo).digest()
        row = db.execute(
            "SELECT code, photo FROM photos WHERE owner=? AND digest=?", (uid, digest)
        ).fetchone()
        if row:
            if row[1] != photo:
                raise AvatarError("AVATAR_UNAVAILABLE", 503)
            return row[0]
        # Never evict another backup to make space. A self-contained file is always an option.
        owned = db.execute("SELECT count(*) FROM photos WHERE owner=?", (uid,)).fetchone()[0]
        count, used = db.execute("SELECT count(*), coalesce(sum(length(photo)), 0) FROM photos").fetchone()
        if owned >= MAX_PER_USER or count >= MAX_PHOTOS or used + len(photo) > MAX_BYTES:
            raise AvatarError("AVATAR_LIMIT", 409)
        code = "av_" + secrets.token_urlsafe(12)
        db.execute(
            "INSERT INTO photos (owner, code, digest, photo) VALUES (?,?,?,?)", (uid, code, digest, photo)
        )
        return code

    @staticmethod
    def _read(db, uid, code):
        row = db.execute(
            "SELECT photo, digest FROM photos WHERE owner=? AND code=?", (uid, code)
        ).fetchone()
        if not row:
            return None
        photo, digest = row
        if hashlib.sha256(photo).digest() != digest:
            raise AvatarError("AVATAR_UNAVAILABLE", 503)
        mime = "png" if photo.startswith(b"\x89PNG") else "jpeg"
        return f"data:image/{mime};base64," + base64.b64encode(photo).decode("ascii")
