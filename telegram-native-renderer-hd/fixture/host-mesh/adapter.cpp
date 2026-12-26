// Desktop transport for the unmodified upstream mesh-gradient function.
// Keeps Android-specific Bitmap access outside the extracted implementation.
#include <jni.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <vector>
#include <utility>
struct AndroidBitmapInfo { uint32_t width,height,stride,format; };
static constexpr int ANDROID_BITMAP_RESULT_SUCCESS=0;
static constexpr int ANDROID_BITMAP_FORMAT_RGBA_8888=1;
static constexpr int ANDROID_BITMAP_FORMAT_A_8=8;
struct Locked {
    jobject bitmap=nullptr;
    AndroidBitmapInfo info{};
    std::vector<uint8_t> pixels, initial;
};
static thread_local Locked slots[4];
static int AndroidBitmap_getInfo(JNIEnv *env, jobject b, AndroidBitmapInfo *i) {
    auto c=env->GetObjectClass(b);
    i->width=env->CallIntMethod(b,env->GetMethodID(c,"getWidth","()I"));
    i->height=env->CallIntMethod(b,env->GetMethodID(c,"getHeight","()I"));
    auto config=env->CallObjectMethod(b,env->GetMethodID(c,"getConfig","()Landroid/graphics/Bitmap$Config;"));
    auto cc=env->GetObjectClass(config);
    auto str=(jstring)env->CallObjectMethod(config,env->GetMethodID(cc,"name","()Ljava/lang/String;"));
    const char *name=env->GetStringUTFChars(str,nullptr);
    i->format=std::strcmp(name,"ALPHA_8")==0?ANDROID_BITMAP_FORMAT_A_8:ANDROID_BITMAP_FORMAT_RGBA_8888;
    env->ReleaseStringUTFChars(str,name);
    i->stride=i->width*(i->format==ANDROID_BITMAP_FORMAT_A_8?1:4);
    env->DeleteLocalRef(str);env->DeleteLocalRef(cc);env->DeleteLocalRef(config);env->DeleteLocalRef(c);
    return env->ExceptionCheck()?-1:0;
}
static int AndroidBitmap_lockPixels(JNIEnv *env, jobject b, void **p) {
    for(auto &slot: slots) if(!slot.bitmap) {
        auto &info=slot.info;
        if(AndroidBitmap_getInfo(env,b,&info)) return -1;
        const auto n=info.height*info.width;
        auto a=env->NewIntArray(n);
        auto c=env->GetObjectClass(b);
        auto method=env->GetMethodID(c,"getPixels","([IIIIIII)V");
        env->CallVoidMethod(b,method,a,0,(jint)info.width,0,0,(jint)info.width,(jint)info.height);
        if(env->ExceptionCheck()) {env->DeleteLocalRef(a);env->DeleteLocalRef(c);return -1;}
        std::vector<jint> pixels(n);
        env->GetIntArrayRegion(a,0,n,pixels.data());
        slot.pixels.resize(info.height*info.stride);
        for(uint32_t i=0;i<n;++i) {
            uint32_t v=pixels[i];
            if(info.format==ANDROID_BITMAP_FORMAT_A_8) slot.pixels[i]=v>>24;
            else {auto *d=&slot.pixels[i*4];d[0]=v>>16;d[1]=v>>8;d[2]=v;d[3]=v>>24;}
        }
        slot.initial=slot.pixels;
        slot.bitmap=env->NewLocalRef(b);
        *p=slot.pixels.data();
        env->DeleteLocalRef(a);env->DeleteLocalRef(c);
        return 0;
    }
    return -1;
}
static int AndroidBitmap_unlockPixels(JNIEnv *env, jobject b) {
    for(auto &slot: slots) if(slot.bitmap && env->IsSameObject(b,slot.bitmap)) {
        auto &info=slot.info;
        if(slot.pixels!=slot.initial) {
            const auto n=info.width*info.height;
            std::vector<jint> pixels(n);
            for(uint32_t i=0;i<n;++i) {
                if(info.format==ANDROID_BITMAP_FORMAT_A_8) pixels[i]=uint32_t(slot.pixels[i])<<24;
                else {
                    const auto *p=&slot.pixels[i*4];
                    pixels[i]=(uint32_t(p[3])<<24)|(uint32_t(p[0])<<16)|(uint32_t(p[1])<<8)|uint32_t(p[2]);
                }
            }
            auto a=env->NewIntArray(n);
            env->SetIntArrayRegion(a,0,n,pixels.data());
            auto c=env->GetObjectClass(b);
            auto method=env->GetMethodID(c,"setPixels","([IIIIIII)V");
            env->CallVoidMethod(b,method,a,0,(jint)info.width,0,0,(jint)info.width,(jint)info.height);
            env->DeleteLocalRef(a); env->DeleteLocalRef(c);
        }
        env->DeleteLocalRef(slot.bitmap);
        slot.bitmap=nullptr;
        return env->ExceptionCheck()?-1:0;
    }
    return -1;
}
// build-host-mesh.sh extracts upstream gatherPositions + generateGradient unchanged.
#include "upstream-mesh.inc"
extern "C" JNIEXPORT void JNICALL Java_org_telegram_renderer_NativeRenderTest_renderMesh(
    JNIEnv *env,jclass owner,jobject bitmap,jint phase,jfloat progress,jintArray colors) {
    Java_org_telegram_messenger_Utilities_generateGradient(env,owner,bitmap,phase,progress,colors);
}

extern "C" JNIEXPORT jboolean JNICALL Java_org_telegram_renderer_NativeRenderTest_renderSoftLight(JNIEnv *e,jclass c,jobject in,jobject out,jint color) { return Java_org_telegram_messenger_Utilities_applySoftLight(e,c,in,out,color); }
extern "C" JNIEXPORT jboolean JNICALL Java_org_telegram_renderer_NativeRenderTest_renderMultiply(JNIEnv *e,jclass c,jobject in,jobject out,jfloat f) { return Java_org_telegram_messenger_Utilities_applyMultiply(e,c,in,out,f); }
extern "C" JNIEXPORT jboolean JNICALL Java_org_telegram_renderer_NativeRenderTest_renderInvert(JNIEnv *e,jclass c,jobject in,jobject out,jint f) { return Java_org_telegram_messenger_Utilities_applyAlphaInvert(e,c,in,out,f); }
