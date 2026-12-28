/* Detached Android editor for the original FlorisBoard v0.5.2 IME (Apache-2.0). */
package dev.patrickgold.florisboard.host

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.text.InputType
import android.view.Gravity
import android.view.inputmethod.BaseInputConnection
import android.view.inputmethod.EditorInfo
import android.widget.EditText
import android.widget.FrameLayout
import android.view.View
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.test.*
import dev.patrickgold.florisboard.FlorisApplication
import dev.patrickgold.florisboard.FlorisImeService
import dev.patrickgold.florisboard.ime.keyboard.KeyboardMode
import dev.patrickgold.florisboard.ime.popup.GlobalStateNumPopupsShowing
import dev.patrickgold.florisboard.ime.text.key.KeyCode
import dev.patrickgold.florisboard.ime.text.keyboard.TextKeyboard
import dev.patrickgold.florisboard.lib.FlorisLocale
import java.io.File
import java.io.DataOutputStream
import java.nio.ByteBuffer
import kotlin.math.roundToInt
import kotlin.system.exitProcess
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Test
import org.junit.runner.JUnitCore
import org.junit.runner.Request
import org.robolectric.Robolectric
import org.robolectric.RuntimeEnvironment
import org.robolectric.util.ReflectionHelpers

class LiveTypingTest : HostKeyboardCaptureTest() {
    companion object {
        @JvmStatic fun main(args: Array<String>) {
            val method = if (System.getProperty("floris.worker") == null) "typeThroughIme" else "serve"
            val result = JUnitCore().run(Request.method(LiveTypingTest::class.java, method))
            result.failures.forEach { System.err.println(it.trace) }
            exitProcess(if (result.wasSuccessful() && result.runCount == 1) 0 else 1)
        }
    }

    private val app get() = RuntimeEnvironment.getApplication() as FlorisApplication
    private val manager get() = app.keyboardManager.value
    private val keyboard get() = manager.activeEvaluator.value.keyboard as TextKeyboard
    private val output by lazy { File(System.getProperty("floris.output")) }
    private val frames = JSONArray()
    private val measurements = JSONObject()
    private lateinit var field: EditText
    private lateinit var image: Bitmap
    private lateinit var ime: FlorisImeService
    private var frameTop = 0
    private var taps = 0
    private var layer: View? = null
    private val packet = ArrayList<ByteBuffer>()
    private var used = 0

    private fun measure(stage: String) {
        val memory = JSONObject()
        File("/proc/self/status").forEachLine { line ->
            val key = line.substringBefore(':')
            if (key in setOf("VmRSS", "VmHWM", "RssAnon")) {
                memory.put(key + "KiB", line.substringAfter(':').trim().substringBefore(' ').toLong())
            }
        }
        // Android's media clock is virtual under Robolectric. Read host time instead.
        memory.put("hostMs", (File("/proc/uptime").readText().substringBefore(' ').toDouble() * 1000).toLong())
        val runtime = Runtime.getRuntime()
        memory.put("heapUsedKiB", (runtime.totalMemory() - runtime.freeMemory()) / 1024)
        measurements.put(stage, memory)
    }

    @Test fun typeThroughIme() {
        val text = System.`in`.bufferedReader(Charsets.UTF_8).readText()
        require(text.isNotEmpty() && text.length <= 4096) { "Expected 1..4096 UTF-16 units on stdin" }
        withKeyboard(text.any { it.lowercaseChar() in 'a'..'z' }) {
            frame("idle")
            measure("ready")
            typeMessage(text) { index ->
                if (index == 0) measure("firstCharacter")
            }
            measure("typed")
            val trace = JSONObject().put("schema", "floris-live.v1").put("verified", true)
                .put("text", field.text.toString()).put("taps", taps).put("frames", frames)
                .put("width", image.width).put("height", image.height).put("measurements", measurements)
            File(output, "trace.json").writeText(trace.toString(2))
            println("Verified ${text.length} UTF-16 units via $taps pointer taps. $measurements")
        }
    }

    private fun withKeyboard(english: Boolean, block: () -> Unit) {
        measure("android")
        runCapture(full = true) {
            check(manager.inputEventDispatcher.keyEventReceiver === manager)
            measure("keyboard")
            val controller = Robolectric.buildService(FlorisImeService::class.java).create()
            ime = controller.get()
            try {
                attachField()
                if (english) {
                    val types = app.subtypeManager.value
                    types.addSubtype(requireNotNull(types.getSubtypePresetForLocale(FlorisLocale.from("en"))).toSubtype())
                    compose.waitUntil(5000L) { types.subtypesFlow.value.size == 2 }
                }
                syncKeyboard()
                block()
            } finally {
                ime.onFinishInputView(true)
                ime.onFinishInput()
                controller.destroy()
                if (::image.isInitialized) image.recycle()
            }
        }
    }

    private fun typeMessage(text: String, onCommit: (Int) -> Unit) {
        for ((i, ch) in text.withIndex()) {
            val base = when (ch) {
                'ё' -> 'е'
                'Ё' -> 'Е'
                'ъ' -> 'ь'
                'Ъ' -> 'Ь'
                else -> ch
            }
            selectKey(base, i)
            tap(base.code, alternate = ch.takeIf { it != base })
            compose.runOnIdle {
                check(field.text.toString() == text.substring(0, i + 1)) { "IME text diverged at index $i" }
                check(field.selectionStart == i + 1 && field.selectionEnd == i + 1)
            }
            onCommit(i)
        }
    }

    private fun resetEditor(newScene: Boolean) {
        compose.runOnIdle {
            ime.onFinishInputView(true)
            ime.onFinishInput()
            field.text.clear()
            val info = EditorInfo()
            val connection = requireNotNull(field.onCreateInputConnection(info))
            ReflectionHelpers.setField(ime, "mStartedInputConnection", connection)
            ime.onStartInput(info, false)
            ime.onStartInputView(info, false)
        }
        val types = app.subtypeManager.value
        if (newScene && types.activeSubtype.primaryLocale.language != "ru") {
            types.switchToSubtypeById(types.subtypesFlow.value.first { it.primaryLocale.language == "ru" }.id)
            compose.waitUntil(5000L) { types.activeSubtype.primaryLocale.language == "ru" }
        }
        syncKeyboard()
        check(field.text.isEmpty() && field.selectionStart == 0)
    }

    // Both JVMs use API 35 native ARGB_8888 on the same host. Only the current
    // character is buffered. The writer never blocks while a key is held down.
    private fun flushPacket(out: DataOutputStream, code: Int) {
        check(used in 1..10)
        out.writeInt(code)
        out.writeInt(used)
        for (i in 0 until used) out.write(packet[i].array())
        used = 0
    }

    @Test fun serve() {
        val base = File(requireNotNull(System.getProperty("floris.worker"))).canonicalFile
        withKeyboard(true) {
            val content = compose.activity.findViewById<FrameLayout>(android.R.id.content)
            layer = content.getChildAt(1)
            check(image.width == 720 && image.height == 617)
            frame("idle")
            check(image.getPixel(0, 0) ushr 24 == 0 && image.getPixel(0, 120) ushr 24 == 255)
            used = 0
            check(File(base, "floris-ready").createNewFile())
            val commands = System.`in`.bufferedReader(Charsets.US_ASCII)
            while (true) {
                val name = commands.readLine() ?: break
                require(name.matches(Regex("[0-9a-f]{32}")))
                val work = File(base, name)
                val texts = JSONArray(File(work, "input/live.json").readText())
                DataOutputStream(File(work, "keyboard").outputStream()).use { out ->
                    out.writeInt(0x464c0100)
                    frame("idle")
                    flushPacket(out, 0)
                    for (n in 0 until texts.length()) {
                        if (n > 0) resetEditor(false)
                        typeMessage(texts.getString(n)) { i -> flushPacket(out, field.text[i].code) }
                    }
                    // Finish each scene with the same empty Russian layout as at startup.
                    resetEditor(true)
                    out.writeInt(-1)
                }
            }
        }
    }

    private fun attachField() {
        val bounds = compose.onNodeWithTag("native-ime").fetchSemanticsNode().boundsInWindow
        compose.runOnIdle {
            val activity = compose.activity
            field = EditText(activity).apply {
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE
                gravity = Gravity.CENTER_VERTICAL
                setBackgroundColor(Color.rgb(28, 38, 48))
                setTextColor(Color.WHITE)
                textSize = 18f
                setPadding(24, 0, 24, 0)
                showSoftInputOnFocus = false
            }
            val fieldHeight = 112
            frameTop = bounds.top.roundToInt() - fieldHeight
            image = Bitmap.createBitmap(bounds.width.roundToInt(), bounds.height.roundToInt() + fieldHeight,
                Bitmap.Config.ARGB_8888)
            // Android normally supplies this connection when it binds the IME to a focused view.
            val content = activity.findViewById<FrameLayout>(android.R.id.content)
            // Draw the editor behind Compose so the first row's popup can extend above the IME.
            content.addView(field, 0, FrameLayout.LayoutParams(image.width, fieldHeight))
            field.requestFocus()
            val info = EditorInfo()
            val connection = requireNotNull(field.onCreateInputConnection(info))
            ReflectionHelpers.setField(ime, "mStartedInputConnection", connection)
            check(FlorisImeService.currentInputConnection() === connection)
            ime.onStartInput(info, false)
            ime.onStartInputView(info, false)
        }
        compose.waitForIdle()
        compose.runOnIdle {
            val pos = IntArray(2)
            field.getLocationInWindow(pos)
            field.translationY = (frameTop - pos[1]).toFloat()
        }
    }

    private fun syncKeyboard() {
        compose.waitUntil(5000L) {
            val ev = manager.activeEvaluator.value
            ev.subtype == app.subtypeManager.value.activeSubtype &&
                ev.keyboard.mode == manager.activeState.keyboardMode &&
                ev.state.inputShiftState == manager.activeState.inputShiftState
        }
        compose.waitForIdle()
    }

    private fun find(code: Int) = keyboard.keys().asSequence().firstOrNull {
        it.computedData.code == code && it.visibleBounds.right > it.visibleBounds.left && it.isEnabled
    }

    private fun selectKey(ch: Char, index: Int) {
        val lang = when (ch.lowercaseChar()) {
            in 'а'..'я', 'ё' -> "ru"
            in 'a'..'z' -> "en"
            else -> null
        }
        if (lang != null) {
            if (keyboard.mode != KeyboardMode.CHARACTERS) tap(KeyCode.VIEW_CHARACTERS)
            if (manager.activeEvaluator.value.subtype.primaryLocale.language != lang) {
                tap(KeyCode.LANGUAGE_SWITCH)
                compose.waitUntil(5000L) { manager.activeEvaluator.value.subtype.primaryLocale.language == lang }
                syncKeyboard()
            }
            if (find(ch.code) == null && (find(ch.lowercaseChar().code) != null ||
                find(ch.uppercaseChar().code) != null)) tap(KeyCode.SHIFT)
        } else if (find(ch.code) == null) {
            if (keyboard.mode != KeyboardMode.SYMBOLS) tap(KeyCode.VIEW_SYMBOLS)
            if (find(ch.code) == null && find(KeyCode.VIEW_SYMBOLS2) != null) tap(KeyCode.VIEW_SYMBOLS2)
        }
        require(find(ch.code) != null) { "No directly tappable key at UTF-16 index $index (U+${ch.code.toString(16)})" }
    }

    private fun tap(code: Int, alternate: Char? = null) {
        val key = requireNotNull(find(code)) { "Missing key $code on ${keyboard.mode}" }
        // FlorisBoard extends the bottom row's touch areas beyond the Compose view.
        // Aim at the visible key, then let its own hit tester choose the recipient.
        val rect = key.visibleBounds
        val center = Offset((rect.left + rect.right) / 2, (rect.top + rect.bottom) / 2)
        val keys = compose.onNodeWithTag("native-keys")
        val old = field.selectionStart
        keys.performTouchInput { down(center) }
        compose.waitForIdle()
        check(key.isPressed) { "Touch missed key $code at $center" }
        frame("down", code)
        if (alternate != null) {
            val candidates = compose.onAllNodesWithText(alternate.toString(), useUnmergedTree = true)
            compose.waitUntil(2500L) { candidates.fetchSemanticsNodes().isNotEmpty() }
            val choice = candidates.fetchSemanticsNodes().last().boundsInWindow.center
            val origin = keys.fetchSemanticsNode().boundsInWindow.topLeft
            keys.performTouchInput { moveTo(choice - origin) }
            compose.waitForIdle()
            frame("hold", code)
        }
        keys.performTouchInput { up() }
        compose.waitForIdle()
        check(!key.isPressed)
        compose.runOnIdle {
            val cursor = field.selectionStart
            if (cursor != old) {
                ime.onUpdateSelection(old, old, cursor, cursor,
                    BaseInputConnection.getComposingSpanStart(field.text),
                    BaseInputConnection.getComposingSpanEnd(field.text))
            }
        }
        syncKeyboard()
        frame("up", code)
        taps++
    }

    private fun frame(event: String, code: Int? = null) {
        val view = layer
        if (view != null) {
            compose.runOnIdle {
                val pos = IntArray(2)
                view.getLocationInWindow(pos)
                image.eraseColor(Color.TRANSPARENT)
                val canvas = Canvas(image)
                canvas.translate(pos[0].toFloat(), (pos[1] - frameTop).toFloat())
                view.draw(canvas)
            }
            check(used < 10)
            if (used == packet.size) packet.add(ByteBuffer.allocate(image.byteCount))
            image.copyPixelsToBuffer(packet[used++].apply { clear() })
            return
        }
        val name = "frame-%04d.png".format(frames.length())
        compose.runOnIdle {
            val canvas = Canvas(image)
            canvas.translate(0f, -frameTop.toFloat())
            compose.activity.window.decorView.draw(canvas)
            frames.put(JSONObject().put("path", name).put("event", event).put("code", code)
                .put("cursor", field.selectionStart).put("popups", GlobalStateNumPopupsShowing.value))
        }
        File(output, name).outputStream().use { check(image.compress(Bitmap.CompressFormat.PNG, 100, it)) }
    }
}
