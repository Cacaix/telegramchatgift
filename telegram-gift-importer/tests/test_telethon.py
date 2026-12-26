"""Uses REAL Telethon-generated TL classes and a fake in-process transport. No network."""
from __future__ import annotations
import tempfile, json, unittest, datetime
from pathlib import Path
from gift_importer import AssetCache, GiftImporter, PermissionGrant, ImportFailure
from gift_importer.fixtures import animation, pattern
from gift_importer.model import document_ref

try:
    from telethon import types, functions, __version__ as telethon_version
    from telethon.sessions import MemorySession
    from gift_importer.telethon_adapter import TelethonVisualBackend, VisualOnlyMemorySession, VisualOnlyStringSession
    HAVE=True
except (ImportError,ImportFailure): HAVE=False

class FakeStream:
    def __init__(self,data): self.data=data; self.used=False; self.closed=False
    def __aiter__(self): return self
    async def __anext__(self):
        if self.used: raise StopAsyncIteration
        self.used=True; return self.data
    async def close(self): self.closed=True

class FakeClient:
    """Only two read-only requests and document iter_download are implementable."""
    def __init__(self):
        self.session=VisualOnlyMemorySession(); self._no_updates=True; self.connected=True; self.calls=[]; self.streams=[]
        self.blobs={-101:animation(),-102:animation(True),-103:pattern()}; self.fail=None
    def is_connected(self):return self.connected
    def doc(self,id_):
        mime='image/png' if id_==-103 else 'application/x-tgsticker'
        return types.Document(id=id_,access_hash=-1234,file_reference=b'PRIVATE-REF',date=datetime.datetime(2020,1,1,tzinfo=datetime.timezone.utc),mime_type=mime,size=len(self.blobs[id_]),dc_id=2,attributes=[])
    async def __call__(self,request,*,flood_sleep_threshold):
        self.calls.append(type(request)); assert flood_sleep_threshold==0
        if self.fail: raise self.fail
        if type(request) is functions.payments.GetStarGiftsRequest:
            assert request.hash==0
            return types.payments.StarGifts(0,[types.StarGift(-201,self.doc(-101),25,15,title='Synthetic demo box')],[],[])
        if type(request) is functions.payments.GetUniqueStarGiftRequest:
            assert request.slug=='DemoHalo-1'; rarity=types.StarGiftAttributeRarity(50)
            gift=types.StarGiftUnique(-202,-201,'Synthetic Halo','DemoHalo-1',1,
                [types.StarGiftAttributeModel('Synthetic model',self.doc(-102),rarity),types.StarGiftAttributePattern('Synthetic pattern',self.doc(-103),rarity),
                 types.StarGiftAttributeBackdrop('Synthetic blue',1,0x394780,0x17203E,0xE2B8F4,0xFFFFFF,rarity),
                 types.StarGiftAttributeOriginalDetails(types.PeerUser(9999),datetime.datetime(2020,1,1,tzinfo=datetime.timezone.utc),sender_id=types.PeerUser(8888),message=types.TextWithEntities('PRIVATE-MESSAGE',[]))],1,1,
                 owner_name='PRIVATE-OWNER',owner_address='PRIVATE-WALLET',gift_address='PRIVATE-GIFT-ADDRESS')
            return types.payments.UniqueStarGift(gift,[],[])
        raise AssertionError('unexpected RPC')
    def iter_download(self,document,*,request_size,chunk_size,file_size,limit):
        self.calls.append('iter_download')
        assert type(document) is types.Document and request_size==65536 and chunk_size==65536 and limit==1 and file_size==document.size
        stream=FakeStream(self.blobs[document.id]); self.streams.append(stream); return stream

@unittest.skipUnless(HAVE,'optional Telethon install not present')
class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.cache=AssetCache(Path(self.temp.name)/'out'); self.client=FakeClient(); self.backend=TelethonVisualBackend(self.client,approved_api_use_reference="test-only-approval");self.i=GiftImporter(self.backend,self.cache)
    async def asyncTearDown(self): self.temp.cleanup()
    def grants(self,*ids):return [PermissionGrant(str(id_),'documented_reuse','mock-license-reference') for id_ in ids]
    async def test_real_tl_classes_readonly_adapter(self):
        self.assertEqual(functions.payments.GetStarGiftsRequest.CONSTRUCTOR_ID,0xc4563590); self.assertEqual(functions.payments.GetUniqueStarGiftRequest.CONSTRUCTOR_ID,0xa1974d72)
        reg=await self.i.import_regular('-201',self.grants(-101)); unique=await self.i.import_collectible('DemoHalo-1',self.grants(-102,-103))
        self.assertEqual(self.client.calls,[functions.payments.GetStarGiftsRequest,'iter_download',functions.payments.GetUniqueStarGiftRequest,'iter_download','iter_download'])
        self.assertTrue(all(x.closed for x in self.client.streams)); self.assertEqual(unique['provenance'],'telegram-readonly')
        for manifest in (reg,unique): self.assertNotIn('PRIVATE',json.dumps(manifest)); self.assertNotIn('DemoHalo-1',json.dumps(manifest))
        self.assertEqual(unique['backdrop']['text'],0xFFFFFF)
    async def test_platform_approval_required(self):
        self.assertRaisesRegex(ImportFailure,"approved_api_use_required",TelethonVisualBackend,self.client,approved_api_use_reference="")
        self.assertEqual(self.client.calls,[])
    async def test_session_updates_and_connection_guards(self):
        self.client.session=MemorySession()
        self.assertRaisesRegex(ImportFailure,'ephemeral_visual_session_required',TelethonVisualBackend,self.client,approved_api_use_reference="test-only-approval")
        self.client.session=VisualOnlyStringSession(); self.client._no_updates=False
        self.assertRaisesRegex(ImportFailure,'disable_client_updates_required',TelethonVisualBackend,self.client,approved_api_use_reference="test-only-approval")
        self.client._no_updates=True; self.client.connected=False
        self.assertRaisesRegex(ImportFailure,'caller_connected_session_required',TelethonVisualBackend,self.client,approved_api_use_reference="test-only-approval")
        self.assertEqual(self.client.calls,[])
    async def test_session_does_not_process_entities(self):
        self.client.session.process_entities({'users':['PRIVATE-OWNER']}); self.assertEqual(self.client.session._entities,set())
    async def test_rpc_allowlist(self):
        with self.assertRaisesRegex(ImportFailure,'unsupported_rpc'):
            await self.backend._rpc(functions.users.GetUsersRequest([types.InputUserSelf()]))
        self.assertEqual(self.client.calls,[])
    async def test_redact_telegram_exception(self):
        self.client.fail=ValueError('PRIVATE-SECRET')
        with self.assertRaisesRegex(ImportFailure,'telegram_read_failed') as result: await self.i.catalog_metadata()
        self.assertNotIn('PRIVATE',str(result.exception))
    async def test_truncated_download_closed(self):
        def stream(*a,**kw):
            item=FakeStream(b'bad'); self.client.streams.append(item); return item
        self.client.iter_download=stream
        with self.assertRaisesRegex(ImportFailure,'download_size_mismatch'):
            await self.i.import_regular(-201,self.grants(-101))
        self.assertTrue(self.client.streams[0].closed); self.assertEqual(list(self.cache.assets.iterdir()),[])
