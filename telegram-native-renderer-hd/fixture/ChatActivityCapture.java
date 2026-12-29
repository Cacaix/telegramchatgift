package org.telegram.renderer;

import android.app.Activity;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import android.os.Bundle;
import android.os.Looper;
import android.view.View;

import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.recyclerview.widget.RecyclerView;

import org.json.JSONArray;
import org.json.JSONObject;
import org.robolectric.Shadows;
import org.robolectric.shadows.ShadowChoreographer;
import org.robolectric.shadows.ShadowSystemClock;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.Emoji;
import org.telegram.messenger.MessageObject;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.Utilities;
import org.telegram.ui.ActionBar.INavigationLayout;
import org.telegram.ui.ActionBar.SimpleTextView;
import org.telegram.ui.Cells.ChatActionCell;
import org.telegram.ui.Cells.ChatMessageCell;
import org.telegram.ui.ChatActivity;
import org.telegram.ui.Components.AnimatedTextView;
import org.telegram.ui.Components.ChatActivityEnterView;
import org.telegram.ui.Components.FireworksOverlay;
import org.telegram.ui.Components.HintsController;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.recyclerview.ChatListItemAnimator;

import java.io.BufferedReader;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Duration;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/**
 * The real Telegram navigation stack owns the fragment, list, cells, composer and item animator.
 */
final class ChatActivityCapture {
    private static final int WIDTH = 720, HEIGHT = 1600, SYSTEM_BAR = 48;
    private final StudioPlan plan;
    private final INavigationLayout nav;
    private final ChatActivity chat;
    private final ChatActivity.ChatActivityFragmentView screen;
    private final RecyclerListView list;
    private final ChatActivityEnterView composer;
    private final FireworksOverlay fireworks;
    private final Rect conversation = new Rect();
    private final KeyboardLayerInput keyboard;
    private final LiveKeyboardInput live;
    private final Path output;
    private final Bitmap pixels = Bitmap.createBitmap(WIDTH, HEIGHT, Bitmap.Config.ARGB_8888);
    private final Canvas canvas = new Canvas(pixels);
    private final ByteBuffer raw = ByteBuffer.allocate(pixels.getByteCount());
    private final Map<Integer, RecordingGiftInput> materials = new HashMap<>();
    private final JSONArray drafts = new JSONArray();
    private final int[] motion;
    private final int keyboardTop;
    private final int composerBottom;
    private final int[] coordinates = new int[2];
    private final int[] origin = new int[2];
    private final String rawFormat = StreamingNativeCapture.detectRawPixelFormat();
    private int nextRow, nextDraft;
    private long clock;
    private Bitmap stagingLabel;
    private Bitmap avatar;
    private Paint stagingBackground;

    // The coordinator owns this private directory and is the only writer on stdin.
    // Keep the Android runtime and theme alive. Each request gets a new fragment,
    // a verified plan and an empty adapter, including after a change of participant.
    static void serve(Activity ctx) throws Exception {
        Path base = Path.of(System.getProperty("renderer.output")).toRealPath();
        byte[] reference = Files.readAllBytes(base.resolve("label.gray"));
        if (reference.length != 188 * 32)
            throw new IllegalStateException("Invalid label reference");
        var commands =
                new BufferedReader(new InputStreamReader(System.in, StandardCharsets.US_ASCII));
        for (String line; (line = commands.readLine()) != null; ) {
            if (!line.matches("[0-9a-f]{32} [0-9a-f]{64}"))
                throw new IllegalArgumentException("Invalid capture command");
            long start = System.nanoTime();
            Path work = base.resolve(line.substring(0, 32));
            System.setProperty("renderer.output", work.toString());
            System.setProperty("studio.input", work.resolve("input").toString());
            System.setProperty("studio.planDigest", line.substring(33));
            StudioPlan plan = StudioPlan.load();
            NativeRenderTest.seedUser(plan.selfName, NativeRenderTest.SELF, true);
            NativeRenderTest.seedUser(plan.otherName, NativeRenderTest.OTHER, false);
            render(ctx, plan, start, reference);
            Files.createFile(work.resolve("done"));
        }
    }

    static void render(Activity ctx, StudioPlan plan, long start) throws Exception {
        render(ctx, plan, start, null);
    }

    private static void render(Activity ctx, StudioPlan plan, long start, byte[] reference)
            throws Exception {
        // Vsync must only advance with the virtual media clock. Telegram also has
        // a recurring choreographer callback when the dialog is idle.
        ShadowChoreographer.setPaused(true);
        ShadowChoreographer.setFrameDelay(Duration.ofMillis(16));
        AndroidUtilities.statusBarHeight = SYSTEM_BAR;
        AndroidUtilities.navigationBarHeight = SYSTEM_BAR;
        ChatActivityCapture session = new ChatActivityCapture(ctx, plan);
        try {
            session.run(start, reference);
        } finally {
            session.nav.removeFragmentFromStack(session.chat, true);
            for (var gift : plan.gifts.values()) gift.close();
            if (session.keyboard != null) session.keyboard.close();
            if (session.live != null) session.live.close();
            session.pixels.recycle();
        }
    }

    // Telegram normally starts decoding the first time a drawable is drawn.
    // In a two-frame key slot that would leave the entire release frame blank.
    private static void prepareEmoji(StudioPlan plan) throws InterruptedException {
        var codes = new HashSet<String>();
        for (var row : plan.rows) {
            for (var span : Emoji.parseEmojis(row.asset().isEmpty() ? row.text() : row.caption()))
                codes.add(span.code.toString());
        }
        if (codes.isEmpty()) return;
        for (var code : codes) {
            var drawable = Emoji.getEmojiDrawable(code);
            if (drawable != null) drawable.preload();
        }
        var decoded = new CountDownLatch(1);
        Utilities.globalQueue.postRunnable(decoded::countDown);
        if (!decoded.await(5, TimeUnit.SECONDS)) throw new IllegalStateException("Emoji decoding timed out");
    }

    private ChatActivityCapture(Activity ctx, StudioPlan plan) throws Exception {
        this.plan = plan;
        if (!"bgra".equals(rawFormat) || pixels.getRowBytes() != WIDTH * 4)
            throw new IllegalStateException("Unexpected bitmap format");
        this.motion = new int[plan.rows.size()];
        output = Path.of(System.getProperty("renderer.output"));
        keyboard =
                KeyboardLayerInput.load(
                        plan.root, plan.keyboardManifest, WIDTH, HEIGHT, SYSTEM_BAR);
        int inset = plan.liveKeyboard ? LiveKeyboardInput.HEIGHT + SYSTEM_BAR :
                keyboard == null ? 0 : keyboard.openInset;
        keyboardTop = HEIGHT - Math.max(SYSTEM_BAR, inset);
        prepareEmoji(plan);
        for (var row : plan.rows)
            if (!row.asset().isEmpty()) {
                materials.put(
                        row.localId(),
                        RecordingGiftInput.load(plan.root, plan.manifest(row.asset())));
            }
        Bundle args = new Bundle();
        args.putLong("user_id", NativeRenderTest.OTHER);
        nav = INavigationLayout.newLayout(ctx, false);
        nav.setFragmentStack(new ArrayList<>());
        ctx.setContentView(nav.getView());
        // Suppress Telegram's first-run voice tutorial in this isolated profile.
        // Otherwise it covers the first card and depends on the number of earlier jobs.
        HintsController.Hint.RoundHint2.doNotShowAgain();
        chat = new ChatActivity(args);
        chat.forceEmptyHistory();
        if (!nav.addFragmentToStack(chat))
            throw new IllegalStateException("Cannot create local dialog");
        screen = chat.contentView;
        if (screen != chat.getFragmentView()
                || screen.getChatActivity() != chat
                || !screen.isAttachedToWindow())
            throw new IllegalStateException("Missing attached Telegram chat");
        chat.openedInstantly();
        fireworks = findFireworks();
        // The real inline separator scrolls with the conversation. The duplicate
        // sticky cell can regain alpha inside ChatActivity.drawChild, including
        // during IME relayout. Keep its measurements but never paint that overlay.
        ChatActionCell floatingDate = findFloatingDate();
        floatingDate.setVisibility(View.INVISIBLE);
        floatingDate.setClipBounds(new Rect());
        list = chat.getChatListView();
        if (!(list.getAdapter() instanceof ChatActivity.ChatActivityAdapter))
            throw new IllegalStateException("Wrong chat adapter");
        composer = chat.getChatActivityEnterView();
        composer.setOverrideHint("Сообщение");
        // No remote greeting sticker or suggestion panel while waiting for the first row.
        View empty = list.getEmptyView();
        list.setEmptyView(null);
        if (empty != null) empty.setVisibility(View.GONE);
        mark();
        layout();
        // Finish the fragment entrance before the first media frame. The
        // following advances simulated Android time without sleeping.
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(400));
        var insets =
                new WindowInsetsCompat.Builder()
                        .setInsets(
                                WindowInsetsCompat.Type.navigationBars(),
                                Insets.of(0, 0, 0, SYSTEM_BAR))
                        .setInsets(
                                WindowInsetsCompat.Type.statusBars(),
                                Insets.of(0, SYSTEM_BAR, 0, 0))
                        .setInsets(
                                WindowInsetsCompat.Type.ime(),
                                Insets.of(0, 0, 0, inset))
                        .setVisible(WindowInsetsCompat.Type.ime(), inset > 0)
                        .build();
        ViewCompat.dispatchApplyWindowInsets(screen, insets);
        layout();
        Shadows.shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(400));
        mark();
        layout();
        if (!plan.otherStatus.isEmpty()) {
            // Reserve the system inset for the original, verifiable Telegram subtitle.
            // Draw it once before giving the subtitle view to the selected presence.
            stagingLabel = Bitmap.createBitmap(188, 32, Bitmap.Config.ARGB_8888);
            Canvas labelCanvas = new Canvas(stagingLabel);
            labelCanvas.translate(-216, -108);
            screen.draw(labelCanvas);
            stagingBackground = new Paint(Paint.ANTI_ALIAS_FLAG);
            stagingBackground.setColor(stagingLabel.getPixel(0, 0));
            mark();
            layout();
        }
        if (!plan.otherAvatar.isEmpty()) {
            byte[] data = java.util.Base64.getDecoder().decode(
                    plan.otherAvatar.substring(plan.otherAvatar.indexOf(',') + 1));
            avatar = BitmapFactory.decodeByteArray(data, 0, data.length);
            if (avatar == null || avatar.getWidth() != avatar.getHeight() || avatar.getWidth() > 512)
                throw new IllegalArgumentException("Invalid profile photo");
        }
        screen.getLocationInWindow(origin);
        composer.getLocationInWindow(coordinates);
        composerBottom = coordinates[1] - origin[1] + composer.getHeight();
        if (screen.getWidth() != WIDTH
                || screen.getHeight() != HEIGHT
                || composerBottom > keyboardTop
                || composerBottom <= 0
                || !composer.isShown()
                || list.getAdapter().getItemCount() != 0)
            throw new IllegalStateException("Invalid initial chat layout");
        live = plan.liveKeyboard ? new LiveKeyboardInput(output.resolve("keyboard"), composer.getEditField()) : null;
    }

    private FireworksOverlay findFireworks() {
        for (int i = 0; i < screen.getChildCount(); i++) {
            if (screen.getChildAt(i) instanceof FireworksOverlay overlay) return overlay;
        }
        throw new IllegalStateException("Missing ChatActivity fireworks overlay");
    }

    private ChatActionCell findFloatingDate() {
        for (int i = 0; i < screen.getChildCount(); i++) {
            if (screen.getChildAt(i) instanceof ChatActionCell cell && cell.isFloating())
                return cell;
        }
        throw new IllegalStateException("Missing ChatActivity floating date");
    }

    private void constrainConversation() {
        // In the software capture the transparent action bar has no device glass blur.
        // Clip the native list in its own coordinates, also when the composer grows.
        list.getLocationInWindow(coordinates);
        int listY = coordinates[1];
        int top = Math.max(SYSTEM_BAR + AndroidUtilities.dp(56), chat.getActionBar().getBottom());
        composer.getLocationInWindow(coordinates);
        conversation.set(0, origin[1] + top - listY, list.getWidth(), coordinates[1] - listY);
        list.setClipBounds(conversation);
    }

    private void celebrateGift() {
        // Keep confetti within the conversation, away from the verified header and composer.
        fireworks.getLocationInWindow(coordinates);
        int y = coordinates[1] - origin[1];
        int top = Math.max(SYSTEM_BAR + AndroidUtilities.dp(56), chat.getActionBar().getBottom());
        fireworks.setClipBounds(new Rect(0, top - y, fireworks.getWidth(),
                composerBottom - composer.getHeight() - y));
        // ChatActivity.startFireworks() ignores new requests during an existing burst.
        // The native overlay itself supports another burst while older particles fall.
        fireworks.start();
    }

    private void layout() {
        View root = nav.getView();
        root.measure(
                View.MeasureSpec.makeMeasureSpec(WIDTH, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(HEIGHT, View.MeasureSpec.EXACTLY));
        root.layout(0, 0, WIDTH, HEIGHT);
        root.getViewTreeObserver().dispatchOnPreDraw();
    }

    private void mark() {
        View label = chat.getAvatarContainer().getSubtitleTextView();
        String text = stagingLabel == null ? "ПОСТАНОВКА" : plan.otherStatus;
        boolean online = text.equals("в сети");
        if (label instanceof SimpleTextView v) {
            v.setText(text);
            if (online) v.setTextColor(0xff6ab3f3);
        } else if (label instanceof AnimatedTextView v) {
            v.setText(text, false);
            if (online) v.setTextColor(0xff6ab3f3);
        } else throw new IllegalStateException("Unsupported subtitle");
        label.setVisibility(View.VISIBLE);
    }

    private void updateDraft(long ms, int frame) throws Exception {
        if (live != null && nextDraft < plan.drafts.size()) {
            var upcoming = plan.drafts.get(nextDraft);
            if (upcoming.pressFrame() == frame) live.press(upcoming, plan.fps);
        }
        while (nextDraft < plan.drafts.size() && plan.drafts.get(nextDraft).at() <= ms) {
            var draft = plan.drafts.get(nextDraft++);
            if (live != null) live.apply(draft, composer.getCursorPosition());
            else composer.setFieldText(draft.text(), true, false);
            composer.checkSendButton(false);
            if (composer.getEditField() == null
                    || !draft.text().equals(composer.getEditText().toString())
                    || composer.getCursorPosition() != draft.text().length())
                throw new IllegalStateException("Native draft not applied");
            drafts.put(
                    new JSONObject()
                            .put("atMs", draft.at())
                            .put("cursorUtf16", composer.getCursorPosition()));
        }
    }

    private void arrive(int n) throws Exception {
        var row = plan.rows.get(nextRow);
        var material = materials.get(row.localId());
        MessageObject message =
                material == null
                        ? NativeRenderTest.message(
                                row.text(), row.outgoing(), row.localId(), row.date())
                        : NativeRenderTest.giftMessage(plan, row, material);
        ArrayList<MessageObject> incoming = new ArrayList<>();
        incoming.add(message);
        // Deliver to this fragment only. Telegram handles its date separator,
        // grouping, stable IDs, layout and the native insertion transition.
        chat.didReceivedNotification(
                NotificationCenter.didReceiveNewMessages,
                chat.getCurrentAccount(),
                chat.getDialogId(),
                incoming,
                false,
                0);
        layout();
        RecyclerView.ViewHolder holder = list.findViewHolderForAdapterPosition(0);
        if (holder == null)
            throw new IllegalStateException(
                    "Missing bound row " + nextRow + " count=" + list.getChildCount());
        View cell = holder.itemView;
        if (cell instanceof ChatActionCell action
                && material != null
                && action.getMessageObject() == message) {
            NativeRenderTest.bindGift(plan, row, action, material);
            celebrateGift();
        } else if (!(cell instanceof ChatMessageCell bubble)
                || material != null
                || bubble.getMessageObject() != message) {
            throw new IllegalStateException("Adapter bound the wrong message: " + cell.getClass());
        }
        composer.getLocationInWindow(coordinates);
        int height = cell.getHeight();
        if (height > coordinates[1] - origin[1] - chat.getActionBar().getBottom() || height <= 0) {
            Files.write(
                    output.resolve("layout-error.txt"), row.id().getBytes(StandardCharsets.UTF_8));
            throw new IllegalStateException("Row outside usable chat area");
        }
        if (message.getId() != row.localId()
                || message.isOutOwner() != row.outgoing()
                || message.messageOwner.date != row.date()
                || message.getDialogId() != chat.getDialogId())
            throw new IllegalStateException("Unexpected bound message");
        plan.entered(nextRow, n, height);
        nextRow++;
        if (!(list.getItemAnimator() instanceof ChatListItemAnimator animator)
                || animator.getMoveDuration() != plan.enterMs)
            throw new IllegalStateException("Missing ChatListItemAnimator");
        animator.runPendingAnimations();
    }

    private void frame(int n) throws Exception {
        long ms = n * 1000L / plan.fps;
        if (ms > clock) {
            ShadowSystemClock.advanceBy(Duration.ofMillis(ms - clock));
            Shadows.shadowOf(Looper.getMainLooper()).idle();
            clock = ms;
        }
        updateDraft(ms, n);
        if (nextRow < plan.rows.size() && plan.rows.get(nextRow).firstFrame() == n) arrive(n);
        mark();
        if (nav.getView().isLayoutRequested()) layout();
        // Update only attached gift cells. RecyclerView may have recycled a
        // previous row by now. Never draw into a receiver belonging to another item.
        for (int i = 0; i < list.getChildCount(); i++) {
            if (list.getChildAt(i) instanceof ChatActionCell cell
                    && cell.getMessageObject() != null) {
                int index = cell.getMessageObject().getId() - 1;
                StudioPlan.GiftTrack gift = plan.gifts.get(index);
                if (gift != null && !cell.getMessageObject().isDateObject)
                    gift.update(ms - plan.rows.get(index).at());
            }
        }
        // A collectible can refresh the peer and rebind the default avatar.
        // Restore this scene's image after Telegram has finished binding the row.
        if (avatar != null) {
            var photo = chat.getAvatarContainer().getAvatarImageView();
            if (photo.getImageReceiver().getBitmap() != avatar) {
                photo.setRoundRadius(AndroidUtilities.dp(24));
                photo.setImageBitmap(avatar);
            }
        }
        constrainConversation();
        int save = canvas.save();
        screen.draw(canvas);
        canvas.restoreToCount(save);
        if (keyboard != null) keyboard.draw(canvas, ms, plan.offset);
        if (live != null) live.draw(canvas, n, keyboardTop);
        if (stagingLabel != null) {
            canvas.drawRoundRect(248, 4, 472, 44, 20, 20, stagingBackground);
            canvas.drawBitmap(stagingLabel, 266, 8, null);
        }
        for (int i = 0; i < list.getChildCount(); i++) {
            View cell = list.getChildAt(i);
            MessageObject msg =
                    cell instanceof ChatMessageCell bubble
                            ? bubble.getMessageObject()
                            : cell instanceof ChatActionCell service
                                    ? service.getMessageObject()
                                    : null;
            if (msg == null || msg.isDateObject || msg.getId() <= 0 || msg.getId() > nextRow)
                continue;
            int idx = msg.getId() - 1;
            var row = plan.rows.get(idx);
            if (idx == nextRow - 1
                    && ms < row.at() + plan.enterMs
                    && cell.getTranslationY() > .1
                    && cell.getTranslationY() < cell.getHeight() - .1) motion[idx]++;
            StudioPlan.GiftTrack gift = plan.gifts.get(idx);
            if (gift != null
                    && ms >= row.at() + plan.enterMs
                    && Math.abs(cell.getTranslationY()) < .2f) {
                cell.getLocationInWindow(coordinates);
                gift.observe(
                        pixels,
                        coordinates[1] - origin[1],
                        n,
                        chat.getActionBar().getBottom(),
                        keyboardTop);
            }
        }
    }

    // A streaming client receives frames before whole-file verification.
    // Check the same letter bands as the decoder before releasing any raw frame.
    private void requireLabel(byte[] reference, int[] rgb) {
        pixels.getPixels(rgb, 0, 188, stagingLabel == null ? 216 : 266,
                stagingLabel == null ? 108 : 8, 188, 32);
        for (int band = 0; band <= 172; band += 12) {
            int error = 0;
            for (int y = 0; y < 32; y++) {
                for (int x = band; x < band + 16; x++) {
                    int i = y * 188 + x, p = rgb[i];
                    int gray =
                            (77 * ((p >> 16) & 255) + 150 * ((p >> 8) & 255) + 29 * (p & 255)) >> 8;
                    error += Math.abs(gray - (reference[i] & 255));
                }
            }
            if (error > 14 * 16 * 32)
                throw new IllegalStateException("Missing visible staging label");
        }
    }

    private void run(long start, byte[] reference) throws Exception {
        int fd = Integer.getInteger("studio.videoFd", -1);
        if (reference == null && fd < 3)
            throw new IllegalArgumentException("Invalid rawvideo descriptor");
        var destination =
                reference == null ? Path.of("/proc/self/fd/" + fd) : output.resolve("frames");
        int[] rgb = reference == null ? null : new int[reference.length];
        long ready = System.nanoTime();
        try (var stream = new FileOutputStream(destination.toFile())) {
            for (int n = 0; n < plan.frameCount; n++) {
                frame(n);
                if (reference != null) requireLabel(reference, rgb);
                raw.clear();
                pixels.copyPixelsToBuffer(raw);
                stream.write(raw.array());
            }
        }
        long done = System.nanoTime();
        if (nextRow != plan.rows.size() || nextDraft != plan.drafts.size())
            throw new IllegalStateException("Incomplete native timeline");
        JSONArray samples = new JSONArray();
        for (int count : motion) {
            if (count == 0) throw new IllegalStateException("No native insertion motion");
            samples.put(count);
        }
        JSONObject gifts = new JSONObject();
        for (var g : plan.gifts.values()) {
            gifts.put(g.id, g.samples);
        }
        JSONObject info =
                new JSONObject()
                        .put("schema", "native-observations.v2")
                        .put("planDigest", plan.hash)
                        .put("frames", plan.frameCount)
                        .put("missed", 0)
                        .put("events", plan.observed)
                        .put("assets", plan.media)
                        .put("gifts", gifts)
                        .put("drafts", drafts)
                        .put("imeCommits", live == null ? 0 : live.finish())
                        .put("initializationMs", (ready - start) / 1000000)
                        .put("captureMs", (done - ready) / 1000000)
                        .put("screen", chat.getClass().getName())
                        .put("adapter", list.getAdapter().getClass().getName())
                        .put("rootView", screen.getClass().getName())
                        .put("animationSamples", samples)
                        .put("chatDate", plan.chatDate)
                        .put("composerBottom", composerBottom)
                        .put("keyboardTop", keyboardTop)
                        .put("animator", ChatListItemAnimator.class.getSimpleName())
                        .put("animatorMs", list.getItemAnimator().getMoveDuration())
                        .put("composer", ChatActivityEnterView.class.getSimpleName())
                        .put("pixelFormat", rawFormat);
        Files.write(
                output.resolve("observations.json"),
                info.toString().getBytes(StandardCharsets.UTF_8));
    }
}
