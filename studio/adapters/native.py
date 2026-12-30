"""Launch the pinned offline JVM and encoder, connected by a bounded OS pipe."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess as sp
import sys
import time
from contextlib import contextmanager, suppress
from pathlib import Path

from studio.errors import Problem
from studio.wire import Snapshot


def _tool(name, home):
    path = shutil.which(name)
    if path:
        return Path(path).resolve()
    return home / "bin" / name


def environment(temp: Path):
    # No inherited secrets, proxy configuration, Gradle options or login home.
    return {
        "HOME": str(temp),
        "TMPDIR": str(temp),
        "PATH": "/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "TZ": "UTC",
    }


def _stop(process: sp.Popen):
    if process.poll() is None:
        with suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(2)
        except sp.TimeoutExpired:
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()


@contextmanager
def process(args, *, stage, cwd, tmp, inherited=(), stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL):
    try:
        p = sp.Popen(
            args,
            cwd=cwd,
            env=environment(tmp),
            pass_fds=inherited,
            start_new_session=True,
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
        )
    except OSError as exc:
        raise Problem(
            "HOST_UNAVAILABLE", "Не удалось запустить локальный инструмент.", stage=stage, exit_code=5
        ) from exc
    try:
        yield p
    finally:
        _stop(p)
        if p.stdout:
            p.stdout.close()


def elapsed_ms(start):
    return round((time.monotonic() - start) * 1000)


def _high_water_kib(pid: int) -> int:
    # Linux keeps VmHWM for the life of a process. Sampling is best effort
    # because the process may have just exited between poll and open.
    with suppress(OSError, ValueError):
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1])
    return 0


class NativeHost:
    def __init__(self, path: Path | None = None, timeout: float = 300):
        home = Path.home() / ".cache" / "telegramchat"
        self.root = (path or home / "native-v1").resolve()
        self.tc = self.root / ".toolchain"
        self.guard = self.tc / "studio-offline"
        self.java = _tool("java", home)
        self.ffmpeg = _tool("ffmpeg", home)
        self.ffprobe = _tool("ffprobe", home)
        self.timeout = timeout
        self.project = self.root / ".upstream" / "TMessagesProj"

    def check(self) -> dict:
        if sys.platform != "linux" or os.uname().machine != "x86_64":
            raise Problem(
                "HOST_UNAVAILABLE",
                "Для выпуска нужен Linux x86_64. В Windows запустите studio.ps1.",
                stage="environment",
                exit_code=5,
            )
        for file in (
            self.guard,
            self.ffmpeg,
            self.ffprobe,
            self.java,
            self.tc / "studio-classpath.txt",
            self.tc / "libtelegram-host-lottie.so",
            self.tc / "libtelegram-host-mesh.so",
            self.tc / "studio-classes/org/telegram/renderer/StudioPlan.class",
            self.tc / "studio-classes/org/telegram/renderer/ChatActivityCapture.class",
            self.project / "build/intermediates/assets/debugUnitTest/mergeDebugUnitTestAssets/emoji.pack",
            self.tc / "android-runtime/android-all-instrumented-15-robolectric-14663667-2-i7.jar",
            self.root / "profiles/android-high-contrast-outline.properties",
            self.project / "build.gradle",
        ):
            if not file.is_file() or file.stat().st_size == 0:
                raise Problem(
                    "HOST_UNAVAILABLE",
                    f"Отсутствует {file.name}. Выполните tools/prepare-host.sh.",
                    stage="environment",
                    exit_code=5,
                )
        self._classpath()
        versions = {
            "telegram": "4a0740dc2a41e53bbb563eee9dafdcf3999bb8d7",
            "robolectric": "4.18.1",
            "screen": "org.telegram.ui.ChatActivity",
            "api": 35,
            "tlottie": "59164037c284f877c75b9b791d2cdd098b4352a9",
        }
        for exe in (self.java, self.ffmpeg, self.ffprobe):
            try:
                result = sp.run(
                    [self.guard, exe, "-version"],
                    env=environment(self.tc),
                    stdout=sp.PIPE,
                    stderr=sp.STDOUT,
                    check=True,
                    timeout=10,
                )
                versions[exe.name] = result.stdout.decode("utf-8", "replace").splitlines()[0][:130]
            except (OSError, sp.SubprocessError, IndexError) as exc:
                raise Problem(
                    "HOST_UNAVAILABLE",
                    f"Не удалось проверить {exe.name} в автономном режиме.",
                    stage="environment",
                    exit_code=5,
                ) from exc
        return versions

    def _classpath(self):
        cp = (self.tc / "studio-classpath.txt").read_text().strip()
        if (
            not cp
            or "\n" in cp
            or ".tmp/" in cp
            or not any(
                Path(item).name.endswith("robolectric-4.18.1.jar") and Path(item).is_file()
                for item in cp.split(os.pathsep)
            )
        ):
            raise Problem(
                "HOST_UNAVAILABLE", "Не найден classpath сборки.", stage="environment", exit_code=5
            )
        return cp

    def _java_args(self, job: Path, sha: str | None = None, write_fd: int | None = None) -> list:
        cp = self._classpath()
        floris = Path(os.getenv("STUDIO_FLORIS_APP") or self.root / "floris")
        emoji_font = floris.resolve() / "build/live-emoji/NotoColorEmoji.ttf"
        destination = (
            ["-Dstudio.worker=true"]
            if sha is None
            else [
                f"-Dstudio.input={job / 'input'}",
                f"-Dstudio.planDigest={sha}",
                f"-Dstudio.videoFd={write_fd}",
            ]
        )
        return [
            self.guard,
            self.java,
            "-Xmx2g",
            "-Dfile.encoding=UTF-8",
            "-Duser.timezone=UTC",
            "-Djava.awt.headless=true",
            f"-Djava.io.tmpdir={job / 'tmp'}",
            f"-Duser.home={job / 'tmp'}",
            "-Dtelegram.renderer.offline=true",
            "-Drobolectric.offline=true",
            f"-Drobolectric.dependency.dir={self.tc / 'android-runtime'}",
            "-Drenderer.glass=true",
            "-Drenderer.trueDensity=true",
            "-Drenderer.recording=true",
            "-Drenderer.typography=android-high-contrast-outline",
            f"-Drenderer.projectRoot={self.root}",
            *([f"-Drenderer.emojiFont={emoji_font}"] if emoji_font.is_file() else []),
            f"-Drenderer.output={job}",
            *destination,
            "-cp",
            f"{self.tc / 'studio-classes'}:{cp}",
            "org.junit.runner.JUnitCore",
            "org.telegram.renderer.NativeRenderTest",
        ]

    def render_timeout(self, spec: dict) -> float:
        # Keep the existing limit for ordinary jobs. A full two minutes at
        # 1320x2868/60 can contain over six times as many pixels as 720x1600/30.
        pixels = spec["width"] * spec["height"] * spec["fps"] * spec["durationMs"]
        baseline = 720 * 1600 * 30 * 120_000
        return self.timeout * min(7, max(1, pixels / baseline))

    def _encoder_args(self, video: Path | None, spec: dict, *, fifo: Path | None = None):
        width, height, fps = spec["width"], spec["height"], spec["fps"]
        if video is not None:
            # A seekable download gets a complete sample table and duration at
            # the front. During a live capture stdout only carries progress.
            output = ["-movflags", "+faststart", video]
            if fifo is not None:
                output[:0] = [
                    "-nostats",
                    "-stats_period",
                    "0.25",
                    "-progress",
                    "pipe:1",
                    "-g",
                    str(fps * 2),
                ]
        else:
            output = [
                "-tune",
                "zerolatency",
                "-g",
                str(fps * (3 if width > 720 else 1)),
                "-movflags",
                "+empty_moov+default_base_moof",
                "-frag_duration",
                "100000",
                "-flush_packets",
                "1",
                "-f",
                "mp4",
                "pipe:1",
            ]
        return [
            self.guard,
            self.ffmpeg,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-n",
            "-xerror",
            "-f",
            "rawvideo",
            "-pixel_format",
            "bgra",
            "-video_size",
            f"{width}x{height}",
            "-framerate",
            str(fps),
            "-i",
            fifo if fifo is not None else "pipe:0",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-crf",
            "18",
            "-threads",
            "2",
            "-pix_fmt",
            # H.264 4:2:0 needs even dimensions. Keep all 1179 columns of the original.
            "yuv444p" if width % 2 else "yuv420p",
            *output,
        ]

    def render(self, plan: Snapshot, work: Path, lease: int) -> dict:
        import fcntl

        document = plan.read()
        if document["keyboard"]["mode"] == "live":
            raise Problem(
                "IME_UNAVAILABLE", "Для живого ввода используйте HTTP API с FlorisBoard.", field="/keyboard"
            )
        work = work.resolve()
        temp = work / "tmp"
        temp.mkdir()
        (work / "input").mkdir(exist_ok=True)
        (work / "input" / "plan.json").write_bytes(plan.data)
        (work / "bundle").mkdir()
        video = work / "bundle/video.mp4"
        command = self._encoder_args(video, document["output"])
        r, w = os.pipe()
        start = time.monotonic()
        try:
            pipe_bytes = fcntl.fcntl(w, fcntl.F_GETPIPE_SZ)
            with process(
                command, stage="encode", cwd=work, tmp=temp, stdin=r, inherited=(lease,)
            ) as encoder:
                os.close(r)
                r = -1
                args = self._java_args(work, plan.sha, w)
                with process(
                    args, stage="render", cwd=self.project, tmp=temp, inherited=(w, lease)
                ) as renderer:
                    os.close(w)
                    w = -1
                    stats = self._wait(
                        renderer, encoder, work, start, plan.sha, self.render_timeout(document["output"])
                    )
                    stats["pipeCapacityBytes"] = pipe_bytes
                    return stats
        finally:
            for fd in (r, w):
                if fd >= 0:
                    os.close(fd)

    def _wait(self, renderer, encoder, work, start, sha, timeout):
        rendered_at = None
        jvm_peak = encoder_peak = 0
        while True:
            jvm_peak = max(jvm_peak, _high_water_kib(renderer.pid))
            encoder_peak = max(encoder_peak, _high_water_kib(encoder.pid))
            render_rc = renderer.poll()
            encode_rc = encoder.poll()
            if render_rc is not None and rendered_at is None:
                rendered_at = time.monotonic()
            if render_rc not in (None, 0):
                problem = work / "layout-error.txt"
                if problem.is_file():
                    raise Problem(
                        "LAYOUT_OVERFLOW",
                        "Строка не помещается в область чата.",
                        event=problem.read_text(),
                        stage="render",
                        exit_code=4,
                    )
                raise Problem(
                    "RENDER_FAILED",
                    "Ошибка нативной отрисовки. Проверьте сборку и материалы.",
                    stage="render",
                    exit_code=4,
                )
            # Closing the writer descriptor and exiting the JVM are independent.
            # A clean encoder may finish during the last JVM shutdown callbacks.
            if encode_rc not in (None, 0):
                raise Problem(
                    "ENCODE_FAILED",
                    f"Ошибка кодировщика FFmpeg (код {encode_rc}).",
                    stage="encode",
                    exit_code=4,
                )
            if render_rc == 0 and encode_rc == 0:
                break
            if time.monotonic() - start >= timeout:
                raise Problem(
                    "STAGE_TIMEOUT",
                    "Истекло время выполнения.",
                    stage="render" if render_rc is None else "encode",
                    exit_code=4,
                )
            time.sleep(0.03)
        try:
            stats = json.loads((work / "observations.json").read_bytes())
            if (
                stats["planDigest"] != sha
                or stats["schema"] != "native-observations.v2"
                or any(type(stats[k]) is not int or stats[k] < 0 for k in ("initializationMs", "captureMs"))
            ):
                raise ValueError("Invalid observations")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise Problem(
                "RENDER_FAILED", "Не получен протокол нативного хоста.", stage="render", exit_code=4
            ) from exc
        stats["rendererPeakRssKiB"] = jvm_peak or None
        stats["encoderPeakRssKiB"] = encoder_peak or None
        stats["encodeDrainMs"] = elapsed_ms(rendered_at)
        stats["wallMs"] = elapsed_ms(start)
        return stats
