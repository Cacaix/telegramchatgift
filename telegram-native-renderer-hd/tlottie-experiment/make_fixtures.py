"""Generate deliberately fictional original geometric Lottie gift assets."""
from pathlib import Path
import json
from math import cos, sin, pi

ROOT = Path(__file__).resolve().parent
GEN = ROOT / '.generated'

def val(v):
    return {'a':0, 'k':v}

def animated(xs):
    """Linear Lottie keyframes; final value explicitly retained."""
    return {'a':1, 'k':[{'t':t,'s':v, 'e':xs[i+1][1],
                        'i':{'x':[0.667], 'y':[0.667]},'o':{'x':[0.333], 'y':[0.333]}}
                        if i+1<len(xs) else {'t':t,'s':v}
                        for i,(t,v) in enumerate(xs)]}

def rect(name, x, y, w, h, radius, rgb):
    return group(name, {'ty':'rc','d':1,'p':val([x,y]),'s':val([w,h]),'r':val(radius),'nm':name},rgb)

def ellipse(name, x, y, w, h, rgb):
    return group(name, {'ty':'el','p':val([x,y]),'s':val([w,h]),'nm':name},rgb)

def polygon(name, points, rgb):
    path={'i': [[0,0] for _ in points], 'o': [[0,0] for _ in points], 'v':points, 'c':True}
    return group(name, {'ty':'sh','d':1,'ks':val(path),'nm':name},rgb)

def group(name, shape, rgb):
    return {'ty':'gr','nm':name,'it':[shape,{'ty':'fl','c':val([*rgb,1]),'o':val(100),'r':1},
        {'ty':'tr','p':val([0,0]),'a':val([0,0]),'s':val([100,100]),'r':val(0),'o':val(100),'sk':val(0),'sa':val(0)}]}

def layer(name, index, shapes, position, rotate=None, opacity=100):
    return {'ddd':0,'ind':index,'ty':4,'nm':name,'sr':1,'ks':{'o':val(opacity),
        'r':rotate or val(0),'p':position,'a':val([0,0,0]),'s':val([100,100,100])},
        'ao':0,'shapes':shapes,'ip':0,'op':60,'st':0,'bm':0}

def fixture(collectible):
    mint=[0.25,0.83,0.74]; magenta=[0.55,0.21,0.68]; purple=[0.3,0.23,0.75]; warm=[1,0.74,0.23]; coral=[0.98,0.45,0.38]
    motion=animated([(0,[128,128,0]),(15,[128,112,0]),(30,[128,128,0]),(45,[128,143,0]),(60,[128,128,0])])
    angle=animated([(0,[0]),(15,[8]),(30,[0]),(45,[-8]),(60,[0])])
    if collectible:
        pts=[[sin(k*pi/3)*58, -cos(k*pi/3)*58] for k in range(6)]
        shapes=[polygon('Faceted center',[[0,-46],[32,-14],[17,39],[-17,39],[-32,-14]],mint),
                polygon('Original geometric collectible',pts,purple),ellipse('Halo',0,0,170,170,[0.81,0.67,1])]
        layers=[layer('Fictional token',1,shapes,motion,angle)]
    else:
        # Shape group stacking is front-to-back, with ribbon drawn on top.
        shapes=[rect('Ribbon',0,11,15,103,1,warm),ellipse('Bow Left',-19,-45,42,28,warm),ellipse('Bow Right',19,-45,42,28,warm),
                rect('Lid',0,-20,128,28,8,coral),rect('Box',0,27,110,82,9,magenta)]
        layers=[layer('Original gift box',1,shapes,motion,angle)]
    return {'v':'5.12.0','fr':30,'ip':0,'op':60,'w':256,'h':256,'nm':'Fictional geometric collectible' if collectible else 'Original gift box','ddd':0,'assets':[],'layers':layers,'markers':[]}

def main():
    GEN.mkdir(exist_ok=True)
    for kind in ('regular','collectible'):
        (GEN/f'{kind}.json').write_text(json.dumps(fixture(kind=='collectible'),separators=(',',':')))

if __name__=='__main__':
    main()
