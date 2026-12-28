"""Assemble an allowlisted Docker context from a prepared Linux Studio host."""

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CONTAINER = Path("/opt/telegram")


def copy(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    else:
        shutil.copy2(src, dest)


def package_floris(app, root, gradle):
    """Keep only the pinned unit-test runtime, never the source tree, caches or message captures."""
    app = app.resolve()
    runtime = root / "floris"
    cp = Path("build/live-typing.classpath")
    driver = (
        app / "build/tmp/kotlin-classes/debugUnitTest/dev/patrickgold/florisboard/host/LiveTypingTest.class"
    )
    if not driver.is_file() or b"floris.worker" not in driver.read_bytes():
        raise ValueError("Build the live driver with run-host-test.sh --live-classpath first")
    for path in (
        "build/intermediates/assets/debug/mergeDebugAssets",
        "build/intermediates/packaged_manifests/debugUnitTest/processDebugUnitTestManifest/AndroidManifest.xml",
        "build/intermediates/apk_for_local_test/debugUnitTest/packageDebugUnitTestForUnitTest/apk-for-local-test.ap_",
    ):
        copy(app / path, runtime / path)
    roots = [app, app.parent / "lib", app.parent.parent / "jetpref", gradle.resolve() / "caches"]
    paths = []
    for i, entry in enumerate((app / cp).read_text().strip().split(":")):
        src = Path(entry)
        if not src.is_absolute() or not any(src.resolve().is_relative_to(base) for base in roots):
            raise ValueError("Unexpected FlorisBoard classpath location")
        if not src.exists():
            continue
        if not (
            src.suffix == ".jar" and src.is_file() or src.is_dir() and src.name in {"out", "debugUnitTest"}
        ):
            raise ValueError("Unexpected FlorisBoard artifact")
        rel = Path("classpath") / str(i) / src.name
        copy(src, runtime / rel)
        paths.append(str(CONTAINER / "floris" / rel))
    (runtime / cp).write_text(":".join(paths) + "\n")
    for name in ("FlorisBoard-LICENSE.txt", "JetPref-LICENSE.txt"):
        copy(REPO / "florisboard-native-jvm" / name, runtime / name)


def package(host, context):
    for src, dst in [
        ("Dockerfile", "Dockerfile"),
        ("tools/requirements.txt", "requirements.txt"),
        ("docs/contracts/scene.v1.schema.json", "docs/contracts/scene.v1.schema.json"),
        ("studio", "studio"),
        ("telegram-gift-importer/gift_importer/media.py", "gift_importer/media.py"),
    ]:
        copy(REPO / src, context / dst)
    root = context / "runtime"
    project = ".upstream/TMessagesProj"
    copy(host / ".toolchain/studio-classes", context / "classes")
    for rel in [
        "profiles",
        ".toolchain/studio-offline",
        ".toolchain/android-runtime",
        ".toolchain/libtelegram-host-lottie.so",
        ".toolchain/libtelegram-host-mesh.so",
        f"{project}/build.gradle",
        f"{project}/build/intermediates/assets/debugUnitTest/mergeDebugUnitTestAssets",
        f"{project}/build/intermediates/apk_for_local_test/debugUnitTest/packageDebugUnitTestForUnitTest/apk-for-local-test.ap_",
        f"{project}/build/intermediates/packaged_manifests/debugUnitTest/processDebugUnitTestManifest/AndroidManifest.xml",
    ]:
        copy(host / rel, root / rel)
    # The classpath includes Gradle caches with machine-specific absolute paths.
    # Preserve order and duplicate basenames without copying the entire cache.
    cp = ".toolchain/studio-classpath.txt"
    paths = []
    for index, name in enumerate((host / cp).read_text().strip().split(":")):
        src = Path(name)
        if not src.is_absolute() or not src.resolve().is_relative_to(host):
            raise ValueError(f"Unexpected classpath entry: {src}")
        if not src.exists():  # Optional, empty Gradle output directories
            continue
        rel = Path("classpath") / str(index) / src.name
        copy(src, root / rel)
        paths.append(str(CONTAINER / rel))
    (root / cp).write_text(":".join(paths) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", default="telegramchat-api:local")
    parser.add_argument("--floris-app", type=Path, help="Optional patched FlorisBoard app directory")
    parser.add_argument(
        "--host", type=Path, default=os.getenv("STUDIO_HOST", "~/.cache/telegramchat/native-v1")
    )
    args = parser.parse_args()
    host = args.host.expanduser().resolve()
    classes = host / ".toolchain/studio-classes/org/telegram/renderer"
    main_class = classes / "NativeRenderTest.class"
    if not main_class.is_file() or not (classes / "ChatActivityCapture.class").is_file():
        parser.error("Build the Linux runtime with bash tools/prepare-host.sh --build first.")
    if b"studio.worker" not in main_class.read_bytes() or any(
        not (host / "fixture" / file.name).is_file()
        or file.read_bytes() != (host / "fixture" / file.name).read_bytes()
        for file in (REPO / "telegram-native-renderer-hd/fixture").glob("*.java")
    ):
        parser.error("Refresh the runtime with bash tools/prepare-host.sh --compile-only.")
    with tempfile.TemporaryDirectory(prefix="telegramchat-image-") as directory:
        package(host, Path(directory))
        if args.floris_app:
            gradle = Path(os.getenv("GRADLE_USER_HOME", Path.home() / ".gradle"))
            package_floris(args.floris_app.expanduser(), Path(directory) / "runtime", gradle)
        subprocess.run(["docker", "build", "--tag", args.tag, directory], check=True)


if __name__ == "__main__":
    main()
