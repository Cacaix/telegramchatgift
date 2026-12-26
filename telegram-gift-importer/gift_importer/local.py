"""Import explicitly supplied licensed local media without any Telegram connection.
Caller supplies official-schema-shaped visual-only data and bytes; no path harvesting.
"""
from __future__ import annotations
from .media import require
from .model import DocumentRef

class LocalLicensedBackend:
    provenance='user-licensed-local'
    def __init__(self,*,catalog,collectibles,assets):
        require(type(catalog) is list and type(collectibles) is dict and type(assets) is dict,'invalid_local_asset_catalog')
        self._catalog=catalog; self._collectibles=collectibles; self._assets=assets
    async def get_star_gifts(self): return {'_':'payments.starGifts','gifts':self._catalog}
    async def get_unique_star_gift(self,slug):
        require(slug in self._collectibles,'local_collectible_not_supplied')
        return {'_':'payments.uniqueStarGift','gift':self._collectibles[slug]}
    async def download(self,ref: DocumentRef):
        require(ref.id in self._assets,'local_asset_not_supplied'); return self._assets[ref.id]
