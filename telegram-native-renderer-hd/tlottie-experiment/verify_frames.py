"""Run the native C harness twice, validate animation, and write PNG frames."""
from pathlib import Path
from hashlib import sha256
from PIL import Image, ImageChops
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
GEN = ROOT/'.generated'

def run(kind, width):
    fixture=GEN/f'{kind}.json'
    raw=GEN/f'{kind}-{width}.rgba'; repeat=GEN/f'{kind}-{width}-repeat.rgba'
    cmd=[str(GEN/'render_frames'),str(fixture),str(width),str(width)]
    result=json.loads(subprocess.check_output([*cmd,str(raw)],text=True))
    subprocess.check_output([*cmd,str(repeat)])
    digest=sha256(raw.read_bytes()).hexdigest()
    assert digest==sha256(repeat.read_bytes()).hexdigest(),f'{kind}: nondeterministic frames'
    repeat.unlink()
    w,h,n=result['width'],result['height'],result['frames']
    assert n==60 and result['fps']==30
    size=w*h*4
    assert raw.stat().st_size==size*n
    folder=ROOT/'frames'/f'{kind}-{width}'
    folder.mkdir(parents=True,exist_ok=True)
    boxes=[]; hashes=set(); previews=[]
    with raw.open('rb') as f:
        for i in range(n):
            b=f.read(size)
            # Native output is premultiplied RGBA; Pillow RGBa conversion unpremultiplies safely.
            im=Image.frombytes('RGBa',(w,h),b).convert('RGBA')
            alpha=im.getchannel('A')
            assert alpha.getextrema()==(0,255),'expected both transparent and opaque pixels'
            box=alpha.getbbox(); assert box is not None
            boxes.append(box); hashes.add(sha256(b).hexdigest())
            im.save(folder/f'{i:03}.png')
            if i%15==0:
                back=Image.new('RGBA',(w,h),(243,245,249,255)); back.alpha_composite(im); previews.append(back.convert('RGB'))
    assert len(hashes)>10 and len(set(boxes))>3,'animation is not moving'
    assert len({(a[1]+a[3])/2 for a in boxes})>3
    contact=Image.new('RGB',(4*w,h),'white')
    for i,im in enumerate(previews): contact.paste(im,(w*i,0))
    contact.save(folder/'preview.png')
    result.update({'kind':kind,'sha256_premul_rgba':digest,'distinct_frames':len(hashes),'distinct_bounds':len(set(boxes)),'repeat_byte_identical':True})
    return result

def main():
    subprocess.check_call([sys.executable,str(ROOT/'make_fixtures.py')])
    results=[run(kind,w) for kind in ('regular','collectible') for w in (256,512)]
    (ROOT/'frames'/'results.json').write_text(json.dumps(results,indent=2)+'\n')
    print(json.dumps(results,indent=2))

if __name__=='__main__':main()
