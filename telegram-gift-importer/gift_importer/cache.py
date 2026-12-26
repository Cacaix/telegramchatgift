"""Local content-addressed asset cache. API documents/credentials never written."""
from __future__ import annotations
import hashlib, json, os, re, stat, tempfile
from pathlib import Path
from typing import Any
from .media import MAX_BYTES, SUPPORTED, ImportFailure, require, validate_media, decode_lottie
from .model import DocumentRef, PermissionGrant, parse_id, rgb, safe_text

SHA = re.compile(r'^[0-9a-f]{64}$')
NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,80}\.json$')

class AssetCache:
    def __init__(self, root: Path | str):
        root = Path(root)
        require(not root.is_symlink(),'unsafe_cache_root')
        try: root.mkdir(mode=0o700,parents=True,exist_ok=True)
        except OSError: raise ImportFailure('cache_unavailable') from None
        self.root=root.resolve(); self.assets=self.root/'assets'
        self._check_assets()
        require(self.root.is_dir() and self.root.stat().st_uid==os.getuid() and self.root.stat().st_mode&0o022==0,'unsafe_cache_root')
    def _check_assets(self):
        require(not self.assets.is_symlink(),'unsafe_cache_directory')
        try: self.assets.mkdir(mode=0o700,exist_ok=True)
        except OSError: raise ImportFailure('cache_unavailable') from None
        require(self.assets.resolve().parent==self.root and self.assets.is_dir() and self.assets.stat().st_uid==os.getuid() and self.assets.stat().st_mode&0o022==0,'unsafe_cache_directory')
    def _read(self,path: Path,max_bytes: int) -> bytes:
        require(not path.is_symlink(),'unsafe_cache_path')
        try:
            fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
            with os.fdopen(fd,'rb') as file:
                st=os.fstat(file.fileno())
                require(stat.S_ISREG(st.st_mode) and 0<st.st_size<=max_bytes,'invalid_cached_file')
                data=file.read(max_bytes+1)
                require(len(data)==st.st_size,'invalid_cached_file')
            return data
        except ImportFailure: raise
        except OSError: raise ImportFailure('cached_file_unavailable') from None
    def _put_atomic(self,path: Path,data: bytes,max_bytes: int):
        require(0<len(data)<=max_bytes,'cache_size_limit')
        tmp=None
        try:
            with tempfile.NamedTemporaryFile(mode='wb',dir=path.parent,delete=False) as out:
                tmp=out.name; out.write(data); out.flush(); os.fsync(out.fileno())
            # Atomic publication without replacing prior files. Duplicate content is OK.
            try: os.link(tmp,path,follow_symlinks=False)
            except FileExistsError:
                require(self._read(path,max_bytes)==data,'cache_conflict_or_corruption')
        except ImportFailure: raise
        except OSError: raise ImportFailure('cache_write_failed') from None
        finally:
            if tmp is not None:
                try: os.unlink(tmp)
                except FileNotFoundError: pass
    def put(self,ref: DocumentRef,data: bytes,grant: PermissionGrant) -> dict[str,Any]:
        self._check_assets()
        require(grant.document_id==ref.id,'grant_document_mismatch')
        require(isinstance(data,bytes) and len(data)==ref.size,'download_size_mismatch')
        info=validate_media(ref.mime,data); sha=hashlib.sha256(data).hexdigest()
        name=sha+SUPPORTED[ref.mime]; path=self.assets/name
        self._put_atomic(path,data,MAX_BYTES)
        return {'path':'assets/'+name,'sha256':sha,'mime':ref.mime,'size':len(data),
                'document_id':ref.id,'rights':{'basis':grant.basis,'evidence_ref':grant.evidence_ref},'media':info}
    def read_verified(self,entry: dict[str,Any]) -> bytes:
        self._check_assets()
        require(type(entry) is dict,'invalid_asset_entry')
        mime,sha=entry.get('mime'),entry.get('sha256')
        require(isinstance(mime,str) and mime in SUPPORTED and isinstance(sha,str) and bool(SHA.fullmatch(sha)),'invalid_asset_entry')
        name=sha+SUPPORTED[mime]
        require(entry.get('path')=='assets/'+name,'unsafe_asset_reference')
        data=self._read(self.assets/name,MAX_BYTES)
        require(type(entry.get('size')) is int and len(data)==entry['size'] and hashlib.sha256(data).hexdigest()==sha,'asset_hash_mismatch')
        require(validate_media(mime,data)==entry.get('media'),'asset_metadata_mismatch')
        return data
    def lottie_json(self,entry: dict[str,Any]) -> bytes:
        require(entry.get('mime')=='application/x-tgsticker','not_lottie')
        return decode_lottie(self.read_verified(entry))[0]
    def save(self,manifest: dict[str,Any],filename: str) -> Path:
        require(isinstance(filename,str) and bool(NAME.fullmatch(filename)),'invalid_manifest_filename')
        self.verify(manifest)
        data=(json.dumps(manifest,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('utf-8')
        path=self.root/filename; self._put_atomic(path,data,256*1024)
        return path
    def load(self,filename: str) -> dict[str,Any]:
        require(isinstance(filename,str) and bool(NAME.fullmatch(filename)),'invalid_manifest_filename')
        def pairs(items):
            out={}
            for k,v in items:
                require(k not in out,'duplicate_manifest_key'); out[k]=v
            return out
        try: value=json.loads(self._read(self.root/filename,256*1024),object_pairs_hook=pairs)
        except (ValueError,UnicodeError,RecursionError): raise ImportFailure('invalid_manifest_json') from None
        self.verify(value); return value
    def verify(self,manifest: dict[str,Any]) -> None:
        require(type(manifest) is dict and set(manifest)=={'schema','type','title','base_gift_id','provenance','demo_only','display_label','assets','backdrop','model_name','pattern_name'},'invalid_manifest_schema')
        require(type(manifest['schema']) is int and manifest['schema']==1 and manifest['type'] in ('regular','collectible') and manifest['demo_only'] is True and manifest['display_label']=='STAGED DEMO — NOT AN ACTUAL TRANSACTION','invalid_manifest_schema')
        provenance=manifest['provenance']; require(provenance in ('synthetic-fixture','telegram-readonly','user-licensed-local'),'invalid_manifest_provenance')
        safe_text(manifest['title']); require(type(manifest['base_gift_id']) is str,'invalid_gift_id'); parse_id(manifest['base_gift_id'])
        roles={'sticker'} if manifest['type']=='regular' else {'model','pattern'}
        require(type(manifest['assets']) is dict and set(manifest['assets'])==roles,'invalid_manifest_roles')
        if manifest['type']=='collectible':
            palette=manifest['backdrop']; require(type(palette) is dict and set(palette)=={'name','center','edge','pattern','text'},'invalid_manifest_palette')
            safe_text(palette['name']); safe_text(manifest['model_name']); safe_text(manifest['pattern_name'])
            for k in ('center','edge','pattern','text'): rgb(palette[k])
        else:
            require(manifest['model_name'] is None and manifest['pattern_name'] is None,'invalid_manifest_schema')
            palette=manifest['backdrop']
            if palette is not None:
                require(type(palette) is dict and bool(palette) and set(palette)<={'center','edge','pattern','text'},'invalid_manifest_palette')
                for color in palette.values(): rgb(color)
        for entry in manifest['assets'].values():
            require(type(entry) is dict and set(entry)=={'path','sha256','size','mime','document_id','rights','media'},'invalid_asset_entry')
            rights=entry['rights']; require(type(rights) is dict and set(rights)=={'basis','evidence_ref'},'invalid_grant_reference')
            grant=PermissionGrant(entry['document_id'],rights['basis'],rights['evidence_ref'])
            require((grant.basis=='original_fixture')==(provenance=='synthetic-fixture'),'invalid_grant_provenance')
            self.read_verified(entry)
