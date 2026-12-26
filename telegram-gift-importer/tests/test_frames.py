from __future__ import annotations
import asyncio, json, tempfile, unittest, stat
from pathlib import Path
from PIL import Image
from gift_importer import AssetCache, GiftImporter, PermissionGrant, ImportFailure
from gift_importer.fixtures import FixtureBackend, fixture_grants
from gift_importer.frames import materialize
from gift_importer.local import LocalLicensedBackend

class FrameTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name); self.cache=AssetCache(self.root/'input'); self.fixture=FixtureBackend(); self.i=GiftImporter(self.fixture,self.cache)
        value=await self.i.import_collectible('DemoHalo-1',fixture_grants(-102,-103)); self.cache.save(value,'unique.json')
    async def asyncTearDown(self): self.temp.cleanup()
    def test_static_pattern_bridge(self):
        record=materialize(self.cache,'unique.json','pattern',self.root/'out',size=256)
        self.assertEqual((record['count'],record['fps']),(1,30)); p=self.root/'out/frames/000.png'
        self.assertTrue(p.exists())
        with Image.open(p) as im: self.assertEqual((im.mode,im.size),('RGBA',(256,256)))
    def test_native_bridge_with_fake_engine(self):
        # Fake native output tests the integration contract only, not tlottie artwork.
        exe=self.root/'fake-test-engine'; exe.write_text('''#!/usr/bin/env python3
import json,sys
_,s,w,h,out=sys.argv; j=json.load(open(s)); w=int(w); h=int(h); n=j['op']-j['ip']
with open(out,'wb') as f:
 for i in range(n):f.write(bytes([i,0,0,255])*w*h)
print(json.dumps(dict(width=w,height=h,frames=n,fps=j['fr'])))
'''); exe.chmod(0o700)
        record=materialize(self.cache,'unique.json','model',self.root/'out',engine=exe,size=32,fps=30)
        self.assertEqual(record['count'],60); self.assertEqual(len(list((self.root/'out/frames').glob('*.png'))),60)
        with Image.open(self.root/'out/frames/059.png') as im: self.assertEqual(im.getpixel((0,0)),(118,0,0,255))
        self.assertRaisesRegex(ImportFailure,'frame_output_exists',materialize,self.cache,'unique.json','model',self.root/'out',engine=exe,size=32)
    def test_native_bridge_requires_engine(self):
        self.assertRaisesRegex(ImportFailure,'native_engine_required',materialize,self.cache,'unique.json','model',self.root/'out')
        self.assertFalse((self.root/'out').exists())
    async def test_local_licensed_backend_fixture_data_in_memory(self):
        # Test licensed-local adapter with synthetic bytes ONLY; not claiming any rights over Telegram art.
        catalog=(await self.fixture.get_star_gifts())['gifts']; unique=(await self.fixture.get_unique_star_gift('DemoHalo-1'))['gift']
        backend=LocalLicensedBackend(catalog=catalog,collectibles={'DemoHalo-1':unique},assets={str(k):v for k,v in self.fixture.blobs.items()})
        importer=GiftImporter(backend,self.cache); result=await importer.import_regular(-201,[PermissionGrant('-101','user_supplied_license','test-only-fixture-license')])
        self.assertEqual(result['provenance'],'user-licensed-local'); self.assertTrue(result['demo_only'])
