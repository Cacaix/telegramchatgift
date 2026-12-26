#!/usr/bin/env python3
"""Translate an authorized, already verified local gift importer cache to V6.
No Telegram credentials or network calls; output is a staged local asset set.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--importer',type=Path,required=True,help='Path to gift-importer source checkout')
p.add_argument('--manifest',type=Path,required=True,help='Verified local import manifest (inside its cache)')
p.add_argument('--name',default='imported',help='Name of generated local asset folder')
a=p.parse_args()
if not a.name.replace('-','').replace('_','').isalnum():raise SystemExit('invalid output name')
sys.path.insert(0,str(a.importer.resolve()))
from gift_importer import AssetCache
manifest=a.manifest.resolve();cache=AssetCache(manifest.parent);m=cache.load(manifest.name)
assert m['demo_only'] and m['display_label']=='STAGED DEMO — NOT AN ACTUAL TRANSACTION'
out=ROOT/'tlottie-experiment'/'.generated'/'v6-assets'/a.name;out.mkdir(parents=True,exist_ok=True)
def write(name,data):
    p=out/name;p.write_bytes(data);return {'path':name,'sha256':hashlib.sha256(data).hexdigest(),'size':len(data)}
role='model' if m['type']=='collectible' else 'sticker'
if m['assets'][role]['mime']!='application/x-tgsticker':raise SystemExit('V6 motion requires a verified animated TGS main model; static/WebM input not supported in this pipeline')
asset=write('animation.json',cache.lottie_json(m['assets'][role]));asset['catalog_asset_sha256']=m['assets'][role]['sha256']
pattern=None
if m['type']=='collectible':
    entry=m['assets']['pattern']
    if entry['mime']=='application/x-tgsticker':
        pattern=write('pattern.json',cache.lottie_json(entry));pattern['format']='lottie'
    elif entry['mime'] in ('image/png','image/webp'):
        pattern=write('pattern.'+entry['mime'].split('/')[-1],cache.read_verified(entry));pattern['format']='bitmap'
    else:raise SystemExit('Unsupported local collectible pattern media')
    pattern['catalog_asset_sha256']=entry['sha256']
config={k:m[k] for k in ('schema','type','title','provenance','demo_only','display_label','backdrop','model_name','pattern_name')}
config.update(animation=asset,pattern=pattern)
(out/'recording-gift.json').write_text(json.dumps(config,indent=2,ensure_ascii=False)+'\n')
print(out/'recording-gift.json')
