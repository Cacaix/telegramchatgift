/*
 * Host-only JNI adapter for Telegram's real RLottieNative drawable.
 * The pinned tlottie library draws; Robolectric supplies the Skia bitmap.
 */
#include <jni.h>
#include <stdint.h>
#include <stdlib.h>
#include "tlottie.h"

static jlong create(JNIEnv *env, jstring input, jintArray metadata, jintArray replace,
                    jint fitz, jobjectArray names, jintArray colors) {
    if (!input || !metadata || (*env)->GetArrayLength(env, metadata) < 3) return 0;
    /* This fixture exercises only local, unmodified icon resources. */
    if ((names && (*env)->GetArrayLength(env,names)) ||
        (colors && (*env)->GetArrayLength(env,colors)) ||
        (replace && (*env)->GetArrayLength(env,replace)) || fitz) return 0;
    const char *json = (*env)->GetStringUTFChars(env,input,NULL);
    if (!json) return 0;
    jsize len = (*env)->GetStringUTFLength(env,input);
    TLottieInstance *renderer = tlottie_new_with_options((const uint8_t *)json,
            (size_t)len, 0, NULL, 0, NULL, 0, TLOTTIE_CHANNEL_BGRA);
    (*env)->ReleaseStringUTFChars(env,input,json);
    if (!renderer) return 0;
    jint result[3] = { (jint)tlottie_frame_count(renderer), (jint)tlottie_frame_rate(renderer), 0 };
    (*env)->SetIntArrayRegion(env,metadata,0,3,result);
    if ((*env)->ExceptionCheck(env)) { tlottie_drop(renderer); return 0; }
    return (jlong)(intptr_t)renderer;
}

JNIEXPORT jlong JNICALL Java_org_telegram_ui_Components_RLottieNative_nCreateWithJson(
    JNIEnv *env,jclass owner,jstring input,jintArray meta,jintArray replace,jobjectArray names,jintArray colors) {
    (void)owner;
    return create(env,input,meta,replace,0,names,colors);
}

JNIEXPORT jlong JNICALL Java_org_telegram_ui_Components_RLottieNative_nCreate(
    JNIEnv *env,jclass owner,jstring src,jstring input,jintArray meta,jintArray replace,jint fitz,jobjectArray names,jintArray colors) {
    (void)owner;
    (void)src;
    return create(env,input,meta,replace,fitz,names,colors);
}

JNIEXPORT jint JNICALL Java_org_telegram_ui_Components_RLottieNative_nGetFrame(
    JNIEnv *env,jclass owner,jlong ptr,jint frame,jobject bitmap,jboolean clear) {
    (void)owner;
    (void)clear;
    if (!ptr || !bitmap) return -1;
    jclass type=(*env)->GetObjectClass(env,bitmap);
    jmethodID getw=(*env)->GetMethodID(env,type,"getWidth","()I");
    jmethodID geth=(*env)->GetMethodID(env,type,"getHeight","()I");
    jmethodID set=(*env)->GetMethodID(env,type,"setPixels","([IIIIIII)V");
    if (!getw || !geth || !set) return -1;
    jint w=(*env)->CallIntMethod(env,bitmap,getw);
    jint h=(*env)->CallIntMethod(env,bitmap,geth);
    if (w<1 || h<1 || w>1024 || h>1024 || (*env)->ExceptionCheck(env)) return -1;
    size_t n=(size_t)w*(size_t)h;
    uint32_t *p=calloc(n,sizeof(uint32_t));
    if (!p) return -1;
    int status=tlottie_render((TLottieInstance *)(intptr_t)ptr,(float)frame,(uint32_t)w,(uint32_t)h,p,n,1);
    if (status != TLOTTIE_OK) { free(p); return -1; }
    /* tlottie BGRA words are premultiplied; Bitmap.setPixels expects straight ARGB. */
    for (size_t i=0;i<n;i++) {
        unsigned a=p[i]>>24;
        if (a==0) { p[i]=0; continue; }
        unsigned r=((p[i]>>16&255)*255+a/2)/a;
        unsigned g=((p[i]>>8&255)*255+a/2)/a;
        unsigned b=((p[i]&255)*255+a/2)/a;
        p[i]=a<<24 | (r>255?255:r)<<16 | (g>255?255:g)<<8 | (b>255?255:b);
    }
    jintArray result=(*env)->NewIntArray(env,(jsize)n);
    if (!result) { free(p); return -1; }
    (*env)->SetIntArrayRegion(env,result,0,(jsize)n,(const jint *)p);
    free(p);
    if ((*env)->ExceptionCheck(env)) return -1;
    (*env)->CallVoidMethod(env,bitmap,set,result,0,w,0,0,w,h);
    return (*env)->ExceptionCheck(env) ? -1 : frame;
}

JNIEXPORT void JNICALL Java_org_telegram_ui_Components_RLottieNative_nDestroy(JNIEnv *env,jclass owner,jlong ptr) {
    (void)env;
    (void)owner;
    tlottie_drop((TLottieInstance *)(intptr_t)ptr);
}

JNIEXPORT jint JNICALL Java_org_telegram_renderer_NativeRenderTest_linkLottie(
        JNIEnv *env,jclass owner,jclass target) {
    (void)owner;
    JNINativeMethod methods[] = {
        { "nCreateWithJson","(Ljava/lang/String;[I[I[Ljava/lang/String;[I)J",
          (void *)Java_org_telegram_ui_Components_RLottieNative_nCreateWithJson },
        { "nCreate","(Ljava/lang/String;Ljava/lang/String;[I[II[Ljava/lang/String;[I)J",
          (void *)Java_org_telegram_ui_Components_RLottieNative_nCreate },
        { "nGetFrame","(JILandroid/graphics/Bitmap;Z)I",
          (void *)Java_org_telegram_ui_Components_RLottieNative_nGetFrame },
        { "nDestroy","(J)V",
          (void *)Java_org_telegram_ui_Components_RLottieNative_nDestroy },
    };
    return (*env)->RegisterNatives(env,target,methods,sizeof(methods)/sizeof(methods[0]));
}
