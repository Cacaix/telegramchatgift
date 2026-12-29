"""Time the first *decodable* MP4 fragment from a running server, then save the complete response."""

import argparse
import http.client
import json
import shutil
import subprocess as sp
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit


def first_fragment(response):
    body = bytearray()
    for expected in [b"ftyp", b"moov", b"moof", b"mdat"]:
        header = response.read(8)
        size = int.from_bytes(header[:4], "big")
        if header[4:] != expected or not 8 <= size <= 16 * 1024 * 1024:
            raise ValueError(f"Expected {expected!r}, got {header!r}")
        payload = response.read(size - 8)
        if len(payload) != size - 8:
            raise ValueError("Incomplete first fragment")
        body.extend(header)
        body.extend(payload)
    return bytes(body)


def check(url, scene, output):
    target = urlsplit(url)
    connection = {"http": http.client.HTTPConnection, "https": http.client.HTTPSConnection}[target.scheme]
    conn = connection(target.hostname, target.port, timeout=330)
    body = scene.read_bytes()
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()

    def ms():
        return round((time.monotonic() - start) * 1000)

    try:
        conn.request("POST", target.path, body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}: {response.read(4096)!r}")
        fragment = first_fragment(response)
        arrival = ms()
        # The decoder only receives the captured prefix. It cannot consume later video.
        decoded = sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-xerror",
                "-i",
                "pipe:0",
                "-frames:v",
                "1",
                "-pix_fmt",
                "gray",
                "-c:v",
                "pgm",
                "-f",
                "image2pipe",
                "pipe:1",
            ],
            input=fragment,
            stdout=sp.PIPE,
            check=True,
            timeout=15,
        )
        magic, dimensions, maximum, pixels = decoded.stdout.split(b"\n", 3)
        width, height = map(int, dimensions.split())
        if magic != b"P5" or maximum != b"255" or not 0 < width < height or len(pixels) != width * height:
            raise ValueError("First fragment did not yield a complete video frame")
        result = {
            "scene": scene.name,
            "width": width,
            "height": height,
            "firstFragmentMs": arrival,
            "firstDecodedMs": ms(),
            "firstBytes": len(fragment),
            "timing": response.getheader("Server-Timing"),
        }
        print(json.dumps(result), flush=True)
        with tempfile.TemporaryFile() as temp:
            temp.write(fragment)
            shutil.copyfileobj(response, temp)
            result.update(totalMs=ms(), bytes=temp.tell())
            temp.seek(0)
            with output.open("xb") as file:
                shutil.copyfileobj(temp, file)
        return result
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scene", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:8080/v1/render")
    args = parser.parse_args()
    measured = check(args.url, args.scene, args.output)
    print(json.dumps(measured), flush=True)
    if measured["firstFragmentMs"] >= 2000:
        raise SystemExit("First complete MP4 fragment exceeded the 2 second target")
