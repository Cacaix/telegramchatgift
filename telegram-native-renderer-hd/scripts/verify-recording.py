#!/usr/bin/env python3
"""Verify native V6 recording metadata and a moving gift region from decode."""
import argparse
import hashlib
import json
import subprocess
from io import BytesIO
from pathlib import Path
from PIL import Image,ImageDraw

def run(cmd):
    return subprocess.check_output(cmd)

p=argparse.ArgumentParser();p.add_argument('directory',type=Path);args=p.parse_args()
folder=args.directory.resolve();video=folder/'native-recording.mp4';metrics=json.loads((folder/'capture-metrics.json').read_text())
report=json.loads(run(['ffprobe','-v','error','-count_frames','-show_streams','-show_format','-of','json',str(video)]))
streams=report['streams'];assert len(streams)==1 and streams[0]['codec_type']=='video',streams
s=streams[0];assert s['codec_name']=='h264' and s['width']==720 and s['height']==1600,s
assert s['avg_frame_rate']==f"{metrics['fps']}/1",s
assert int(s['nb_read_frames'])==metrics['frames_encoded']==metrics['native_captures']+metrics['missed_slots_duplicated']
assert abs(float(report['format']['duration'])-metrics['duration_s'])<.05
burst_count=metrics.get("florisboard_typing_bursts",1)
assert metrics['gift_visible_distinct_raw_crc32']>=5 and metrics['native_enter_events']==2*burst_count+2
if metrics['clock']=='deterministic':assert metrics['missed_slots_duplicated']==0 and min(metrics['native_interior_by_event'])>0
# Decode a crop in the centered gift card after it settles and before the
# next message. This verifies changed encoded pixels, not only source updates.
w,h=300,500
y=300 if metrics.get("keyboard_top_px") else 650
gift_s=metrics.get('gift_event_ms',2050)/1000
last_s=metrics.get('last_event_ms',4400)/1000
raw=run(['ffmpeg','-v','error','-ss',str(gift_s+.40),'-i',str(video),'-t','1.65','-vf',f'crop={w}:{h}:210:{y}','-pix_fmt','rgb24','-threads','1','-f','rawvideo','-'])
size=w*h*3;assert len(raw)%size==0
hashes={hashlib.sha256(raw[i:i+size]).hexdigest() for i in range(0,len(raw),size)}
assert len(hashes)>=5, 'Gift region did not animate in the encoded video'
# QA contact sheet only, not part of the recording pipeline.
timestamps=[.10,.44,.74,.98,1.30,2.45,3.10,5.70] if metrics.get("keyboard_top_px") else [.10,.44,1.30,2.17,2.45,3.10,4.65,5.70]
keyboard_hashes=None
if metrics.get("keyboard_top_px"):
    assert metrics["keyboard_draft_updates"]>=3
    assert metrics["keyboard_max_draft_graphemes"]>=(1 if metrics.get("florisboard_release") else 2)
if metrics.get("florisboard_release"):
    assert metrics["florisboard_distinct_frames"]>=2 and metrics["florisboard_distinct_drawn"]>=2
    assert metrics["florisboard_observed_draft_changes"]>=1
    send_s=gift_s-.95
    top=metrics["keyboard_top_px"]
    kh=1600-top
    # Stream one decoded keyboard region at a time; a several-burst clip
    # should never allocate its whole raw keyboard timeline in Python RAM.
    stride=720*kh*3;decoded_hashes=set()
    command=['ffmpeg','-v','error','-ss','0.40','-i',str(video),'-t',str(send_s-.40),'-vf',f'crop=720:{kh}:0:{top}:exact=1','-pix_fmt','rgb24','-threads','1','-f','rawvideo','-']
    with subprocess.Popen(command,stdout=subprocess.PIPE) as proc:
        while True:
            raw=proc.stdout.read(stride)
            if not raw:break
            assert len(raw)==stride
            decoded_hashes.add(hashlib.sha256(raw).digest())
        assert proc.wait()==0
    keyboard_hashes=len(decoded_hashes)
    assert keyboard_hashes>=2
    if metrics.get("native_composer_dispatch_trace_verified"):
        trace=json.loads((folder/"native-draft-trace.json").read_text())
        assert trace[0]["text"]=="" and trace[-1]["text"]==""
        assert len(trace)==metrics["keyboard_draft_updates"]
        assert sum(1 for e in trace[1:] if e["text"]=="")==burst_count
        assert all(e["cursor"]==len(e["text"].encode("utf-16-le"))//2 for e in trace)
        assert len(trace)==1+metrics["florisboard_observed_draft_changes"]+burst_count
    if burst_count>1:
        sends=[v/1000 for v in metrics["florisboard_send_times_ms"]]
        # Capture both key movement and the visible outgoing native row
        # at each verified staged send, then gift and finished chat.
        timestamps=[.65,sends[0]+.30]
        for j in range(1,len(sends)):timestamps.extend([sends[j-1]+1.25,sends[j]+.30])
        timestamps.extend([gift_s+.60,metrics["duration_s"]-.30])
    else:
        timestamps=[.10,.44,.40+(send_s-.70)*.30,.40+(send_s-.70)*.70,send_s+.20,gift_s+.40,gift_s+1.05,metrics['duration_s']-.30]
thumbs=[]
for t in timestamps:
    png=run(['ffmpeg','-v','error','-ss',str(t),'-i',str(video),'-frames:v','1','-f','image2pipe','-c:v','png','-threads','1','-'])
    im=Image.open(BytesIO(png)).convert('RGB');assert im.size==(720,1600);im.thumbnail((216,480));thumbs.append(im)
contact=Image.new('RGB',(4*216,((len(thumbs)+3)//4)*504),(19,23,29));d=ImageDraw.Draw(contact)
for i,(t,im) in enumerate(zip(timestamps,thumbs)):
    x,y=(i%4)*216,(i//4)*504;contact.paste(im,(x,y));d.text((x+8,y+480),f'{t:.2f} s',fill='white')
contact.save(folder/'recording-qa-contact.png')
result={'codec':s['codec_name'],'width':s['width'],'height':s['height'],'fps':s['avg_frame_rate'],'decoded_frames':int(s['nb_read_frames']),'duration_s':float(report['format']['duration']),'audio_streams':0,'gift_crop_distinct_decoded_frames':len(hashes),'mp4_size_bytes':video.stat().st_size,'sha256':hashlib.sha256(video.read_bytes()).hexdigest(),'qa_contact':'recording-qa-contact.png','keyboard_crop_distinct_decoded_frames':keyboard_hashes,'typing_bursts':burst_count,'native_composer_dispatch_trace_verified':metrics.get('native_composer_dispatch_trace_verified',False)}
(folder/'verification.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
