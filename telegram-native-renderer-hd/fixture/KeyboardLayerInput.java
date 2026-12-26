package org.telegram.renderer;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.Set;

/** A verified keyboard-only visual layer beside, never inside, the actual
 * Telegram composer. No Gboard binary, input engine, account or screenshots
 * are fetched by the renderer. The supplied generic demo is not Gboard. */
public final class KeyboardLayerInput {
    public final Bitmap bitmap;
    public final FlorisBoardMotion motion;
    public final String kind,provenance;
    public final int scaledHeight,openInset,top,delta,navPx;
    private final int viewportWidth,viewportHeight;
    private final boolean includedNav;
    private final Paint paint=new Paint(Paint.FILTER_BITMAP_FLAG);
    private final Rect rect;

    private KeyboardLayerInput(JSONObject m,Path folder,int width,int height,int closedNav) throws Exception {
        motion=null;
        if(!"telegram-demo-ime/v1".equals(m.getString("schema"))||!m.getBoolean("demo_only")||!m.getBoolean("static_layer")||!"STAGED DEMO — STATIC KEYBOARD LAYER".equals(m.getString("label")))
            throw new IllegalArgumentException("Expected explicit staged keyboard-only manifest");
        kind=m.getString("kind");provenance=m.getString("provenance");
        if(!Set.of("generic-static","gboard-static-crop").contains(kind)||
           !(kind.equals("generic-static")&&provenance.equals("synthetic-demo")||kind.equals("gboard-static-crop")&&provenance.equals("user-authorized-keyboard-crop")))
            throw new IllegalArgumentException("Keyboard kind/provenance mismatch");
        JSONObject a=m.getJSONObject("asset");
        if(!"image/png".equals(a.getString("mime")))throw new IllegalArgumentException("Keyboard layer must use PNG");
        String name=a.getString("path");
        if(!name.matches("keyboard-[0-9a-f]{64}\\.png"))throw new IllegalArgumentException("Unsafe keyboard asset path");
        Path p=folder.resolve(name);
        if(Files.isSymbolicLink(p)||!Files.isRegularFile(p)||!p.toRealPath().getParent().equals(folder))throw new IllegalArgumentException("Keyboard asset missing or escaped local folder");
        long n=a.getLong("size");if(n<1||n>8*1024*1024||Files.size(p)!=n)throw new IllegalArgumentException("Invalid keyboard asset size");
        byte[] bytes=Files.readAllBytes(p);
        String digest=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
        if(!digest.equals(a.getString("sha256"))||!name.equals("keyboard-"+digest+".png"))throw new IllegalArgumentException("Keyboard asset SHA-256 mismatch");
        BitmapFactory.Options bounds=new BitmapFactory.Options();bounds.inJustDecodeBounds=true;BitmapFactory.decodeByteArray(bytes,0,bytes.length,bounds);
        if(bounds.outWidth!=a.getInt("width_px")||bounds.outHeight!=a.getInt("height_px")||bounds.outWidth<300||bounds.outWidth>2048||bounds.outHeight<120||bounds.outHeight>2048)
            throw new IllegalArgumentException("Invalid keyboard crop dimensions");
        bitmap=BitmapFactory.decodeByteArray(bytes,0,bytes.length);
        if(bitmap==null)throw new IllegalArgumentException("Keyboard PNG decode failed");
        // Force opaque keyboard-only layer: transparent pixels could leave
        // private/incorrect background visible. No reinterpretation of keys.
        int[] pixels=new int[bitmap.getWidth()*bitmap.getHeight()];bitmap.getPixels(pixels,0,bitmap.getWidth(),0,0,bitmap.getWidth(),bitmap.getHeight());
        for(int pixel:pixels)if((pixel>>>24)!=255)throw new IllegalArgumentException("Keyboard asset must be opaque");
        JSONObject nav=m.getJSONObject("navigation");includedNav=nav.getBoolean("included_in_crop");
        int referenceNav=nav.getInt("reference_bottom_px");
        if(referenceNav<0||referenceNav>=bitmap.getHeight()||closedNav<0)throw new IllegalArgumentException("Invalid navigation inset");
        viewportWidth=width;viewportHeight=height;navPx=closedNav;
        scaledHeight=Math.round((float)bitmap.getHeight()*width/bitmap.getWidth());
        openInset=includedNav?Math.max(closedNav,scaledHeight):scaledHeight+closedNav;
        if(openInset<=closedNav||openInset>height*.55f)throw new IllegalArgumentException("Keyboard inset outside safe viewport range");
        top=height-openInset;delta=openInset-closedNav;
        rect=new Rect(0,top,width,top+scaledHeight);
        System.out.printf("V7 keyboard layer %s (%s) %dx%d scaled=%dpx, top=%d, inset=%d, delta=%d, navIncluded=%s%n",kind,provenance,bitmap.getWidth(),bitmap.getHeight(),scaledHeight,top,openInset,delta,includedNav);
    }

    private KeyboardLayerInput(FlorisBoardMotion motion,int width,int height,int closedNav) {
        this.motion=motion;kind="florisboard-original-ui";provenance=motion.provenance;bitmap=motion.first();
        viewportWidth=width;viewportHeight=height;navPx=closedNav;includedNav=motion.includesNav;
        scaledHeight=Math.round((float)motion.height*width/motion.width);
        openInset=includedNav?Math.max(closedNav,scaledHeight):scaledHeight+closedNav;
        if(openInset<=closedNav||openInset>height*.55f)throw new IllegalArgumentException("Motion keyboard inset outside safe viewport range");
        top=height-openInset;delta=openInset-closedNav;rect=new Rect(0,top,width,top+scaledHeight);
        System.out.printf("Original FlorisBoard keyboard geometry: top=%d, inset=%d, scaling=%dpx%n",top,openInset,scaledHeight);
    }

    public long sendAtMs(){return motion==null?1100L:motion.sendAtMs(motion.bursts.size()-1);}
    public String draftAt(long mediaMs){
        if(motion==null)return null;
        return motion.draftAt(Math.max(0,mediaMs-400L));
    }

    public static KeyboardLayerInput load(Path project,String selected,int width,int height,int closedNav) throws Exception {
        if(selected==null||selected.isBlank())return null;
        if(selected.equals("generic"))selected="profiles/keyboard-generic/keyboard.json";
        if(selected.equals("generic-en"))selected="profiles/keyboard-generic-en/keyboard.json";
        Path p=project.resolve(selected).normalize();
        if(!p.startsWith(project)||Files.isSymbolicLink(p)||!Files.isRegularFile(p)||Files.size(p)>256*1024||!p.toRealPath().startsWith(project.toRealPath()))
            throw new IllegalArgumentException("Supply a verified local keyboard-only manifest inside this renderer project");
        Path file=p.toRealPath();
        JSONObject manifest=new JSONObject(new String(Files.readAllBytes(file),StandardCharsets.UTF_8));
        if("telegram-demo-ime-motion/v1".equals(manifest.optString("schema")))
            return new KeyboardLayerInput(new FlorisBoardMotion(manifest,file.getParent()),width,height,closedNav);
        return new KeyboardLayerInput(manifest,file.getParent(),width,height,closedNav);
    }

    public void draw(Canvas canvas,long mediaMs){
        draw(canvas,mediaMs,400L);
    }

    public void draw(Canvas canvas,long mediaMs,long offset){
        Bitmap active=motion==null?bitmap:motion.frameAt(Math.max(0,Math.min(mediaMs-offset,motion.durationMs)));
        canvas.drawBitmap(active,null,rect,paint);
        if(!includedNav){
            // For a crop without a nav bar, preserve only a neutral sampled
            // strip; never invent real OS navigation buttons or Gboard UI.
            paint.setColor(active.getPixel(active.getWidth()/2,active.getHeight()-1));
            canvas.drawRect(0,rect.bottom,viewportWidth,viewportHeight,paint);
        }
    }
    public void close(){if(motion!=null)motion.close();else bitmap.recycle();}
}
