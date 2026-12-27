package org.telegram.renderer;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.drawable.BitmapDrawable;
import org.json.JSONObject;
import org.telegram.ui.Components.RLottieNative;
import org.telegram.ui.Components.AnimatedEmojiDrawable;

import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.Set;

/** Verified local adapter between a rights-cleared GiftImporter output and V6.
 * The metadata and artwork never come from the Telegram network at runtime. */
public final class RecordingGiftInput {
    public final String title,displayTitle,modelName,patternName,backdropName,provenance,animationJson;
    public final boolean collectible,publicMirrorDemo,officialBotDemo,apiFixtureDemo,externalDemo;
    public final int catalogStars;
    public final int center,edge,patternColor,text;
    private final byte[] patternBytes;
    private final String patternFormat,animationSha,patternSha;
    private final org.json.JSONArray verifiedMethods;

    private RecordingGiftInput(JSONObject m,Path folder) throws Exception {
        if(m.getInt("schema")!=1||!m.getBoolean("demo_only")||!"STAGED DEMO — NOT AN ACTUAL TRANSACTION".equals(m.getString("display_label")))
            throw new IllegalArgumentException("Expected staged GiftImporter schema 1");
        provenance=m.getString("provenance");
        if(!Set.of("synthetic-fixture","telegram-readonly","user-licensed-local","public-third-party-mirror-private-demo","telegram-bot-api-readonly").contains(provenance))throw new IllegalArgumentException("Unsupported gift provenance");
        publicMirrorDemo="public-third-party-mirror-private-demo".equals(provenance);
        officialBotDemo="telegram-bot-api-readonly".equals(provenance);
        apiFixtureDemo="synthetic-fixture".equals(provenance)&&m.optBoolean("test_only",false);
        externalDemo=publicMirrorDemo||officialBotDemo||apiFixtureDemo;
        JSONObject evidence=m.optJSONObject("source_evidence");
        if(publicMirrorDemo){
            if(!m.getBoolean("private_demo_only")||m.getBoolean("commercial_rights_claimed")||evidence==null||evidence.length()<3||!evidence.getString("rights_caveat").contains("No rights claimed"))
                throw new IllegalArgumentException("Third-party mirror art is restricted to this explicit private staged technical demo");
        }
        if(officialBotDemo){
            if(m.optBoolean("test_only",false)||!m.getBoolean("private_demo_only")||m.getBoolean("commercial_rights_claimed")||evidence==null||
               !evidence.getBoolean("live_authenticated_api_used")||!evidence.getString("source").startsWith("official Telegram Bot API"))
                throw new IllegalArgumentException("Official Bot API art requires a verified live read-only acquisition and explicit private demo; test fixtures cannot claim live provenance");
        }
        if(apiFixtureDemo&&evidence!=null&&evidence.optBoolean("live_authenticated_api_used",false))
            throw new IllegalArgumentException("A test fixture cannot claim live authenticated API use");
        String type=m.getString("type");
        if(!Set.of("regular","collectible").contains(type))throw new IllegalArgumentException("Unsupported gift type");
        collectible=type.equals("collectible");title=m.getString("title");
        String reference = collectible && (publicMirrorDemo || officialBotDemo)
                ? evidence.optString("public_reference", "") : "";
        if (reference.matches("https://t[.]me/nft/[A-Za-z0-9_-]{1,96}-[1-9][0-9]{0,12}")) {
            String digits = reference.substring(reference.lastIndexOf('-') + 1);
            displayTitle = title + " #" + digits.replaceAll("(?<=\\d)(?=(\\d{3})+$)", " ");
        } else {
            displayTitle = title;
        }
        verifiedMethods=new org.json.JSONArray();
        if(officialBotDemo){
            org.json.JSONArray methods=evidence.getJSONArray("methods");
            java.util.HashSet<String> seen=new java.util.HashSet<>();
            for(int i=0;i<methods.length();i++){
                String method=methods.getString(i);
                if(!Set.of("getAvailableGifts","getUniqueGift","getFile").contains(method))throw new IllegalArgumentException("Unexpected API method outside read-only acquisition");
                if(seen.add(method))verifiedMethods.put(method);
            }
            if(!seen.contains("getFile")||!seen.contains(collectible?"getUniqueGift":"getAvailableGifts"))
                throw new IllegalArgumentException("Missing official Bot API catalog/download provenance");
        }
        catalogStars=collectible ? 0 : (publicMirrorDemo||officialBotDemo)
            ? evidence.getInt("catalog_stars") : m.optInt("stars",15);
        if((publicMirrorDemo||officialBotDemo)&&!collectible&&(catalogStars<1||catalogStars>100000))
            throw new IllegalArgumentException("Missing verified regular gift catalog price");
        if(publicMirrorDemo&&!collectible&&!evidence.getString("catalog_gift_id").matches("[0-9]{1,20}"))
            throw new IllegalArgumentException("Missing corroborated public mirror gift ID");
        if(title.isEmpty()||title.length()>160)throw new IllegalArgumentException("Invalid gift title");
        modelName=collectible?m.getString("model_name"):"";
        patternName=collectible?m.getString("pattern_name"):"";
        JSONObject colors=m.optJSONObject("backdrop");
        if(collectible&&colors==null)throw new IllegalArgumentException("Collectible backdrop metadata missing");
        backdropName=colors==null?"Демонстрационный":colors.optString("name","Демонстрационный");
        boolean protocolColors=publicMirrorDemo||officialBotDemo||apiFixtureDemo&&colors!=null&&colors.has("center_color");
        String patternKey=protocolColors&&colors!=null&&colors.has("symbol_color")?"symbol_color":protocolColors?"pattern_color":"pattern";
        center=rgb(colors,protocolColors?"center_color":"center",0x6344AD);edge=rgb(colors,protocolColors?"edge_color":"edge",0x312256);patternColor=rgb(colors,patternKey,0xDFE6FE);text=rgb(colors,protocolColors?"text_color":"text",0xffffff);
        if((publicMirrorDemo||officialBotDemo)&&collectible){
            JSONObject attrs=evidence.getJSONObject("verified_public_visual_attributes");
            if(!title.equals(attrs.getString("title"))||!modelName.equals(attrs.getString("model"))||!patternName.equals(attrs.getString("pattern"))||!backdropName.equals(attrs.getString("backdrop"))||
               publicMirrorDemo&&!evidence.getString("public_reference").startsWith("https://t.me/nft/")||
               !colors.has("center_color")||!colors.has("edge_color")||!colors.has(patternKey)||!colors.has("text_color"))
                throw new IllegalArgumentException("Incomplete verified collectible visual attribute evidence");
        }
        JSONObject animation=m.getJSONObject("animation");
        byte[] animationBytes=asset(folder,animation);
        if(publicMirrorDemo||officialBotDemo)verifyOriginalTgs(folder,animation,animationBytes,officialBotDemo);
        animationSha=animation.optString("catalog_asset_sha256",animation.getString("sha256"));
        animationJson=new String(animationBytes,StandardCharsets.UTF_8);
        JSONObject pattern=m.optJSONObject("pattern");
        if(collectible&&pattern==null)throw new IllegalArgumentException("Collectible pattern missing");
        patternBytes=pattern==null?null:asset(folder,pattern);
        patternFormat=pattern==null?"":pattern.getString("format");
        patternSha=pattern==null?"":pattern.optString("catalog_asset_sha256",pattern.getString("sha256"));
        if(pattern!=null&&!Set.of("lottie","bitmap").contains(patternFormat))throw new IllegalArgumentException("Unsupported pattern format");
        if((publicMirrorDemo||officialBotDemo)&&pattern!=null){
            if(!"lottie".equals(patternFormat))throw new IllegalArgumentException("Verified gift pattern must preserve original vector TGS");
            verifyOriginalTgs(folder,pattern,patternBytes,officialBotDemo);
        }
    }

    /** Verify exact original compressed TGS and decoded bytes. For official Bot API
     * media no actual token-bearing URL or file path is accepted or persisted. */
    private static void verifyOriginalTgs(Path folder,JSONObject meta,byte[] decoded,boolean officialBot) throws Exception {
        JSONObject original=meta.getJSONObject("source_tgs");
        String reference=meta.optString("catalog_asset_url","");
        boolean safeSource=officialBot?(reference.isEmpty()||"https://core.telegram.org/bots/api#getfile".equals(reference)):reference.startsWith("https://");
        if(!"lottie".equals(meta.getString("format"))||!safeSource||
           !original.getString("sha256").equals(meta.getString("catalog_asset_sha256"))||
           original.getLong("size")!=meta.getLong("catalog_asset_size")||original.getLong("size")>256*1024)
            throw new IllegalArgumentException("Original compressed TGS provenance mismatch");
        byte[] compressed=asset(folder,original);
        try(var in=new java.util.zip.GZIPInputStream(new java.io.ByteArrayInputStream(compressed));
            var out=new java.io.ByteArrayOutputStream()){
            byte[] buf=new byte[8192];int n;
            while((n=in.read(buf))!=-1){if(out.size()+n>4*1024*1024)throw new IllegalArgumentException("TGS decompression budget exceeded");out.write(buf,0,n);}
            if(!java.util.Arrays.equals(out.toByteArray(),decoded))throw new IllegalArgumentException("Decoded animation differs from the original TGS bytes");
        }
    }

    /** Safe source proof, never the upstream API response or bot token/file URL. */
    public void writeSourceVerification(Path output) throws Exception {
        Files.createDirectories(output);
        JSONObject v=new JSONObject().put("schema",1).put("type",collectible?"collectible":"regular")
            .put("title",title).put("provenance",provenance).put("demo_only",true)
            .put("live_authenticated_api_used",officialBotDemo).put("test_only",apiFixtureDemo)
            .put("methods",verifiedMethods).put("animation_source_sha256",animationSha);
        if(collectible)v.put("model",modelName).put("pattern",patternName).put("backdrop",backdropName).put("pattern_source_sha256",patternSha)
            .put("backdrop_colors",new JSONObject().put("center",center).put("edge",edge).put("pattern",patternColor).put("text",text)).put("real_serial_used",false);
        else if(catalogStars>0)v.put("catalog_stars",catalogStars);
        if(externalDemo)v.put("private_demo_only",true).put("commercial_rights_claimed",false).put("no_real_transfer",true);
        Files.write(output.resolve("gift-source-verification.json"),v.toString(2).getBytes(StandardCharsets.UTF_8));
    }

    private static int rgb(JSONObject o,String k,int fallback) throws Exception {
        int color=o==null?fallback:o.optInt(k,fallback);
        if(color<0||color>0xffffff)throw new IllegalArgumentException("Invalid RGB "+k);return color;
    }
    private static byte[] asset(Path folder,JSONObject o) throws Exception {
        String name=o.getString("path");
        if(!name.matches("[A-Za-z0-9][A-Za-z0-9_.-]+"))throw new IllegalArgumentException("Unsafe local asset path");
        Path candidate=folder.resolve(name);
        if(Files.isSymbolicLink(candidate)||!Files.isRegularFile(candidate)||!candidate.toRealPath().getParent().equals(folder))throw new IllegalArgumentException("Missing local asset");
        long n=o.getLong("size");if(n<1||n>4*1024*1024||Files.size(candidate)!=n)throw new IllegalArgumentException("Asset size mismatch");
        byte[] bytes=Files.readAllBytes(candidate);
        String actual=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
        if(!actual.equals(o.getString("sha256")))throw new IllegalArgumentException("Local asset checksum mismatch");
        return bytes;
    }

    public static RecordingGiftInput load(Path project,String file) throws Exception {
        if(file==null||file.isBlank())return null;
        Path candidate=project.resolve(file).normalize();
        if(!candidate.startsWith(project)||Files.isSymbolicLink(candidate)||!Files.isRegularFile(candidate)||Files.size(candidate)>64*1024)
            throw new IllegalArgumentException("Use a generated local gift manifest inside this renderer project");
        Path path=candidate.toRealPath();if(!path.startsWith(project.toRealPath()))throw new IllegalArgumentException("Gift manifest escaped project");
        return new RecordingGiftInput(new JSONObject(new String(Files.readAllBytes(path),StandardCharsets.UTF_8)),path.getParent());
    }

    /** The original StarGiftPatterns renderer owns all repeated placements,
     * color/tint, alpha and geometry. Supply just the local decoded pattern
     * bitmap to the original SwapAnimatedEmojiDrawable; no imitation pattern.
     * The static source is the native tlottie first frame when animated.
     */
    public void bindPattern(Object layout) throws Exception {
        if(!collectible||patternBytes==null)return;
        Bitmap bitmap;
        if(patternFormat.equals("lottie")){
            RLottieNative decoder=RLottieNative.createFromRawJson(new String(patternBytes,StandardCharsets.UTF_8));
            if(decoder==null)throw new IllegalStateException("Local pattern decoder unavailable");
            try {
                bitmap=Bitmap.createBitmap(128,128,Bitmap.Config.ARGB_8888);
                if(decoder.getFrame(0,bitmap,true)!=0)throw new IllegalStateException("Native pattern frame unavailable");
            } finally {decoder.recycle();}
        } else {
            bitmap=BitmapFactory.decodeByteArray(patternBytes,0,patternBytes.length);
            if(bitmap==null||bitmap.getWidth()>1024||bitmap.getHeight()>1024)throw new IllegalStateException("Invalid local pattern bitmap");
        }
        Field f=layout.getClass().getDeclaredField("emoji");f.setAccessible(true);
        AnimatedEmojiDrawable.SwapAnimatedEmojiDrawable emoji=(AnimatedEmojiDrawable.SwapAnimatedEmojiDrawable)f.get(layout);
        emoji.set(new BitmapDrawable(null,bitmap),false);
        System.out.println("V6 local collectible pattern bound to native StarGiftPatterns drawable");
    }
}
