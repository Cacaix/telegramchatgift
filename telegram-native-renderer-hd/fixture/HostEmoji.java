package org.telegram.renderer;

import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.Typeface;
import org.robolectric.annotation.Implementation;
import org.robolectric.annotation.Implements;
import org.robolectric.shadow.api.Shadow;
import org.robolectric.util.ReflectionHelpers.ClassParameter;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.Emoji;

/** Use the keyboard font only for keys absent from Telegram's local emoji pack. */
@Implements(value = Emoji.class, isInAndroidSdk = false)
public final class HostEmoji {
    private static final String FONT = System.getProperty("renderer.emojiFont");
    private static Typeface typeface;

    @Implementation
    protected static Emoji.EmojiDrawable getEmojiDrawable(CharSequence code) {
        Emoji.EmojiDrawable original = Shadow.directlyOn(
                Emoji.class, "getEmojiDrawable", ClassParameter.from(CharSequence.class, code));
        if (original != null || FONT == null || code == null || code.length() == 0) return original;
        if (typeface == null) typeface = Typeface.createFromFile(FONT);
        var fallback = new FontEmoji(code.toString());
        return fallback.paint.hasGlyph(fallback.text) ? fallback : null;
    }

    // Keep the original EmojiSpan for placement, sizing and baseline handling.
    private static final class FontEmoji extends Emoji.EmojiDrawable {
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
        private final String text;
        private final float advance;

        FontEmoji(String text) {
            this.text = text;
            paint.setTypeface(typeface);
            paint.setTextAlign(Paint.Align.CENTER);
            paint.setTextSize(64);
            advance = paint.measureText(text);
            setBounds(0, 0, AndroidUtilities.dp(20), AndroidUtilities.dp(20));
        }

        @Override public boolean isLoaded() { return true; }
        @Override public void setAlpha(int alpha) { paint.setAlpha(alpha); }
        @Override public void setColorFilter(ColorFilter filter) { paint.setColorFilter(filter); }
        @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }

        @Override
        public void draw(Canvas canvas) {
            var bounds = getBounds();
            if (advance <= 0 || bounds.isEmpty()) return;
            paint.setTextSize(64f * bounds.width() / advance);
            float baseline = bounds.exactCenterY() - (paint.ascent() + paint.descent()) / 2f;
            canvas.drawText(text, bounds.exactCenterX(), baseline, paint);
        }
    }
}
