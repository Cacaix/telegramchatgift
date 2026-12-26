from __future__ import annotations

import gzip
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from studio.adapters.catalog import LocalMedia
from studio.adapters.demo import demo_materials
from studio.adapters.materials import Material, read_material
from studio.errors import Problem
from studio.media.application import Catalog
from studio.media.domain import bot_limits
from studio.staging.application import prepare
from studio.wire import canonical, digest

from .test_staging import ROOT, example


class MaterialsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.materials = {m.revision["ref"]: m for m in demo_materials(ROOT / "telegram-native-renderer-hd")}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.media = LocalMedia(self.root / "workspace")
        self.source = self.root / "source"
        self.source.mkdir()
        self.file = self.source / "manifest.json"

    def stage(self, ref):
        item = self.materials[ref]
        for obj in item.revision["files"]:
            p = self.source / obj["path"]
            p.parent.mkdir(exist_ok=True)
            p.write_bytes(item.blobs[obj["sha256"]])
        return json.loads(self.file.read_bytes())

    def reject(self, name, expected, public=False):
        with self.assertRaises(Problem) as e:
            read_material(self.file, name, public)
        self.assertEqual(e.exception.code, expected)

    def test_roundtrip_local_types(self):
        for ref in ("generic-ru@1", "generic-en@1", "star-demo@1", "moon-demo@1"):
            self.stage(ref)
            item = read_material(self.file, ref)
            self.assertEqual(item, self.materials[ref])
            self.assertEqual(self.media.publish(item), ref)
            self.assertEqual(self.media.publish(item), ref)
            self.assertEqual(self.media.get(ref)[0], item.revision)

    def test_manifest_alias_and_mismatch(self):
        self.stage("generic-ru@1")
        wrapper = self.source / "wrapper.json"
        wrapper.write_bytes(canonical({"schema": "asset.v1", "ref": "keys@1", "manifest": "manifest.json"}))
        self.assertEqual(read_material(wrapper, None).revision["ref"], "keys@1")
        with self.assertRaises(Problem):
            read_material(wrapper, "other@2")

    def test_revision_collision(self):
        m = self.materials["star-demo@1"]
        self.media.publish(m)
        copy = deepcopy(m.revision)
        copy["metadata"]["title"] = "Другое название"
        with self.assertRaises(Problem) as e:
            self.media.publish(Material(copy, m.blobs))
        self.assertEqual(e.exception.code, "VERSION_CONFLICT")
        self.assertEqual(self.media.get("star-demo@1")[0], m.revision)

    def test_source_file_limits_and_containment(self):
        m = self.stage("moon-demo@1")
        old = m["animation"]["path"]
        for unsafe in ("../file.json", "/etc/passwd", "d:\\file.json", "frames/../file.json"):
            m["animation"]["path"] = unsafe
            self.file.write_bytes(canonical(m))
            self.reject("sample@1", "ASSET_INCOMPATIBLE")
        m["animation"]["path"] = old
        self.file.write_bytes(canonical(m))
        (self.source / m["pattern"]["path"]).unlink()
        self.reject("sample@1", "ASSET_MISSING")
        m.pop("pattern")
        self.file.write_bytes(canonical(m))
        self.reject("sample@1", "ASSET_INCOMPATIBLE")
        self.assertFalse((self.media.base / "revisions").exists())

    def test_no_external_symlinks(self):
        m = self.stage("star-demo@1")
        source = self.source / m["animation"]["path"]
        other = self.root / "outside.json"
        source.rename(other)
        try:
            source.symlink_to(other)
        except OSError:
            self.skipTest("Symlinks not available on this platform")
        self.reject("star@1", "ASSET_CORRUPT")

    def test_tamper_after_plan(self):
        for item in self.materials.values():
            self.media.publish(item)
        plan = prepare(example("floris"), Catalog(self.media)).plan.read()
        item = self.materials["moon-demo@1"]
        blob = self.media.base / "blobs" / item.revision["files"][0]["sha256"]
        data = blob.read_bytes()
        blob.write_bytes(bytes([data[0] ^ 1]) + data[1:])
        with self.assertRaises(Problem) as error:
            self.media.stage(plan, self.root / "opened")
        self.assertEqual(error.exception.code, "ASSET_CORRUPT")
        blob.unlink()
        with self.assertRaises(Problem) as error:
            self.media.confirm(plan)
        self.assertEqual(error.exception.code, "ASSET_MISSING")

    def test_access_revocation_survives_reimport(self):
        material = self.materials["generic-ru@1"]
        self.media.publish(material)
        catalog = Catalog(self.media)
        catalog.resolve({"generic-ru@1": "static"}, "private-demo")
        self.media.revoke("generic-ru@1")
        self.media.publish(material)
        with self.assertRaises(Problem) as e:
            catalog.resolve({"generic-ru@1": "static"}, "private-demo")
        self.assertEqual(e.exception.code, "USAGE_DENIED")
        with self.assertRaises(Problem) as e:
            catalog.resolve({"unknown@1": "static"}, "private-demo")
        self.assertEqual(e.exception.code, "ASSET_MISSING")

    def test_private_grant_never_auto_expands(self):
        m = self.stage("star-demo@1")
        self.assertEqual(read_material(self.file, "test@1").revision["purposes"], ["private-demo"])
        self.assertIn("public-demo", read_material(self.file, "test@1", True).revision["purposes"])
        m["private_demo_only"] = True
        self.file.write_bytes(canonical(m))
        self.reject("test@1", "USAGE_DENIED", True)

    def test_sensitive_acquisition_fields_rejected(self):
        m = self.stage("star-demo@1")
        for key in ("file_id", "api_response", "bot_token", "owner", "serial"):
            m["source_evidence"] = {key: "UNIQUE_TEST_MARKER"}
            self.file.write_bytes(canonical(m))
            self.reject("test@1", "USAGE_DENIED")
        self.assertFalse(self.media.base.exists())

    def test_bot_profile_edges(self):
        for raw in (262143, 262144, 262145):
            for unpacked in (4194303, 4194304, 4194305):
                for price in (0, 1, 100000, 100001):
                    if raw <= 262144 and unpacked <= 4194304 and 1 <= price <= 100000:
                        bot_limits(raw, unpacked, price)
                    else:
                        with self.assertRaises(Problem):
                            bot_limits(raw, unpacked, price)

    def test_exact_tgs_pair_under_synthetic_provenance(self):
        m = self.stage("star-demo@1")
        part = m["animation"]
        raw = gzip.compress((self.source / part["path"]).read_bytes(), mtime=0)
        (self.source / "model.tgs").write_bytes(raw)
        part.update(
            source_tgs={"path": "model.tgs", "sha256": digest(raw), "size": len(raw)},
            catalog_asset_size=len(raw),
            catalog_asset_sha256=digest(raw),
        )
        self.file.write_bytes(canonical(m))
        self.assertEqual(read_material(self.file, "tgs@1").revision["source"], "synthetic-fixture")
        raw = gzip.compress(b"{}", mtime=0)
        (self.source / "model.tgs").write_bytes(raw)
        part.update(
            source_tgs={"path": "model.tgs", "sha256": digest(raw), "size": len(raw)},
            catalog_asset_size=len(raw),
            catalog_asset_sha256=digest(raw),
        )
        self.file.write_bytes(canonical(m))
        self.reject("tgs@2", "ASSET_CORRUPT")
