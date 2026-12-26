package org.telegram.renderer;

import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.view.View;
import org.telegram.ui.Components.ChatActivityEnterView;
import org.telegram.ui.Components.chat.ChatInputViewsContainer;
import org.telegram.ui.Components.chat.ViewPositionWatcher;

import android.icu.text.BreakIterator;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/** Captures the actual native Telegram composer while a staged draft is
 * typed. The keyboard is an external static, verified visual layer; it does
 * not produce or receive keyboard events or take over a real app. */
public final class KeyboardCaptureLayer {
    public final KeyboardLayerInput keyboard;
    public final ChatInputViewsContainer input;
    private final ChatActivityEnterView composer;
    private final ViewPositionWatcher watcher;
    private final Bitmap nativeInput;
    private final Canvas inputCanvas;
    private final int width,height;
    private final String fullDraft;
    private StudioPlan plan;
    private int nextDraft;

    KeyboardCaptureLayer(KeyboardLayerInput keyboard, ChatInputViewsContainer input,
            ChatActivityEnterView composer, ViewPositionWatcher watcher, int width, int height, StudioPlan plan) {
        this(keyboard,input,composer,watcher,width,height,plan.drafts.get(1).text());
        this.plan = plan;
    }
    private final List<Integer> boundaries=new ArrayList<>();
    private String previous=null;
    public int updates=0,maxDraftGraphemes=0;
    public final List<String> verifiedValues=new ArrayList<>();
    public final org.json.JSONArray verifiedTrace=new org.json.JSONArray();

    public KeyboardCaptureLayer(KeyboardLayerInput keyboard,ChatInputViewsContainer input,
            ChatActivityEnterView composer,ViewPositionWatcher watcher,int width,int height,String draft){
        this.keyboard=keyboard;this.input=input;this.composer=composer;this.watcher=watcher;this.width=width;this.height=height;
        fullDraft=draft;
        // The real composer expects its containing Activity delegate even
        // for its local attach/mic visibility notifications. Keep those UI
        // callbacks inert in this staged mode and fail any production action.
        composer.setDelegate(new ChatActivityEnterView.ChatActivityEnterViewDelegate(){
            private void noAction(){throw new IllegalStateException("No real composer action in staged keyboard mode");}
            @Override public void onMessageSend(CharSequence m,boolean n,int d,int r,long p){noAction();}
            @Override public void needSendTyping(){noAction();}
            @Override public void onTextChanged(CharSequence t,boolean b,boolean d){}
            @Override public void onTextSelectionChanged(int s,int e){}
            @Override public void onTextSpansChanged(CharSequence t){}
            @Override public void onAttachButtonHidden(){}
            @Override public void onAttachButtonShow(){}
            @Override public void onWindowSizeChanged(int s){}
            @Override public void onStickersTab(boolean opened){}
            @Override public void onMessageEditEnd(boolean loading){}
            @Override public void didPressAttachButton(){noAction();}
            @Override public void needStartRecordVideo(int s,boolean n,int d,int r,int t,long e,long stars){noAction();}
            @Override public void toggleVideoRecordingPause(){noAction();}
            @Override public boolean isVideoRecordingPaused(){return false;}
            @Override public void needChangeVideoPreviewState(int s,float p){}
            @Override public void onSwitchRecordMode(boolean v){}
            @Override public void onPreAudioVideoRecord(){noAction();}
            @Override public void needStartRecordAudio(int s){noAction();}
            @Override public void needShowMediaBanHint(){}
            @Override public void onStickersExpandedChange(){}
            @Override public void onUpdateSlowModeButton(View b,boolean s,CharSequence t){}
            @Override public void onSendLongClick(){noAction();}
            @Override public void onAudioVideoInterfaceUpdated(){}
            @Override public boolean hasScheduledMessages(){return false;}
            @Override public int getContentViewHeight(){return height-keyboard.openInset;}
            @Override public int measureKeyboardHeight(){return keyboard.openInset;}
        });

        BreakIterator iterator=BreakIterator.getCharacterInstance(Locale.forLanguageTag("ru-RU"));iterator.setText(draft);
        for(int i=iterator.first();i!=BreakIterator.DONE;i=iterator.next())boundaries.add(i);
        if(boundaries.size()<2)throw new IllegalArgumentException("Keyboard demo requires a visible fictional draft");
        nativeInput=Bitmap.createBitmap(width,height,Bitmap.Config.ARGB_8888);
        inputCanvas=new Canvas(nativeInput);
    }

    public void refresh(long mediaMs){
        // The native incoming message arrives first. Type the same text as
        // the staged outgoing bubble, then clear the field when its local
        // event enters at 1100ms. No production send method is invoked.
        int graphemes=0;
        String draft;
        if (plan != null) {
            while (nextDraft < plan.drafts.size() && plan.drafts.get(nextDraft).at() <= mediaMs) {
                StudioPlan.Draft change = plan.drafts.get(nextDraft++);
                applyDraft(change.at(), change.text(), change.text().codePointCount(0,change.text().length()));
            }
            return;
        }
        if(keyboard.motion!=null){
            draft=keyboard.draftAt(mediaMs);
            BreakIterator it=BreakIterator.getCharacterInstance(Locale.ROOT);it.setText(draft);
            it.first();while(it.next()!=BreakIterator.DONE)graphemes++;
        }else{
            if(mediaMs>=400&&mediaMs<1100){
                graphemes=Math.min(boundaries.size()-1,1+(int)((mediaMs-400)*(boundaries.size()-1)/600));
            }
            draft=fullDraft.substring(0,boundaries.get(graphemes));
        }
        applyDraft(mediaMs,draft,graphemes);
    }

    private void applyDraft(long mediaMs,String draft,int graphemes) {
        if(draft.equals(previous))return;
        composer.setFieldText(draft,true,false);
        composer.checkSendButton(false);
        if(composer.getEditField()==null||!composer.getEditText().toString().equals(draft)||composer.getCursorPosition()!=draft.length())
            throw new IllegalStateException("Native editable composer failed staged draft/cursor update");
        // Native input layout only; the fixed header, wallpaper and all
        // previously cached message rows stay unchanged.
        input.checkInsets();
        input.measure(View.MeasureSpec.makeMeasureSpec(width,View.MeasureSpec.EXACTLY),View.MeasureSpec.makeMeasureSpec(height,View.MeasureSpec.EXACTLY));
        input.layout(0,0,width,height);watcher.onPreDraw();
        nativeInput.eraseColor(Color.TRANSPARENT);
        int save=inputCanvas.save();input.draw(inputCanvas);inputCanvas.restoreToCount(save);
        previous=draft;updates++;maxDraftGraphemes=Math.max(maxDraftGraphemes,graphemes);
        verifiedValues.add(draft);
        try{verifiedTrace.put(new org.json.JSONObject().put("t_ms",mediaMs).put("text",composer.getEditText().toString()).put("cursor",composer.getCursorPosition()));}
        catch(org.json.JSONException e){throw new IllegalStateException("Could not save verified native composer trace",e);}
        System.out.printf(Locale.ROOT,"V7 native draft at %dms: graphemes=%d cursor=%d inputBottom=%.1f%n",mediaMs,graphemes,composer.getCursorPosition(),input.getInputBubbleBottom());
    }

    public void draw(Canvas capture,long mediaMs){
        capture.drawBitmap(nativeInput,0,0,null);
        keyboard.draw(capture,mediaMs,plan==null ? 400L : plan.offset);
    }
    public void close(){nativeInput.recycle();keyboard.close();}
}
