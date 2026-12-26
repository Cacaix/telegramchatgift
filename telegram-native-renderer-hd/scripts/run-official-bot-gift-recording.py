#!/usr/bin/env python3
"""Read official Bot API media through the read-only importer, then render offline.

The live acquisition process alone may receive TELEGRAM_BOT_TOKEN from a
protected environment or hidden terminal prompt. The token is never passed
as a CLI argument, persisted, forwarded to the native renderer or logged.
A prepared manifest must be a verified live official acquisition; fixture,
mirror and synthetic manifests are expressly rejected here.
"""
import argparse
import getpass
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import warnings

ROOT=Path(__file__).resolve().parents[1]
TOKEN_ENV="TELEGRAM_BOT_TOKEN"
PROVENANCE="telegram-bot-api-readonly"
MAX_RAW=256*1024
MAX_DECODED=4*1024*1024
SECRET=re.compile(r"(?<![A-Za-z0-9_-])\d{6,}:[A-Za-z0-9_-]{20,}")
REDACTED_KEYS={"token","bot_token","file_id","file_path","file_unique_id","owner","owner_id","owner_user","owner_chat","serial","number"}

def require(ok,msg):
    if not ok: raise ValueError(msg)

def check_metadata(obj):
    if isinstance(obj,dict):
        require(not REDACTED_KEYS.intersection(obj),"Sensitive API identity omitted from renderer manifest")
        for value in obj.values():check_metadata(value)
    elif isinstance(obj,list):
        for value in obj:check_metadata(value)
    elif isinstance(obj,str):
        require(not SECRET.search(obj) and "api.telegram.org/file/bot" not in obj and "api.telegram.org/bot" not in obj,"Reject token-bearing URL/data")

def read_exact(folder,entry,limit):
    name=entry["path"]
    require(isinstance(name,str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]+",name),"Unsafe local asset path")
    path=folder/name
    require(not path.is_symlink() and path.is_file() and path.resolve().parent==folder,"Missing exact local asset")
    require(type(entry["size"]) is int and 0<path.stat().st_size==entry["size"]<=limit,"Local asset size mismatch")
    data=path.read_bytes()
    require(hashlib.sha256(data).hexdigest()==entry["sha256"],"Local asset SHA mismatch")
    return name,data

def stage_prepared(manifest_path,destination):
    manifest_path=manifest_path.resolve(strict=True)
    require(manifest_path.is_file() and manifest_path.stat().st_size<=65536,"Invalid official manifest")
    m=json.loads(manifest_path.read_text());check_metadata(m)
    require(m.get("schema")==1 and m.get("provenance")==PROVENANCE and m.get("demo_only") is True and
            m.get("private_demo_only") is True and m.get("commercial_rights_claimed") is False and not m.get("test_only",False),
            "Only actual official Bot API private staged manifests; no fixture or public-mirror substitution")
    kind=m.get("type");e=m.get("source_evidence",{})
    require(kind in ("regular","collectible") and e.get("live_authenticated_api_used") is True and
            str(e.get("source","")).startswith("official Telegram Bot API"),"Live official acquisition evidence missing")
    methods=e.get("methods",[])
    require(type(methods) is list and set(methods)<=set(("getAvailableGifts","getUniqueGift","getFile")) and
            {"getFile","getUniqueGift" if kind=="collectible" else "getAvailableGifts"}<=set(methods),"Read-only API methods incomplete")
    require(not destination.exists(),"Choose a new private asset directory; no overwrite")
    data={}
    for role in ["animation"]+(["pattern"] if kind=="collectible" else []):
        asset=m[role]
        require(asset.get("format")=="lottie" and asset.get("catalog_asset_url","") in ("","https://core.telegram.org/bots/api#getfile"),"Unexpected official asset reference")
        name,decoded=read_exact(manifest_path.parent,asset,MAX_DECODED)
        raw_name,raw=read_exact(manifest_path.parent,asset["source_tgs"],MAX_RAW)
        require(len(raw)==asset["catalog_asset_size"] and hashlib.sha256(raw).hexdigest()==asset["catalog_asset_sha256"],"Original TGS provenance mismatch")
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream: original=stream.read(MAX_DECODED+1)
        require(len(original)<=MAX_DECODED and original==decoded,"Decoded TGS differs from exact original official bytes")
        data.update({name:decoded,raw_name:raw})
    destination.mkdir(parents=True,mode=0o700,exist_ok=False)
    for name,value in data.items():
        p=destination/name;p.write_bytes(value);p.chmod(0o600)
    out=destination/f"{kind}.json";out.write_text(json.dumps(m,ensure_ascii=False,indent=2)+"\n");out.chmod(0o600)
    return out,m

def clean_renderer_env(env):
    # No credential even if a caller exported one for import or another app.
    return {k:v for k,v in env.items() if k not in (TOKEN_ENV,"BOT_TOKEN","TELEGRAM_TOKEN")}

def run_cli(args,acquisition):
    require(args.importer is not None and (args.importer/"gift_importer"/"bot_api_cli.py").is_file(),"Provide trusted read-only gift importer checkout")
    if args.kind=="regular":require(bool(args.id and args.title),"Regular gift requires public catalog ID and local display title")
    if args.kind=="collectible":require(bool(args.name),"Collectible requires public unique gift name")
    if args.prompt_token:
        require(sys.stdin.isatty(),"Hidden token input requires a real terminal")
        with warnings.catch_warnings():
            warnings.simplefilter("error",getpass.GetPassWarning)
            token=getpass.getpass("Dedicated Bot API token (hidden): ")
    else: token=os.environ.get(TOKEN_ENV,"")
    require(bool(token),"Provide a dedicated token via protected environment or --prompt-token in a real terminal")
    env=clean_renderer_env(os.environ.copy());env[TOKEN_ENV]=token
    env["PYTHONPATH"]=str(args.importer.resolve())
    command=[sys.executable,"-m","gift_importer.bot_api_cli",args.kind,"--private-demo-only","--output",str(acquisition)]
    command+=["--id",args.id,"--title",args.title] if args.kind=="regular" else ["--name",args.name]
    before=time.perf_counter()
    try:
        # Never echo importer stdout/stderr (even failure messages) to the
        # renderer log; only allow sanitized structured error codes.
        p=subprocess.run(command,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=240)
    finally:
        env.pop(TOKEN_ENV,None);token=None
    wall=time.perf_counter()-before
    if p.returncode:
        code="official_acquisition_failed"
        try:
            candidate=json.loads(p.stderr.decode("utf-8"))["error"]
            if re.fullmatch(r"[a-z0-9_]{1,80}",candidate):code=candidate
        except Exception:pass
        raise RuntimeError(code)
    return acquisition/f"{args.kind}.json",wall

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private-demo-only",action="store_true",required=True)
    p.add_argument("--label",required=True,help="New isolated local scene/output slug")
    p.add_argument("--prepared-manifest",type=Path,help="Previously verified live official Bot API private manifest")
    p.add_argument("--importer",type=Path,help="Trusted read-only gift importer checkout for live acquisition")
    p.add_argument("--prompt-token",action="store_true",help="Hidden input in real terminal; never pass a token argument")
    p.add_argument("--kind",choices=["regular","collectible"])
    p.add_argument("--id");p.add_argument("--title");p.add_argument("--name")
    p.add_argument("--cold",action="store_true",help="Build native Gradle from a configured environment first; default warm quick mode")
    a=p.parse_args(argv)
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,64}",a.label),"Invalid output slug")
    require(bool(a.prepared_manifest)!=bool(a.kind),"Select either a prepared live-API manifest or a real read-only acquisition kind")
    base=ROOT/"tlottie-experiment"/".generated"/"v6-assets"/("official-bot-"+a.label)
    output=ROOT/"output"/("official-bot-"+a.label)
    require(not base.exists() and not output.exists(),"Choose new isolated output label")
    acquisition=base/"acquired";stage=base/"verified"
    if a.prepared_manifest:
        manifest=a.prepared_manifest;acquisition_wall=None
    else:
        base.mkdir(parents=True,mode=0o700,exist_ok=False)
        manifest,acquisition_wall=run_cli(a,acquisition)
    start=time.perf_counter()
    prepared,m=stage_prepared(manifest,stage)
    stage_wall=time.perf_counter()-start
    env=clean_renderer_env(os.environ.copy())
    env.update(RENDER_QUICK="false" if a.cold else "true",RENDER_KEYBOARD_MANIFEST="profiles/florisboard-original-full/floris-motion.json",
               RENDER_RECORDING_GIFT=str(prepared.relative_to(ROOT)),RENDER_OUTPUT_DIR=str(output.relative_to(ROOT)))
    output.mkdir(parents=True,mode=0o700,exist_ok=False)
    start=time.perf_counter()
    with (output/"render.log").open("w") as log:
        proc=subprocess.run([str(ROOT/"scripts"/"run-recording.sh")],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
    render_wall=time.perf_counter()-start
    require(proc.returncode==0,"Native render failed; inspect isolated render.log")
    metrics=json.loads((output/"capture-metrics.json").read_text())
    verification=json.loads((output/"verification.json").read_text())
    source=json.loads((output/"gift-source-verification.json").read_text())
    require(source["provenance"]==PROVENANCE and source["live_authenticated_api_used"] is True and not source["test_only"] and
            source["animation_source_sha256"]==m["animation"]["catalog_asset_sha256"],"Native renderer source proof inconsistent")
    require(verification["decoded_frames"]==metrics["frames_encoded"] and metrics["missed_slots_duplicated"]==0 and
            metrics["native_composer_dispatch_trace_verified"],"Native output verification failed")
    report={"schema":1,"private_demo_only":True,"commercial_rights_claimed":False,"source":source,
            "official_acquisition_wall_s":acquisition_wall,"prepared_local_verification_wall_s":round(stage_wall,4),
            "render_command_wall_s":round(render_wall,4),"cold_gradle_mode":a.cold,"native_metrics":metrics,"encoded_verification":verification}
    (output/"official-generation-timing.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({"ok":True,"kind":m["type"],"provenance":PROVENANCE,"acquisition_wall_s":acquisition_wall,
                      "render_wall_s":round(render_wall,4),"frames":verification["decoded_frames"],"output":str(output.relative_to(ROOT))}))
    return 0

if __name__=="__main__":
    try:raise SystemExit(main())
    except (ValueError,RuntimeError,subprocess.TimeoutExpired):
        # Exception args can contain an external subprocess message or path,
        # so avoid replaying them; official API token must never appear here.
        print("Official gift preparation/render failed; inspect the local phase status without credentials.",file=sys.stderr)
        raise SystemExit(1)
