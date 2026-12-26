#!/usr/bin/env python3
"""Normalize an actual local, staged original FlorisBoard frame/event trace.

This is a transport/import step. It cannot turn a generic or generated
keyboard into FlorisBoard and never generates pressed keys or popups.
"""
import argparse
import hashlib
import json
import shutil
from pathlib import Path
from PIL import Image

COMMIT="2e82060251897226c0739b9f52d1d051b02305fb"
MAX_MEMORY=256*1024*1024

def fail(condition,msg):
    if not condition: raise ValueError(msg)

def normalize(source,output,provenance,runtime):
    source=source.resolve(strict=True)
    evidence=json.loads(source.read_text())
    fail(provenance=="florisboard-original-compose","Only original host Compose rendering is supported")
    fail(bool(runtime.strip()),"Specify actual capture runtime")
    fail(evidence.get("source_commit")==COMMIT and evidence.get("release")=="v0.5.2","Source evidence release/commit mismatch")
    fail(evidence.get("event_trace_verified") is True,"Original local input trace was not verified")
    fail(evidence.get("mode")=="original-compose-pointer-events","Host source evidence must identify original pointer-event rendering")
    dur=evidence["duration_ms"]
    fail(type(dur)==int and 200<=dur<=10000,"Capture duration must be 200–10000ms")
    nav=evidence["navigation"];ref=nav["reference_bottom_px"]
    fail(type(nav["included_in_crop"])==bool and type(ref)==int and ref>=0,"Document actual capture navigation geometry")
    frames=evidence["frames"];fail(2<=len(frames)<=600,"Require 2–600 original timestamped frames")
    events=evidence["draft_events"];fail(2<=len(events)<=60,"Require original observed local draft transitions")
    last=-1
    for i,ev in enumerate(events):
        t=ev["t_ms"];draft=ev["text"]
        fail(type(t)==int and last<t<=dur and t>=0 and type(draft)==str and len(draft)<=80 and not any(ord(c)<32 or 127<=ord(c)<=159 for c in draft),"Invalid observed draft event")
        if i==0:fail(t==0 and draft=="","Initial draft must be empty")
        last=t
    fail(bool(events[-1]["text"]),"Observed final draft must be nonempty")
    bursts=evidence.get("bursts")
    observed_changes=len(events)-1
    if bursts is not None:
        fail(type(bursts)==list and 2<=len(bursts)<=3,"Require two or three distinct original typing bursts")
        flattened=[];previous_send=-600;observed_changes=0
        for i,b in enumerate(bursts):
            start=b["start_ms"];send=b["send_ms"];phrase=b["text"];group=b["draft_events"]
            fail(type(start)==int and type(send)==int and start>=0 and start>=previous_send+600 and (i>0 or start==0) and start<send<=dur,"Invalid staged send/burst timing")
            fail(type(phrase)==str and bool(phrase) and 2<=len(group)<=40 and group[0]=={"t_ms":start,"text":""},"Burst must start with an empty native draft")
            last_time=start;last_text=""
            for ev in group[1:]:
                t=ev["t_ms"];text=ev["text"]
                fail(type(t)==int and last_time<t<=send-250 and type(text)==str and text.startswith(last_text) and len(text)>len(last_text),"Each burst must carry actual observed increasing dispatcher text")
                last_time=t;last_text=text
            fail(last_text==phrase,"Staged outgoing text must exactly match original dispatcher burst")
            flattened.extend(group);previous_send=send;observed_changes+=len(group)-1
        fail(flattened==events,"Global draft evidence differs from original burst traces")
        fail(len({b["text"] for b in bursts})==len(bursts),"Require distinct staged phrases")

    fail(not output.exists(),"Choose a new isolated profile directory; no overwrite")
    geometry=None;last=-1;entries=[];unique={};pixels=set()
    for i,frame in enumerate(frames):
        t=frame["t_ms"];fail(type(t)==int and 0<=t<=dur and t>last and (i>0 or t==0),"Invalid original frame timestamps")
        path=source.parent / frame["path"]
        fail(not path.is_symlink() and path.resolve(strict=True).is_relative_to(source.parent),"Source frame must stay within capture evidence folder")
        fail(path.is_file() and 0<path.stat().st_size<=8*1024*1024,"Malformed original frame")
        with Image.open(path) as im:
            fail(im.format=="PNG","Original captured frame must be PNG")
            im.load()
            fail(300<=im.width<=2048 and 100<=im.height<=2048 and ref<im.height,"Invalid captured keyboard-only dimensions")
            if geometry is None:geometry=im.size
            fail(im.size==geometry,"Original keyboard frame geometry changed")
            rgba=im.convert("RGBA")
            fail(rgba.getchannel("A").getextrema()==(255,255),"Keyboard capture must be opaque; no manufactured backing")
            pixels.add(hashlib.sha256(rgba.tobytes()).hexdigest())
        digest=hashlib.sha256(path.read_bytes()).hexdigest();unique[digest]=path
        entries.append({"t_ms":t,"path":f"frames/{digest}.png","sha256":digest,"size":path.stat().st_size});last=t
    fail(len(unique)>=2 and len(pixels)>=2,"Original key-state capture must change visually, not only file bytes")
    width,height=geometry;fail(len(unique)*width*height*4<=MAX_MEMORY,"Decoded keyboard cache exceeds memory limit")
    output.mkdir(parents=True,exist_ok=False);(output/"frames").mkdir()
    for digest,path in unique.items(): shutil.copyfile(path,output/"frames"/f"{digest}.png")
    manifest={"schema":"telegram-demo-ime-motion/v1","kind":"florisboard-original-ui","provenance":provenance,
              "demo_only":True,"static_layer":False,"label":"STAGED DEMO — ORIGINAL FLORISBOARD CAPTURE",
              "source":{"release":"v0.5.2","commit":COMMIT,"license":"Apache-2.0","runtime":runtime},
              "capture_evidence_sha256":hashlib.sha256(source.read_bytes()).hexdigest(),
              "actual_dispatcher_event_trace":True,"direct_ime_text_commit_verified":evidence.get("text_commit_verified") is True,
              "timeline":evidence.get("timeline","scripted-samples-not-realtime-recording"),
              "locale":evidence.get("locale","unknown"),"width_px":width,"height_px":height,"duration_ms":dur,
              "navigation":nav,"frames":entries,"draft_events":events,
              "includes_original_smartbar":evidence.get("includes_original_smartbar") is True}
    if bursts is not None:manifest["bursts"]=bursts
    result=output/"floris-motion.json";result.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n")
    print(f"Imported {len(entries)} actual original FlorisBoard samples / {len(unique)} unique; {width}x{height}; {observed_changes} observed draft transitions; {result}")
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("evidence",type=Path);p.add_argument("output",type=Path);p.add_argument("--provenance",required=True,choices=["florisboard-original-compose"]);p.add_argument("--runtime",required=True);p.add_argument("--reviewed-keyboard-only-original-staged",action="store_true",required=True,help="Confirm actual pinned upstream original UI, no private text/screenshots")
    a=p.parse_args();normalize(a.evidence,a.output,a.provenance,a.runtime)
