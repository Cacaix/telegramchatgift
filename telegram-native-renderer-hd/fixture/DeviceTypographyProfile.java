package org.telegram.renderer;

import android.content.Context;
import android.content.res.Configuration;
import android.content.res.Resources;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.HardwareRenderer;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.graphics.fonts.Font;
import android.graphics.fonts.FontFamily;
import android.graphics.fonts.FontStyle;
import android.util.TypedValue;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.SharedConfig;

import java.io.File;
import java.io.IOException;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.lang.reflect.Proxy;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;
import java.util.Properties;

/**
 * An isolated Android-process typography profile. This is not font substitution
 * in individual Telegram views: the Android default sans-serif family is
 * installed into the native system font map before Telegram's paints exist.
 * The original app's explicit font assets, serif/monospace families, and
 * the Android fallback collection are preserved.
 */
public final class DeviceTypographyProfile implements AutoCloseable {
    private static final String PROBE = "Покажешь свою коллекцию?";
    private static final String SECOND_PROBE = "Эти цвета невероятные";
    private static final String MONO_PROBE = "Mono 123 abc";
    private final Properties config;
    private final Path profileFile;
    private final String name;
    private final String mode;
    public final int messageFontSize;
    public final float platformFontScale;
    public final boolean systemBold;
    public final boolean highContrastText;
    public final String highContrastStyle;
    private final ArrayList<Resources> resources = new ArrayList<>();
    private final ArrayList<Float> oldScales = new ArrayList<>();
    private final boolean oldSystemBold;
    private final int oldMessageFontSize;
    private final Typeface oldMediumTypeface;
    private Map<String,Typeface> originalMap;
    private boolean closed;
    private Boolean oldHighContrastText;
    private Field frameworkFlagsField;
    private Object oldFrameworkFlags;
    private float oldMono;
    private float oldSerif;
    private boolean oldEmojiGlyph;
    private float oldRegular;
    private Typeface customRegular;
    private Typeface customMedium;
    private Typeface customBold;

    private DeviceTypographyProfile(Properties config,Path file) {
        this.config=config;
        profileFile=file;
        name=config.getProperty("name",file.getFileName().toString());
        mode=config.getProperty("mode","android-default");
        if(!"android-default".equals(mode)&&!"local-sans".equals(mode))
            throw new IllegalArgumentException("Invalid typography mode "+mode);
        messageFontSize=Integer.parseInt(value("renderer.messageFontSize","messageFontSize","20"));
        platformFontScale=Float.parseFloat(value("renderer.platformFontScale","platformFontScale","1.0"));
        String systemBoldString=value("renderer.systemBold","systemBold","false");
        if(!"true".equalsIgnoreCase(systemBoldString)&&!"false".equalsIgnoreCase(systemBoldString))
            throw new IllegalArgumentException("systemBold must be true or false");
        systemBold=Boolean.parseBoolean(systemBoldString);
        String contrast=value("renderer.highContrastText","highContrastText","false");
        if(!"true".equalsIgnoreCase(contrast)&&!"false".equalsIgnoreCase(contrast))
            throw new IllegalArgumentException("highContrastText must be true or false");
        highContrastText=Boolean.parseBoolean(contrast);
        highContrastStyle=value("renderer.highContrastStyle","highContrastStyle","native");
        if(!"native".equals(highContrastStyle)&&!"outline".equals(highContrastStyle))
            throw new IllegalArgumentException("highContrastStyle must be native or outline");
        if(messageFontSize<8||messageFontSize>64)
            throw new IllegalArgumentException("Message size must be between 8 and 64 dp");
        if(!Float.isFinite(platformFontScale)||platformFontScale<0.5f||platformFontScale>3f)
            throw new IllegalArgumentException("Platform fontScale must be finite and in [0.5, 3.0]");
        oldSystemBold=SharedConfig.useSystemBoldFont;
        oldMessageFontSize=SharedConfig.fontSize;
        oldMediumTypeface=AndroidUtilities.mediumTypeface;
    }

    private String value(String property,String key,String fallback) {
        String override=System.getProperty(property,"").trim();
        return override.isEmpty()?config.getProperty(key,fallback).trim():override;
    }

    public static DeviceTypographyProfile load(Path project,Context app) throws Exception {
        String selected=System.getProperty("renderer.typography","").trim();
        if(selected.isEmpty()) selected="android-default";
        Path file=selected.matches("[A-Za-z0-9_-]+")?
                project.resolve("profiles").resolve(selected+".properties"):Path.of(selected);
        if(!file.isAbsolute()) file=project.resolve(file);
        file=file.toRealPath();
        Properties config=new Properties();
        try(var in=Files.newBufferedReader(file,java.nio.charset.StandardCharsets.UTF_8)){config.load(in);}
        DeviceTypographyProfile profile=new DeviceTypographyProfile(config,file);
        try {
            profile.install(app);
            return profile;
        } catch(Exception|Error e) {
            try { profile.close(); } catch(Exception failure) { e.addSuppressed(failure); }
            throw e;
        }
    }

    /** The hidden Android 35 API is used only inside this Robolectric renderer. */
    @SuppressWarnings("unchecked")
    private static Map<String,Typeface> getMap() throws Exception {
        Method m=Typeface.class.getDeclaredMethod("getSystemFontMap");
        m.setAccessible(true);
        return new HashMap<>((Map<String,Typeface>)m.invoke(null));
    }
    private static void setMap(Map<String,Typeface> map) throws Exception {
        Method m=Typeface.class.getDeclaredMethod("setSystemFontMap",Map.class);
        m.setAccessible(true);
        m.invoke(null,map);
    }

    private Path fontPath(String key) throws IOException {
        String raw=config.getProperty(key,"").trim();
        if(raw.isEmpty()) throw new IllegalArgumentException("Missing local font file: "+key);
        Path path=Path.of(raw);
        if(!path.isAbsolute()) path=profileFile.getParent().resolve(path);
        path=path.toRealPath();
        if(!Files.isRegularFile(path)) throw new IllegalArgumentException("Not a regular font file: "+key);
        String filename=path.getFileName().toString().toLowerCase(Locale.ROOT);
        if(!filename.endsWith(".ttf")&&!filename.endsWith(".otf")&&!filename.endsWith(".ttc"))
            throw new IllegalArgumentException("Expected a .ttf, .otf or .ttc font: "+key);
        return path;
    }

    private Font font(String role,int weight,int slant) throws IOException {
        Font.Builder builder=new Font.Builder(fontPath(role).toFile());
        String axis=config.getProperty(role+"Variation","").trim();
        if(!axis.isEmpty()) builder.setFontVariationSettings(axis);
        String ttc=config.getProperty(role+"TtcIndex","").trim();
        if(!ttc.isEmpty()) builder.setTtcIndex(Integer.parseInt(ttc));
        Font font=builder.setWeight(weight).setSlant(slant).build();
        if(font.getStyle().getWeight()!=weight||font.getStyle().getSlant()!=slant)
            throw new IllegalStateException("Native font style mismatch for "+role);
        System.out.printf(Locale.ROOT,"Typography font %s: %s weight=%d slant=%d variation=%s%n",
                role,fontPath(role).getFileName(),weight,slant,axis);
        return font;
    }

    private static Typeface fallback(FontFamily family,int weight,int slant) {
        // Construct this before modifying the original Android map. Its
        // fallback collection contains the original emoji/script fallback.
        return new Typeface.CustomFallbackBuilder(family)
                .setSystemFallback("sans-serif")
                .setStyle(new FontStyle(weight,slant)).build();
    }

    private void install(Context app) throws Exception {
        oldHighContrastText=queryHighContrast();
        // Verify typeface glyphs without accessibility outlines first. The
        // real requested framework mode is enabled after the font install.
        setHighContrast(false);
        oldRegular=measure(null,PROBE,40f);
        oldMono=measure(Typeface.MONOSPACE,MONO_PROBE,40f);
        oldSerif=measure(Typeface.SERIF,MONO_PROBE,40f);
        Paint stockProbe=new Paint(Paint.ANTI_ALIAS_FLAG);
        stockProbe.setTextSize(40f);
        oldEmojiGlyph=stockProbe.hasGlyph("🌙");
        if("local-sans".equals(mode)) {
            int[] stockGlyphs=glyphRaster(null,SECOND_PROBE);
            originalMap=getMap();
            if(originalMap.get("sans-serif")==null)
                throw new IllegalStateException("Android sans-serif system font map is unavailable");
            FontFamily.Builder builder=new FontFamily.Builder(font("regular",400,FontStyle.FONT_SLANT_UPRIGHT));
            builder.addFont(font("medium",500,FontStyle.FONT_SLANT_UPRIGHT));
            builder.addFont(font("bold",700,FontStyle.FONT_SLANT_UPRIGHT));
            // Optional real italic files, never invent a different font asset.
            if(config.containsKey("italic"))
                builder.addFont(font("italic",400,FontStyle.FONT_SLANT_ITALIC));
            if(config.containsKey("boldItalic"))
                builder.addFont(font("boldItalic",700,FontStyle.FONT_SLANT_ITALIC));
            FontFamily family=builder.build();
            customRegular=fallback(family,400,FontStyle.FONT_SLANT_UPRIGHT);
            customMedium=fallback(family,500,FontStyle.FONT_SLANT_UPRIGHT);
            customBold=fallback(family,700,FontStyle.FONT_SLANT_UPRIGHT);
            Map<String,Typeface> next=new HashMap<>(originalMap);
            next.put("sans-serif",customRegular);
            // Aliases of the ordinary system UI font. Deliberately do not
            // replace condensed, thin, mono, serif, script or emoji families.
            for(String alias:new String[]{"system-ui","arial","helvetica","tahoma","verdana"})
                if(next.containsKey(alias)) next.put(alias,customRegular);
            next.put("sans-serif-medium",customMedium);
            if(next.containsKey("sans-serif-bold")) next.put("sans-serif-bold",customBold);
            setMap(next);
            // Confirm Android's native default and selected weights, not just
            // a Java property or a manually recolored paint.
            float actual=measure(null,PROBE,40f);
            float chosen=measure(customRegular,PROBE,40f);
            if(Math.abs(actual-chosen)>0.05f)
                throw new AssertionError("Native default font did not switch: "+actual+" != "+chosen);
            int[] nativeGlyphs=glyphRaster(null,SECOND_PROBE);
            if(!Arrays.equals(nativeGlyphs,glyphRaster(customRegular,SECOND_PROBE)))
                throw new AssertionError("Native default glyphs differ from the selected font family");
            int differences=0;
            for(int i=0;i<stockGlyphs.length;i++) if(stockGlyphs[i]!=nativeGlyphs[i]) differences++;
            System.out.printf(Locale.ROOT,"Typography actual native regular raster changed pixels=%d, second probe stock vs selected means different glyphs=%s%n",differences,differences>0);
            float medium=measure(Typeface.create((Typeface)null,500,false),PROBE,40f);
            if(Math.abs(medium-measure(customMedium,PROBE,40f))>0.05f)
                throw new AssertionError("Native system-medium mapping failed");
            float bold=measure(Typeface.create((Typeface)null,700,false),PROBE,40f);
            if(Math.abs(bold-measure(customBold,PROBE,40f))>0.05f)
                throw new AssertionError("Native system-bold mapping failed");
        }
        SharedConfig.fontSize=messageFontSize;
        SharedConfig.useSystemBoldFont=systemBold;
        // Exact upstream AndroidUtilities.bold() cache should be created
        // under the selected device profile, not reused from another scene.
        AndroidUtilities.mediumTypeface=null;
        applyTo(app);
        verifyNative();
        if(highContrastText&&"outline".equals(highContrastStyle)) enableLegacyOutlineFlag();
        setHighContrast(highContrastText);
        if(queryHighContrast()!=highContrastText)
            throw new AssertionError("Native Canvas accessibility mode did not follow profile");
        System.out.printf("Typography native high-contrast-text=%s style=%s%n",highContrastText,highContrastStyle);
    }

    public void applyTo(Context context) {
        Resources res=context.getResources();
        if(!resources.contains(res)) {
            resources.add(res);
            oldScales.add(res.getConfiguration().fontScale);
        }
        if(Math.abs(res.getConfiguration().fontScale-platformFontScale)>0.0001f) {
            Configuration cfg=new Configuration(res.getConfiguration());
            cfg.fontScale=platformFontScale;
            // Keep density untouched; Resources implements Android's SP
            // scaling, while Telegram's DP-configured body size is separate.
            res.updateConfiguration(cfg,null);
        }
        float dp16=TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP,16,res.getDisplayMetrics());
        float sp16=TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP,16,res.getDisplayMetrics());
        if(Math.abs(res.getConfiguration().fontScale-platformFontScale)>0.0001f)
            throw new AssertionError("Platform fontScale value did not apply");
        if(platformFontScale>1.05f&&sp16<=dp16)
            throw new AssertionError("Native SP scaling failed: "+sp16+" <= "+dp16);
        System.out.printf(Locale.ROOT,"Typography profile %s: mode=%s message=%ddp systemBold=%s platformFontScale=%.2f 16dp=%.2fpx 16sp=%.2fpx%n",
                name,mode,messageFontSize,systemBold,platformFontScale,dp16,sp16);
    }

    /** Use actual Android framework accessibility rendering, not custom strokes. */
    private static void setHighContrast(boolean enabled) throws Exception {
        Method m=HardwareRenderer.class.getDeclaredMethod("setHighContrastText",boolean.class);
        m.setAccessible(true);
        m.invoke(null,enabled);
    }

    /** Select the original upstream Layout branch used by Android builds
     * with the solid text background feature flag disabled. This toggles
     * just the JVM flag; the HWUI library already draws native glyph outlines.
     * Device builds can differ; this is a renderer-only compatibility profile. */
    private void enableLegacyOutlineFlag() throws Exception {
        Class<?> flags=Class.forName("com.android.graphics.hwui.flags.Flags");
        Class<?> contract=Class.forName("com.android.graphics.hwui.flags.FeatureFlags");
        frameworkFlagsField=flags.getDeclaredField("FEATURE_FLAGS");
        frameworkFlagsField.setAccessible(true);
        oldFrameworkFlags=frameworkFlagsField.get(null);
        Object original=oldFrameworkFlags;
        Object replacement=Proxy.newProxyInstance(contract.getClassLoader(),new Class<?>[]{contract},
                (proxy,method,args)->"highContrastTextSmallTextRect".equals(method.getName())?false:method.invoke(original,args));
        frameworkFlagsField.set(null,replacement);
        boolean effective=(Boolean)flags.getDeclaredMethod("highContrastTextSmallTextRect").invoke(null);
        if(effective)throw new AssertionError("Framework high contrast background flag didn't change");
        System.out.println("Typography AOSP Layout highContrastTextSmallTextRect=false (legacy glyph outline)");
    }

    private static boolean queryHighContrast() throws Exception {
        Bitmap b=Bitmap.createBitmap(1,1,Bitmap.Config.ARGB_8888);
        try {
            Method m=Canvas.class.getDeclaredMethod("isHighContrastTextEnabled");
            m.setAccessible(true);
            return (Boolean)m.invoke(new Canvas(b));
        } finally {b.recycle();}
    }

    private static int[] glyphRaster(Typeface typeface,String text) {
        Bitmap b=Bitmap.createBitmap(620,100,Bitmap.Config.ARGB_8888);
        try {
            Canvas c=new Canvas(b);
            c.drawColor(Color.WHITE);
            Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
            p.setColor(Color.BLACK);p.setTextSize(40f);p.setTypeface(typeface);
            c.drawText(text,8,64,p);
            int[] out=new int[620*100];
            b.getPixels(out,0,620,0,0,620,100);
            return out;
        } finally {b.recycle();}
    }

    private static float measure(Typeface typeface,String text,float px) {
        Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
        p.setTextSize(px);
        p.setTypeface(typeface);
        return p.measureText(text);
    }

    public void verifyNative() {
        float mono=measure(Typeface.MONOSPACE,MONO_PROBE,40f);
        if(Math.abs(mono-oldMono)>0.01f)
            throw new AssertionError("Monospace changed unexpectedly");
        Paint probe=new Paint(Paint.ANTI_ALIAS_FLAG);
        probe.setTextSize(40f);
        if(!probe.hasGlyph("А")||!probe.hasGlyph("Я"))
            throw new AssertionError("Cyrillic disappeared from fallback collection");
        boolean emoji=probe.hasGlyph("🌙");
        if(emoji!=oldEmojiGlyph)throw new AssertionError("Android emoji fallback changed");
        if(Math.abs(measure(Typeface.SERIF,MONO_PROBE,40f)-oldSerif)>0.01f)
            throw new AssertionError("Serif changed unexpectedly");
        float actual=measure(null,PROBE,40f);
        float medium=measure(Typeface.create((Typeface)null,500,false),PROBE,40f);
        float bold=measure(Typeface.create((Typeface)null,700,false),PROBE,40f);
        Typeface appBold=AndroidUtilities.bold();
        if(systemBold&&Math.abs(measure(appBold,PROBE,40f)-medium)>0.05f)
            throw new AssertionError("Telegram's original system-bold branch did not use configured system medium");
        System.out.printf(Locale.ROOT,
                "Typography native metrics at 40px: stock-default %.3f selected-default %.3f medium %.3f bold %.3f app-bold %.3f mono %.3f→%.3f emoji-fallback=%s%n",
                oldRegular,actual,medium,bold,measure(appBold,PROBE,40f),oldMono,mono,emoji);
    }

    /** Verify that the actual original Telegram chat paint uses the selected
     * system default, not only a separately created test Paint. */
    public void verifyTelegramMessagePaint(Paint telegramPaint) {
        float nativeDefault=measure(null,PROBE,telegramPaint.getTextSize());
        float realTelegram=telegramPaint.measureText(PROBE);
        float nativeSecond=measure(null,SECOND_PROBE,telegramPaint.getTextSize());
        float telegramSecond=telegramPaint.measureText(SECOND_PROBE);
        if(Math.abs(nativeSecond-telegramSecond)>0.05f)
            throw new AssertionError("Native second probe does not match the Telegram chat paint");
        System.out.printf(Locale.ROOT,"Typography second Telegram probe %.3fpx nativeDefault %.3fpx%n",telegramSecond,nativeSecond);
        System.out.printf(Locale.ROOT,"Typography original Telegram TextPaint: textSize %.2fpx probeWidth %.3fpx nativeDefault %.3fpx%n",
                telegramPaint.getTextSize(),realTelegram,nativeDefault);
        if(Math.abs(nativeDefault-realTelegram)>0.05f)
            throw new AssertionError("Original chat paint uses a different font than the selected system default");
    }

    @Override public void close() throws Exception {
        if(closed)return;
        closed=true;
        for(int i=resources.size()-1;i>=0;i--){
            Resources res=resources.get(i);
            float old=oldScales.get(i);
            if(Math.abs(res.getConfiguration().fontScale-old)>0.0001f){
                Configuration cfg=new Configuration(res.getConfiguration());
                cfg.fontScale=old;
                res.updateConfiguration(cfg,null);
            }
        }
        SharedConfig.fontSize=oldMessageFontSize;
        SharedConfig.useSystemBoldFont=oldSystemBold;
        AndroidUtilities.mediumTypeface=oldMediumTypeface;
        try { if(originalMap!=null)setMap(originalMap); }
        finally {
            try { if(oldHighContrastText!=null)setHighContrast(oldHighContrastText); }
            finally { if(frameworkFlagsField!=null&&oldFrameworkFlags!=null)frameworkFlagsField.set(null,oldFrameworkFlags); }
        }
    }
}
