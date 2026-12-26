#!/usr/bin/env python3
"""Encode the captured native-render PNGs; refuse to certify partial/placeholder runs."""
import argparse
import json
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--output", type=Path, default=root / "output")
parser.add_argument("--scale", type=int, choices=(1, 2), default=1)
args = parser.parse_args()
output = args.output.resolve()
width, height = 360 * args.scale, 640 * args.scale
scenes = [p for p in sorted((output / "frames").glob("*")) if p.is_dir()]
if len(scenes) != 10:
    raise SystemExit(f"Expected 10 captured scenes, found {len(scenes)}")
videos = output / "videos"
videos.mkdir(exist_ok=True)
report = {}
for scene in scenes:
    frames = sorted(scene.glob("*.png"))
    if [p.name for p in frames] != [f"{i:04d}.png" for i in range(84)]:
        raise SystemExit(f"Incomplete frames: {scene.name}")
    if len({frames[i].read_bytes() for i in (0, 15, 27, 38, 64)}) != 5:
        raise SystemExit(f"Repeated keyframes in {scene.name}")
    dst = videos / (scene.name + ".webm")
    subprocess.run(["ffmpeg","-v","error","-nostdin","-y","-framerate","24","-i",
                    str(scene / "%04d.png"),"-an","-c:v","libvpx-vp9","-crf","25","-b:v","0",
                    "-pix_fmt","yuv420p","-deadline","good","-cpu-used","4",str(dst)],check=True)
    metadata = json.loads(subprocess.check_output(["ffprobe","-v","error","-count_frames",
                    "-show_entries","stream=codec_name,width,height,avg_frame_rate,nb_read_frames:format=duration",
                    "-of","json",str(dst)]))
    stream = metadata["streams"][0]
    assert (stream["codec_name"], stream["width"], stream["height"], stream["avg_frame_rate"],
            int(stream["nb_read_frames"])) == ("vp9",width,height,"24/1",84), metadata
    assert abs(float(metadata["format"]["duration"])-3.5)<.05
    report[dst.name] = metadata
(videos / "ffprobe-report.json").write_text(json.dumps(report,indent=2)+"\n")
print(f"Validated 10 VP9/WebM clips, {width}x{height}, 24 fps, 84 frames, 3.5 s each.")
