package org.telegram.renderer;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import org.json.JSONArray;
import org.json.JSONObject;
import org.telegram.messenger.ImageReceiver;
import org.telegram.ui.Cells.ChatActionCell;
import org.telegram.ui.Components.RLottieNative;

/** A sealed, local input for the Android adapter. No catalog lookup or timing policy here. */
final class StudioPlan {
    record Row(String id, int localId, long at, int firstFrame, boolean outgoing,
               int date, String text, String asset, String caption, long typingFrom, GiftDisplay display) {}
    record GiftDisplay(String notice, String price, String channel, String title, String ribbon,
                       boolean celebrate, boolean anonymous) {
        static GiftDisplay read(JSONObject event) throws Exception {
            if (!event.has("asset")) return null;
            JSONObject spec = event.getJSONObject("giftDisplay");
            return new GiftDisplay(spec.getString("notice"), spec.getString("price"),
                event.optString("channel", "").trim(), spec.getString("title"),
                spec.getString("ribbon"), spec.getBoolean("celebrate"),
                "anonymous".equals(event.optString("giftAction")));
        }
    }
    record Draft(long at, String text, int pressFrame) {}
    record KeyboardInset(int frame, int height) {}

    final List<Row> rows = new ArrayList<>();
    final List<Draft> drafts = new ArrayList<>();
    final List<KeyboardInset> keyboardInsets = new ArrayList<>();
    final Map<Integer, GiftTrack> gifts = new HashMap<>();
    private final Map<String,String> manifests = new HashMap<>();
    final Path root;
    final String hash, selfName, otherName, otherStatus, otherAvatar, keyboardManifest, chatDate;
    final int fps, frameCount, offset, enterMs, width, height, layoutWidth, layoutHeight;
    final int minMotionSamples;
    final long durationMs;
    final boolean liveKeyboard, hiddenKeyboard, showLabel, autoTyping;
    final JSONArray observed = new JSONArray();
    final JSONArray media = new JSONArray();

    static StudioPlan load() throws Exception {
        String directory = System.getProperty("studio.input", "");
        return directory.isEmpty() ? null : new StudioPlan(Path.of(directory).toRealPath());
    }

    private static void require(boolean ok, String message) {
        if (!ok) throw new IllegalArgumentException(message);
    }

    private static String sha(byte[] bytes) throws Exception {
        return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
    }

    private StudioPlan(Path root) throws Exception {
        this.root = root;
        byte[] raw = Files.readAllBytes(root.resolve("plan.json"));
        hash = sha(raw);
        require(hash.equals(System.getProperty("studio.planDigest")), "Plan digest mismatch");
        JSONObject plan = new JSONObject(new String(raw, StandardCharsets.UTF_8));
        JSONObject output = plan.getJSONObject("output");
        fps = output.getInt("fps");
        width = output.getInt("width");
        height = output.getInt("height");
        require(width >= 720 && width <= 1320 && height >= 1334 && height <= 2868,
            "Unsupported portrait size");
        layoutWidth = output.optInt("layoutWidth", 720);
        layoutHeight = output.optInt("layoutHeight", 1600);
        showLabel = output.optBoolean("showLabel", true);
        autoTyping = output.optInt("typingMs", 0) > 0;
        durationMs = output.getLong("durationMs");
        frameCount = plan.getInt("frameCount");
        enterMs = plan.getInt("enterMs");
        minMotionSamples = plan.getJSONObject("checks").getInt("minMotionSamples");
        require("render-plan.v1".equals(plan.getString("schema"))
            && "studio-1.1".equals(plan.getString("compiler"))
            && (showLabel ? "ПОСТАНОВКА" : "").equals(plan.getString("label"))
            && showLabel == plan.getJSONObject("checks").getBoolean("labelEveryFrame")
            && "android-xhdpi-dark-v1".equals(output.getString("profile"))
            && layoutWidth >= 720 && layoutWidth <= 1024 && layoutHeight >= 1280 && layoutHeight <= 1822
            && Math.abs(width * layoutHeight - height * layoutWidth) <= height / 2
            && enterMs == 250 && minMotionSamples == 5 && (fps == 24 || fps == 30 || fps == 60)
            && frameCount == (durationMs * fps + 999) / 1000, "Incompatible plan");
        JSONArray assets = plan.getJSONArray("assets");
        for (int i = 0; i < assets.length(); i++) {
            JSONObject asset = assets.getJSONObject(i);
            String base = "assets/" + i + "/";
            JSONArray files = asset.getJSONArray("files");
            for (int n = 0; n < files.length(); n++) {
                JSONObject f = files.getJSONObject(n);
                String name = f.getString("path");
                require(name.matches("(frames/)?[a-zA-Z0-9][a-zA-Z0-9_.-]{1,140}"), "Invalid asset name");
                Path file = root.resolve(base + name);
                require(file.toRealPath().equals(file) && Files.isRegularFile(file)
                    && Files.size(file) == f.getInt("size") && Files.size(file) <= 8 * 1024 * 1024
                    && sha(Files.readAllBytes(file)).equals(f.getString("sha256")), "Corrupt material");
            }
            String ref = asset.getString("ref");
            manifests.put(ref, base + "manifest.json");
            media.put(new JSONObject().put("ref",ref).put("kind",asset.getString("kind"))
                .put("files", files));
        }
        String self = plan.getString("selfId");
        JSONArray people = plan.getJSONArray("participants");
        int own = people.getJSONObject(0).getString("id").equals(self) ? 0 : 1;
        selfName = people.getJSONObject(own).getString("name");
        JSONObject other = people.getJSONObject(1-own);
        otherName = other.getString("name");
        otherAvatar = other.optString("avatar", "");
        otherStatus = switch (other.optString("status", "")) {
            case "" -> "";
            case "online" -> "в сети";
            case "typing" -> "печатает";
            case "demo" -> "демонстрация";
            case "recently" -> "был недавно";
            case "long_ago" -> "был давно";
            case "very_long_ago" -> "был очень давно";
            default -> throw new IllegalArgumentException("Invalid participant status");
        };
        JSONObject kb = plan.getJSONObject("keyboard");
        liveKeyboard = "live".equals(kb.getString("mode"));
        hiddenKeyboard = "hidden".equals(kb.optString("visibility"));
        JSONArray insets = plan.optJSONArray("keyboardInsets");
        if (insets != null) {
            require(liveKeyboard && insets.length() > 0, "Invalid IME track");
            int last = -1;
            for (int i = 0; i < insets.length(); i++) {
                JSONObject step = insets.getJSONObject(i);
                int frame = step.getInt("frame"), visible = step.getInt("height");
                require((i == 0 ? frame == 0 : frame > last) && frame < frameCount
                        && visible >= 0 && visible <= LiveKeyboardInput.height(layoutWidth)
                        && (!hiddenKeyboard || visible == 0), "Invalid IME inset");
                keyboardInsets.add(new KeyboardInset(frame, visible));
                last = frame;
            }
        }
        keyboardManifest = kb.has("asset") ? manifest(kb.getString("asset")) : "";
        offset = kb.optInt("offsetMs", 0);
        JSONArray changes = plan.getJSONArray("draftChanges");
        for (int i = 0; i < changes.length(); i++) {
            JSONObject d = changes.getJSONObject(i);
            String text = d.getString("text");
            require(text.length() == d.getInt("cursorUtf16"), "Invalid cursor");
            drafts.add(new Draft(d.getLong("atMs"),text,d.optInt("pressFrame", -1)));
        }
        chatDate = plan.getString("chatDate");
        java.time.LocalDate day = java.time.LocalDate.parse(chatDate);
        JSONArray events = plan.getJSONArray("events");
        for (int i = 0; i < events.length(); i++) {
            JSONObject e = events.getJSONObject(i);
            String time = e.getString("chatTime");
            int hour = Integer.parseInt(time.substring(0,2)), minute = Integer.parseInt(time.substring(3));
            int timestamp = Math.toIntExact(day.atTime(hour,minute).toEpochSecond(java.time.ZoneOffset.UTC));
            require(timestamp > 0, "Invalid chat date");
            long at = e.getLong("atMs");
            int first = e.getInt("firstFrame");
            require(e.getInt("localRowId") == i+1 && (at*fps+999)/1000 == first && first < frameCount
                && (i == 0 || at >= rows.get(i-1).at()+250), "Invalid row ordering");
            rows.add(new Row(e.getString("id"), i+1, at, first, e.getString("senderId").equals(self),
                timestamp, e.optString("text", ""), e.optString("asset", ""), e.optString("caption", ""),
                e.optLong("typingFromMs", -1), GiftDisplay.read(e)));
        }
        require(!rows.isEmpty(), "Empty plan");
    }

    String manifest(String ref) {
        String path = manifests.get(ref);
        require(path != null, "Unknown material");
        return path;
    }

    void entered(int i, int frame, int height) throws Exception {
        Row row = rows.get(i);
        require(frame == row.firstFrame(), "Unexpected event at frame " + frame);
        observed.put(new JSONObject().put("id",row.id()).put("localRowId",row.localId())
            .put("firstFrame",frame).put("height",height).put("outgoing",row.outgoing())
            .put("component",gifts.containsKey(i) ? "ChatActionCell" : "ChatMessageCell"));
    }

    /** Track the actual ImageReceiver bounds, including the collectible layout translation.
     * Bounded thumbnail observations let a separate decoder distinguish model motion
     * from unrelated keyboard or wallpaper movement and from encoder noise. */
    static final class GiftTrack {
        private final ChatActionCell cell;
        private final ImageReceiver receiver;
        private final RLottieNative decoder;
        private final Bitmap art = Bitmap.createBitmap(256,256,Bitmap.Config.ARGB_8888);
        private final Bitmap thumb = Bitmap.createBitmap(24,24,Bitmap.Config.ARGB_8888);
        private final Canvas mini = new Canvas(thumb);
        private final Paint filter = new Paint(Paint.FILTER_BITMAP_FLAG);
        private final boolean collectible;
        private int previous = -1;
        private int lastSample = -1000;
        private final JSONArray samples = new JSONArray();
        private final JSONArray moving = new JSONArray();
        final String id;

        GiftTrack(String id, ChatActionCell cell, ImageReceiver receiver, RecordingGiftInput gift) {
            this.id=id;
            this.cell=cell;
            this.receiver=receiver;
            collectible=gift.collectible;
            decoder=RLottieNative.createFromRawJson(gift.animationJson);
            require(decoder != null && decoder.getFrameCount() > 1 && decoder.getFps() > 0,
                "Invalid native gift animation");
            update(0);
            receiver.setAllowStartLottieAnimation(false);
            receiver.setImageBitmap(art);
        }

        boolean update(long elapsed) {
            int frame = (int)((elapsed * decoder.getFps()/1000) % decoder.getFrameCount());
            if (frame == previous) return false;
            require(decoder.getFrame(frame,art,true) == frame, "Native model frame failed");
            previous=frame;
            return true;
        }

        private float translation(String field) throws Exception {
            if (!collectible) return 0;
            Field f=ChatActionCell.class.getDeclaredField(field);
            f.setAccessible(true);
            return f.getFloat(cell);
        }

        void observe(Bitmap bitmap, StudioPlan plan, float rowTop, int frame, int clipTop, int bottom,
                     boolean settled) throws Exception {
            if (samples.length() >= 32 || (samples.length() >= 6 && frame-lastSample < 2)) return;
            int x = Math.round(receiver.getImageX()+translation("starGiftLayoutX"));
            int y = Math.round(rowTop+receiver.getImageY()+translation("starGiftLayoutY"));
            int w = Math.round(receiver.getImageWidth()), h = Math.round(receiver.getImageHeight());
            if (w<24 || h<24 || x<0 || x+w>plan.layoutWidth) return;
            // Keep the normal full-size, stationary samples whenever possible.
            // A rapid burst can move the artwork above the viewport before that.
            // Follow the same central region through entry, rest and scroll, never
            // sampling the header, composer or keyboard. Keep its source separately
            // so that translating an otherwise frozen card cannot count as motion.
            if (samples.length() < plan.minMotionSamples && moving.length() < 32) {
                int dx = w / 8, dy = h / 8;
                if (y + dy >= clipTop && y + h - dy <= bottom && w - 2*dx >= 24 && h - 2*dy >= 24) {
                    JSONObject item = sample(bitmap, plan, frame, x + dx, y + dy, w - 2*dx, h - 2*dy);
                    thumb.eraseColor(0xff808080);
                    mini.drawBitmap(art, new Rect(32,32,224,224), new Rect(0,0,24,24), filter);
                    moving.put(item.put("modelLuma", luma()));
                }
            }
            if (!settled || y<clipTop || y+h>bottom) return;
            samples.put(sample(bitmap, plan, frame, x, y, w, h));
            lastSample=frame;
        }

        JSONArray observations() {
            // Use one coordinate system throughout a comparison. Prefer the
            // stationary full image on ties and for long-lived cards.
            return moving.length() > samples.length() ? moving : samples;
        }

        private JSONObject sample(Bitmap bitmap, StudioPlan plan, int frame, int x, int y, int w, int h)
                throws Exception {
            float sx = bitmap.getWidth() / (float)plan.layoutWidth;
            float sy = bitmap.getHeight() / (float)plan.layoutHeight;
            Rect area = new Rect(Math.round(x*sx), Math.round(y*sy), Math.round((x+w)*sx), Math.round((y+h)*sy));
            mini.drawBitmap(bitmap, area, new Rect(0,0,24,24), filter);
            return new JSONObject().put("frame",frame).put("x",x).put("y",y).put("w",w).put("h",h)
                .put("luma", luma());
        }

        private String luma() {
            int[] rgb=new int[24*24];
            thumb.getPixels(rgb,0,24,0,0,24,24);
            byte[] luma=new byte[rgb.length];
            for(int i=0;i<rgb.length;i++) {
                int p=rgb[i];
                luma[i]=(byte)((77*((p>>16)&255)+150*((p>>8)&255)+29*(p&255))>>8);
            }
            return java.util.Base64.getEncoder().encodeToString(luma);
        }

        void close() {
            decoder.recycle();
            art.recycle();
            thumb.recycle();
        }
    }
}
