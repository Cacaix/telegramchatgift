package org.telegram.renderer;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import org.json.JSONArray;
import org.json.JSONObject;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.List;


/** A content-addressed sequence of genuinely captured/rendered original
 * FlorisBoard keyboard pixels and the corresponding observed local draft
 * text events. This transport never manufactures keyboard states, labels,
 * touch highlight, popup or key geometry. It is not the IME service. */
public final class FlorisBoardMotion {
    public static final String COMMIT="2e82060251897226c0739b9f52d1d051b02305fb";
    public final String provenance,release,sourceCommit,runtime;
    public final int width,height,durationMs;
    public final boolean includesNav;
    public final int referenceNav;
    public final String finalDraft;
    public final int draftChanges;
    public final boolean includesOriginalSmartbar;
    public record Burst(int startMs,int sendMs,String text,List<Draft> events){}
    public final List<Burst> bursts=new ArrayList<>();
    private record Frame(int time,String sha,Bitmap bitmap){}
    public record Draft(int time,String value){}
    private final List<Frame> frames=new ArrayList<>();
    private final List<Draft> drafts=new ArrayList<>();
    private final HashMap<String,Bitmap> bitmaps=new HashMap<>();
    private final HashSet<String> drawn=new HashSet<>();
    public final int frameCount,distinctFrames;

    public FlorisBoardMotion(JSONObject m,Path folder) throws Exception {
        if(!"telegram-demo-ime-motion/v1".equals(m.getString("schema"))||!m.getBoolean("demo_only")||m.getBoolean("static_layer")||!"STAGED DEMO — ORIGINAL FLORISBOARD CAPTURE".equals(m.getString("label")))
            throw new IllegalArgumentException("Expected explicit staged original FlorisBoard motion manifest");
        if(!"florisboard-original-ui".equals(m.getString("kind")))throw new IllegalArgumentException("Unexpected keyboard kind");
        provenance=m.getString("provenance");
        if(!"florisboard-original-compose".equals(provenance))throw new IllegalArgumentException("Only original host Compose rendering is supported");
        if(!m.getBoolean("actual_dispatcher_event_trace")||!m.getString("capture_evidence_sha256").matches("[0-9a-f]{64}"))
            throw new IllegalArgumentException("Verified original host event trace and evidence hash required");
        JSONObject source=m.getJSONObject("source");
        release=source.getString("release");sourceCommit=source.getString("commit");runtime=source.getString("runtime");
        if(!"v0.5.2".equals(release)||!COMMIT.equals(sourceCommit)||!"Apache-2.0".equals(source.getString("license")))
            throw new IllegalArgumentException("FlorisBoard source/release pin mismatch");
        includesOriginalSmartbar=m.optBoolean("includes_original_smartbar",false);
        durationMs=m.getInt("duration_ms");width=m.getInt("width_px");height=m.getInt("height_px");
        if(durationMs<200||durationMs>10000||width<300||width>2048||height<100||height>2048)throw new IllegalArgumentException("Invalid keyboard motion size/duration");
        JSONObject nav=m.getJSONObject("navigation");includesNav=nav.getBoolean("included_in_crop");referenceNav=nav.getInt("reference_bottom_px");
        if(referenceNav<0||referenceNav>=height)throw new IllegalArgumentException("Invalid native keyboard navigation crop");
        JSONArray assets=m.getJSONArray("frames");
        if(assets.length()<2||assets.length()>600)throw new IllegalArgumentException("Need genuine distinct keyboard capture frames");
        long memory=0;int last=-1;
        for(int i=0;i<assets.length();i++){
            JSONObject a=assets.getJSONObject(i);int time=a.getInt("t_ms");
            if(time<0||time<=last||time>durationMs||(i==0&&time!=0))throw new IllegalArgumentException("Invalid keyboard frame timestamps");
            String hash=a.getString("sha256");String path=a.getString("path");
            if(!hash.matches("[0-9a-f]{64}")||!path.equals("frames/"+hash+".png"))throw new IllegalArgumentException("Invalid keyboard frame content address");
            Bitmap bitmap=bitmaps.get(hash);
            if(bitmap==null){
                Path dir=folder.resolve("frames");Path f=dir.resolve(hash+".png");
                if(Files.isSymbolicLink(dir)||Files.isSymbolicLink(f)||!Files.isRegularFile(f)||!f.toRealPath().getParent().equals(dir.toRealPath())||!dir.toRealPath().getParent().equals(folder))throw new IllegalArgumentException("Keyboard frame escaped the verified local cache");
                long size=a.getLong("size");if(size<1||size>8*1024*1024||Files.size(f)!=size)throw new IllegalArgumentException("Invalid keyboard frame file size");
                byte[] bytes=Files.readAllBytes(f);String actual=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
                if(!actual.equals(hash))throw new IllegalArgumentException("Keyboard frame content hash mismatch");
                BitmapFactory.Options bounds=new BitmapFactory.Options();bounds.inJustDecodeBounds=true;BitmapFactory.decodeByteArray(bytes,0,bytes.length,bounds);
                if(bounds.outWidth!=width||bounds.outHeight!=height)throw new IllegalArgumentException("Keyboard frame geometry changed");
                memory+=(long)width*height*4;
                if(memory>256L*1024*1024)throw new IllegalArgumentException("Native keyboard cache exceeds 256 MiB");
                bitmap=BitmapFactory.decodeByteArray(bytes,0,bytes.length);
                if(bitmap==null)throw new IllegalStateException("Keyboard native frame decode failed");
                int[] rgba=new int[width*height];bitmap.getPixels(rgba,0,width,0,0,width,height);
                for(int pixel:rgba)if((pixel>>>24)!=255)throw new IllegalArgumentException("Original keyboard PNG must be opaque");
                bitmaps.put(hash,bitmap);
            }
            frames.add(new Frame(time,hash,bitmap));last=time;
        }
        frameCount=frames.size();distinctFrames=bitmaps.size();
        if(distinctFrames<2)throw new IllegalArgumentException("Original keyboard motion requires more than a static image");
        JSONArray trace=m.getJSONArray("draft_events");
        if(trace.length()<2||trace.length()>60)throw new IllegalArgumentException("Actual local input trace required");
        last=-1;String value="";
        for(int i=0;i<trace.length();i++){
            JSONObject d=trace.getJSONObject(i);int time=d.getInt("t_ms");value=d.getString("text");
            if(time<0||time<=last||time>durationMs||(i==0&&(time!=0||!value.isEmpty()))||value.length()>80||value.codePoints().anyMatch(Character::isISOControl))throw new IllegalArgumentException("Invalid keyboard draft trace");
            drafts.add(new Draft(time,value));last=time;
        }
        finalDraft=value;
        if(finalDraft.isEmpty())throw new IllegalArgumentException("Captured keyboard trace must result in a visible staged draft");
        JSONArray groups=m.optJSONArray("bursts");
        if(groups==null){
            bursts.add(new Burst(0,durationMs+300,finalDraft,List.copyOf(drafts)));
            draftChanges=drafts.size()-1;
        }else{
            if(groups.length()<2||groups.length()>3)throw new IllegalArgumentException("Expected 2–3 observed original typing bursts");
            int prevSend=-600,count=0;List<Draft> flattened=new ArrayList<>();HashSet<String> phrases=new HashSet<>();
            for(int i=0;i<groups.length();i++){
                JSONObject group=groups.getJSONObject(i);
                int start=group.getInt("start_ms"),send=group.getInt("send_ms");String phrase=group.getString("text");
                if(start<0||start<prevSend+600||(i==0&&start!=0)||send<=start||send>durationMs||phrase.isEmpty()||!phrases.add(phrase))
                    throw new IllegalArgumentException("Invalid staged multi-burst boundaries");
                JSONArray actual=group.getJSONArray("draft_events");
                if(actual.length()<2||actual.length()>40)throw new IllegalArgumentException("Invalid observed original dispatcher burst");
                List<Draft> groupDrafts=new ArrayList<>();int lastTime=-1;String lastText="";
                for(int j=0;j<actual.length();j++){
                    JSONObject d=actual.getJSONObject(j);int t=d.getInt("t_ms");String text=d.getString("text");
                    if(j==0){if(t!=start||!text.isEmpty())throw new IllegalArgumentException("Original burst must begin empty");}
                    else if(t<=lastTime||t>send-250||!text.startsWith(lastText)||text.length()<=lastText.length())
                        throw new IllegalArgumentException("Burst text did not follow original observed dispatcher transitions");
                    groupDrafts.add(new Draft(t,text));lastTime=t;lastText=text;
                }
                if(!lastText.equals(phrase))throw new IllegalArgumentException("Staged outgoing text differs from original dispatcher burst");
                flattened.addAll(groupDrafts);bursts.add(new Burst(start,send,phrase,List.copyOf(groupDrafts)));count+=groupDrafts.size()-1;prevSend=send;
            }
            if(!flattened.equals(drafts))throw new IllegalArgumentException("Global original dispatcher trace differs from individual bursts");
            draftChanges=count;
        }
        System.out.printf("Original FlorisBoard %s keyboard cache: %dx%d, %d frames / %d distinct, %dms, %d observed draft changes (%s)%n",release,width,height,frameCount,distinctFrames,durationMs,draftChanges,provenance);
    }

    public Bitmap first(){return frames.get(0).bitmap;}
    public Bitmap frameAt(long t){Frame f=frames.get(0);for(Frame item:frames){if(item.time>t)break;f=item;}drawn.add(f.sha);return f.bitmap;}
    public String draftAt(long t){
        for(Burst burst:bursts){
            if(t<burst.startMs)return "";
            if(t>=burst.sendMs)continue;
            Draft selected=burst.events.get(0);
            for(Draft d:burst.events){if(d.time>t)break;selected=d;}
            return selected.value;
        }
        return "";
    }
    public long sendAtMs(int i){return 400L+bursts.get(i).sendMs;}
    public List<String> expectedNativeDrafts(){
        List<String> result=new ArrayList<>();result.add("");
        for(Burst b:bursts){for(Draft d:b.events)if(!d.value.isEmpty())result.add(d.value);result.add("");}
        return result;
    }
    public int distinctDrawn(){return drawn.size();}
    public void close(){for(Bitmap b:bitmaps.values())b.recycle();}
}
