"""CLI intentionally performs only original offline synthetic imports."""
import argparse, asyncio, json, sys
from pathlib import Path
from . import AssetCache, GiftImporter, ImportFailure
from .fixtures import FixtureBackend, fixture_grants

async def run(output: Path):
    cache=AssetCache(output); backend=FixtureBackend(); importer=GiftImporter(backend,cache)
    regular=await importer.import_regular(-201,fixture_grants(-101))
    collectible=await importer.import_collectible('DemoHalo-1',fixture_grants(-102,-103))
    cache.save(regular,'regular-demo.json'); cache.save(collectible,'collectible-demo.json')
    for file in ('regular-demo.json','collectible-demo.json'):
        manifest=cache.load(file)
        print(json.dumps({'file':file,'type':manifest['type'],'provenance':manifest['provenance'],'assets':{role:{'sha256':asset['sha256'],'mime':asset['mime'],'media':asset['media']} for role,asset in manifest['assets'].items()}},ensure_ascii=False))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True); args=parser.parse_args()
    try: asyncio.run(run(args.output))
    except ImportFailure as exc:
        print('Import failed: '+exc.code,file=sys.stderr); return 1
    return 0
if __name__=='__main__': raise SystemExit(main())
