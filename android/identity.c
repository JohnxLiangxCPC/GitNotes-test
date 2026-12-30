#include <android/log.h>
#include <jni.h>
#include <unistd.h>

#if defined(__aarch64__)
#define ABI "arm64-v8a"
#elif defined(__x86_64__)
#define ABI "x86_64"
#else
#error Unexpected test architecture
#endif

JNIEXPORT jint JNICALL JNI_OnLoad(JavaVM *vm, void *reserved) {
    __android_log_print(ANDROID_LOG_INFO, "RetentionCheck", "native %d %s %d %ld",
                        getpid(), ABI, REVISION, sysconf(_SC_PAGESIZE));
    return JNI_VERSION_1_6;
}
