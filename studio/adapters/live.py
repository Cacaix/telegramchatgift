"""Single warm Android runtime. Each capture has its own files and bounded FIFO."""

from __future__ import annotations

import json
import os
import selectors
import shutil
import subprocess as sp
import tempfile
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from studio.adapters.files import lock_file
from studio.adapters.native import NativeHost, _stop, process
from studio.adapters.verify import OutputVerifier, reference_label
from studio.errors import Problem
from studio.render_stream import progress_frame
from studio.wire import canonical

MAX_FRAGMENT = 16 * 1024 * 1024


def export_progress(blocks, total):
    """Parse FFmpeg -progress, independent of how the pipe splits its lines."""
    pending = b""
    previous = frames = size = 0
    for block in blocks:
        *lines, pending = (pending + block).split(b"\n")
        if len(pending) > 4096:
            raise Problem("ENCODE_FAILED", "Нет данных о ходе кодирования.", stage="encode")
        for line in lines:
            key, _, value = line.partition(b"=")
            if key == b"frame" and value.strip().isdigit():
                frames = int(value)
            elif key == b"total_size" and value.strip().isdigit():
                size = int(value)
            elif key == b"progress" and previous < frames < total:
                previous = frames
                yield progress_frame(frames, size)
    if frames != total:
        raise Problem("VIDEO_INVALID", "Кодировщик записал не все кадры.", stage="encode")


def fragments(blocks):
    """Emit the initialization segment together with the first complete moof/mdat.

    FFmpeg writes bounded, 32-bit boxes for this profile. A pipe read may split
    either a box or its header. A trailing mfra is only an index, not a frame.
    """
    buf = bytearray()
    cursor = 0
    before = [b"ftyp", b"moov"]
    types = iter(before)
    expected = next(types)
    sent = False
    for block in blocks:
        buf.extend(block)
        while len(buf) - cursor >= 8:
            size = int.from_bytes(buf[cursor : cursor + 4], "big")
            kind = bytes(buf[cursor + 4 : cursor + 8])
            if size < 8 or cursor + size > MAX_FRAGMENT:
                raise Problem("VIDEO_INVALID", "Недопустимый размер блока MP4.", stage="encode")
            if len(buf) < cursor + size:
                break
            cursor += size
            if kind == b"mfra" and sent and expected == b"moof":
                expected = None
            elif kind != expected:
                raise Problem("VIDEO_INVALID", "Нарушена структура фрагмента MP4.", stage="encode")
            elif kind == b"mdat":
                if size == 8:
                    raise Problem("VIDEO_INVALID", "Пустой видеофрагмент.", stage="encode")
                yield bytes(buf[:cursor])
                del buf[:cursor]
                cursor = 0
                expected = b"moof"
                sent = True
            elif kind == b"moof":
                expected = b"mdat"
            else:
                expected = next(types, b"moof")
    if not sent or len(buf) != cursor or expected not in (b"moof", None):
        raise Problem("VIDEO_INVALID", "Неполный поток MP4.", stage="encode")
    if buf:
        yield bytes(buf)


@contextmanager
def floris_worker(host, root):
    """Optional prewarmed IME. It has its own sandbox, classpath and Android resources."""
    app = Path(os.getenv("STUDIO_FLORIS_APP") or host.root / "floris")
    if not os.getenv("STUDIO_FLORIS_APP") and not app.is_dir():
        yield None
        return
    temp = root / "floris-tmp"
    temp.mkdir()
    command = [
        host.guard,
        host.java,
        "-Xms24m",
        "-Xmx168m",
        "-XX:+UseSerialGC",
        "-XX:ActiveProcessorCount=2",
        "-XX:TieredStopAtLevel=1",
        "-Dfile.encoding=UTF-8",
        "-Djava.awt.headless=true",
        "-Drobolectric.offline=true",
        f"-Drobolectric.dependency.dir={host.tc / 'android-runtime'}",
        f"-Duser.home={temp}",
        f"-Djava.io.tmpdir={temp}",
        f"-Dfloris.worker={root}",
        "-cp",
        (app / "build/live-typing.classpath").read_text().strip(),
        "dev.patrickgold.florisboard.host.LiveTypingTest",
    ]
    with process(command, stage="render", cwd=app, tmp=temp, stdin=sp.PIPE) as ime:
        deadline = time.monotonic() + 90
        while not (root / "floris-ready").exists():
            if ime.poll() is not None or time.monotonic() > deadline:
                raise Problem("IME_UNAVAILABLE", "Не удалось запустить FlorisBoard.", stage="render")
            time.sleep(0.05)
        try:
            yield ime
        finally:
            ime.stdin.close()


@contextmanager
def runtime(host: NativeHost, media):
    with tempfile.TemporaryDirectory(prefix="telegramchat-jvm-") as directory:
        root = Path(directory).resolve()
        temp = root / "tmp"
        temp.mkdir()
        (root / "label.gray").write_bytes(reference_label().tobytes())
        with (
            process(
                host._java_args(root), stage="render", cwd=host.project, tmp=temp, stdin=sp.PIPE
            ) as jvm,
            floris_worker(host, root) as ime,
        ):
            try:
                yield Capture(host, media, root, jvm, ime)
            finally:
                jvm.stdin.close()


class Capture:
    def __init__(self, host, media, root, jvm, ime=None):
        self.host, self.media, self.root, self.jvm = host, media, root, jvm
        self.ime = ime

    def running(self):
        return self.jvm.poll() is None and (self.ime is None or self.ime.poll() is None)

    def _check(self, work, deadline):
        if (work / "layout-error.txt").is_file():
            raise Problem(
                "LAYOUT_OVERFLOW",
                "Строка не помещается в область чата.",
                event=(work / "layout-error.txt").read_text(),
                stage="render",
            )
        if not self.running():
            raise Problem("RENDER_FAILED", "Исполнитель остановлен.", stage="render")
        if time.monotonic() >= deadline:
            raise Problem("STAGE_TIMEOUT", "Истекло время отрисовки.", stage="render")

    def _read(self, encoder, work, deadline):
        with selectors.DefaultSelector() as selector:
            selector.register(encoder.stdout, selectors.EVENT_READ)
            while True:
                data = os.read(encoder.stdout.fileno(), 65536) if selector.select(0.1) else None
                # A layout error can close the FIFO while we wait. Check the renderer
                # before interpreting FFmpeg's empty trailer as a damaged MP4.
                self._check(work, deadline)
                if data == b"":
                    break
                if data:
                    yield data
        while encoder.poll() is None or not (work / "done").exists():
            self._check(work, deadline)
            if encoder.returncode not in (None, 0):
                break
            time.sleep(0.01)
        self._check(work, deadline)
        if encoder.returncode:
            raise Problem("ENCODE_FAILED", "Сбой кодирования MP4.", stage="encode")

    def render(self, plan, emit, *, media=None, download=False):
        """A failed or interrupted job never leaves a writer attached to the next job."""
        work = self.root / uuid.uuid4().hex
        work.mkdir()
        try:
            document = plan.read()
            live = document["keyboard"]["mode"] == "live"
            if live and self.ime is None:
                raise Problem(
                    "IME_UNAVAILABLE", "FlorisBoard не подключена к этому рендереру.", field="/keyboard"
                )
            inputs = work / "input"
            inputs.mkdir()
            (inputs / "plan.json").write_bytes(plan.data)
            (media if media is not None else self.media).stage(document, inputs / "assets")
            os.mkfifo(work / "frames", mode=0o600)
            if live:
                replies = set(document["keyboard"]["replyIds"])
                texts = [e["text"] for e in document["events"] if e["id"] in replies]
                (inputs / "live.json").write_bytes(canonical(texts))
                os.mkfifo(work / "keyboard", mode=0o600)
            path = work / "video.mp4"
            command = self.host._encoder_args(
                path if download else None, document["output"], fifo=work / "frames"
            )
            deadline = time.monotonic() + self.host.render_timeout(document["output"])
            try:
                with process(command, stage="encode", cwd=work, tmp=work, stdout=sp.PIPE) as encoder:
                    if live:
                        self.ime.stdin.write(f"{work.name}\n".encode("ascii"))
                        self.ime.stdin.flush()
                    self.jvm.stdin.write(f"{work.name} {plan.sha}\n".encode("ascii"))
                    self.jvm.stdin.flush()
                    blocks = self._read(encoder, work, deadline)
                    if download:
                        for report in export_progress(blocks, document["frameCount"]):
                            emit(report)
                        emit(progress_frame(document["frameCount"], path.stat().st_size))
                    else:
                        with path.open("xb") as video:
                            for fragment in fragments(blocks):
                                video.write(fragment)
                                emit(fragment)
            except BaseException:
                # The renderer may be blocked opening or writing the per-request FIFO.
                # Killing it also prevents a partially applied dialog from leaking.
                _stop(self.jvm)
                if self.ime is not None:
                    _stop(self.ime)
                raise
            # _read has confirmed the JVM's done marker and a clean encoder exit.
            # A rejected MP4 cannot leave a FIFO writer or an unfinished dialog.
            stats = json.loads((work / "observations.json").read_bytes())
            with lock_file(work / "lease") as lease:
                checks = OutputVerifier(self.host).verify(
                    work, plan, stats, lease, contact=False, indexed=download
                )
            if download:
                # Only send the actual file after verifying these exact bytes.
                with path.open("rb") as video:
                    while block := video.read(65536):
                        emit(block)
            return checks
        finally:
            shutil.rmtree(work)
