"""Atomic publication and advisory locks on one local volume."""

from __future__ import annotations

import errno
import hashlib
import os
import tempfile
import time
from contextlib import contextmanager, suppress
from pathlib import Path

from studio.errors import Problem


def sha_file(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def sync_dir(folder: Path) -> None:
    if os.name == "posix":
        fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def atomic_write(path: Path, data: bytes, *, replace=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        if replace:
            os.replace(temp, path)
        else:
            try:
                if os.name == "nt":
                    os.rename(temp, path)  # Windows rename never replaces an existing path
                else:
                    os.link(temp, path)
            except FileExistsError:
                if path.is_symlink() or path.read_bytes() != data:
                    raise
        sync_dir(path.parent)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def lock_file(path: Path, *, timeout=0.0):
    """The kernel releases the lock even after an abrupt coordinator exit."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as f:
        deadline = time.monotonic() + timeout
        if os.name == "nt":
            import msvcrt

            if f.tell() == 0:
                f.write(b"0")
                f.flush()
            f.seek(0)
        else:
            import fcntl
        while True:
            try:
                if os.name == "nt":
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                if time.monotonic() >= deadline:
                    raise Problem(
                        "WORKER_BUSY",
                        "Исполнитель занят. Повторите запрос позже.",
                        stage="register",
                        exit_code=3,
                    ) from exc
                time.sleep(0.025)
        try:
            yield f.fileno()
        finally:
            if os.name == "nt":
                with suppress(OSError):
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            # POSIX unlocks on last close, including any inherited process handles.
