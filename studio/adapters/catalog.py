from __future__ import annotations

import re
from pathlib import Path

from studio.errors import Problem
from studio.media.application import Catalog
from studio.media.domain import MAX_FILE, check, validate_ref
from studio.wire import canonical, digest, parse

from .files import atomic_write, lock_file
from .materials import SAFE_FILE, Material


class LocalMedia:
    """One immutable manifest and an independent revocable grant per asset version."""

    def __init__(self, workspace: Path):
        self.base = workspace / "media"

    def lock(self):
        return lock_file(self.base / "policy.lock", timeout=10)

    def _paths(self, ref):
        validate_ref(ref)
        name, version = ref.split("@")
        return (
            self.base / "revisions" / name / (version + ".json"),
            self.base / "policy" / name / (version + ".json"),
        )

    def _blob(self, sha):
        check(
            isinstance(sha, str) and re.fullmatch("[a-f0-9]{64}", sha),
            "Некорректный адрес содержимого.",
            "ASSET_CORRUPT",
        )
        return self.base / "blobs" / sha

    def publish(self, material: Material) -> str:
        ref = material.revision["ref"]
        path, grant = self._paths(ref)
        data = canonical(material.revision)
        with self.lock():
            if path.exists():
                check(
                    path.read_bytes() == data,
                    "Материал изменился. Укажите новую версию.",
                    "VERSION_CONFLICT",
                    ref,
                )
                self.get(ref)
                return ref
            for sha, content in material.blobs.items():
                check(sha == digest(content), "Повреждение при импорте.", "ASSET_CORRUPT", ref)
                try:
                    atomic_write(self._blob(sha), content)
                except FileExistsError as exc:
                    raise Problem(
                        "ASSET_CORRUPT", "Испорчен файл в медиатеке.", stage="assets", field=ref
                    ) from exc
            atomic_write(
                grant,
                canonical({"revision": digest(data), "allow": material.revision["purposes"]}),
                replace=True,
            )
            atomic_write(path, data)  # publication point
        return ref

    def revoke(self, ref):
        with self.lock():
            revision, _ = self.get(ref)
            _, grant = self._paths(ref)
            atomic_write(
                grant, canonical({"revision": digest(canonical(revision)), "allow": []}), replace=True
            )

    def read_blob(self, f: dict) -> bytes:
        path = self._blob(f["sha256"])
        check(not path.is_symlink() and path.is_file(), "Файл версии отсутствует.", "ASSET_MISSING")
        check(path.stat().st_size == f["size"] <= MAX_FILE, "Расходится размер файла.", "ASSET_CORRUPT")
        data = path.read_bytes()
        check(digest(data) == f["sha256"], "Неверная контрольная сумма.", "ASSET_CORRUPT")
        return data

    def get(self, ref: str) -> tuple[dict, list[str]]:
        path, grant = self._paths(ref)
        check(
            path.is_file() and not path.is_symlink(),
            "Версия не найдена. Импортируйте материал.",
            "ASSET_MISSING",
            ref,
        )
        check(grant.is_file() and not grant.is_symlink(), "Нет допуска к материалу.", "USAGE_DENIED", ref)
        try:
            data = path.read_bytes()
            policy, rev = parse(grant.read_bytes()), parse(data)
            check(
                policy["revision"] == digest(data)
                and rev["ref"] == ref
                and isinstance(policy["allow"], list),
                "Манифест версии изменён.",
                "ASSET_CORRUPT",
                ref,
            )
            for entry in rev["files"]:
                self.read_blob(entry)
            return rev, policy["allow"]
        except (Problem, KeyError, TypeError) as exc:
            if isinstance(exc, Problem) and exc.stage == "assets":
                raise
            raise Problem(
                "ASSET_CORRUPT", "Повреждены метаданные версии.", stage="assets", field=ref
            ) from exc

    def confirm(self, plan: dict):
        refs = {
            a["ref"]: (a["kind"] if a["kind"] in {"static", "replay"} else "gift") for a in plan["assets"]
        }
        bundle = Catalog(self).resolve(refs, plan["purpose"])
        check(
            bundle.sha == plan["bundleDigest"] and bundle.read()["assets"] == plan["assets"],
            "Версии материалов изменились после планирования.",
            "ASSET_CORRUPT",
        )

    def stage(self, plan: dict, directory: Path):
        self.confirm(plan)
        for i, asset in enumerate(plan["assets"]):
            target = directory / str(i)
            for f in asset["files"]:
                check(SAFE_FILE.fullmatch(f["path"]), "Небезопасный путь ресурса.", "ASSET_CORRUPT")
                path = target / f["path"]
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as out:
                    out.write(self.read_blob(f))
