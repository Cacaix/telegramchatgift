"""Optional official MTProto request adapter, with caller-owned ephemeral client.
Never creates, connects, authorizes, logs in, or serializes a user session.
"""
from __future__ import annotations
import asyncio
from .media import ImportFailure, MAX_BYTES, require
from .model import DocumentRef, SLUG, REF

try:
    from telethon import functions, types, __version__ as telethon_version
    from telethon.sessions import MemorySession, StringSession
except ImportError:
    raise ImportFailure('telethon_live_extra_required') from None

class VisualOnlyMemorySession(MemorySession):
    def process_entities(self, tlo): pass
    def set_update_state(self, entity_id, state): pass

class VisualOnlyStringSession(StringSession):
    def process_entities(self, tlo): pass
    def set_update_state(self, entity_id, state): pass

class TelethonVisualBackend:
    provenance='telegram-readonly'
    CHUNK=64*1024
    def __init__(self,client,*,approved_api_use_reference: str):
        require(isinstance(approved_api_use_reference,str) and bool(REF.fullmatch(approved_api_use_reference)) and "://" not in approved_api_use_reference and not approved_api_use_reference.startswith("/"),"approved_api_use_required")
        # Caller attests that its application and export use comply with Telegram API/content terms.
        # Do not log, serialize, or retain this opaque approval reference.
        require(telethon_version=='1.45.0','unsupported_telethon_version')
        # Exact classes: SQLiteSession inherits MemorySession, so isinstance is not sufficient.
        require(type(client.session) in (VisualOnlyMemorySession,VisualOnlyStringSession),'ephemeral_visual_session_required')
        require(getattr(client,'_no_updates',False) is True,'disable_client_updates_required')
        require(client.is_connected(),'caller_connected_session_required')
        self._client=client
    def _check(self):
        require(type(self._client.session) in (VisualOnlyMemorySession,VisualOnlyStringSession) and getattr(self._client,'_no_updates',False) is True and self._client.is_connected(),'caller_connected_session_required')
    async def _rpc(self,request):
        self._check()
        require(type(request) in (functions.payments.GetStarGiftsRequest,functions.payments.GetUniqueStarGiftRequest),'unsupported_rpc')
        try: return await asyncio.wait_for(self._client(request, flood_sleep_threshold=0),timeout=30)
        except Exception as exc:
            # sanitized status categories; no vendor message/requests/token/raw replies.
            name=type(exc).__name__
            code=('authorization_required' if name in ('AuthKeyUnregisteredError','UnauthorizedError','SessionRevokedError','UserDeactivatedError','BotMethodInvalidError') else
                  'rate_limited' if name.startswith('FloodWait') else 'invalid_collectible_slug' if name=='StargiftSlugInvalidError' else
                  'backend_timeout' if isinstance(exc,TimeoutError) else 'telegram_read_failed')
            raise ImportFailure(code) from None
    async def get_star_gifts(self):
        # hash=0 intentionally requests metadata fresh; no entity-cache persistence.
        return await self._rpc(functions.payments.GetStarGiftsRequest(hash=0))
    async def get_unique_star_gift(self,slug):
        require(isinstance(slug,str) and bool(SLUG.fullmatch(slug)),'invalid_collectible_slug')
        return await self._rpc(functions.payments.GetUniqueStarGiftRequest(slug=slug))
    async def download(self,ref: DocumentRef) -> bytes:
        self._check()
        require(type(ref.document) is types.Document,'invalid_visual_document')
        require(0<ref.size<=MAX_BYTES and ref.document.size==ref.size and str(ref.document.id)==ref.id,'invalid_visual_document')
        require(ref.document.mime_type==ref.mime,'asset_mime_mismatch')
        # Document contains incidental ephemeral file_reference/access_hash necessary for
        # Telegram file retrieval. Never serialize them or use an arbitrary URL. The
        # SDK's iterator implements upload.getFile and associated DC/CDN retrieval.
        stream=None; data=bytearray()
        try:
            stream=self._client.iter_download(ref.document,request_size=self.CHUNK,chunk_size=self.CHUNK,
                file_size=ref.size,limit=(ref.size+self.CHUNK-1)//self.CHUNK)
            async with asyncio.timeout(30):
                async for chunk in stream:
                    require(isinstance(chunk,(bytes,bytearray,memoryview)),'invalid_download_chunk')
                    require(0<len(chunk)<=self.CHUNK and len(data)+len(chunk)<=ref.size,'download_size_mismatch')
                    data.extend(chunk)
            require(len(data)==ref.size,'download_size_mismatch')
        except ImportFailure: raise
        except Exception as exc:
            name=type(exc).__name__
            code='file_reference_expired' if name=='FileReferenceExpiredError' else 'rate_limited' if name.startswith('FloodWait') else 'backend_timeout' if isinstance(exc,TimeoutError) else 'telegram_download_failed'
            raise ImportFailure(code) from None
        finally:
            # Closing the iterator cleans up only its borrowed file transport, not caller's client.
            if stream is not None:
                try: await asyncio.wait_for(stream.close(),timeout=5)
                except Exception: pass
        return bytes(data)
