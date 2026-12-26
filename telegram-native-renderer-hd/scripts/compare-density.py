#!/usr/bin/env python3
"""Compare original V3 and xhdpi V4 fixture PNGs (no image editing)."""
import argparse,json
from PIL import Image
p=argparse.ArgumentParser()
p.add_argument("v3");p.add_argument("v4")
args=p.parse_args()
regions={"dots":(640,77,682,132),"handset":(554,79,615,129),
         "header_title":(251,67,374,103),"incoming_text":(39,493,369,596)}
def summarize(path):
    im=Image.open(path).convert("RGBA")
    if im.size!=(720,1600) or im.getchannel("A").getextrema()!=(255,255):
        raise SystemExit("Expected fully opaque 720×1600 fixture")
    rgb=im.convert("RGB")
    result={}
    for name,box in regions.items():
        vals=[min(px) for px in rgb.crop(box).getdata()]
        core=sum(v>=235 for v in vals)
        edge=sum(90<=v<235 for v in vals)
        result[name]={"core":core,"transition":edge,"core_fraction":round(core/(core+edge),3)}
    return result
a,b=summarize(args.v3),summarize(args.v4)
print(json.dumps({"v3":a,"v4":b},indent=2))
assert b["dots"]["core_fraction"]>a["dots"]["core_fraction"], "Overflow dot target was not sharper"
assert a["handset"]==b["handset"], "Vector handset unexpectedly changed"
