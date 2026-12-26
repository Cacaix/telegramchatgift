package org.telegram.renderer;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.view.View;
import android.view.ViewPropertyAnimator;
import android.widget.LinearLayout;
import androidx.recyclerview.widget.RecyclerView;
import org.telegram.messenger.ImageReceiver;
import org.telegram.ui.Cells.ChatMessageCell;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.RLottieNative;
import org.telegram.ui.recyclerview.ChatListItemAnimator;

import java.io.File;
import java.io.OutputStream;
import java.lang.reflect.Field;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.TimeUnit;
import java.util.zip.CRC32;

/**
 * One persistent native scene. The native cells and original Telegram
 * chat animator remain alive. The fixture controls only staged event timing,
 * viewport anchoring and layer composition; it never runs the networked chat.
 */
public final class StreamingNativeCapture {
    private static final long DEFAULT_DURATION_MS=6000;
    private static final long[] DEFAULT_EVENT_MS={240,1100,2050,4400};
    private final StudioPlan plan;
    private final long[] eventMs;
    private final int giftRow,burstCount;
    private final long durationMs;
    private final int width,height,clipTop,bottom;
    private final View scene;
    private final KeyboardCaptureLayer keyboardLayer;
    private final LinearLayout messages;
    private final View[] rows;
    private final Bitmap[] cached;
    private final Canvas[] rowCanvas;
    private final Bitmap chrome,frame,giftArt;
    private final Canvas capture;
    private final Paint layerPaint=new Paint(Paint.FILTER_BITMAP_FLAG);
    private final ChatListItemAnimator animator;
    private final RLottieNative giftLottie;
    private final ByteBuffer raw;
    private final String rawFormat;
    private final Path output;
    private final int fps,totalFrames;
    private final String clock;
    private int active=-1,previousGiftFrame=-1,nativeSteps=0,nativeInteriorSamples=0;
    private final int[] nativeInteriorByEvent;
    private ValueAnimator activeAnimation;
    private float lastTranslation;
    private final List<String> eventTraces=new ArrayList<>();
    private long drawSum=0,copySum=0,pipeSum=0;
    private int cacheBuilds=0,giftRenders=0,transitionDraws=0;
    private final double sceneInitMs,cacheInitMs;

    public StreamingNativeCapture(Context ctx,View scene,LinearLayout messages,
            ImageReceiver giftReceiver,String giftJson,int clipTop,int bottom,Path output,double sceneInitMs,KeyboardCaptureLayer keyboardLayer) throws Exception {
        this(ctx,scene,messages,giftReceiver,giftJson,clipTop,bottom,output,sceneInitMs,keyboardLayer,null);
    }

    StreamingNativeCapture(Context ctx,View scene,LinearLayout messages,
            ImageReceiver giftReceiver,String giftJson,int clipTop,int bottom,Path output,
            double sceneInitMs,KeyboardCaptureLayer keyboardLayer,StudioPlan plan) throws Exception {
        this.plan = plan;
        this.sceneInitMs=sceneInitMs;this.keyboardLayer=keyboardLayer;
        this.scene=scene;this.messages=messages;this.clipTop=clipTop;this.bottom=bottom;this.output=output;
        width=scene.getWidth();height=scene.getHeight();
        if(width!=720||height!=1600) throw new IllegalStateException("V6 requires true xhdpi 720x1600");
        fps=plan==null ? Integer.getInteger("renderer.captureFps",30) : plan.fps;
        if(fps!=24&&fps!=30)throw new IllegalArgumentException("captureFps must be 24 or 30");
        FlorisBoardMotion motion=keyboardLayer==null?null:keyboardLayer.keyboard.motion;
        burstCount=motion==null?1:motion.bursts.size();
        giftRow=plan==null ? 2*burstCount : -1;
        if (plan != null) {
            eventMs = plan.rows.stream().mapToLong(StudioPlan.Row::at).toArray();
        } else if(motion==null){eventMs=DEFAULT_EVENT_MS.clone();}
        else{
            eventMs=new long[2*burstCount+2];
            for(int i=0;i<burstCount;i++){
                eventMs[2*i]=i==0?240:motion.sendAtMs(i-1)+400;
                eventMs[2*i+1]=motion.sendAtMs(i);
            }
            eventMs[giftRow]=eventMs[giftRow-1]+950;
            eventMs[giftRow+1]=eventMs[giftRow]+2350;
        }
        for(int i=1;i<eventMs.length;i++)if(eventMs[i]-eventMs[i-1]<250)
            throw new IllegalArgumentException("Staged message events must leave time for their original native animation");
        nativeInteriorByEvent=new int[eventMs.length];
        durationMs=plan==null ? Math.max(DEFAULT_DURATION_MS,eventMs[eventMs.length-1]+1600) : plan.durationMs;
        totalFrames=plan==null ? (int)Math.ceil(durationMs*fps/1000.0) : plan.frameCount;
        clock=System.getProperty("renderer.captureClock","deterministic");
        if(!clock.equals("deterministic")&&!clock.equals("realtime"))throw new IllegalArgumentException("captureClock must be deterministic or realtime");
        if(messages.getChildCount()!=eventMs.length)throw new IllegalStateException("Native staged message row count differs from actual typing-burst timeline");
        Files.createDirectories(output);
        final long start=System.nanoTime();
        // Static scene/chrome/wallpaper resource work is done only once, using
        // the very same original native views, not CSS or a screenshot clone.
        chrome=Bitmap.createBitmap(width,height,Bitmap.Config.ARGB_8888);
        messages.setVisibility(View.INVISIBLE);
        if(keyboardLayer!=null)keyboardLayer.input.setVisibility(View.INVISIBLE);
        scene.draw(new Canvas(chrome));
        messages.setVisibility(View.VISIBLE);
        if(keyboardLayer!=null){keyboardLayer.input.setVisibility(View.VISIBLE);keyboardLayer.refresh(0);}
        rows=new View[messages.getChildCount()];cached=new Bitmap[rows.length];rowCanvas=new Canvas[rows.length];
        if (plan != null) {
            giftArt=null;
            giftLottie=null;
        } else {
            giftLottie=RLottieNative.createFromRawJson(giftJson);
            if(giftLottie==null||giftLottie.getFrameCount()<2||giftLottie.getFps()<1)
                throw new IllegalStateException("Native gift Lottie decoder was not created");
            giftArt=Bitmap.createBitmap(256,256,Bitmap.Config.ARGB_8888);
            renderGiftSource(0);
            // Keep the receiver's native drawable attached to a mutable bitmap.
            // Every animation tick updates this same buffer; no PNGs, no rebind.
            giftReceiver.setAllowStartLottieAnimation(false);
            giftReceiver.setImageBitmap(giftArt);
        }
        for(int i=0;i<rows.length;i++){
            rows[i]=messages.getChildAt(i);
            if(motion!=null&&i<giftRow&&i%2==1){
                if(!(rows[i] instanceof ChatMessageCell)||!motion.bursts.get(i/2).text().equals(((ChatMessageCell)rows[i]).getMessageObject().messageOwner.message))
                    throw new IllegalStateException("Native staged outgoing bubble differs from original observed dispatcher payload");
            }
            if(rows[i].getWidth()!=width||rows[i].getHeight()<1)
                throw new IllegalStateException("Missing persistent row layout "+i+" "+rows[i].getWidth()+"x"+rows[i].getHeight());
            if (plan != null && rows[i].getHeight() > bottom - clipTop) {
                Files.write(output.resolve("layout-error.txt"),plan.rows.get(i).id().getBytes(StandardCharsets.UTF_8));
                throw new IllegalArgumentException("Planned row exceeds the visible area");
            }
            cached[i]=Bitmap.createBitmap(width,rows[i].getHeight(),Bitmap.Config.ARGB_8888);
            rowCanvas[i]=new Canvas(cached[i]);
            redrawRow(i);cacheBuilds++;
        }
        // The precise upstream bottom-enter method works on a native holder;
        // this detached native recycler supplies its animation lifecycle.
        // No real ChatActivity/account or RecyclerView adapter is required.
        animator=new ChatListItemAnimator(null,new RecyclerListView(ctx),null);
        animator.setShouldAnimateEnterFromBottom(true);
        frame=Bitmap.createBitmap(width,height,Bitmap.Config.ARGB_8888);
        if(frame.getRowBytes()!=width*4)throw new IllegalStateException("capture row stride differs from rawvideo format");
        capture=new Canvas(frame);
        raw=ByteBuffer.allocate(frame.getByteCount());
        rawFormat=detectRawPixelFormat();
        cacheInitMs=(System.nanoTime()-start)/1e6;
        if (plan != null) {
            if (!"bgra".equals(rawFormat)) throw new IllegalStateException("Plan requires BGRA");
            return;
        }
        System.out.printf(Locale.ROOT,"V6 prepared persistent scene in %.2fms: %dx%d, %d cached rows, source gift %d frames/%dfps, raw %s, native move duration %dms%n",
                cacheInitMs,width,height,rows.length,giftLottie.getFrameCount(),giftLottie.getFps(),rawFormat,animator.getMoveDuration());
    }

    private static String detectRawPixelFormat(){
        Bitmap b=Bitmap.createBitmap(1,1,Bitmap.Config.ARGB_8888);
        try {
            b.setPixel(0,0,0xff123456);
            ByteBuffer bb=ByteBuffer.allocate(b.getByteCount());b.copyPixelsToBuffer(bb);
            byte[] a=bb.array();
            if((a[0]&255)==0x12&&(a[1]&255)==0x34&&(a[2]&255)==0x56&&(a[3]&255)==255)return "rgba";
            if((a[0]&255)==0x56&&(a[1]&255)==0x34&&(a[2]&255)==0x12&&(a[3]&255)==255)return "bgra";
            throw new IllegalStateException("Unsupported native bitmap byte order "+Arrays.toString(a));
        } finally {b.recycle();}
    }

    private void renderGiftSource(int index){
        if(index==previousGiftFrame)return;
        int result=giftLottie.getFrame(index,giftArt,true);
        if(result!=index)throw new IllegalStateException("Native Lottie frame failed: "+result+" for "+index);
        previousGiftFrame=index;giftRenders++;
    }

    private void redrawRow(int i){
        cached[i].eraseColor(Color.TRANSPARENT);
        int save=rowCanvas[i].save();
        rows[i].draw(rowCanvas[i]);
        rowCanvas[i].restoreToCount(save);
    }

    /** Sample the actual Android animator created by the original Telegram
     * ChatListItemAnimator.animateAddImpl, rather than inventing its curve.
     * We seek ValueAnimator play time, not the global UI looper (which would
     * wake unrelated Telegram services in this detached offline harness).
     */
    private void beginEvent(int index) throws Exception {
        if(activeAnimation!=null){activeAnimation.end();activeAnimation=null;redrawRow(active);}
        active=index;
        View view=rows[index];
        if(view instanceof ChatMessageCell)
            ((ChatMessageCell)view).getTransitionParams().messageEntering=true;
        RecyclerView.ViewHolder holder=new RecyclerView.ViewHolder(view){};
        animator.animateAddImpl(holder,view.getHeight());
        ViewPropertyAnimator vpa=view.animate();
        Field f=ViewPropertyAnimator.class.getDeclaredField("mAnimatorMap");f.setAccessible(true);
        Map<?,?> map=(Map<?,?>)f.get(vpa);
        for(Object key:map.keySet()) if(key instanceof ValueAnimator) {
            if(activeAnimation!=null)throw new IllegalStateException("Unexpected duplicate native animation");
            activeAnimation=(ValueAnimator)key;
        }
        if(activeAnimation==null)throw new IllegalStateException("Native Telegram enter animator did not create an Android ValueAnimator");
        if(activeAnimation.getDuration()!=animator.getMoveDuration())throw new IllegalStateException("Native animation duration changed");
        activeAnimation.pause();activeAnimation.setCurrentPlayTime(0);
        if(Math.abs(view.getTranslationY()-view.getHeight())>1f)
            throw new IllegalStateException("Native incoming row initial translation incorrect "+view.getTranslationY());
        lastTranslation=view.getTranslationY();
        eventTraces.add(String.format(Locale.ROOT,"event %d height %d native duration %dms interpolator %s",index,view.getHeight(),activeAnimation.getDuration(),activeAnimation.getInterpolator().getClass().getName()));
        System.out.println("V6 "+eventTraces.get(eventTraces.size()-1));
    }

    private float sampleNative(long mediaMs) throws Exception {
        int desired=-1;
        for(int i=0;i<eventMs.length;i++)if(mediaMs>=eventMs[i])desired=i;
        while(active<desired)beginEvent(active+1);
        if(active<0)return 0f;
        if(activeAnimation==null)return 0f;
        long elapsed=mediaMs-eventMs[active];
        if(elapsed>=activeAnimation.getDuration()){
            activeAnimation.setCurrentPlayTime(activeAnimation.getDuration());activeAnimation.end();activeAnimation=null;
            if(Math.abs(rows[active].getTranslationY())>1f)throw new IllegalStateException("Native animation did not settle to zero");
            redrawRow(active);
            return 0f;
        }
        activeAnimation.setCurrentPlayTime(elapsed);nativeSteps++;
        float offset=rows[active].getTranslationY();
        if(offset<-.1f||offset>rows[active].getHeight()+1f)throw new IllegalStateException("Native translate out of bounds "+offset);
        if(offset>0.1f&&offset<rows[active].getHeight()-.1f){
            nativeInteriorSamples++;
            if(nativeInteriorByEvent[active]++==0){
                String trace=String.format(Locale.ROOT,"event %d native interior at %dms: translationY %.3fpx of %dpx",active,elapsed,offset,rows[active].getHeight());
                eventTraces.add(trace);System.out.println("V6 "+trace);
            }
        }
        if(offset>lastTranslation+1f)throw new IllegalStateException("Native incoming translation reversed unexpectedly");
        lastTranslation=offset;
        // The entering message still draws its actual transition parameters;
        // once settled the stable native bitmap is reused for every capture.
        redrawRow(active);transitionDraws++;
        return offset;
    }

    private void drawFrame(int n) throws Exception {
        long mediaMs=n*1000L/fps;
        if (plan != null && keyboardLayer != null) keyboardLayer.refresh(mediaMs);
        int before=active;
        float newTranslation=sampleNative(mediaMs);
        if (plan != null) {
            if (before != active) plan.entered(active,n,rows[active].getHeight());
        } else if(active>=giftRow){
            int giftFrame=(int)(((mediaMs-eventMs[giftRow])*giftLottie.getFps()/1000)%giftLottie.getFrameCount());
            if(giftFrame!=previousGiftFrame){renderGiftSource(giftFrame);redrawRow(giftRow);}
        }
        capture.drawBitmap(chrome,0,0,null);
        int saved=capture.save();capture.clipRect(0,clipTop,width,bottom);
        // Native new row rises from below the viewport; preceding stable cells
        // scroll by the exact offset sampled from the original native animator.
        int visibleHeight=0;for(int i=0;i<=active;i++)visibleHeight+=rows[i].getHeight();
        float top=bottom-visibleHeight+newTranslation;
        for(int i=0;i<=active;i++){
            if(top+rows[i].getHeight()>clipTop&&top<bottom) {
                StudioPlan.GiftTrack gift = plan == null ? null : plan.gifts.get(i);
                if (gift != null && gift.update(mediaMs-eventMs[i])) redrawRow(i);
                capture.drawBitmap(cached[i],0,top,layerPaint);
                if (gift != null && mediaMs >= eventMs[i]+250) {
                    gift.observe(frame,top,n,clipTop,bottom);
                }
            }
            top+=rows[i].getHeight();
        }
        capture.restoreToCount(saved);
        if(keyboardLayer!=null){
            if (plan == null) keyboardLayer.refresh(mediaMs);
            keyboardLayer.draw(capture,mediaMs);
        }
    }

    private void copyRaw(){raw.clear();frame.copyPixelsToBuffer(raw);if(raw.position()!=raw.capacity())throw new IllegalStateException("short native frame copy");}
    private static long now(){return System.nanoTime();}
    private static void sleepUntil(long deadline) throws InterruptedException {
        long remain=deadline-now();
        if(remain>0)TimeUnit.NANOSECONDS.sleep(remain);
    }
    private static double ms(long ns){return ns/1e6;}
    private static double percentile(long[] ns,int used,double p){
        long[] a=Arrays.copyOf(ns,used);Arrays.sort(a);return ms(a[Math.min(used-1,(int)Math.ceil(p*used)-1)]);
    }

    private void runPlanned() throws Exception {
        // Only pixel bytes use this descriptor. JUnit and the Android runtime log
        // independently. The coordinator owns the encoder and the pipe's read end.
        int fd = Integer.getInteger("studio.videoFd", -1);
        if (fd < 3) throw new IllegalArgumentException("Missing rawvideo channel");
        long start=now();
        try (OutputStream pipe=new java.io.FileOutputStream("/proc/self/fd/"+fd)) {
            for (int n=0;n<totalFrames;n++) {
                drawFrame(n);
                copyRaw();
                pipe.write(raw.array());
            }
        }
        long end=now();
        if (active != rows.length-1 || animator.getMoveDuration()!=250)
            throw new IllegalStateException("Not all rows were animated");
        for (int count : nativeInteriorByEvent) {
            if (count==0) throw new IllegalStateException("Missing native enter animation");
        }
        org.json.JSONObject gifts=new org.json.JSONObject();
        for (StudioPlan.GiftTrack g : plan.gifts.values()) gifts.put(g.id,g.samples);
        org.json.JSONArray drafts=new org.json.JSONArray();
        if (keyboardLayer!=null) {
            if (keyboardLayer.verifiedTrace.length()!=plan.drafts.size())
                throw new IllegalStateException("Missing native drafts");
            for (int i=0; i<plan.drafts.size(); i++) {
                StudioPlan.Draft d=plan.drafts.get(i);
                org.json.JSONObject o=keyboardLayer.verifiedTrace.getJSONObject(i);
                if (o.getLong("t_ms")!=d.at() || !o.getString("text").equals(d.text())
                        || o.getInt("cursor")!=d.text().length())
                    throw new IllegalStateException("Native field differs from planned draft");
                drafts.put(new org.json.JSONObject().put("atMs",d.at()).put("cursorUtf16",o.getInt("cursor")));
            }
        }
        org.json.JSONObject info=new org.json.JSONObject()
            .put("schema","native-observations.v1").put("planDigest",plan.hash)
            .put("frames",totalFrames).put("missed",0).put("events",plan.observed)
            .put("assets",plan.media).put("gifts",gifts).put("drafts",drafts)
            .put("initializationMs",Math.round(sceneInitMs+cacheInitMs)).put("captureMs",Math.round(ms(end-start)))
            .put("animator",animator.getClass().getSimpleName()).put("animatorMs",animator.getMoveDuration())
            .put("composer","ChatActivityEnterView").put("pixelFormat",rawFormat);
        Files.write(output.resolve("observations.json"),info.toString().getBytes(StandardCharsets.UTF_8));
        if (activeAnimation!=null) activeAnimation.end();
        for (StudioPlan.GiftTrack gift : plan.gifts.values()) gift.close();
        frame.recycle();chrome.recycle();for(Bitmap b:cached)b.recycle();
        if(keyboardLayer!=null)keyboardLayer.close();
    }

    public void run() throws Exception {
        if (plan != null) {
            runPlanned();
            return;
        }
        final Path video=output.resolve("native-recording.mp4"),error=output.resolve("ffmpeg.log");
        String ffmpeg=System.getProperty("renderer.ffmpeg","ffmpeg");
        List<String> command=List.of(ffmpeg,"-hide_banner","-loglevel","warning","-y","-f","rawvideo","-pixel_format",rawFormat,
                "-video_size",width+"x"+height,"-framerate",Integer.toString(fps),"-i","pipe:0","-an","-c:v","libx264","-preset","ultrafast","-crf","18",
                "-threads","2","-pix_fmt","yuv420p","-movflags","+faststart",video.toString());
        Process encoder=new ProcessBuilder(command).redirectError(error.toFile()).redirectOutput(output.resolve("ffmpeg-stdout.log").toFile()).start();
        final long period=1_000_000_000L/fps;
        long[] serviceTimes=new long[totalFrames];int rendered=0,duplicates=0,overBudget=0;
        HashSet<Long> hashes=new HashSet<>(),giftVisibleHashes=new HashSet<>();CRC32 crc=new CRC32();
        final long start=now();
        try(OutputStream pipe=encoder.getOutputStream()) {
            int next=0;
            while(next<totalFrames){
                int target=next;
                if(clock.equals("realtime")&&next>0){
                    sleepUntil(start+next*period);
                    target=Math.min(totalFrames-1,Math.max(next,(int)((now()-start)/period)));
                    // Constant-FPS recording: missed capture slots keep the
                    // previous real frame, not fabricated motion/speedup.
                    while(next<target){long b=now();pipe.write(raw.array());pipeSum+=now()-b;next++;duplicates++;}
                }
                long beginning=now();drawFrame(target);long afterDraw=now();drawSum+=afterDraw-beginning;
                copyRaw();long afterCopy=now();copySum+=afterCopy-afterDraw;
                crc.reset();crc.update(raw.array());hashes.add(crc.getValue());
                long mediaMs=target*1000L/fps;
                if(mediaMs>=eventMs[giftRow]+350&&mediaMs<eventMs[giftRow+1]-200)giftVisibleHashes.add(crc.getValue());
                long beforePipe=now();pipe.write(raw.array());long afterPipe=now();pipeSum+=afterPipe-beforePipe;
                long cost=afterPipe-beginning;serviceTimes[rendered++]=cost;if(cost>period)overBudget++;
                next=target+1;
            }
        } catch(Throwable failure){encoder.destroyForcibly();throw failure;}
        final long captured=now();
        if(!encoder.waitFor(90,TimeUnit.SECONDS)){encoder.destroyForcibly();throw new IllegalStateException("FFmpeg did not finish");}
        if(encoder.exitValue()!=0)throw new IllegalStateException("FFmpeg failed with status "+encoder.exitValue()+": "+new String(Files.readAllBytes(error),StandardCharsets.UTF_8));
        final long ended=now();
        if(rendered+duplicates!=totalFrames||hashes.size()<10||giftVisibleHashes.size()<5||active!=eventMs.length-1||giftRenders<10||nativeInteriorSamples<1)
            throw new IllegalStateException("Insufficient visible/native timeline movement; rendered="+rendered+" duplicate="+duplicates+" unique="+hashes.size()+" events="+(active+1)+" nativeInterior="+nativeInteriorSamples);
        if(clock.equals("deterministic"))for(int count:nativeInteriorByEvent)if(count==0)throw new IllegalStateException("A deterministic enter event omitted its native animation interior");
        double captureSeconds=(captured-start)/1e9;
        String json=String.format(Locale.ROOT,
            "{\n  \"clock\":\"%s\", \"width\":%d, \"height\":%d, \"fps\":%d, \"duration_s\":%.3f, \"gift_event_ms\":%d, \"last_event_ms\":%d,\n  \"frames_encoded\":%d, \"native_captures\":%d, \"missed_slots_duplicated\":%d, \"distinct_raw_crc32\":%d, \"gift_visible_distinct_raw_crc32\":%d,\n  \"scene_initialization_ms\":%.3f, \"cache_initialization_ms\":%.3f,\n  \"capture_wall_s\":%.4f, \"native_capture_fps_wall\":%.3f, \"encode_drain_ms\":%.3f,\n  \"service_p50_ms\":%.3f, \"service_p95_ms\":%.3f, \"over_frame_period\":%d,\n  \"mean_draw_ms\":%.3f, \"mean_copy_ms\":%.3f, \"total_pipe_ms\":%.3f,\n  \"native_enter_events\":%d, \"native_animator_duration_ms\":%d, \"native_timeline_samples\":%d, \"native_interior_samples\":%d, \"native_interior_by_event\":%s,\n  \"cached_initial_rows\":%d, \"gift_native_updates\":%d, \"enter_transition_redraws\":%d,\n  \"raw_pixel_format\":\"%s\", \"full_scene_png_staging\":false\n}\n",
            clock,width,height,fps,totalFrames/(double)fps,eventMs[giftRow],eventMs[giftRow+1],totalFrames,rendered,duplicates,hashes.size(),giftVisibleHashes.size(),sceneInitMs,cacheInitMs,captureSeconds,rendered/captureSeconds,ms(ended-captured),
            percentile(serviceTimes,rendered,.5),percentile(serviceTimes,rendered,.95),overBudget,ms(drawSum)/rendered,ms(copySum)/rendered,ms(pipeSum),
            active+1,animator.getMoveDuration(),nativeSteps,nativeInteriorSamples,Arrays.toString(nativeInteriorByEvent),cacheBuilds,giftRenders,transitionDraws,rawFormat);
        if(keyboardLayer!=null){
            if(keyboardLayer.maxDraftGraphemes<(keyboardLayer.keyboard.motion==null?2:1)||keyboardLayer.updates<3)throw new IllegalStateException("Native draft typing was not exercised");
            String keyboardJson=String.format(Locale.ROOT,",\n  \"keyboard_kind\":\"%s\", \"keyboard_provenance\":\"%s\",\n  \"keyboard_top_px\":%d, \"keyboard_inset_px\":%d, \"keyboard_draft_updates\":%d, \"keyboard_max_draft_graphemes\":%d\n}\n",keyboardLayer.keyboard.kind,keyboardLayer.keyboard.provenance,keyboardLayer.keyboard.top,keyboardLayer.keyboard.openInset,keyboardLayer.updates,keyboardLayer.maxDraftGraphemes);
                        json=json.substring(0,json.lastIndexOf('}')).trim()+keyboardJson;
            if(keyboardLayer.keyboard.motion!=null){
                FlorisBoardMotion original=keyboardLayer.keyboard.motion;
                if(original.distinctDrawn()<2)throw new IllegalStateException("Original keyboard render never showed a native key-state change");
                if(!keyboardLayer.verifiedValues.equals(original.expectedNativeDrafts()))
                    throw new IllegalStateException("Native composer did not exactly reproduce original dispatcher draft transitions and staged clears: "+keyboardLayer.verifiedValues);
                long[] sends=new long[burstCount];for(int i=0;i<burstCount;i++)sends[i]=original.sendAtMs(i);
                Files.write(output.resolve("native-draft-trace.json"),keyboardLayer.verifiedTrace.toString(2).getBytes(StandardCharsets.UTF_8));
                String nativeMotion=String.format(Locale.ROOT,",\n  \"florisboard_release\":\"%s\", \"florisboard_commit\":\"%s\",\n  \"florisboard_original_frames\":%d, \"florisboard_distinct_frames\":%d, \"florisboard_distinct_drawn\":%d, \"florisboard_observed_draft_changes\":%d, \"florisboard_typing_bursts\":%d, \"florisboard_send_times_ms\":%s, \"florisboard_original_smartbar\":%s, \"native_composer_dispatch_trace_verified\":true\n}\n",original.release,original.sourceCommit,original.frameCount,original.distinctFrames,original.distinctDrawn(),original.draftChanges,burstCount,Arrays.toString(sends),original.includesOriginalSmartbar);
                json=json.substring(0,json.lastIndexOf('}')).trim()+nativeMotion;
            }
        }
        Files.write(output.resolve("capture-metrics.json"),json.getBytes(StandardCharsets.UTF_8));
        Files.write(output.resolve("native-events.txt"),(String.join("\n",eventTraces)+"\n").getBytes(StandardCharsets.UTF_8));
        System.out.println("V6 capture metrics:\n"+json);
        if(activeAnimation!=null)activeAnimation.end();
        giftLottie.recycle();
        frame.recycle();chrome.recycle();for(Bitmap b:cached)b.recycle();
        if(keyboardLayer!=null)keyboardLayer.close();
        // The gift receiver still owns giftArt until the test scene is discarded.
    }
}
