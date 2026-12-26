"""Ten originally drawn geometric vector illustrations for fictional demo scenes."""
from pathlib import Path
from math import sin, cos, pi
import json, hashlib, subprocess, concurrent.futures
from PIL import Image, ImageDraw
from make_fixtures import val, animated, rect, ellipse, polygon, layer

ROOT=Path(__file__).resolve().parent
GEN=ROOT/'.generated'
OUT=ROOT/'frames'/'scenes'
SLUGS=['01-birthday','02-coffee','03-rocket','04-balloon','05-star','06-moon','07-whale','08-sun','09-gem','10-comet']

def c(s):
    s=s.lstrip('#'); return [int(s[i:i+2],16)/255 for i in (0,2,4)]

def R(n,x,y,w,h,r,color):return rect(n,x,y,w,h,r,c(color))
def E(n,x,y,w,h,color):return ellipse(n,x,y,w,h,c(color))
def P(n,points,color):return polygon(n,points,c(color))
def star(cx,cy,outer,inner,num=5,rotate=-pi/2):
    return [[cx+cos(rotate+i*pi/num)*(outer if i%2==0 else inner),cy+sin(rotate+i*pi/num)*(outer if i%2==0 else inner)] for i in range(num*2)]

def art(kind):
    if kind=='birthday':
        return [E('candle glow',0,-64,21,26,'FFE37E'),E('flame',0,-68,11,18,'FFAC49'),R('candle',0,-39,12,31,2,'72D8CB'),
                E('icing dot left',-35,3,14,18,'FFB9C9'),E('icing dot center',0,9,15,24,'FFB9C9'),E('icing dot right',35,3,14,18,'FFB9C9'),
                R('icing',0,-10,119,29,12,'FFB9C9'),R('cake highlight',0,21,109,8,4,'FFD789'),R('cake',0,20,115,55,8,'E98B65'),
                E('plate',0,51,148,17,'B89EE9'),E('shadow',0,58,136,9,'987FC9')]
    if kind=='coffee':
        return [P('steam 1',[[-31,-58],[-23,-73],[-26,-87],[-19,-88],[-14,-72],[-22,-56]],'E7CDBA'),
                P('steam 2',[[4,-58],[13,-73],[10,-85],[18,-88],[23,-71],[15,-55]],'E7CDBA'),
                E('liquid',-9,-27,82,19,'784D43'),E('rim',-9,-27,98,31,'FFF1CD'),
                R('cup highlight',-43,3,10,38,5,'C4EEEB'),R('cup',-9,9,98,68,22,'6FCEC9'),
                E('handle middle',52,2,31,39,'F7E5D2'),E('handle',52,2,53,60,'6FCEC9'),
                E('saucer',0,54,151,23,'DAB9F1'),E('saucer shade',0,61,126,10,'C29CE4')]
    if kind=='rocket':
        return [E('window highlight',-3,-15,21,20,'AFF2F4'),E('porthole',0,-12,33,33,'4273A2'),
                P('red nose',[[-32,-40],[0,-83],[32,-40]],'F66964'),P('silver body',[[-32,-40],[32,-40],[33,28],[20,44],[-20,44],[-33,28]],'EAF1F4'),
                P('fin left',[[-27,8],[-59,43],[-45,49],[-23,29]],'527DC9'),P('fin right',[[27,8],[59,43],[45,49],[23,29]],'527DC9'),
                P('flame white',[[-13,39],[13,39],[0,71]],'FFECA3'),P('flame',[[-25,39],[25,39],[0,87]],'FFB24C')]
    if kind=='balloon':
        return [E('gleam',-24,-36,15,37,'FFF5EE'),E('balloon',0,-19,101,125,'F47DAB'),
                P('knot',[[-4,39],[-13,53],[13,53],[4,39]],'CF568A'),P('string',[[0,52],[6,64],[-5,78],[0,94],[5,94],[0,79],[11,64],[4,52]],'C890BE'),
                P('confetti 1',[[-62,-18],[-71,-9],[-64,0],[-55,-9]],'FDD179'),P('confetti 2',[[58,-40],[68,-33],[63,-25],[54,-33]],'7ADAC8')]
    if kind=='star':
        return [E('shine',-22,-18,14,18,'FFF7BB'),P('highlight',star(-8,-7,42,18),'FFE49A'),P('lucky star',star(0,0,72,33),'FFBD4F'),
                P('sparkle left',star(-77,-51,12,4,4),'7BDDD1'),P('sparkle right',star(78,39,13,4,4),'EF90C0')]
    if kind=='moon':
        crescent=[[-2,-60],[-27,-53],[-46,-38],[-57,-17],[-59,8],[-50,33],[-31,52],[-5,60],[20,55],[39,42],[50,24],[56,7],[41,19],[21,23],[2,18],[-11,5],[-16,-13],[-12,-31],[0,-46],[16,-56]]
        return [P('tiny star',star(38,-35,16,5,4),'FFDD78'),P('tiny star 2',star(58,12,9,3,4),'FFF6CA'),
                E('crater',-27,19,14,11,'D88E55'),E('crater 2',-38,-7,10,13,'D88E55'),P('crescent',crescent,'FFD08B')]
    if kind=='whale':
        return [E('bubble 1',-4,-67,13,13,'A7E9ED'),E('bubble 2',12,-49,9,9,'D7FAF6'),E('eye',-32,-4,8,8,'243F75'),
                E('belly',-5,20,103,43,'A5DCE9'),P('fin',[[2,6],[24,17],[16,38],[-4,42]],'4889CC'),E('whale',-4,2,128,81,'579DD7'),
                P('tail',[[42,5],[64,-14],[74,-32],[91,-37],[88,-12],[65,6],[87,15],[90,30],[67,24],[43,15]],'478BC7')]
    if kind=='sun':
        return [E('central glow',-12,-12,27,24,'FFEFA1'),E('sun center',0,0,87,87,'FFC05C'),P('rays',star(0,0,76,45,12),'FF985D'),
                P('first light',star(-76,-50,10,3,4),'FFDFC0'),P('second light',star(73,51,9,3,4),'FFDFC0')]
    if kind=='gem':
        return [P('light facet',[[-55,-20],[-27,-47],[0,-13]],'EAF4FF'),P('top facet',[[-55,-20],[-27,-47],[30,-47],[57,-20],[0,-13]],'A4D7FA'),
                P('left facet',[[-55,-20],[0,-13],[0,64]],'6698DF'),P('right facet',[[57,-20],[0,-13],[0,64]],'448BD3'),
                P('right top',[[0,-13],[30,-47],[57,-20]],'C8DEF9'),P('main gem',[[-55,-20],[-27,-47],[30,-47],[57,-20],[0,64]],'689DE8'),
                P('sparkle',star(57,-55,18,6,4),'FCE9AD')]
    if kind=='comet':
        return [E('comet shine',29,-28,13,13,'F6FFDC'),E('comet head',19,-12,59,59,'C6F3C1'),
                P('tail inner',[[-78,55],[-10,-38],[31,-11]],'6CD8C9'),P('tail outer',[[-88,67],[-23,-42],[46,12]],'579FD5'),
                P('sparkle',star(69,-46,16,5,4),'FFE6A5'),P('sparkle 2',star(-54,-61,11,4,4),'FCE1AC')]
    raise ValueError(kind)

PALETTES={'moon':('282956','484977','6568A0'),'whale':('226F91','458DAC','74B8CD'), 'sun':('A75245','D57852','E79B67'), 'gem':('454D91','666DAC','949ADE'), 'comet':('236E79','398D93','64ADB1')}

def variant(slug):
    idx=int(slug.split('-')[0]); kind=slug.split('-')[1]
    tilt=5+idx%5
    motion=animated([(0,[128,128,0]),(15,[128,115,0]),(30,[128,128,0]),(45,[128,140,0]),(60,[128,128,0])])
    angle=animated([(0,[0]),(15,[tilt]),(30,[0]),(45,[-tilt]),(60,[0])])
    l=layer('Fictional '+kind,1,art(kind),motion,angle)
    layers=[l]
    if idx>=6:
        a,b,d=PALETTES[kind]
        # Distinct geometric collectible frame. No real branding or real NFT ownership credentials.
        rings=[P('ring glint '+str(i),star(cos(i*pi/4)*89,sin(i*pi/4)*89,7,2.4,4),d) for i in range(8)]
        rings += [E('inner face',0,0,174,174,b),E('outer frame',0,0,209,209,a)]
        layers.append(layer('Fictional decorative backdrop',2,rings,val([128,128,0])))
    return {'v':'5.12.0','fr':30,'ip':0,'op':60,'w':256,'h':256,'nm':'Original staged scene '+slug,'ddd':0,'assets':[],'layers':layers,'markers':[]}

def render(slug):
    folder=OUT/slug; folder.mkdir(parents=True,exist_ok=True)
    scene=folder/'fixture.json'; scene.write_text(json.dumps(variant(slug),separators=(',',':'))+'\n')
    raw=GEN/(slug+'.rgba'); repeat=GEN/(slug+'-repeat.rgba')
    cmd=[str(GEN/'render_frames'),str(scene),'256','256']
    result=json.loads(subprocess.check_output([*cmd,str(raw)],text=True)); subprocess.check_output([*cmd,str(repeat)])
    a=raw.read_bytes(); digest=hashlib.sha256(a).hexdigest(); assert digest==hashlib.sha256(repeat.read_bytes()).hexdigest()
    assert result['frames']==60 and result['fps']==30 and len(a)==60*256*256*4
    hashes=set(); size=256*256*4
    for i in range(60):
        b=a[i*size:(i+1)*size]; hashes.add(hashlib.sha256(b).hexdigest())
        im=Image.frombytes('RGBa',(256,256),b).convert('RGBA'); assert im.getchannel('A').getextrema()==(0,255)
        im.save(folder/f'{i:03}.png')
    assert len(hashes)>10
    raw.unlink(); repeat.unlink(); result.update(slug=slug,distinct_frames=len(hashes),repeat_byte_identical=True,sha256_premul_rgba=digest)
    return result

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex: results=list(ex.map(render,SLUGS))
    (OUT/'results.json').write_text(json.dumps(results,indent=2)+'\n')
    contact=Image.new('RGB',(5*256,2*284),'#F3F4F7'); d=ImageDraw.Draw(contact)
    for i,slug in enumerate(SLUGS):
        x,y=(i%5)*256,(i//5)*284; im=Image.open(OUT/slug/'000.png'); contact.paste(im,(x,y),im); d.text((x+10,y+257),slug,fill='#232A38')
    contact.save(OUT/'preview.png')
    print(json.dumps(results,indent=2))

if __name__=='__main__':main()
