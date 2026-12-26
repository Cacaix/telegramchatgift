"""Optional bridge to an already built trusted tlottie C harness.
No network, no process discovery, no executable download. Native engine supplied by caller.
"""
from __future__ import annotations
import argparse, json, math, os, shutil, subprocess, sys, tempfile
from pathlib import Path
from typing import Any
from PIL import Image
from io import BytesIO
from .cache import AssetCache
from .media import ImportFailure, require

# Bridge uses the prior renderer's standalone render_frames executable convention:
# render_frames source.json width height output.rgba, returning statistics JSON.
# Limit the intermediate frame buffer, verify metadata/size and resample to final FPS.
def materialize(cache: AssetCache, manifest_filename: str, role: str, output: Path|str,
                *, engine: Path|str|None=None, size: int=256, fps: int=30) -> dict[str,Any]:
    require(type(size) is int and 16<=size<=512 and type(fps) is int and 1<=fps<=60,'invalid_render_geometry')
    manifest=cache.load(manifest_filename)
    require(role in manifest['assets'],'invalid_asset_role'); entry=manifest['assets'][role]
    output=Path(output); require(not output.exists() and not output.is_symlink(),'frame_output_exists')
    require(output.parent.is_dir() and not output.parent.is_symlink(),'unsafe_frame_output')
    tmp=Path(tempfile.mkdtemp(prefix='.gift-frames-',dir=output.parent)); success=False
    try:
        frame_dir=tmp/'frames'; frame_dir.mkdir(mode=0o700)
        info=entry['media']
        if entry['mime']=='application/x-tgsticker':
            require(engine is not None,'native_engine_required')
            exe=Path(engine).resolve(); require(exe.is_file() and os.access(exe,os.X_OK),'invalid_native_engine')
            source=tmp/'source.json'; source.write_bytes(cache.lottie_json(entry)); raw=tmp/'source.rgba'
            n_src=info['frame_count']; source_fps=info['fps']; stride=size*size*4
            require(n_src*stride<=256*1024*1024,'frame_buffer_limit')
            expected=math.ceil(n_src*fps/source_fps); require(1<=expected<=600,'frame_count_limit')
            try:
                res=subprocess.run([str(exe),str(source),str(size),str(size),str(raw)],
                    cwd=tmp,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=45,check=True)
                report=json.loads(res.stdout)
            except (OSError,ValueError,subprocess.SubprocessError): raise ImportFailure('native_engine_failed') from None
            require(type(report) is dict and report.get('width')==size and report.get('height')==size and report.get('frames')==n_src and math.isclose(report.get('fps',0),source_fps,rel_tol=1e-5),'native_engine_metadata_mismatch')
            require(raw.is_file() and raw.stat().st_size==n_src*stride,'native_engine_buffer_mismatch')
            with raw.open('rb') as f:
                for i in range(expected):
                    index=min(n_src-1,int(i*source_fps/fps)); f.seek(index*stride)
                    data=f.read(stride); require(len(data)==stride,'native_engine_buffer_mismatch')
                    image=Image.frombytes('RGBa',(size,size),data).convert('RGBA')
                    image.save(frame_dir/f'{i:03}.png')
        else:
            # Static pattern/sticker has one RGBA frame, retaining aspect ratio.
            expected=1
            with Image.open(BytesIO(cache.read_verified(entry))) as im:
                im=im.convert('RGBA'); im.thumbnail((size,size),Image.Resampling.LANCZOS)
                canvas=Image.new('RGBA',(size,size)); canvas.alpha_composite(im,((size-im.width)//2,(size-im.height)//2)); canvas.save(frame_dir/'000.png')
        record={'schema':1,'asset_sha256':entry['sha256'],'source_provenance':manifest['provenance'],'demo_only':True,
                'directory':'frames','width':size,'height':size,'fps':fps,'count':expected}
        (tmp/'frames.json').write_text(json.dumps(record,indent=2,sort_keys=True)+'\n')
        for name in ('source.json','source.rgba'):
            member=tmp/name
            if member.exists(): member.unlink()
        require(not output.exists(),'frame_output_exists')
        tmp.rename(output); success=True; return record
    except ImportFailure: raise
    except (OSError,ValueError,TypeError): raise ImportFailure('frame_output_failed') from None
    finally:
        if not success: shutil.rmtree(tmp,ignore_errors=True)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache',type=Path,required=True); parser.add_argument('--manifest',required=True); parser.add_argument('--role',required=True)
    parser.add_argument('--output',type=Path,required=True); parser.add_argument('--engine',type=Path); parser.add_argument('--size',type=int,default=256); parser.add_argument('--fps',type=int,default=30)
    args=parser.parse_args()
    try: print(json.dumps(materialize(AssetCache(args.cache),args.manifest,args.role,args.output,engine=args.engine,size=args.size,fps=args.fps)))
    except ImportFailure as exc:
        print('Materialization failed: '+exc.code,file=sys.stderr); return 1
    return 0
if __name__=='__main__': raise SystemExit(main())
