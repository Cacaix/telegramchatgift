package org.telegram.renderer;

import android.content.Context;
import android.app.Activity;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.BitmapDrawable;
import android.text.Layout;
import android.text.SpannableStringBuilder;
import android.text.StaticLayout;
import android.text.TextUtils;
import android.text.Spanned;
import android.text.style.AbsoluteSizeSpan;
import android.text.style.TypefaceSpan;
import android.util.TypedValue;
import org.telegram.ui.ComposeDrawable;
import org.telegram.ui.Components.Text;
import org.telegram.ui.Gifts.GiftSheet;
import org.telegram.ui.Stars.StarGiftUniqueActionLayout;
import android.widget.ImageView;
import androidx.core.graphics.Insets;
import androidx.core.view.WindowInsetsCompat;
import org.telegram.messenger.SharedConfig;
import org.telegram.messenger.LiteMode;
import org.telegram.ui.ActionBar.BackDrawable;
import org.telegram.ui.ActionBar.SimpleTextView;
import org.telegram.ui.Components.ChatActivityTopPanelLayout;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.PinnedLineView;
import org.telegram.ui.Components.chat.ChatInputViewsContainer;
import org.telegram.ui.Components.chat.ViewPositionWatcher;
import org.telegram.ui.Components.inset.WindowInsetsProvider;
import org.telegram.ui.Components.blur3.BlurredBackgroundDrawableViewFactory;
import org.telegram.ui.Components.blur3.drawable.color.BlurredBackgroundColorProviderThemed;
import org.telegram.ui.Components.blur3.drawable.color.impl.BlurredBackgroundProviderImpl;
import org.telegram.utils.glass.source.GlassSourceBitmap;
import org.telegram.utils.wallpaper.drawable.MotionBackgroundDrawable;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.Gravity;
import android.util.SparseIntArray;
import android.widget.LinearLayout;
import android.widget.FrameLayout;
import android.widget.TextView;

import org.junit.Test;
import org.junit.runner.RunWith;
import org.junit.runners.model.FrameworkMethod;
import org.junit.runners.model.InitializationError;
import org.robolectric.RobolectricTestRunner;
import org.robolectric.Robolectric;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.annotation.Config;
import org.robolectric.annotation.GraphicsMode;
import org.robolectric.annotation.Implementation;
import org.robolectric.annotation.Implements;
import org.robolectric.internal.bytecode.InstrumentationConfiguration;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.MessageObject;
import org.telegram.messenger.ImageReceiver;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.R;
import org.telegram.messenger.ResLottieMeta;
import org.telegram.messenger.Utilities;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.UserConfig;
import org.telegram.tgnet.TLRPC;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.tl.TL_stars;
import org.telegram.utils.localization.Localization;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ActionBar;
import org.telegram.ui.Components.ChatAvatarContainer;
import org.telegram.ui.Components.AvatarDrawable;
import org.telegram.ui.Components.ChatActivityEnterView;
import org.telegram.ui.Components.SizeNotifierFrameLayout;
import org.telegram.ui.Components.RLottieNative;
import org.telegram.ui.Cells.ChatActionCell;
import org.telegram.ui.Cells.ChatMessageCell;

import java.io.File;
import java.io.FileOutputStream;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.HashMap;
import java.util.Locale;

import static org.junit.Assert.assertTrue;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertEquals;

@RunWith(NativeRenderTest.HostRunner.class)
@Config(application = NativeRenderTest.OfflineApplication.class, sdk = 35, qualifiers = "ru-rRU-w360dp-h800dp-mdpi",
        shadows = {NativeRenderTest.HostBitmapEffects.class, NativeRenderTest.HostNetworkState.class,
                NativeRenderTest.HostLottieMeta.class, HostEmoji.class})
@GraphicsMode(GraphicsMode.Mode.NATIVE)
public class NativeRenderTest {
    static final long SELF = 201, OTHER = 202;
    private static final ThreadLocal<Boolean> RASTERIZE_NATIVE_SVG = ThreadLocal.withInitial(() -> false);

    public static final class HostRunner extends RobolectricTestRunner {
        public HostRunner(Class<?> testClass) throws InitializationError { super(testClass); }
        @Override protected InstrumentationConfiguration createClassLoaderConfig(FrameworkMethod method) {
            return new InstrumentationConfiguration.Builder(super.createClassLoaderConfig(method))
                    .addInstrumentedClass("org.telegram.messenger.Emoji")
                    .addInstrumentedClass("org.telegram.messenger.Utilities")
                    .addInstrumentedClass("org.telegram.tgnet.ConnectionsManager")
                    .addInstrumentedClass("org.telegram.messenger.ResLottieMeta").build();
        }
    }

    public static final class OfflineApplication extends ApplicationLoader {
        @Override public void onCreate() {
            applicationLoaderInstance = this;
            applicationContext = this;
            applicationHandler = new Handler(Looper.getMainLooper());
        }
        @Override protected String onGetApplicationId() { return getPackageName(); }
        @Override protected boolean isAndroidTestEnv() { return !RASTERIZE_NATIVE_SVG.get(); }
    }


    private static TLRPC.TL_peerUser peer(long id) {
        TLRPC.TL_peerUser peer = new TLRPC.TL_peerUser();
        peer.user_id = id;
        return peer;
    }

    private static ChatMessageCell bubble(Context context, String text, boolean outgoing, int id) throws Exception {
        return bubble(context, text, outgoing, id, 1766660400 + id * 60);
    }

    static MessageObject message(String text, boolean outgoing, int id, int date) {
        TLRPC.TL_message message = new TLRPC.TL_message();
        message.id = id;
        message.date = date;
        message.message = text;
        message.from_id = peer(outgoing ? SELF : OTHER);
        message.peer_id = peer(outgoing ? OTHER : SELF);
        message.dialog_id = OTHER;
        message.flags = 259;
        message.out = outgoing;
        message.media = new TLRPC.TL_messageMediaEmpty();

        MessageObject wrapped = new MessageObject(0, message, true, false);
        wrapped.resetLayout();
        return wrapped;
    }

    private static ChatMessageCell bubble(Context context, String text, boolean outgoing, int id, int date) throws Exception {
        MessageObject wrapped = message(text, outgoing, id, date);
        wrapped.eventId = id;
        ChatMessageCell cell = new ChatMessageCell(context, 0, false, null, null);
        cell.setDelegate(new ChatMessageCell.ChatMessageCellDelegate() { });
        cell.setFullyDraw(true);
        // setMessageObject defers until window attach, which these offscreen
        // views intentionally never enter. Use the same binding implementation.
        cell.setParentViewSize(AndroidUtilities.dp(360), AndroidUtilities.dp(Boolean.getBoolean("renderer.glass") ? 800 : 640));
        Method bind = ChatMessageCell.class.getDeclaredMethod("setMessageContent",
                MessageObject.class, MessageObject.GroupedMessages.class,
                boolean.class, boolean.class, boolean.class, boolean.class);
        bind.setAccessible(true);
        bind.invoke(cell, wrapped, null, false, false, false, false);
        return cell;
    }

    @Test
    public void drawOriginalCellsUsingOfflineFixture() throws Exception {
        org.junit.Assume.assumeFalse(Boolean.getBoolean("renderer.glass"));
        Context context = setup();
        LinearLayout scene = new LinearLayout(context);
        scene.setOrientation(LinearLayout.VERTICAL);
        scene.setBackgroundColor(Color.rgb(223, 236, 218));
        TextView title = new TextView(context);
        title.setBackgroundColor(Color.rgb(40, 100, 145));
        title.setTextColor(Color.WHITE);
        title.setPadding(12, 12, 12, 12);
        title.setText("ПОСТАНОВКА · Альма и Мирон");
        scene.addView(title);

        ChatActionCell service = new ChatActionCell(context);
        service.setCustomText("Демонстрационная переписка");
        scene.addView(service);
        ChatMessageCell incoming = bubble(context, "Привет! Ты готова увидеть сюрприз?", false, 1);
        ChatMessageCell outgoing = bubble(context, "Да, показывай!", true, 2);
        scene.addView(incoming);
        scene.addView(outgoing);

        int width = 360;
        int height = 640;
        scene.measure(View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(height, View.MeasureSpec.EXACTLY));
        scene.layout(0, 0, width, height);
        assertTrue(incoming.getHeight() >= 26 && outgoing.getHeight() >= 26 && service.getHeight() > 0);
        Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        scene.draw(new Canvas(bitmap));
        int background = bitmap.getPixel(0, height - 1);
        int differentPixels = 0;
        for (int y = incoming.getTop(); y < outgoing.getBottom(); y++)
            for (int x = 0; x < width; x++)
                if (bitmap.getPixel(x, y) != background) differentPixels++;
        assertTrue("native message cells did not paint enough pixels", differentPixels >= 1000);
        assertNotEquals("demo header missing", background, bitmap.getPixel(0, 0));
        png(bitmap, new File(System.getProperty("renderer.output"), "native-cells.png"));
    }

    private static Context setup() throws Exception {
        Context context = RuntimeEnvironment.getApplication();
        ApplicationLoader.applicationContext = context;
        ApplicationLoader.applicationHandler = new Handler(Looper.getMainLooper());
        UserConfig.selectedAccount = 0;
        AndroidUtilities.checkDisplaySize(context, null);
        setupLocalStrings(context);
        Theme.createChatResources(context, false);
        return context;
    }

    private static void setField(Class<?> type, Object instance, String name, Object value) throws Exception {
        Field field = type.getDeclaredField(name);
        field.setAccessible(true);
        field.set(instance, value);
    }

    private static Object getField(Class<?> type,Object instance,String name) throws Exception {
        Field field = type.getDeclaredField(name);
        field.setAccessible(true);
        return field.get(instance);
    }

    private static void setupLocalStrings(Context context) throws Exception {
        // Telegram usually packs these maps in a final APK at link time.
        // Our test APK has the actual string resources but not the generated assets.
        SparseIntArray ids = new SparseIntArray();
        HashMap<String, String> translations = new HashMap<>();
        for (Field f : R.string.class.getFields()) {
            if (f.getType() != int.class || !java.lang.reflect.Modifier.isStatic(f.getModifiers())) continue;
            int id = f.getInt(null);
            try {
                String value = context.getString(id);
                translations.put(f.getName(), value);
                ids.put(id, f.getName().hashCode());
            } catch (android.content.res.Resources.NotFoundException ignored) {
                // Some translations are incomplete by design.
            }
        }
        assertTrue("Telegram strings weren't loaded", translations.size() > 2000);
        if (Boolean.getBoolean("studio.worker") || System.getProperty("studio.input") != null) {
            translations.put("Gift2UniqueTitle", "Подарок от %s");
            translations.put("Gift2UniqueRibbon", "подарок");
            translations.put("Gift2ActionTitle", "Подарок от");
            translations.put("Gift2ActionTitleTo", "Получатель ·");
            translations.put("Gift2AttributeModel", "Модель");
            translations.put("Gift2AttributeBackdrop", "Фон");
            translations.put("Gift2AttributeSymbol", "Значок");
            translations.put("Gift2UniqueView", "Посмотреть");
            translations.put("ActionGiftStarsView", "Посмотреть");
            translations.put("Gift2ActionOutInfoNoConvert", "Получатель · **%s**");
        }
        setField(Localization.class,null,"rawResBindings",ids);
        Localization localized = new Localization.Builder().addLocalization(translations).build();
        var controller = LocaleController.getInstance();
        setField(LocaleController.class,controller,"localizationInternalDefault",localized);
        setField(LocaleController.class,controller,"localizationInternal",localized);
        setField(LocaleController.class,controller,"localizationInternalLastLocale",
                getField(LocaleController.class,controller,"currentLocale"));
    }

    @Implements(value = ConnectionsManager.class, isInAndroidSdk = false)
    public static final class HostNetworkState {
        @Implementation
        protected static int native_isTestBackend(int account) { return 0; }
    }

    @Implements(value = ResLottieMeta.class, isInAndroidSdk = false)
    public static final class HostLottieMeta {
        @Implementation
        protected static long find(int resId) {
            try {
                String raw = AndroidUtilities.readRes(resId);
                org.json.JSONObject json = new org.json.JSONObject(raw);
                int fps = (int)json.getDouble("fr");
                int frames = (int)Math.ceil(json.getDouble("op") - json.getDouble("ip"));
                return ((long)resId << 32) | ((long)fps << 24) | frames;
            } catch (Exception e) {
                throw new IllegalStateException("Local Lottie icon metadata was unavailable",e);
            }
        }
    }

    @Implements(value = Utilities.class, isInAndroidSdk = false)
    public static final class HostBitmapEffects {
        /** The original JNI blur is a separable triangular convolution of
         * premultiplied RGB and alpha. Small Android particle bitmaps only. */
        @Implementation
        protected static void generateGradient(Bitmap bitmap,int phase,float progress,int[] colors) {
            renderMesh(bitmap,phase,progress,colors);
        }
        @Implementation
        protected static boolean applySoftLight(Bitmap input,Bitmap output,int color) {
            return renderSoftLight(input,output,color);
        }
        @Implementation
        protected static boolean applyMultiply(Bitmap input,Bitmap output,float factor) {
            return renderMultiply(input,output,factor);
        }
        @Implementation
        protected static boolean applyAlphaInvert(Bitmap input,Bitmap output,int intensity) {
            return renderInvert(input,output,intensity);
        }
        @Implementation
        protected static void stackBlurBitmap(Bitmap bitmap,int radius) {
            if (radius < 1) return;
            int w=bitmap.getWidth(),h=bitmap.getHeight();
            int[] p=new int[w*h];
            bitmap.getPixels(p,0,w,0,0,w,h);
            int[][] src=new int[4][p.length];
            for(int i=0;i<p.length;i++){
                int a=Color.alpha(p[i]);
                src[0][i]=a;
                src[1][i]=(Color.red(p[i])*a+127)/255;
                src[2][i]=(Color.green(p[i])*a+127)/255;
                src[3][i]=(Color.blue(p[i])*a+127)/255;
            }
            int den=(radius+1)*(radius+1);
            for (int c=0;c<4;c++){
                int[] mid=new int[p.length];
                for(int y=0;y<h;y++)for(int x=0;x<w;x++){
                    int sum=0;
                    for(int j=-radius;j<=radius;j++)sum+=(radius+1-Math.abs(j))*src[c][y*w+Math.min(w-1,Math.max(0,x+j))];
                    mid[y*w+x]=sum/den;
                }
                for(int y=0;y<h;y++)for(int x=0;x<w;x++){
                    int sum=0;
                    for(int j=-radius;j<=radius;j++)sum+=(radius+1-Math.abs(j))*mid[Math.min(h-1,Math.max(0,y+j))*w+x];
                    src[c][y*w+x]=sum/den;
                }
            }
            for(int i=0;i<p.length;i++){
                int a=src[0][i];
                p[i]=a==0?0:Color.argb(a,Math.min(255,(src[1][i]*255+a/2)/a),
                        Math.min(255,(src[2][i]*255+a/2)/a),Math.min(255,(src[3][i]*255+a/2)/a));
            }
            bitmap.setPixels(p,0,w,0,0,w,h);
        }
    }

    private static void png(Bitmap bitmap, File output) throws Exception {
        assertTrue(output.getParentFile().isDirectory() || output.getParentFile().mkdirs());
        try (FileOutputStream stream = new FileOutputStream(output)) {
            assertTrue(bitmap.compress(Bitmap.CompressFormat.PNG, 100, stream));
        }
    }

    private record Scene(String slug, String name, String opening, String reply, String thanks,
                         String object, int color, int accent, boolean collectible) {}

    private static final Scene[] SCENES = {
        new Scene("01-birthday", "Альма", "У меня для тебя сюрприз!", "Даже не угадаю какой", "Вот это подарок! Спасибо", "Подарочная коробка", 0xD75093, 0xFFE2A3, false),
        new Scene("02-coffee", "Лея", "Кофе сегодня с меня", "Тогда у меня тоже кое-что есть", "Хочу такую кружку вживую", "Кофейная чашка", 0xA36B4D, 0xEFF3FF, false),
        new Scene("03-rocket", "Нор", "Первый запуск удался", "Тогда держи ракету на память", "Поехали дальше!", "Ракета", 0x3965DC, 0xF5BA68, false),
        new Scene("04-balloon", "Тая", "Загляни в чат на минутку", "Уже здесь", "Какой классный шар!", "Воздушный шар", 0x3DA78F, 0xD4FFEA, false),
        new Scene("05-star", "Лис", "Мы закончили ролик", "В честь премьеры держи звезду", "Сохраняю на память", "Звезда", 0xF07646, 0xFFEB91, false),
        new Scene("06-moon", "Мира", "Покажешь свою коллекцию?", "Это мой любимый экземпляр", "Эти цвета невероятные", "Лунная эмаль", 0x6344AD, 0xDFE6FE, true),
        new Scene("07-whale", "Рина", "Нашла редкую модель", "Тебе понравится её фон", "Глубокое море, мой любимый", "Сапфировый кит", 0x146B9D, 0x60F1D9, true),
        new Scene("08-sun", "Лу", "Вот солнечная версия", "А можно посмотреть карточку?", "Похоже на летний закат", "Янтарное солнце", 0x9F3927, 0xFFCF5E, true),
        new Scene("09-gem", "Эйра", "Какой оттенок выбрать?", "Попробуй зелёную грань", "Она идеально подходит!", "Нефритовый кристалл", 0x1B7757, 0xADFFCB, true),
        new Scene("10-comet", "Таир", "Ещё один на прощание", "Покажи самый яркий", "Спасибо за эту комету!", "Лиловая комета", 0x7645A7, 0xFFD8FB, true),
    };

    static void seedUser(String name, long id, boolean self) {
        TLRPC.TL_user user = new TLRPC.TL_user();
        user.id = id;
        // A scene supplies one display name. Telegram's getForcedFirstName would
        // otherwise cut a multi-word nickname at the first ASCII space in gift titles.
        user.first_name = name.replace(' ', '\u00a0');
        user.self = self;
        MessagesController.getInstance(0).putUser(user, false);
        if (self) UserConfig.getInstance(0).setCurrentUser(user);
    }

    private static ChatActionCell gift(Context context, Scene scene, int index) {
        return gift(context,scene,index,null);
    }

    private static ChatActionCell gift(Context context, Scene scene, int index, RecordingGiftInput imported) {
        var cell = new ChatActionCell(context);
        cell.setMessageObject(giftMessage(scene, index, imported, null));
        if (scene.collectible) {
            assertNotNull("native collectible surface not initialized", cell.starGiftLayout);
            assertTrue("native collectible card disabled", cell.hasStarGiftLayout());
        }
        return cell;
    }

    private static final Pattern NOTICE_TOKEN = Pattern.compile("\\{(sender|peer|gift|price|channel)\\}");

    static MessageObject giftMessage(StudioPlan plan, StudioPlan.Row row, RecordingGiftInput imported) {
        Scene spec = new Scene("","","","","",imported.title,imported.center,
                               imported.patternColor,imported.collectible);
        MessageObject message = giftMessage(spec, row.localId(), imported, row);
        // Substitute only the template. User text may itself contain braces or dollar signs.
        var notice = new SpannableStringBuilder();
        var display = row.display();
        // Keep the last two words of the transfer notice together, as in the mobile client.
        String template = display.notice().replace("коллекционный подарок", "коллекционный\u00a0подарок");
        Matcher matcher = NOTICE_TOKEN.matcher(template);
        int offset = 0;
        while (matcher.find()) {
            notice.append(template, offset, matcher.start());
            int start = notice.length();
            notice.append(switch (matcher.group(1)) {
                case "sender" -> row.outgoing() ? plan.selfName : plan.otherName;
                case "peer" -> plan.otherName;
                case "gift" -> imported.title + imported.displayTitle.substring(imported.title.length())
                        .replace(' ', '\u00a0');
                case "price" -> display.price().replace(' ', '\u00a0');
                case "channel" -> display.channel();
                default -> throw new IllegalStateException("Unknown gift token");
            });
            notice.setSpan(new TypefaceSpan(AndroidUtilities.bold()), start, notice.length(),
                           Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
            offset = matcher.end();
        }
        notice.append(template, offset, template.length());
        // Apply the body font before the bold values, even when the cell's default paint is bold.
        notice.setSpan(new TypefaceSpan(Typeface.DEFAULT), 0, notice.length(),
                       Spanned.SPAN_EXCLUSIVE_EXCLUSIVE | (1 << Spanned.SPAN_PRIORITY_SHIFT));
        notice.setSpan(new AbsoluteSizeSpan(AndroidUtilities.dp(13)), 0, notice.length(),
                       Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        message.messageText = notice;
        return message;
    }

    private static MessageObject giftMessage(Scene scene, int index, RecordingGiftInput imported, StudioPlan.Row row) {
        TLRPC.TL_messageService service = new TLRPC.TL_messageService();
        service.id = row == null ? 3 : row.localId();
        service.date = row == null ? 1766660400 + 180 : row.date();
        service.message = "";
        service.out = row == null || row.outgoing();
        service.from_id = peer(service.out ? SELF : OTHER);
        service.peer_id = peer(service.out ? OTHER : SELF);
        service.dialog_id = OTHER;
        service.flags = 259;

        TLRPC.TL_textWithEntities caption = null;
        if (row != null) {
            String text = row.caption();
            // The editor shows the regular gift's name when no incoming note was supplied.
            if (text.isEmpty() && !scene.collectible && (!service.out || !row.display().title().isEmpty()))
                text = scene.object;
            if (!text.isEmpty()) {
                caption = new TLRPC.TL_textWithEntities();
                caption.text = text;
            }
        }
        if (scene.collectible) {
            var gift = new TL_stars.TL_starGiftUnique();
            gift.id = 900 + index;
            gift.gift_id = 700 + index;
            gift.title = scene.object;
            gift.slug = "";
            // Keep a local placeholder in the protocol object. The display number
            // comes from the verified public listing, if one is available.
            gift.num = row != null || imported!=null&&imported.externalDemo ? 0 : 100 + index * 29;
            gift.attributes = new ArrayList<>();
            var backdrop = new TL_stars.starGiftAttributeBackdrop();
            backdrop.name = "Демонстрационный";
            backdrop.backdrop_id = index;
            backdrop.center_color = scene.color;
            backdrop.edge_color = Color.rgb(Color.red(scene.color) / 2,
                    Color.green(scene.color) / 2, Color.blue(scene.color) / 2) & 0xFFFFFF;
            backdrop.pattern_color = scene.accent;
            backdrop.text_color = 0xFFFFFF;
            if(imported!=null){
                backdrop.name=imported.backdropName;
                backdrop.center_color=imported.center;backdrop.edge_color=imported.edge;
                backdrop.pattern_color=imported.patternColor;backdrop.text_color=imported.text;
                // Metadata is local only; the true model/pattern bytes are
                // attached by the fixture. A synthetic empty doc avoids
                // representing any real transfer or download identity.
                var model=new TL_stars.starGiftAttributeModel();
                model.name=imported.modelName;
                var document=new TLRPC.TL_documentEmpty();document.id=-9001;
                model.document=document;gift.attributes.add(model);
                var pattern=new TL_stars.starGiftAttributePattern();
                pattern.name=imported.patternName;pattern.document=null;gift.attributes.add(pattern);
            }
            gift.attributes.add(backdrop);
            var action = new TLRPC.TL_messageActionStarGiftUnique();
            // Telegram draws the sender avatar next to the caption independently of the heading.
            action.name_hidden = row != null && row.display().anonymous();
            if (caption != null) {
                action.flags |= 1 << 18;
                action.message = caption;
            }
            action.gift = gift;
            action.from_id = peer(service.out ? SELF : OTHER);
            service.action = action;
        } else {
            var gift = new TL_stars.TL_starGift();
            gift.id = 400 + index;
            gift.stars = row != null || imported!=null&&imported.externalDemo ? imported.catalogStars : 15 + index * 5;
            gift.title = scene.object;
            var action = new TLRPC.TL_messageActionStarGift();
            if (caption != null) {
                action.flags |= 1 << 1;
                action.message = caption;
            }
            action.gift = gift;
            action.from_id = peer(service.out ? SELF : OTHER);
            service.action = action;
        }
        var msg = new MessageObject(0, service, false, false);
        if (!scene.collectible) assertEquals(MessageObject.TYPE_GIFT_STARS, msg.type);
        return msg;
    }

    static void bindGift(StudioPlan plan, StudioPlan.Row row, ChatActionCell cell, RecordingGiftInput input) throws Exception {
        ImageReceiver receiver;
        if (input.collectible) {
            receiver = cell.starGiftLayout.imageReceiver;
            input.bindPattern(cell.starGiftLayout);
            var layout = cell.starGiftLayout;
            var display = row.display();
            int available = (int) layout.getWidth() - AndroidUtilities.dp(12);
            String heading = display.title().isEmpty()
                    ? "Подарок от " + (row.outgoing() ? plan.selfName : plan.otherName)
                    : display.title();
            Text title = new Text(heading, 14, AndroidUtilities.bold());
            if (title.getCurrentWidth() > available) {
                float size = Math.max(11f, 14f * available / title.getCurrentWidth());
                title = new Text(heading, size, AndroidUtilities.bold()).ellipsize(available);
            }
            setField(StarGiftUniqueActionLayout.class, layout, "title", title);
            setField(StarGiftUniqueActionLayout.class, layout, "subtitle",
                     new Text(input.displayTitle, 12).ellipsize(available));
            if (!display.ribbon().equals("подарок")) {
                var ribbon = (GiftSheet.RibbonDrawable) getField(
                        StarGiftUniqueActionLayout.class, layout, "ribbon");
                ribbon.setColor(0xffdf3650);
                ribbon.setText(11, display.ribbon(), true);
            }
        } else {
            if (!row.display().title().isEmpty()) {
                StaticLayout previous = (StaticLayout) getField(ChatActionCell.class, cell, "giftPremiumTitleLayout");
                String title = row.display().title();
                StaticLayout heading = StaticLayout.Builder.obtain(title, 0, title.length(),
                        previous.getPaint(), previous.getWidth())
                    .setAlignment(Layout.Alignment.ALIGN_CENTER).setIncludePad(false)
                    .setMaxLines(1).setEllipsize(TextUtils.TruncateAt.END).build();
                setField(ChatActionCell.class, cell, "giftPremiumTitleLayout", heading);
            }
            Field field = ChatActionCell.class.getDeclaredField("imageReceiver");
            field.setAccessible(true);
            receiver = (ImageReceiver)field.get(cell);
        }
        plan.gifts.put(row.localId()-1, new StudioPlan.GiftTrack(row.id(), cell, receiver, input));
    }

    private static Bitmap artwork(Scene scene, int frame) throws java.io.IOException {
        File project = new File(System.getProperty("renderer.projectRoot",
                new File(System.getProperty("renderer.output")).getParent()));
        int sourceFrame = (frame * 30 / 24) % 60;
        File input = new File(project, "tlottie-experiment/frames/scenes/" + scene.slug + "/"
                + String.format(Locale.ROOT, "%03d.png", sourceFrame));
        byte[] bytes = java.nio.file.Files.readAllBytes(input.toPath());
        Bitmap bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.length);
        assertNotNull("Missing tlottie asset frame " + input.getName() + " for " + scene.slug, bitmap);
        assertEquals(256, bitmap.getWidth());
        assertEquals(256, bitmap.getHeight());
        return bitmap;
    }

    @Test
    public void renderTenNativeScenes() throws Exception {
        org.junit.Assume.assumeTrue(Boolean.getBoolean("renderer.batch"));
        Context context = setup();
        seedUser("Саша", SELF, true);
        Field image = ChatActionCell.class.getDeclaredField("imageReceiver");
        image.setAccessible(true);

        int width=360, height=640;
        boolean chrome = Boolean.getBoolean("renderer.chrome");
        if (chrome) { loadHostLottie(); Theme.createCommonResources(context); }
        Activity activity = chrome ? Robolectric.buildActivity(Activity.class).create().get() : null;
        for (int n=0;n<SCENES.length;n++) {
            Scene spec=SCENES[n];
            seedUser(spec.name, OTHER, false);
            Context sceneContext=chrome ? activity : context;
            LinearLayout messages = new LinearLayout(sceneContext);
            messages.setOrientation(LinearLayout.VERTICAL);
            View scene;
            if (chrome) {
                SizeNotifierFrameLayout window = new SizeNotifierFrameLayout(sceneContext);
                window.setBackgroundColor(Color.rgb(223,236,218));
                FrameLayout.LayoutParams messageBox=new FrameLayout.LayoutParams(-1,-2,Gravity.BOTTOM);
                messageBox.bottomMargin=62;
                window.addView(messages,messageBox);
                window.addView(nativeHeader(sceneContext,spec.name),
                        new FrameLayout.LayoutParams(-1,56,Gravity.TOP));
                var composer = new ChatActivityEnterView(activity,window,null,true);
                window.addView(composer,new FrameLayout.LayoutParams(-1,54,Gravity.BOTTOM));
                primeLottie();
                scene = window;
            } else {
                messages.setBackgroundColor(Color.rgb(223,236,218));
                TextView title=new TextView(sceneContext);
                title.setBackgroundColor(Color.rgb(40,100,145));
                title.setTextColor(Color.WHITE); title.setPadding(12,12,12,12);
                title.setText("ПОСТАНОВКА · "+spec.name);
                messages.addView(title);
                scene = messages;
            }
            messages.addView(bubble(sceneContext,spec.opening,false,1));
            ChatMessageCell reply=bubble(sceneContext,spec.reply,true,2);
            messages.addView(reply);
            ChatActionCell action=gift(sceneContext,spec,n);
            messages.addView(action);
            ChatMessageCell thanks=bubble(sceneContext,spec.thanks,false,4);
            messages.addView(thanks);
            ImageReceiver receiver=(spec.collectible ? action.starGiftLayout.imageReceiver : (ImageReceiver)image.get(action));
            receiver.setAllowStartLottieAnimation(false);
            for (int frame=0;frame<84;frame++) {
                reply.setVisibility(frame>=12 ? View.VISIBLE : View.GONE);
                action.setVisibility(frame>=24 ? View.VISIBLE : View.GONE);
                thanks.setVisibility(frame>=55 ? View.VISIBLE : View.GONE);
                if (frame>=24) receiver.setImageBitmap(artwork(spec,frame-24));
                scene.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),
                        View.MeasureSpec.makeMeasureSpec(height,View.MeasureSpec.EXACTLY));
                scene.layout(0,0,width,height);
                int scale=chrome ? 2 : 1;
                Bitmap bitmap=Bitmap.createBitmap(width*scale,height*scale,Bitmap.Config.ARGB_8888);
                Canvas capture = new Canvas(bitmap);
                capture.scale(scale,scale);
                scene.draw(capture);
                if(frame==28) assertTrue("gift has no room in "+spec.slug,
                        action.getMeasuredHeight()>110 && action.getBottom()<height);
                png(bitmap,new File(System.getProperty("renderer.output"),"frames/"+spec.slug+"/"+String.format(Locale.ROOT,"%04d.png",frame)));
                bitmap.recycle();
            }
        }
    }

    private static ActionBar nativeHeader(Context context,String name) {
        ActionBar header = new ActionBar(context);
        header.setOccupyStatusBar(false);
        header.setBackgroundColor(Theme.getColor(Theme.key_actionBarDefault));
        header.setItemsColor(Theme.getColor(Theme.key_actionBarDefaultIcon),false);
        header.setBackButtonImage(R.drawable.ic_ab_back);
        header.createMenu().addItem(1,R.drawable.msg_callback);
        header.createMenu().addItem(2,R.drawable.ic_ab_other);
        ChatAvatarContainer avatar = new ChatAvatarContainer(context,null,false);
        avatar.setOccupyStatusBar(false);
        avatar.setTitle(name);
        avatar.setSubtitle("ПОСТАНОВКА");
        TLRPC.User user = MessagesController.getInstance(0).getUser(OTHER);
        AvatarDrawable initials = new AvatarDrawable();
        initials.setInfo(0,user);
        avatar.getAvatarImageView().setImageDrawable(initials);
        header.setChatAvatarContainer(avatar);
        FrameLayout.LayoutParams placement = new FrameLayout.LayoutParams(-1,-1,Gravity.START|Gravity.TOP);
        placement.leftMargin=54;
        placement.rightMargin=96;
        header.addView(avatar,placement);
        return header;
    }

    private static native int linkLottie(Class<?> target);

    private static void loadHostLottie() {
        File project = new File(System.getProperty("renderer.projectRoot",
                new File(System.getProperty("renderer.output")).getParent()));
        System.load(new File(project,".toolchain/libtelegram-host-lottie.so").getAbsolutePath());
        assertEquals("failed to bind host Lottie JNI to the sandbox",0,linkLottie(RLottieNative.class));
    }

    private static void primeLottie() throws InterruptedException {
        // The worker has time to decode the first icon frame. Do not drain
        // unrelated production message/storage tasks on the sandbox main looper.
        Thread.sleep(150);
    }

    @Test
    public void nativeChromePreview() throws Exception {
        org.junit.Assume.assumeTrue(Boolean.getBoolean("renderer.chrome") && !Boolean.getBoolean("renderer.batch") && !Boolean.getBoolean("renderer.glass"));
        Context app = setup();
        loadHostLottie();
        Theme.createCommonResources(app);
        Activity context=Robolectric.buildActivity(Activity.class).create().get();
        seedUser("Саша",SELF,true);
        seedUser("Мира",OTHER,false);
        SizeNotifierFrameLayout scene=new SizeNotifierFrameLayout(context);
        scene.setBackgroundColor(Color.rgb(223,236,218));
        ActionBar header=nativeHeader(context,"Мира");
        scene.addView(header,new FrameLayout.LayoutParams(-1,56,Gravity.TOP));
        LinearLayout messages=new LinearLayout(context);
        messages.setOrientation(LinearLayout.VERTICAL);
        messages.addView(bubble(context,"Покажешь свою коллекцию?",false,1));
        messages.addView(bubble(context,"Это мой любимый экземпляр",true,2));
        var gift=gift(context,SCENES[5],5);
        gift.starGiftLayout.imageReceiver.setImageBitmap(artwork(SCENES[5],18));
        messages.addView(gift);
        messages.addView(bubble(context,"Эти цвета невероятные",false,4));
        FrameLayout.LayoutParams msgParams=new FrameLayout.LayoutParams(-1,-2,Gravity.BOTTOM);
        msgParams.bottomMargin=62;
        scene.addView(messages,msgParams);
        var composer=new ChatActivityEnterView(context,scene,null,true);
        scene.addView(composer,new FrameLayout.LayoutParams(-1,54,Gravity.BOTTOM));
        primeLottie();
        scene.measure(View.MeasureSpec.makeMeasureSpec(360,View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(640,View.MeasureSpec.EXACTLY));
        scene.layout(0,0,360,640);
        Bitmap bitmap=Bitmap.createBitmap(360,640,Bitmap.Config.ARGB_8888);
        scene.draw(new Canvas(bitmap));
        png(bitmap,new File(System.getProperty("renderer.output"),"native-chrome-preview.png"));
    }

    private static native void renderMesh(Bitmap bitmap,int phase,float progress,int[] colors);
    private static native boolean renderSoftLight(Bitmap input,Bitmap output,int color);
    private static native boolean renderMultiply(Bitmap input,Bitmap output,float factor);
    private static native boolean renderInvert(Bitmap input,Bitmap output,int intensity);

    // Desktop-only transport; the native upstream code is extracted at build time
    // from image.cpp, not reimplemented or assigned substitute gradients.
    private static void loadHostMesh() {
        File project = new File(System.getProperty("renderer.projectRoot"));
        System.load(new File(project,".toolchain/libtelegram-host-mesh.so").getAbsolutePath());
    }

    private static int dp(float value){return AndroidUtilities.dp(value);}
    private static final class DemoInsets implements WindowInsetsProvider {
        private final int imeBottom;
        DemoInsets(){this(0);}
        DemoInsets(int imeBottom){this.imeBottom=imeBottom;}
        @Override public float getAnimatedMaxBottomInset(){return Math.max(dp(24),imeBottom);}
        @Override public float getAnimatedImeBottomInset(){return imeBottom;}
        @Override public float getAnimatedKeyboardVisibility(){return imeBottom>0?1:0;}
        @Override public int getCurrentMaxBottomInset(){return Math.max(dp(24),imeBottom);}
        @Override public Insets getInsets(int type){
            int ime=(type & WindowInsetsCompat.Type.ime()) != 0 ? imeBottom:0;
            int nav=(type & WindowInsetsCompat.Type.navigationBars()) != 0 ? dp(24):0;
            return Insets.of(0,(type & WindowInsetsCompat.Type.statusBars()) != 0 ? dp(24):0,0,Math.max(ime,nav));
        }
        @Override public boolean inAppViewIsVisible(){return false;}
        @Override public int getInAppKeyboardRecommendedViewHeight(){return 0;}
    }

    private static ActionBar actualGlassHeader(Context context,String name,
                                                BlurredBackgroundDrawableViewFactory factory,
                                                boolean trueDensity) {
        ActionBar a = new ActionBar(context);
        a.setOccupyStatusBar(false);
        a.setItemsColor(Theme.getColor(Theme.key_actionBarDefaultIcon),false);
        a.setBackButtonDrawable(new BackDrawable(false));
        a.createMenu().addItem(1,R.drawable.call);
        if(trueDensity) {
            // ChatActivity's original overflow composite. Mini-attach is
            // hidden in an ordinary chat; no custom menu icon is drawn.
            Drawable dots=context.getResources().getDrawable(R.drawable.ic_ab_other).mutate();
            TypedValue selected=new TypedValue();
            context.getResources().getValue(R.drawable.ic_ab_other,selected,true);
            assertTrue("Overflow should load a real density-specific bitmap",dots instanceof BitmapDrawable);
            Bitmap dotBitmap=((BitmapDrawable)dots).getBitmap();
            System.out.printf(Locale.ROOT,"V4 native icons: DPI %d overflow source %s density %d bitmap %dx%d intrinsic %dx%d call %s%n",
                    context.getResources().getDisplayMetrics().densityDpi,selected.string,selected.density,
                    dotBitmap.getWidth(),dotBitmap.getHeight(),dots.getIntrinsicWidth(),dots.getIntrinsicHeight(),
                    context.getDrawable(R.drawable.call).getClass().getName());
            assertEquals(320,selected.density);
            assertEquals(48,dotBitmap.getWidth());
            assertEquals(48,dots.getIntrinsicWidth());
            ComposeDrawable overflow=new ComposeDrawable(dots,
                    context.getResources().getDrawable(R.drawable.mini_attach).mutate());
            overflow.setIconTranslate(-dp(6),dp(6.66f));
            var item=a.createMenu().addItem(2,overflow);
            overflow.addView(item.getIconView());
            item.setContentDescription("Дополнительные параметры");
        } else a.createMenu().addItem(2,R.drawable.ic_ab_other);
        ChatAvatarContainer avatar=new ChatAvatarContainer(context,null,false);
        avatar.setOccupyStatusBar(false);
        avatar.setGlassMode();
        avatar.setTitleColors(Theme.getColor(Theme.key_actionBarDefaultTitle),
                Theme.getColor(Theme.key_actionBarDefaultSubtitle));
        avatar.setTitle(name);
        avatar.setSubtitle("ПОСТАНОВКА");
        AvatarDrawable initials=new AvatarDrawable();
        initials.setInfo(0, MessagesController.getInstance(0).getUser(OTHER));
        avatar.getAvatarImageView().setImageDrawable(initials);
        a.setChatAvatarContainer(avatar);
        avatar.setActionBar(a);
        FrameLayout.LayoutParams placement=new FrameLayout.LayoutParams(-1,-1,Gravity.START|Gravity.TOP);
        placement.leftMargin=dp(52); placement.rightMargin=dp(96);
        a.addView(avatar,placement);
        a.setupGlass(factory,BlurredBackgroundProviderImpl.topPanelChatActivity(null));
        // No enter/exit animation required for a still. Seed original layout
        // width animation to the fully shown state rather than draw a custom pill.
        a.setForcedMenuWidth(dp(96));
        return a;
    }

    // These are the original Telegram pinned-panel views, positioned just as
    // ChatActivity.createPinnedMessageView lays out the simple text case.
    private static View pinnedPanel(Context ctx, BlurredBackgroundDrawableViewFactory factory,RecordingGiftInput giftInput) {
        boolean externalDemo=giftInput!=null&&giftInput.externalDemo;
        boolean apiFixture=giftInput!=null&&giftInput.apiFixtureDemo;
        ChatActivityTopPanelLayout top=new ChatActivityTopPanelLayout(ctx);
        top.setPadding(dp(7),dp(7),dp(7),dp(7));
        top.setBlurredBackground(factory.create(top)
                .setColorProvider(BlurredBackgroundProviderImpl.topPanelChatActivity(null))
                .setRadius(dp(18)).setPadding(dp(7)));
        FrameLayout pin=new FrameLayout(ctx);
        top.addView(pin,LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT,48));
        PinnedLineView line=new PinnedLineView(ctx,null);
        pin.addView(line,LayoutHelper.createFrame(3,48,Gravity.LEFT|Gravity.TOP,13,0,0,0));
        line.set(0,1,false);
        SimpleTextView title=new SimpleTextView(ctx);
        title.setTextSize(14);
        title.setTextColor(Theme.getColor(Theme.key_chat_topPanelTitle));
        title.setTypeface(AndroidUtilities.bold());
        title.setText(apiFixture?"ТЕСТ · API FIXTURE":externalDemo?"ПОСТАНОВКА · ДЕМО":"Закреплённое сообщение");
        pin.addView(title,LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT,18,Gravity.TOP|Gravity.LEFT,23,7.3f,44,0));
        SimpleTextView body=new SimpleTextView(ctx);
        body.setTextSize(14);
        body.setTextColor(Theme.getColor(Theme.key_chat_topPanelMessage));
        body.setText(apiFixture?"Не вызов Telegram API":externalDemo?"Не отправка и не владение":"Это демонстрация интерфейса");
        pin.addView(body,LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT,18,Gravity.TOP|Gravity.LEFT,23,25.3f,44,0));
        ImageView list=new ImageView(ctx);
        list.setImageResource(R.drawable.msg_pinnedlist);
        list.setColorFilter(Theme.getColor(Theme.key_chat_topPanelClose));
        list.setScaleType(ImageView.ScaleType.CENTER);
        pin.addView(list,LayoutHelper.createFrame(36,48,Gravity.RIGHT|Gravity.TOP,0,0,7,0));
        top.setViewVisible(pin,true,false);
        return top;
    }

    @Test
    public void nativeDarkGlassPreview() throws Exception {
        org.junit.Assume.assumeTrue(Boolean.getBoolean("renderer.glass")&&!Boolean.getBoolean("renderer.trueDensity"));
        renderDarkGlassPreview(false);
    }

    @Test
    @Config(qualifiers="ru-rRU-w360dp-h800dp-xhdpi")
    public void nativeXhdpiGlassPreview() throws Exception {
        org.junit.Assume.assumeTrue(Boolean.getBoolean("renderer.glass")&&Boolean.getBoolean("renderer.trueDensity"));
        renderDarkGlassPreview(true);
    }

    private void renderDarkGlassPreview(boolean trueDensity) throws Exception {
        final long setupStart=System.nanoTime();
        Context app=RuntimeEnvironment.getApplication();
        ApplicationLoader.applicationContext=app;
        ApplicationLoader.applicationHandler=new Handler(Looper.getMainLooper());
        UserConfig.selectedAccount=0;
        AndroidUtilities.checkDisplaySize(app,null);
        final int width=dp(360), height=dp(800);
        final int outputScale=trueDensity?1:2;
        System.out.printf(Locale.ROOT,"Renderer density: %.2f, display %s logical 360x800 physical %dx%d capture scale %d%n",
                AndroidUtilities.density,AndroidUtilities.displaySize,width,height,outputScale);
        assertEquals(trueDensity?720:360,width);
        assertEquals(trueDensity?1600:800,height);
        assertEquals(width,AndroidUtilities.displaySize.x);
        assertEquals(height,AndroidUtilities.displaySize.y);
        setupLocalStrings(app);
        loadHostMesh(); loadHostLottie();
        try(DeviceTypographyProfile typography=DeviceTypographyProfile.load(
                java.nio.file.Path.of(System.getProperty("renderer.projectRoot")),app)) {
        SharedConfig.compactMode=false;
        LiteMode.toggleFlag(LiteMode.FLAG_CHAT_BACKGROUND,true);
        LiteMode.toggleFlag(LiteMode.FLAG_CHAT_BLUR,true);
        LiteMode.toggleFlag(LiteMode.FLAG_LIQUID_GLASS,false); // bitmap frost, not actual GPU optical refraction
        Theme.ThemeInfo dark=Theme.getTheme("Dark Blue");
        assertNotNull("Built-in dark blue theme not loaded",dark);
        dark.setCurrentAccentId(Integer.getInteger("renderer.accent",9));
        Theme.applyTheme(dark,false,false);
        Theme.createCommonResources(app);
        Theme.createChatResources(app,false);
        assertTrue("Dark themed paints didn't load",Theme.getCurrentTheme().isDark());
        final long wallpaperStart=System.nanoTime();
        Theme.reloadWallpaper(false);
        Drawable wallpaper=Theme.getCachedWallpaper();
        assertNotNull("Dark wallpaper did not load",wallpaper);
        assertTrue("Dark wallpaper substituted with a flat color",wallpaper instanceof MotionBackgroundDrawable);
        MotionBackgroundDrawable motion=(MotionBackgroundDrawable)wallpaper;
        if (motion.getPatternBitmap()==null) {
            // The dark theme uses the same bundled SVG as createDefaultWallpaper.
            // If its cache-store raster is unavailable on the host, use the
            // upstream default fallback parser, not a substitute pattern.
            var accent=dark.getAccent(false);
            System.out.printf("Native theme accent: %s %f, display: %s%n",accent.patternSlug,accent.patternIntensity,AndroidUtilities.displaySize);
            assertEquals("Unexpected accent pattern","fqv01SQemVIBAAAApND8LDRUhRU",accent.patternSlug);
            // Android's SAX reader supplies localName. Desktop JAXP defaults
            // namespace-awareness off, yielding empty localName and no mask.
            // Invoke the same original SVGHandler with the Android parser mode.
            Class<?> type=Class.forName("org.telegram.messenger.SvgHelper$SVGHandler");
            var ctor=type.getDeclaredConstructor(int.class,int.class,Integer.class,boolean.class,
                    float.class,org.telegram.messenger.SvgHelper.ScaleMode.class);
            ctor.setAccessible(true);
            Object handler=ctor.newInstance(width,width,Color.BLACK,false,1f,
                    org.telegram.messenger.SvgHelper.ScaleMode.ByWidth);
            var sax=javax.xml.parsers.SAXParserFactory.newInstance();
            sax.setNamespaceAware(true);
            var reader=sax.newSAXParser().getXMLReader();
            reader.setContentHandler((org.xml.sax.ContentHandler)handler);
            // SvgHelper.doPath normally deliberately returns an empty Path
            // in Android tests. Permit the ordinary path parser on this one
            // thread only; offline app/network initialization remains intact.
            RASTERIZE_NATIVE_SVG.set(true);
            try(var source=app.getResources().openRawResource(R.raw.default_pattern)) {
                reader.parse(new org.xml.sax.InputSource(source));
            } finally { RASTERIZE_NATIVE_SVG.remove(); }
            Bitmap raster=((org.telegram.messenger.SvgHelper.SvgResult)handler).getBitmap();
            assertNotNull("Bundled pattern parser fallback failed",raster);
            int[] rasterPixels=new int[raster.getWidth()*raster.getHeight()];
            raster.getPixels(rasterPixels,0,raster.getWidth(),0,0,raster.getWidth(),raster.getHeight());
            long painted=java.util.Arrays.stream(rasterPixels).filter(p->Color.alpha(p)>0).count();
            System.out.printf("Native ARGB SVG raster painted=%d%n",painted);
            assertTrue("Original SVG parser produced an empty raster",painted>100);
            Bitmap mask=raster.extractAlpha();
            motion.setPatternBitmap(Math.round(accent.patternIntensity*100),mask);
            motion.setPatternColorFilter(motion.getPatternColor());
        }
        assertNotNull("Bundled pattern wasn't loaded", motion.getPatternBitmap());
        Bitmap actualMask=motion.getPatternBitmap();
        java.nio.ByteBuffer maskBytes=java.nio.ByteBuffer.allocate(actualMask.getByteCount());
        actualMask.copyPixelsToBuffer(maskBytes);
        long maskNonzero=0;
        for(byte v:maskBytes.array()) if(v!=0) maskNonzero++;
        System.out.printf("Native mask raster %dx%d %s nonzero=%d%n",actualMask.getWidth(),actualMask.getHeight(),actualMask.getConfig(),maskNonzero);
        assertTrue("Native pattern raster is empty",maskNonzero>100);
        assertTrue("Dark chat palette wasn't activated",
                AndroidUtilities.computePerceivedBrightness(Theme.getColor(Theme.key_chat_inBubble))<.5f);
        if (Boolean.getBoolean("studio.worker")) {
            assertTrue("A worker requires the recording profile", trueDensity && Boolean.getBoolean("renderer.recording"));
            org.telegram.messenger.LocaleController.is24HourFormat = true;
            org.telegram.messenger.LocaleController.getInstance().recreateFormatters();
            var worker = Robolectric.buildActivity(Activity.class).create().start().resume().visible();
            try {
                typography.applyTo(worker.get());
                ChatActivityCapture.serve(worker.get());
            } finally {
                worker.pause().stop().destroy();
            }
            return;
        }
        StudioPlan plan = StudioPlan.load();
        var controller = Robolectric.buildActivity(Activity.class).create();
        if (plan != null) controller.start().resume().visible();
        Activity ctx = controller.get();
        typography.applyTo(ctx);
        if (plan != null) {
            org.telegram.messenger.LocaleController.is24HourFormat = true;
            org.telegram.messenger.LocaleController.getInstance().recreateFormatters();
        }
        seedUser(plan == null ? "Саша" : plan.selfName, SELF, true);
        seedUser(plan == null ? "Мира" : plan.otherName, OTHER, false);
        if (plan != null) {
            assertTrue("A plan requires the recording profile", trueDensity && Boolean.getBoolean("renderer.recording"));
            try {
                ChatActivityCapture.render(ctx, plan, setupStart);
            } finally {
                controller.pause().stop().destroy();
            }
            return;
        }
        // Exact native wallpaper is rasterized once for the static glass capture.
        Bitmap backing=Bitmap.createBitmap(width,height,Bitmap.Config.ARGB_8888);
        wallpaper.setBounds(0,0,width,height);
        wallpaper.draw(new Canvas(backing));
        assertTrue("Wallpaper painted blank",Color.alpha(backing.getPixel(180,400))==255);
        if(!Boolean.getBoolean("renderer.recording"))png(backing,new File(System.getProperty("renderer.output"),"native-wallpaper.png"));
        Bitmap frost=backing.copy(Bitmap.Config.ARGB_8888,true);
        final long blurStart=System.nanoTime();
        HostBitmapEffects.stackBlurBitmap(frost,dp(36)); // upstream frost radius; CPU triangle transport, not GPU RenderEffect
        final long blurEnd=System.nanoTime();
        // Match ChatActivityFragmentView: wallpaper covers status/action bar.
        SizeNotifierFrameLayout scene=new SizeNotifierFrameLayout(ctx) {
            @Override protected boolean isActionBarVisible(){return false;}
            @Override protected boolean isStatusBarVisible(){return false;}
        };
        scene.setClipChildren(false);
        scene.setBackgroundImage(wallpaper,false);
        // Original glass drawable over a real blurred native wallpaper sample;
        // Android hardware RenderNode and the optical shader are not emulated.
        GlassSourceBitmap base=new GlassSourceBitmap();
        base.setBitmap(backing);base.setMatrix(new Matrix());
        GlassSourceBitmap blurred=new GlassSourceBitmap();
        blurred.setBitmap(frost);blurred.setMatrix(new Matrix());
        ViewPositionWatcher watcher=new ViewPositionWatcher(scene);
        BlurredBackgroundDrawableViewFactory factory=new BlurredBackgroundDrawableViewFactory(blurred,blurred,base);
        factory.setSourceRootView(watcher,scene);
        boolean record=Boolean.getBoolean("renderer.recording");
        java.nio.file.Path project=java.nio.file.Path.of(System.getProperty("renderer.projectRoot"));
        RecordingGiftInput imported=record?RecordingGiftInput.load(project,System.getProperty("renderer.recordingGift","")):null;
        ActionBar header=actualGlassHeader(ctx,"Мира",factory,trueDensity);
        FrameLayout.LayoutParams hp=new FrameLayout.LayoutParams(-1,dp(56),Gravity.TOP);
        hp.topMargin=dp(24);scene.addView(header,hp);
        FrameLayout.LayoutParams pp=new FrameLayout.LayoutParams(-1,dp(62),Gravity.TOP);
        pp.topMargin=dp(80);scene.addView(pinnedPanel(ctx,factory,imported),pp);
        LinearLayout messages=new LinearLayout(ctx);
        messages.setOrientation(LinearLayout.VERTICAL);
        KeyboardLayerInput keyboard=record?KeyboardLayerInput.load(project,System.getProperty("renderer.keyboardManifest",""),width,height,dp(24)):null;
        Scene spec=SCENES[5];
        if(imported!=null){
            Scene words=imported.collectible?SCENES[5]:SCENES[0];
            spec=new Scene(words.slug,words.name,words.opening,words.reply,words.thanks,imported.title,imported.center,imported.patternColor,imported.collectible);
            System.out.printf("V6 staged local gift import: %s (%s)%n",imported.title,imported.provenance);
        }
        if(keyboard!=null){
            boolean english="generic-en".equals(System.getProperty("renderer.keyboardManifest",""));
            String draft=keyboard.motion!=null?keyboard.motion.finalDraft:english?(spec.collectible?"My favorite!":"I'm looking!"):(spec.collectible?"Вот любимый!":"Уже смотрю!");
            spec=new Scene(spec.slug,spec.name,spec.opening,draft,spec.thanks,spec.object,spec.color,spec.accent,spec.collectible);
        }
        int burstCount=keyboard!=null&&keyboard.motion!=null?keyboard.motion.bursts.size():1;
        if(burstCount>1){
            String[] incoming={"Начнём демонстрацию?","Подготовила подарок для примера.","А это финальный вариант."};
            for(int i=0;i<burstCount;i++){
                messages.addView(bubble(ctx,incoming[i],false,2*i+1));
                messages.addView(bubble(ctx,keyboard.motion.bursts.get(i).text(),true,2*i+2));
            }
        }else{
            messages.addView(bubble(ctx,spec.opening,false,1));
            messages.addView(bubble(ctx,spec.reply,true,2));
        }
        var gift=gift(ctx,spec,burstCount>1?2*burstCount+1:5,imported);
        ImageReceiver liveGiftReceiver;
        if(spec.collectible){
            liveGiftReceiver=gift.starGiftLayout.imageReceiver;
            if(imported!=null)imported.bindPattern(gift.starGiftLayout);
        } else {
            Field field=ChatActionCell.class.getDeclaredField("imageReceiver");field.setAccessible(true);
            liveGiftReceiver=(ImageReceiver)field.get(gift);
        }
        if(!record)liveGiftReceiver.setImageBitmap(artwork(SCENES[5],18));
        messages.addView(gift);
        messages.addView(bubble(ctx,spec.thanks,false,burstCount>1?2*burstCount+2:4));
        FrameLayout.LayoutParams mp=new FrameLayout.LayoutParams(-1,-2,Gravity.BOTTOM);
        mp.bottomMargin=dp(84)+(keyboard==null?0:keyboard.delta);
        scene.addView(messages,mp);

        ChatInputViewsContainer input=new ChatInputViewsContainer(ctx);
        input.setClipChildren(false);
        input.setWindowInsetsProvider(new DemoInsets(keyboard==null?0:keyboard.openInset));
        var panelColor=new BlurredBackgroundColorProviderThemed(null,Theme.key_chat_messagePanelBackground);
        input.setInputIslandBubbleDrawable(factory.create(input,panelColor));
        input.setUnderKeyboardBackgroundDrawable(factory.create(input,panelColor));
        input.setInputBubbleHeight(dp(44));
        input.setInputBubbleOffsets(0,dp(46));
        var composer=new ChatActivityEnterView(ctx,scene,null,true);
        composer.shouldDrawBackground=false;
        composer.setMinimumHeight(dp(51));
        composer.setOverrideHint("Сообщение");
        FrameLayout island=input.getInputIslandBubbleContainer();
        island.setClipChildren(false);
        FrameLayout.LayoutParams cp=new FrameLayout.LayoutParams(-1,dp(51),Gravity.BOTTOM);
        cp.leftMargin=dp(7);cp.rightMargin=dp(7);
        island.addView(composer,cp);
        scene.addView(input,new FrameLayout.LayoutParams(-1,-1,Gravity.BOTTOM));
        input.checkInsets();
        primeLottie();
        final long layoutStart=System.nanoTime();
        scene.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),
                View.MeasureSpec.makeMeasureSpec(height,View.MeasureSpec.EXACTLY));
        scene.layout(0,0,width,height);
        watcher.onPreDraw();
        if(record){
            assertTrue("V6 requires true device density",trueDensity);
            assertEquals((float)dp(typography.messageFontSize),Theme.chat_msgTextPaint.getTextSize(),0.05f);
            typography.verifyNative();typography.verifyTelegramMessagePaint(Theme.chat_msgTextPaint);
            java.nio.file.Path asset=project.resolve("tlottie-experiment/.generated/v6-assets/06-moon.json");
            String json=imported==null?new String(java.nio.file.Files.readAllBytes(asset),java.nio.charset.StandardCharsets.UTF_8):imported.animationJson;
            if(imported!=null)imported.writeSourceVerification(java.nio.file.Path.of(System.getProperty("renderer.output")));
            KeyboardCaptureLayer keyboardLayer=keyboard==null?null:new KeyboardCaptureLayer(keyboard,input,composer,watcher,width,height,spec.reply);
            new StreamingNativeCapture(ctx,scene,messages,liveGiftReceiver,json,dp(142),height-dp(84)-(keyboard==null?0:keyboard.delta),
                    java.nio.file.Path.of(System.getProperty("renderer.output")),(System.nanoTime()-setupStart)/1e6,keyboardLayer).run();
            return;
        }
        final long drawStart=System.nanoTime();
        Bitmap bitmap=Bitmap.createBitmap(width*outputScale,height*outputScale,Bitmap.Config.ARGB_8888);
        Canvas capture=new Canvas(bitmap);
        if(outputScale!=1) capture.scale(outputScale,outputScale);
        scene.draw(capture);
        final long drawEnd=System.nanoTime();
        assertTrue(messages.getTop() >= dp(138));
        assertTrue(gift.getMeasuredHeight()>dp(110));
        assertEquals((float)dp(typography.messageFontSize),Theme.chat_msgTextPaint.getTextSize(),0.05f);
        typography.verifyNative();
        typography.verifyTelegramMessagePaint(Theme.chat_msgTextPaint);
        final long pngStart=System.nanoTime();
        png(bitmap,new File(System.getProperty("renderer.output"),trueDensity?"native-xhdpi-glass-preview.png":"native-dark-glass-preview.png"));
        final long pngEnd=System.nanoTime();
        System.out.printf(Locale.ROOT,
            "Glass timing ms: native setup %.2f wallpaper %.2f static frost %.2f view construction %.2f layout %.2f draw+allocation %.2f PNG %.2f total %.2f%n",
            (wallpaperStart-setupStart)/1e6,(blurStart-wallpaperStart)/1e6,(blurEnd-blurStart)/1e6,
            (layoutStart-blurEnd)/1e6,(drawStart-layoutStart)/1e6,(drawEnd-drawStart)/1e6,
            (pngEnd-pngStart)/1e6,(pngEnd-setupStart)/1e6);
        System.out.printf(Locale.ROOT,
            "Glass font properties: SharedConfig.fontSize=%d useSystemBoldFont=%s chat paint %.1fpx time paint %.1fpx bold asset=%s%n",
            SharedConfig.fontSize,SharedConfig.useSystemBoldFont,Theme.chat_msgTextPaint.getTextSize(),
            Theme.chat_timePaint.getTextSize(),AndroidUtilities.getTypeface(AndroidUtilities.TYPEFACE_ROBOTO_MEDIUM)!=null);
        int repeated=Integer.getInteger("renderer.benchmarkFrames",0);
        if(repeated>0){
            long total=0;double best=Double.POSITIVE_INFINITY,worst=0;
            for(int i=0;i<repeated;i++){
                long begin=System.nanoTime();
                Bitmap other=Bitmap.createBitmap(width*outputScale,height*outputScale,Bitmap.Config.ARGB_8888);
                Canvas c=new Canvas(other);if(outputScale!=1)c.scale(outputScale,outputScale);scene.draw(c);
                other.recycle();
                long dur=System.nanoTime()-begin;total+=dur;
                best=Math.min(best,dur/1e6);worst=Math.max(worst,dur/1e6);
            }
            System.out.printf(Locale.ROOT,"Glass repeated still draws (no relayout, no PNG, no encoding): n=%d average %.2f ms min %.2f ms max %.2f ms%n",repeated,total/1e6/repeated,best,worst);
        }
        }
    }

    /** Diagnostic only: a real framework high-contrast toggle and pixel
     * comparison. We do not paint manual strokes or claim native support
     * merely because an accessibility setting changed. */
    @Test
    @Config(qualifiers="ru-rRU-w360dp-h800dp-xhdpi")
    public void probeNativeHighContrastText() throws Exception {
        org.junit.Assume.assumeTrue(Boolean.getBoolean("renderer.highContrastProbe"));
        Context app=RuntimeEnvironment.getApplication();
        ApplicationLoader.applicationContext=app;
        ApplicationLoader.applicationHandler=new Handler(Looper.getMainLooper());
        AndroidUtilities.checkDisplaySize(app,null);
        Method set=android.graphics.HardwareRenderer.class.getDeclaredMethod("setHighContrastText",boolean.class);
        set.setAccessible(true);
        Bitmap warm=Bitmap.createBitmap(1,1,Bitmap.Config.ARGB_8888);
        warm.recycle();
        try {
            set.invoke(null,false);
            Bitmap plain=highContrastSoftwareProbe();
            set.invoke(null,true);
            Bitmap contrast=highContrastSoftwareProbe();
            int softwareDiff=diffProbe(plain,contrast);
            System.out.printf(Locale.ROOT,"Native accessibility contrast software bitmap changed pixels=%d%n",softwareDiff);
            png(plain,new File(System.getProperty("renderer.output"),"contrast-software-disabled.png"));
            png(contrast,new File(System.getProperty("renderer.output"),"contrast-software-enabled.png"));
            // Try real RenderNode recording/hardware bitmap separately. This
            // host can lack the required HWUI/GPU context; that is an honest
            // capability limitation, not permission to fake the outline.
            if(Boolean.getBoolean("renderer.probeRenderNode")) {
                try {
                    set.invoke(null,false);
                    Bitmap gpuOff=highContrastHardwareProbe();
                    set.invoke(null,true);
                    Bitmap gpuOn=highContrastHardwareProbe();
                    int hardwareDiff=diffProbe(gpuOff,gpuOn);
                    System.out.printf(Locale.ROOT,"Native accessibility contrast RenderNode bitmap changed pixels=%d%n",hardwareDiff);
                    png(gpuOff,new File(System.getProperty("renderer.output"),"contrast-hw-disabled.png"));
                    png(gpuOn,new File(System.getProperty("renderer.output"),"contrast-hw-enabled.png"));
                } catch(Throwable unsupported) {
                    System.out.printf("Native RenderNode capture unsupported: %s%n",unsupported);
                }
            }
        } finally {set.invoke(null,false);}
    }

    private static Bitmap highContrastSoftwareProbe() {
        Bitmap b=Bitmap.createBitmap(300,120,Bitmap.Config.ARGB_8888);
        Canvas c=new Canvas(b);
        drawContrastProbe(c);
        return b;
    }

    private static Bitmap highContrastHardwareProbe() throws Exception {
        android.graphics.RenderNode node=new android.graphics.RenderNode("Native accessibility probe");
        node.setPosition(0,0,300,120);
        var c=node.beginRecording();
        drawContrastProbe(c);
        node.endRecording();
        Method capture=android.graphics.HardwareRenderer.class.getDeclaredMethod("createHardwareBitmap",android.graphics.RenderNode.class,int.class,int.class);
        capture.setAccessible(true);
        Bitmap out=(Bitmap)capture.invoke(null,node,300,120);
        assertNotNull(out);
        return out.copy(Bitmap.Config.ARGB_8888,false);
    }

    private static void drawContrastProbe(Canvas c) {
        c.drawColor(0xff3a4b60);
        var p=new android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG);
        p.setTextSize(40f);p.setColor(Color.WHITE);
        c.drawText("ПОСТАНОВКА",8,72,p);
        try {
            Method m=Canvas.class.getDeclaredMethod("isHighContrastTextEnabled");
            m.setAccessible(true);
            System.out.printf("Canvas hardware=%s native contrast query=%s%n",c.isHardwareAccelerated(),m.invoke(c));
        } catch(Throwable unavailable) {
            System.out.printf("Native canvas contrast query unavailable: %s%n",unavailable);
        }
    }

    private static int diffProbe(Bitmap a,Bitmap b) {
        int n=a.getWidth()*a.getHeight(),count=0;
        int[] x=new int[n],y=new int[n];
        a.getPixels(x,0,a.getWidth(),0,0,a.getWidth(),a.getHeight());
        b.getPixels(y,0,b.getWidth(),0,0,b.getWidth(),b.getHeight());
        for(int i=0;i<n;i++)if(x[i]!=y[i])count++;
        return count;
    }
}
