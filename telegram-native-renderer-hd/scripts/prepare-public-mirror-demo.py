#!/usr/bin/env python3
"""Materialize only previously verified local public mirror TGS for private demo.

No downloads, accounts, API calls or claim of commercial reuse permission.
The metadata contains hashes/source references; the archive has no third-
party gift art. Supply authorized local TGS bytes yourself.
"""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[1]
METADATA=ROOT/'docs'/'public-mirror-private-demo'
MAX_DECODED=4*1024*1024
MAX_COMPRESSED=256*1024

def require(condition,message):
    if not condition:raise ValueError(message)

def checked_original(raw_folder,entry):
    original=entry['source_tgs'];name=original['path']
    require(Path(name).name==name and name.endswith('.tgs'),'Unsafe original TGS filename')
    path=raw_folder/name
    require(not path.is_symlink() and path.is_file() and path.resolve().parent==raw_folder,'Missing local original TGS')
    require(0<path.stat().st_size==original['size']==entry['catalog_asset_size']<=MAX_COMPRESSED,'Original TGS size mismatch')
    raw=path.read_bytes()
    require(hashlib.sha256(raw).hexdigest()==original['sha256']==entry['catalog_asset_sha256'],'Original TGS hash mismatch')
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        decoded=stream.read(MAX_DECODED+1)
    require(0<len(decoded)<=MAX_DECODED and len(decoded)==entry['size'],'Decoded TGS size mismatch')
    require(hashlib.sha256(decoded).hexdigest()==entry['sha256'],'Decoded TGS hash mismatch')
    content=json.loads(decoded);t=entry['timeline']
    require(content['w']==t['width'] and content['h']==t['height'] and content['fr']==t['fps'] and content['ip']==t['in_point'] and content['op']==t['out_point'],'Original timeline mismatch')
    require(all('p' not in asset and 'u' not in asset and 'e' not in asset for asset in content.get('assets',[])),'Original vector asset references external artwork')
    return raw,decoded

def prepare(raw_folder,variant,out):
    require(variant in ('regular','collectible'),'Invalid variant')
    raw_folder=raw_folder.resolve(strict=True)
    require(not out.exists(),'Choose a new local asset folder; no overwrite')
    manifest=json.loads((METADATA/f'{variant}.json').read_text())
    require(manifest['private_demo_only'] and manifest['demo_only'] and not manifest['commercial_rights_claimed'] and manifest['provenance']=='public-third-party-mirror-private-demo','Only explicitly staged private demo mode')
    roles=['animation']+(['pattern'] if variant=='collectible' else [])
    files=[]
    for role in roles:
        entry=manifest[role];raw,decoded=checked_original(raw_folder,entry)
        files.extend([(entry['source_tgs']['path'],raw),(entry['path'],decoded)])
    out.mkdir(parents=True,exist_ok=False)
    try:
        for name,data in files:
            require(Path(name).name==name,'Unsafe asset output filename')
            (out/name).write_bytes(data)
        path=out/f'{variant}.json';path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    except BaseException:
        shutil.rmtree(out)
        raise
    print(path)
    return path

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--raw-dir',type=Path,required=True)
    p.add_argument('--variant',choices=['regular','collectible'],required=True)
    p.add_argument('--name',default='public-mirror-private-demo')
    p.add_argument('--reviewed-private-demo-only',action='store_true',required=True)
    a=p.parse_args()
    require(a.name.replace('-','').replace('_','').isalnum(),'Invalid local output name')
    prepare(a.raw_dir,a.variant,ROOT/'tlottie-experiment'/'.generated'/'v6-assets'/a.name/a.variant)
