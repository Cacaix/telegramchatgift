#!/usr/bin/env python3
"""Patch only the disposable pinned upstream checkout; never modifies the core cell drawing code."""
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = ROOT / ".upstream"
PIN = "4a0740dc2a41e53bbb563eee9dafdcf3999bb8d7"


def edit(relative, transform):
    before = subprocess.check_output(["git", "show", f"{PIN}:{relative}"], cwd=UPSTREAM, text=True)
    (UPSTREAM / relative).write_text(transform(before))


def remove_block(source, token):
    while match := re.search(r"(?<![\w.])" + token + r"\s*\{", source):
        index = match.end()
        depth = 1
        while depth and index < len(source):
            depth += int(source[index] == "{") - int(source[index] == "}")
            index += 1
        if depth:
            raise ValueError(f"Unclosed block: {token}")
        source = source[:match.start()] + source[index:]
    return source


def headless_project(s):
    s = remove_block(s, "externalNativeBuild")
    s = re.sub(r"(?m)^\s*ndkVersion [^\n]+", "", s)
    s = re.sub(r"(?m)^\s*ndk\.debugSymbolLevel [^\n]+", "", s)
    s = s.replace("apply plugin: 'com.google.gms.google-services'", "")
    s = s.replace(
        "testImplementation 'junit:junit:4.13.2'",
        "testImplementation 'junit:junit:4.13.2'\n"
        "    testImplementation 'org.robolectric:robolectric:4.18.1'",
    )
    return s + """
android {
    testOptions {
        unitTests.includeAndroidResources = true
        unitTests.all {
            // Capture the resolved test runtime, including Android resources.
            // The offline runner must not depend on Gradle worker temp files.
            doFirst {
                def target = new File(rootProject.projectDir, '../.toolchain/studio-classpath.txt')
                target.parentFile.mkdirs()
                target.setText(classpath.asPath, 'UTF-8')
            }
            systemProperty 'telegram.renderer.offline', 'true'
            systemProperty 'renderer.batch', project.findProperty('rendererBatch') ?: 'false'
            systemProperty 'renderer.chrome', project.findProperty('rendererChrome') ?: 'false'
            systemProperty 'renderer.glass', project.findProperty('rendererGlass') ?: 'false'
            systemProperty 'renderer.trueDensity', project.findProperty('rendererTrueDensity') ?: 'false'
            systemProperty 'renderer.messageFontSize', project.findProperty('rendererFontSize') ?: ''
            systemProperty 'renderer.typography', project.findProperty('rendererTypography') ?: 'android-default'
            systemProperty 'renderer.platformFontScale', project.findProperty('rendererPlatformFontScale') ?: ''
            systemProperty 'renderer.systemBold', project.findProperty('rendererSystemBold') ?: ''
            systemProperty 'renderer.highContrastText', project.findProperty('rendererHighContrastText') ?: ''
            systemProperty 'renderer.highContrastStyle', project.findProperty('rendererHighContrastStyle') ?: ''
            systemProperty 'renderer.recording', project.findProperty('rendererRecording') ?: 'false'
            systemProperty 'renderer.keyboardManifest', project.findProperty('rendererKeyboardManifest') ?: ''
            systemProperty 'renderer.recordingGift', project.findProperty('rendererRecordingGift') ?: ''
            systemProperty 'renderer.captureFps', project.findProperty('rendererCaptureFps') ?: '30'
            systemProperty 'renderer.captureClock', project.findProperty('rendererCaptureClock') ?: 'deterministic'
            systemProperty 'renderer.ffmpeg', project.findProperty('rendererFfmpeg') ?: 'ffmpeg'
            systemProperty 'renderer.highContrastProbe', project.findProperty('rendererHighContrastProbe') ?: 'false'
            systemProperty 'renderer.probeRenderNode', project.findProperty('rendererProbeRenderNode') ?: 'false'
            systemProperty 'renderer.accent', project.findProperty('rendererAccent') ?: '9'
            systemProperty 'renderer.benchmarkFrames', project.findProperty('rendererBenchmarkFrames') ?: '0'
            systemProperty 'robolectric.dependency.repo.url', 'https://repo.maven.apache.org/maven2'
            systemProperty 'maven.repo.local', new File(rootProject.projectDir, '../.toolchain/robo-m2').absolutePath
            systemProperty 'renderer.projectRoot', rootProject.projectDir.parentFile.absolutePath
            systemProperty 'renderer.output', new File(rootProject.projectDir.parentFile, project.findProperty('rendererOutput') ?: 'output').absolutePath
            maxHeapSize = '2048m'
        }
    }
}
"""


def no_network(s):
    constructor = "public ConnectionsManager(int instance) {\n        super(instance);"
    assert s.count(constructor) == 1
    s = s.replace(constructor, constructor + """
        if (Boolean.getBoolean("telegram.renderer.offline")) {
            connectionState = ConnectionStateWaitingForNetwork;
            return;
        }
""")
    entry = "public int getCurrentTime() {"
    assert s.count(entry) == 1
    s = s.replace(entry, entry + """
        if (Boolean.getBoolean("telegram.renderer.offline")) return 1766660400;
""")
    request = "private void sendRequestInternal("
    request_at = s.index("{", s.index(request)) + 1
    s = s[:request_at] + """
        if (Boolean.getBoolean("telegram.renderer.offline")) return;
""" + s[request_at:]
    get_ms = "public long getCurrentTimeMillis() {"
    assert s.count(get_ms) == 1
    s = s.replace(get_ms, get_ms + """
        if (Boolean.getBoolean("telegram.renderer.offline")) return 1766660400000L;
""")
    # No generic runtime/network fallbacks; if another native call is reached,
    # have it fail rather than ever load the production library in the desktop task.
    return s


def controller(s):
    s = s.replace(
        "        getMessagesStorage();\n        getLocationController();",
        """        if (!Boolean.getBoolean("telegram.renderer.offline")) {
            getMessagesStorage();
            getLocationController();
        }""",
        1,
    )
    s = s.replace(
        "boolean isTest = ConnectionsManager.native_isTestBackend(currentAccount) != 0;",
        "boolean isTest = !Boolean.getBoolean(\"telegram.renderer.offline\") && ConnectionsManager.native_isTestBackend(currentAccount) != 0;",
    )
    return s



def offline_storage(s):
    # The detached renderer has no account database. Never start storage
    # runnables (the production JNI waits six seconds and then attempts SQLite).
    # Keep a non-running queue facade for original UI components that post
    # incidental local work; explicit synchronous database access still fails.
    entry = "public MessagesStorage(int instance) {\n        super(instance);"
    assert s.count(entry) == 1
    s = s.replace(entry, entry + """
        if (Boolean.getBoolean("telegram.renderer.offline")) {
            storageQueue = new DispatchQueue2("renderer-offline-storage", false) {
                @Override public boolean postRunnable(Runnable r) { return false; }
                @Override public boolean postRunnable(Runnable r, long delay) { return false; }
                @Override public boolean postToFrontRunnable(Runnable r) { return false; }
                @Override public void sendMessage(android.os.Message m, int delay) { }
                @Override public android.os.Handler getHandlerSync() {
                    throw new IllegalStateException("No database handler in offline renderer");
                }
            };
            openSync.countDown();
            return;
        }
""")
    entry = "public void openDatabase(int openTries) {"
    assert s.count(entry) == 1
    return s.replace(entry, entry + """
        if (Boolean.getBoolean("telegram.renderer.offline")) {
            throw new IllegalStateException("No account database in offline renderer");
        }
""")


def offline_chat(s):
    # A recorded IME is already open at frame zero. Apply its insets on the
    # native layout path without scheduling an extra Android opening animation.
    call = "        windowInsetsStateHolder.setInsets(insets);"
    if s.count(call) != 1:
        raise ValueError("Pinned ChatActivity inset path changed")
    return s.replace(call, """        if (Boolean.getBoolean("telegram.renderer.offline") && System.getProperty("studio.input") != null) {
            windowInsetsStateHolder.setInsetsWithoutAnimation(insets);
        } else {
            windowInsetsStateHolder.setInsets(insets);
        }""")


def offline_emoji_pack(s):
    # Robolectric cannot open an APK's compressed asset as a file descriptor.
    # Map the very same pack from the Gradle merged assets instead. All EPK3
    # validation, decoding and the glyph cache remain Telegram's original code.
    begin = s.index("        try (AssetFileDescriptor afd =")
    end = s.index("        buffer.order(", begin)
    return s[:begin] + """
        if (Boolean.getBoolean("telegram.renderer.offline")) {
            try (FileInputStream stream = new FileInputStream(
                    "build/intermediates/assets/debugUnitTest/mergeDebugUnitTestAssets/emoji.pack")) {
                long length = stream.getChannel().size();
                if (length < HEADER_SIZE || length > Integer.MAX_VALUE) {
                    throw new IOException("Invalid local emoji pack length");
                }
                buffer = stream.getChannel().map(FileChannel.MapMode.READ_ONLY, 0, length);
            }
        } else {
""" + s[begin:end] + "        }\n" + s[end:]


def remove_media_ndk():
    # Upstream configures even androidTest-only native modules during the
    # composite build's dependency substitution. They are unused at runtime.
    media = UPSTREAM / "TMessagesProj_Modules/media"
    media_pin = "393837e1b6f2591d0fa943c176fefeb5952955ad"
    for component in ("effect_ndk", "decoder_av1", "decoder_flac", "decoder_iamf", "decoder_mpegh", "decoder_opus"):
        rel = f"libraries/{component}/build.gradle.kts"
        old = subprocess.check_output(["git", "show", f"{media_pin}:{rel}"], cwd=media, text=True)
        changed = remove_block(old, r"android\.externalNativeBuild\.cmake")
        changed = remove_block(changed, "externalNativeBuild")
        (media / rel).write_text(changed)


if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=UPSTREAM, text=True).strip() != PIN:
    raise SystemExit("Unexpected upstream commit")
edit("settings.gradle", lambda s: re.sub(r"(?m)^include ':TMessagesProj_App[^\n]*\n", "", s)
     .replace("include ':TMessagesProj'", "rootProject.name = 'TelegramNativeRenderer'\ninclude ':TMessagesProj'", 1))
edit("build.gradle", lambda s: re.sub(r"(?m)^\s*classpath '(com\.google\.|com\.huawei\.)[^\n]+", "", s))
edit("TMessagesProj/build.gradle", headless_project)
remove_media_ndk()
edit("TMessagesProj/src/main/java/org/telegram/tgnet/ConnectionsManager.java", no_network)
edit("TMessagesProj/src/main/java/org/telegram/messenger/MessagesController.java", controller)
edit("TMessagesProj/src/main/java/org/telegram/messenger/MessagesStorage.java", offline_storage)
edit("TMessagesProj/src/main/java/org/telegram/messenger/EmojiPack.java", offline_emoji_pack)
edit("TMessagesProj/src/main/java/org/telegram/ui/ChatActivity.java", offline_chat)
dest = UPSTREAM / "TMessagesProj/src/test/java/org/telegram/renderer/NativeRenderTest.java"
dest.parent.mkdir(parents=True, exist_ok=True)
shutil.copyfile(ROOT / "fixture/NativeRenderTest.java", dest)

shutil.copyfile(ROOT / "fixture/DeviceTypographyProfile.java", dest.with_name("DeviceTypographyProfile.java"))
shutil.copyfile(ROOT / "fixture/StreamingNativeCapture.java", dest.with_name("StreamingNativeCapture.java"))

shutil.copyfile(ROOT / "fixture/RecordingGiftInput.java", dest.with_name("RecordingGiftInput.java"))

shutil.copyfile(ROOT / "fixture/KeyboardLayerInput.java", dest.with_name("KeyboardLayerInput.java"))
shutil.copyfile(ROOT / "fixture/KeyboardCaptureLayer.java", dest.with_name("KeyboardCaptureLayer.java"))

shutil.copyfile(ROOT / "fixture/FlorisBoardMotion.java", dest.with_name("FlorisBoardMotion.java"))
shutil.copyfile(ROOT / "fixture/StudioPlan.java", dest.with_name("StudioPlan.java"))
shutil.copyfile(ROOT / "fixture/ChatActivityCapture.java", dest.with_name("ChatActivityCapture.java"))
