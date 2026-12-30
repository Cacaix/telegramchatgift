package org.telegram.renderer;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.widget.EditText;
import java.io.DataInputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.Path;

/** Reads native FlorisBoard touch states from the private FIFO for one scene. */
final class LiveKeyboardInput implements AutoCloseable {
    private static final int WIDTH = 720, HEIGHT = 505;
    static int height(int width) {
        return Math.round(HEIGHT * width / (float) WIDTH);
    }
    // The top row's key popups can overlap the composer. This strip is transparent at rest.
    private static final int OVERLAP = 112;
    private final DataInputStream input;
    private final Bitmap layer = Bitmap.createBitmap(WIDTH, HEIGHT + OVERLAP, Bitmap.Config.ARGB_8888);
    private final ByteBuffer[] states = new ByteBuffer[10];
    private final Paint background = new Paint();
    private final Paint filter = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final Rect bounds = new Rect();
    private final InputConnection connection;
    private int count, down, release, displayed = -1;
    private String committed;
    private int commits, visiblePresses;

    LiveKeyboardInput(Path pipe, EditText editor) throws IOException {
        connection = editor.onCreateInputConnection(new EditorInfo());
        if (connection == null || editor.length() != 0) throw new IOException("Missing empty Telegram editor");
        input = new DataInputStream(Files.newInputStream(pipe));
        if (input.readInt() != 0x464c0200) throw new IOException("Incompatible keyboard stream");
        readPacket();
        if (!committed.isEmpty() || count != 1) throw new IOException("Expected idle keyboard");
        background.setColor(0xff212121);
    }

    private void readPacket() throws IOException {
        committed = input.readUTF();
        count = input.readInt();
        if (count < 1 || count > states.length) throw new IOException("Invalid keyboard packet");
        for (int i = 0; i < count; i++) {
            if (states[i] == null) states[i] = ByteBuffer.allocate(layer.getByteCount());
            input.readFully(states[i].array());
        }
        displayed = -1;
    }

    void press(StudioPlan.Draft next, int fps) throws IOException {
        readPacket();
        down = next.pressFrame();
        release = (int) ((next.at() * fps + 999) / 1000);
        if (count < 2 || down >= release || committed.isEmpty() || !next.text().endsWith(committed))
            throw new IOException("Unexpected IME character");
    }

    void apply(StudioPlan.Draft draft, int cursor) throws IOException {
        if (draft.text().isEmpty()) {
            if (!connection.deleteSurroundingText(cursor, 0))
                throw new IOException("Telegram did not clear the sent draft");
        } else {
            // A single key may commit several UTF-16 units. Forward exactly what FlorisBoard entered.
            if (cursor + committed.length() != draft.text().length() || !connection.commitText(committed, 1))
                throw new IOException("Telegram rejected IME input");
            commits++;
        }
    }

    void draw(Canvas canvas, int frame, int keyboardTop, int width, int height, int barHeight) {
        int index = count - 1;
        if (frame < release) {
            // Always show the actual key, even if the slot is too short for the modifier keys.
            index = count - 2 - (release - 1 - frame) * (count - 1) / (release - down);
            if (index == count - 2 && frame == release - 1) visiblePresses++;
        }
        if (index != displayed) {
            layer.copyPixelsFromBuffer(states[index].rewind());
            displayed = index;
        }
        int bottom = keyboardTop + height(width);
        int overlap = Math.round(OVERLAP * width / (float) WIDTH);
        bounds.set(0, keyboardTop - overlap, width, bottom);
        // Slide the native layer underneath the fixed navigation bar without stretching keys.
        canvas.drawRect(0, height - barHeight, width, height, background);
        int save = canvas.save();
        canvas.clipRect(0, 0, width, height - barHeight);
        canvas.drawBitmap(layer, null, bounds, filter);
        canvas.restoreToCount(save);
    }

    int finish(boolean hidden) throws IOException {
        if (visiblePresses != (hidden ? 0 : commits) || input.readInt() != -1)
            throw new IOException("Incomplete keyboard stream");
        return commits;
    }

    public void close() throws IOException {
        input.close();
        layer.recycle();
    }
}
