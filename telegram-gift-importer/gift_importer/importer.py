"""Read-only import orchestration; only whitelisted gift metadata/documents are used."""
from __future__ import annotations
import asyncio
from typing import Any, Protocol, Iterable
from .cache import AssetCache
from .media import ImportFailure, require, validate_media
from .model import DocumentRef, PermissionGrant, VisualDescriptor, SLUG, collectible, field_value, kind, parse_id, regular

class Backend(Protocol):
    provenance: str
    async def get_star_gifts(self) -> Any: ...
    async def get_unique_star_gift(self,slug: str) -> Any: ...
    async def download(self,ref: DocumentRef) -> bytes: ...

async def guarded(awaitable):
    try: return await asyncio.wait_for(awaitable,timeout=45)
    except ImportFailure: raise
    except TimeoutError: raise ImportFailure('backend_timeout') from None
    except Exception: raise ImportFailure('backend_request_failed') from None

class GiftImporter:
    def __init__(self,backend: Backend,cache: AssetCache):
        require(backend.provenance in ('synthetic-fixture','telegram-readonly','user-licensed-local'),'unknown_backend_provenance')
        self.backend=backend; self.cache=cache
    async def _catalog(self) -> list[Any]:
        response=await guarded(self.backend.get_star_gifts())
        require(kind(response) in ('StarGifts','payments.starGifts'),'invalid_or_not_modified_catalog')
        gifts=field_value(response,'gifts') # never inspect users/chats
        require(type(gifts) is list and len(gifts)<=2000,'catalog_size_limit')
        return gifts
    async def catalog_metadata(self) -> list[dict[str,Any]]:
        # No writes or asset downloads; unsupported visual formats intentionally omitted.
        found=[]
        for gift in await self._catalog():
            if kind(gift) not in ('StarGift','starGift'): continue
            try: found.append(regular(gift).public())
            except ImportFailure: continue
        return found
    async def _regular(self,gift_id: int|str) -> VisualDescriptor:
        target=parse_id(gift_id); matches=[]
        for gift in await self._catalog():
            if kind(gift) in ('StarGift','starGift') and str(field_value(gift,'id'))==target:
                matches.append(gift)
        require(len(matches)==1,'regular_gift_missing_or_ambiguous')
        return regular(matches[0])
    async def _collectible(self,slug: str) -> VisualDescriptor:
        require(isinstance(slug,str) and bool(SLUG.fullmatch(slug)),'invalid_collectible_slug')
        response=await guarded(self.backend.get_unique_star_gift(slug))
        require(kind(response) in ('UniqueStarGift','payments.uniqueStarGift'),'invalid_unique_gift_response')
        gift=field_value(response,'gift')
        # Bind returned gift to selected public slug, but never export it or actual serial.
        require(field_value(gift,'slug')==slug,'collectible_slug_mismatch')
        return collectible(gift)
    async def inspect_regular(self,gift_id: int|str) -> dict[str,Any]:
        return (await self._regular(gift_id)).public()
    async def inspect_collectible(self,slug: str) -> dict[str,Any]:
        return (await self._collectible(slug)).public()
    async def import_regular(self,gift_id: int|str,grants: Iterable[PermissionGrant]) -> dict[str,Any]:
        return await self._import(await self._regular(gift_id),grants)
    async def import_collectible(self,slug: str,grants: Iterable[PermissionGrant]) -> dict[str,Any]:
        return await self._import(await self._collectible(slug),grants)
    async def _import(self,desc: VisualDescriptor,grants: Iterable[PermissionGrant]) -> dict[str,Any]:
        table={}
        for grant in grants:
            require(isinstance(grant,PermissionGrant) and grant.document_id not in table and len(table)<32,'invalid_grants')
            require((grant.basis=='original_fixture')==(self.backend.provenance=='synthetic-fixture'),'invalid_grant_provenance')
            table[grant.document_id]=grant
        # All visual rights must be explicitly supplied before any document bytes are downloaded.
        require(set(table)=={doc.id for doc in desc.assets.values()},'explicit_asset_grants_required')
        pending={}
        for role,ref in desc.assets.items():
            data=await guarded(self.backend.download(ref))
            require(isinstance(data,bytes) and len(data)==ref.size,'download_size_mismatch')
            validate_media(ref.mime,data); pending[role]=(ref,data,table[ref.id])
        # Only publish after every asset has been validated. If publication fails, duplicate
        # immutable assets may remain; no partial manifest or private data is ever written.
        assets={role:self.cache.put(ref,data,grant) for role,(ref,data,grant) in pending.items()}
        manifest={'schema':1,'type':desc.type,'title':desc.title,'base_gift_id':desc.base_gift_id,'provenance':self.backend.provenance,
                  'demo_only':True,'display_label':'STAGED DEMO — NOT AN ACTUAL TRANSACTION','assets':assets,
                  'backdrop':desc.backdrop,'model_name':desc.model_name,'pattern_name':desc.pattern_name}
        self.cache.verify(manifest); return manifest
