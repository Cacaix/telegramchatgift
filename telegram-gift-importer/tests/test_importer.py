from __future__ import annotations
import asyncio, copy, gzip, hashlib, json, tempfile, unittest
from pathlib import Path
from gift_importer import AssetCache, GiftImporter, ImportFailure, PermissionGrant, decode_lottie
from gift_importer.fixtures import FixtureBackend, fixture_grants, animation, pattern
from gift_importer.media import validate_media
from gift_importer.model import collectible, document_ref, kind, regular

class ImportTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.cache=AssetCache(Path(self.temp.name)/'out'); self.b=FixtureBackend(); self.i=GiftImporter(self.b,self.cache)
    async def asyncTearDown(self): self.temp.cleanup()
    async def test_regular_and_collectible(self):
        reg=await self.i.import_regular('-201',fixture_grants(-101)); unique=await self.i.import_collectible('DemoHalo-1',fixture_grants(-102,-103))
        self.assertEqual(set(reg['assets']),{'sticker'}); self.assertEqual(set(unique['assets']),{'model','pattern'})
        self.assertEqual(unique['backdrop']['center'],0x394780); self.assertTrue(unique['demo_only']); self.assertEqual(unique['provenance'],'synthetic-fixture')
        self.assertEqual(unique['model_name'],'Halo'); self.assertEqual(unique['pattern_name'],'Original spark')
        for name,value in [('regular.json',reg),('unique.json',unique)]:
            f=self.cache.save(value,name); self.assertEqual(self.cache.load(name),value)
            b=f.read_bytes(); self.assertNotIn(b'SENTINEL',b); self.assertNotIn(b'DemoHalo-1',b); self.assertNotIn(b'access_hash',b); self.assertNotIn(b'file_reference',b); self.assertNotIn(b'owner_',b)
            self.assertNotIn(b'"num"',b)
            for entry in value['assets'].values(): self.assertEqual(hashlib.sha256(self.cache.read_verified(entry)).hexdigest(),entry['sha256'])
        self.assertEqual(self.b.download_calls,['-101','-102','-103'])
        self.assertEqual(len(json.loads(self.cache.lottie_json(reg['assets']['sticker']))['layers']),1)
    async def test_metadata_only_no_downloads(self):
        self.assertEqual((await self.i.catalog_metadata())[0]['assets']['sticker']['document_id'],'-101')
        result=await self.i.inspect_collectible('DemoHalo-1')
        self.assertEqual(set(result['assets']),{'model','pattern'}); self.assertEqual(self.b.download_calls,[])
        self.assertNotIn('SENTINEL',json.dumps(result)); self.assertEqual(list(self.cache.assets.iterdir()),[])
    async def test_grants_all_required_before_any_download(self):
        with self.assertRaisesRegex(ImportFailure,'explicit_asset_grants_required'):
            await self.i.import_collectible('DemoHalo-1',fixture_grants(-102))
        self.assertEqual(self.b.download_calls,[])
        with self.assertRaisesRegex(ImportFailure,'invalid_grants'):
            await self.i.import_regular(-201,fixture_grants(-101,-101))
        self.assertEqual(self.b.download_calls,[])
    async def test_live_cannot_use_fixture_grant(self):
        self.b.provenance='telegram-readonly'
        with self.assertRaisesRegex(ImportFailure,'invalid_grant_provenance'):
            await self.i.import_regular(-201,fixture_grants(-101))
        self.assertEqual(self.b.download_calls,[])
    async def test_slug_validation_pre_network(self):
        for slug in ('../secret','https://evil.tld/a','DemoHalo-0','Demo Halo-1','a-99999999999999'):
            with self.assertRaisesRegex(ImportFailure,'invalid_collectible_slug'):
                await self.i.inspect_collectible(slug)
        self.assertEqual(self.b.calls,[])
    async def test_duplicate_missing_attributes(self):
        raw=(await self.b.get_unique_star_gift('DemoHalo-1'))['gift']
        raw['attributes'].append(raw['attributes'][0]); self.assertRaisesRegex(ImportFailure,'duplicate_collectible_attribute',collectible,raw)
        raw['attributes']=raw['attributes'][:2]+raw['attributes'][3:4]; self.assertRaisesRegex(ImportFailure,'missing_collectible_attribute',collectible,raw)
    async def test_invalid_backdrop_color(self):
        raw=(await self.b.get_unique_star_gift('DemoHalo-1'))['gift']; raw['attributes'][2]['center_color']=2**28
        self.assertRaisesRegex(ImportFailure,'invalid_backdrop_rgb',collectible,raw)
    async def test_size_mismatch_no_publication(self):
        async def fail(ref): return b'a'
        self.b.download=fail
        with self.assertRaisesRegex(ImportFailure,'download_size_mismatch'):
            await self.i.import_regular(-201,fixture_grants(-101))
        self.assertEqual(list(self.cache.assets.iterdir()),[])
    async def test_invalid_second_asset_no_partial_manifest(self):
        async def fail(ref): return (b'x'*ref.size) if ref.id=='-103' else self.b.blobs[int(ref.id)]
        self.b.download=fail
        with self.assertRaisesRegex(ImportFailure,'invalid_raster_asset'):
            await self.i.import_collectible('DemoHalo-1',fixture_grants(-102,-103))
        self.assertEqual(list(self.cache.assets.iterdir()),[])
    async def test_redact_backend_failure(self):
        async def fail(): raise ValueError('secret token & private owner')
        self.b.get_star_gifts=fail
        with self.assertRaisesRegex(ImportFailure,'backend_request_failed') as result: await self.i.catalog_metadata()
        self.assertNotIn('secret',str(result.exception))
    async def test_cache_integrity_paths_and_symlink(self):
        reg=await self.i.import_regular(-201,fixture_grants(-101)); asset=reg['assets']['sticker']
        self.cache.save(reg,'regular.json'); self.cache.save(reg,'regular.json')
        for name in ('../manifest.json','x/y.json','/tmp/x.json'):
            self.assertRaisesRegex(ImportFailure,'invalid_manifest_filename',self.cache.save,reg,name)
        quirk=copy.deepcopy(reg); quirk['assets']['sticker']['path']='assets/../../secret'; self.assertRaisesRegex(ImportFailure,'unsafe_asset_reference',self.cache.verify,quirk)
        path=self.cache.root/asset['path']; path.write_bytes(b'bad')
        self.assertRaisesRegex(ImportFailure,'asset_hash_mismatch',self.cache.verify,reg)
        path.unlink(); path.symlink_to(self.cache.root/'regular.json')
        self.assertRaisesRegex(ImportFailure,'unsafe_cache_path',self.cache.verify,reg)
    async def test_manifest_extra_private_field_denied(self):
        reg=await self.i.import_regular(-201,fixture_grants(-101)); reg['owner_id']='not allowed'
        self.assertRaisesRegex(ImportFailure,'invalid_manifest_schema',self.cache.verify,reg)
    async def test_concurrent_reimport_same_content_address(self):
        a,b=await asyncio.gather(self.i.import_regular(-201,fixture_grants(-101)),self.i.import_regular(-201,fixture_grants(-101)))
        self.assertEqual(a,b); self.assertEqual(len(list(self.cache.assets.iterdir())),1)

class MediaTests(unittest.TestCase):
    @staticmethod
    def modified(**changes):
        obj=json.loads(gzip.decompress(animation()));obj.update(changes);return gzip.compress(json.dumps(obj).encode())
    def test_timeline(self):
        _,info=decode_lottie(animation()); self.assertEqual((info['width'],info['height'],info['fps'],info['frame_count']),(512,512,60,120))
    def test_gzip_bomb_bound(self): self.assertRaisesRegex(ImportFailure,'lottie_size_limit',decode_lottie,gzip.compress(b' '*((8<<20)+1)))
    def test_invalid_and_duplicate_json(self):
        for b in [b'bad',gzip.compress(b'\xff'),gzip.compress(b'{'),gzip.compress(b'{"w":1,"w":2}')]:
            with self.assertRaises(ImportFailure): decode_lottie(b)
    def test_invalid_dimension_time_and_external_assets(self):
        for change in ({'w':999999},{'fr':0},{'op':999999},{'assets':[{'id':'x','p':'https://example.com/image.png','u':'/'}]},{'layers':[{'ty':2}]}):
            with self.assertRaises(ImportFailure): decode_lottie(self.modified(**change))
    def test_precomp_cycle_dropped(self):
        cyclic=self.modified(layers=[{'ty':0,'refId':'A'}],assets=[{'id':'A','layers':[{'ty':0,'refId':'A'}]}])
        self.assertRaisesRegex(ImportFailure,'invalid_precomp_reference',decode_lottie,cyclic)
    def test_static_and_mime_mismatch(self):
        self.assertEqual(validate_media('image/png',pattern())['width'],100)
        with self.assertRaises(ImportFailure): validate_media('image/webp',pattern())
        with self.assertRaisesRegex(ImportFailure,'unsupported_asset_mime'):validate_media('video/webm',b'fake')
    def test_grant_deny_sensitive_ref(self):
        for ref in ('https://host/token','abc?secret=123','/root/private','secret phrase'):
            with self.assertRaises(ImportFailure): PermissionGrant('10','documented_reuse',ref)
