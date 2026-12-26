"""Original fictional artwork and official-schema-shaped synthetic responses.
No Telegram art, real gift slug, live account, owner information, or network.
"""
from __future__ import annotations
import gzip, io, json
from typing import Any
from .media import require
from .model import DocumentRef, PermissionGrant

def val(v): return {'a':0,'k':v}
def group(shape, color):
    return {'ty':'gr','it':[shape,{'ty':'fl','c':val([*color,1]),'o':val(100),'r':1},
                           {'ty':'tr','p':val([0,0]),'a':val([0,0]),'s':val([100,100]),'r':val(0),'o':val(100),'sk':val(0),'sa':val(0)}]}
def rect(x,y,w,h,r,c):return group({'ty':'rc','d':1,'p':val([x,y]),'s':val([w,h]),'r':val(r)},c)
def ellipse(x,y,w,h,c):return group({'ty':'el','p':val([x,y]),'s':val([w,h])},c)
def animation(collectible: bool=False) -> bytes:
    pink=[.93,.36,.57]; mint=[.28,.82,.71]; gold=[1,.72,.24]; purple=[.34,.31,.71]
    if collectible: shapes=[ellipse(0,0,110,110,mint),ellipse(0,0,200,200,purple)]
    else: shapes=[rect(0,15,20,190,2,gold),ellipse(-22,-81,48,38,gold),ellipse(22,-81,48,38,gold),rect(0,-39,230,40,9,pink),rect(0,44,190,135,12,purple)]
    keys=[{'t':0,'s':[256,256,0],'e':[256,229,0],'i':{'x':[.667],'y':[.667]},'o':{'x':[.333],'y':[.333]}},
          {'t':60,'s':[256,229,0],'e':[256,256,0],'i':{'x':[.667],'y':[.667]},'o':{'x':[.333],'y':[.333]}},{'t':120,'s':[256,256,0]}]
    root={'v':'5.12.0','fr':60,'ip':0,'op':120,'w':512,'h':512,'nm':'Original staged visual','ddd':0,'assets':[],
        'layers':[{'ddd':0,'ind':1,'ty':4,'nm':'Original original artwork','sr':1,
                   'ks':{'o':val(100),'r':val(0),'p':{'a':1,'k':keys},'a':val([0,0,0]),'s':val([100,100,100])},
                   'ao':0,'shapes':shapes,'ip':0,'op':120,'st':0,'bm':0}],'markers':[]}
    return gzip.compress(json.dumps(root,separators=(',',':')).encode(),mtime=0)
def pattern() -> bytes:
    from PIL import Image, ImageDraw
    image=Image.new('RGBA',(100,100),(0,0,0,0)); d=ImageDraw.Draw(image)
    d.polygon([(50,8),(60,35),(92,50),(60,65),(50,92),(40,65),(8,50),(40,35)],fill=(255,255,255,255))
    stream=io.BytesIO(); image.save(stream,'PNG'); return stream.getvalue()

def fixture_document(id_: int,data: bytes,mime: str) -> dict[str,Any]:
    return {'_':'document','id':id_,'size':len(data),'mime_type':mime,'access_hash':-88888888,'file_reference':b'fixture-secret-not-exported'}

class FixtureBackend:
    provenance='synthetic-fixture'
    def __init__(self):
        self.blobs={-101:animation(),-102:animation(True),-103:pattern()}
        self.download_calls=[]; self.calls=[]
    async def get_star_gifts(self):
        self.calls.append('getStarGifts')
        return {'_':'payments.starGifts','hash':0,'gifts':[{'_':'starGift','id':-201,'sticker':fixture_document(-101,self.blobs[-101],'application/x-tgsticker'), 'title':'Original gift box','stars':25,'convert_stars':15}],
                'users':[{'name':'SENTINEL-PRIVATE-FIXTURE'}],'chats':[]}
    async def get_unique_star_gift(self,slug):
        self.calls.append('getUniqueStarGift')
        require(slug=='DemoHalo-1','fixture_slug_unknown')
        return {'_':'payments.uniqueStarGift','gift':{'_':'starGiftUnique','id':-202,'gift_id':-201,'title':'Original Halo (demo)','slug':'DemoHalo-1','num':1,
            'owner_id':{'private':'SENTINEL-OWNER-FIXTURE'},'owner_name':'SENTINEL-OWNER-NAME','owner_address':'SENTINEL-WALLET-FIXTURE',
            'attributes':[{'_':'starGiftAttributeModel','name':'Halo','document':fixture_document(-102,self.blobs[-102],'application/x-tgsticker')},
                          {'_':'starGiftAttributePattern','name':'Original spark','document':fixture_document(-103,self.blobs[-103],'image/png')},
                          {'_':'starGiftAttributeBackdrop','name':'Deep Violet','backdrop_id':1,'center_color':0x394780,'edge_color':0x17203E,'pattern_color':0xE2B8F4,'text_color':0xFFFFFF},
                          {'_':'starGiftAttributeOriginalDetails','sender_id':'SENTINEL-SENDER','recipient_id':'SENTINEL-RECIPIENT','message':'SENTINEL-MESSAGE'}]},
                'users':[{'private':'SENTINEL-USER'}],'chats':[]}
    async def download(self,ref: DocumentRef):
        self.download_calls.append(ref.id); return self.blobs[int(ref.id)]

def fixture_grants(*ids: int) -> list[PermissionGrant]:
    return [PermissionGrant(str(id_),'original_fixture','original-demo-art') for id_ in ids]
