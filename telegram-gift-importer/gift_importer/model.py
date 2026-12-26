"""Minimal privacy-preserving projection of Telegram Gift API objects."""
from __future__ import annotations
from dataclasses import dataclass, field
import re, unicodedata
from typing import Any
from .media import MAX_BYTES, SUPPORTED, require
SLUG = re.compile(r'^[A-Za-z][A-Za-z0-9_-]{0,95}-[1-9][0-9]{0,12}$')
REF = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._:/-]{0,159}$')
# Read attributes explicitly. Never call to_dict(), str() or repr() on API data.
def field_value(obj: Any, key: str, default: Any=None) -> Any:
    if type(obj) is dict: return obj.get(key,default)
    return getattr(obj,key,default)
def kind(obj: Any) -> str:
    if type(obj) is dict:
        value=obj.get('_',''); return value if isinstance(value,str) else ''
    return type(obj).__name__
def integer_id(value: Any) -> str:
    require(type(value) is int and value!=0 and -(1<<63)<=value<(1<<63),'invalid_document_or_gift_id')
    return str(value)
def parse_id(value: int | str) -> str:
    if type(value) is str:
        require(bool(re.fullmatch(r'-?[1-9][0-9]{0,18}',value)),'invalid_gift_id'); return integer_id(int(value))
    return integer_id(value)
def safe_text(value: Any, fallback: str | None=None) -> str:
    if value is None and fallback is not None: value=fallback
    require(isinstance(value,str) and 0<len(value)<=160,'invalid_visual_name')
    require(all(unicodedata.category(char)[0]!='C' or char=='\u200d' for char in value),'invalid_visual_name')
    return value
def rgb(value: Any) -> int:
    require(type(value) is int and 0<=value<=0xffffff,'invalid_backdrop_rgb'); return value

@dataclass(frozen=True)
class DocumentRef:
    id: str
    mime: str
    size: int
    document: Any = field(repr=False,compare=False)
    def public(self) -> dict[str,Any]: return {'document_id':self.id,'mime':self.mime,'size':self.size}

def document_ref(doc: Any) -> DocumentRef:
    require(kind(doc) in ('Document','document'),'invalid_visual_document')
    id_=integer_id(field_value(doc,'id')); mime,size=field_value(doc,'mime_type'),field_value(doc,'size')
    require(isinstance(mime,str) and mime in SUPPORTED,'unsupported_asset_mime')
    require(type(size) is int and 0<size<=MAX_BYTES,'asset_size_limit')
    return DocumentRef(id_,mime,size,doc)

@dataclass(frozen=True)
class VisualDescriptor:
    type: str
    title: str
    base_gift_id: str
    assets: dict[str,DocumentRef] = field(repr=False)
    backdrop: dict[str,Any] | None = None
    model_name: str | None = None
    pattern_name: str | None = None
    def public(self) -> dict[str,Any]:
        return {'type':self.type,'title':self.title,'base_gift_id':self.base_gift_id,
                'assets':{role:ref.public() for role,ref in self.assets.items()},
                'backdrop':self.backdrop,'model_name':self.model_name,'pattern_name':self.pattern_name}

def backdrop_values(obj: Any, *, name=False) -> dict[str,Any]:
    palette={k:rgb(field_value(obj,k+'_color')) for k in ('center','edge','pattern','text')}
    if name: palette['name']=safe_text(field_value(obj,'name'))
    return palette

def regular(gift: Any) -> VisualDescriptor:
    require(kind(gift) in ('StarGift','starGift'),'not_regular_gift')
    base=integer_id(field_value(gift,'id')); title=safe_text(field_value(gift,'title'),'Gift')
    background=field_value(gift,'background'); palette=None
    if background is not None:
        palette={}
        for key in ('center','edge','pattern','text'):
            v=field_value(background,key+'_color')
            if v is not None: palette[key]=rgb(v)
        if not palette: palette=None
    return VisualDescriptor('regular',title,base,{'sticker':document_ref(field_value(gift,'sticker'))},palette)

def collectible(gift: Any) -> VisualDescriptor:
    require(kind(gift) in ('StarGiftUnique','starGiftUnique'),'not_collectible_gift')
    base=integer_id(field_value(gift,'gift_id')); title=safe_text(field_value(gift,'title')); attrs=field_value(gift,'attributes')
    require(type(attrs) is list and 3<=len(attrs)<=32,'invalid_collectible_attributes'); seen={}
    roles={'stargiftattributemodel':'model','stargiftattributepattern':'pattern','stargiftattributebackdrop':'backdrop'}
    for attribute in attrs:
        role=roles.get(kind(attribute).lower())
        # OriginalDetails and all ownership/serial fields ignored wholesale.
        if role:
            require(role not in seen,'duplicate_collectible_attribute'); seen[role]=attribute
    require(set(seen)=={'model','pattern','backdrop'},'missing_collectible_attribute')
    return VisualDescriptor('collectible',title,base,{role:document_ref(field_value(seen[role],'document')) for role in ('model','pattern')},
        backdrop_values(seen['backdrop'],name=True),safe_text(field_value(seen['model'],'name')),safe_text(field_value(seen['pattern'],'name')))

@dataclass(frozen=True)
class PermissionGrant:
    """Caller attestation referencing rights evidence. Public visibility grants no reuse rights."""
    document_id: str
    basis: str
    evidence_ref: str
    def __post_init__(self) -> None:
        require(parse_id(self.document_id)==self.document_id,'invalid_grant_id')
        require(self.basis in ('documented_reuse','user_supplied_license','original_fixture'),'invalid_grant_basis')
        require(isinstance(self.evidence_ref,str) and bool(REF.fullmatch(self.evidence_ref)),'invalid_grant_reference')
        require('://' not in self.evidence_ref and not self.evidence_ref.startswith('/'),'invalid_grant_reference')
