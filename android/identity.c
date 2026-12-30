#include <android/log.h>
#include <errno.h>
#include <fcntl.h>
#include <jni.h>
#include <sys/file.h>
#include <sys/stat.h>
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

static int try_flock(int fd) {
    if (flock(fd, LOCK_EX | LOCK_NB)) return errno;
    return flock(fd, LOCK_UN) ? -1 : 0;
}

static int ofd(int fd, short type) {
    struct flock range = {.l_type = type, .l_whence = SEEK_SET};
    return fcntl(fd, F_OFD_SETLK, &range) ? errno : 0;
}

// The second writer must be a fresh open, not a duplicate of the owner.
JNIEXPORT jboolean JNICALL Java_dev_example_probe_Check_checkLocks(
        JNIEnv *env, jclass cls, jint reader, jint writer, jint other) {
    struct stat r, w, b;
    if (fstat(reader, &r) || fstat(writer, &w) || fstat(other, &b)
        || !S_ISREG(r.st_mode) || !S_ISREG(w.st_mode) || !S_ISREG(b.st_mode)
        || r.st_size || w.st_size || b.st_size) return JNI_FALSE;
    int read_same = r.st_dev == w.st_dev && r.st_ino == w.st_ino;
    int write_same = w.st_dev == b.st_dev && w.st_ino == b.st_ino;
    int rf = try_flock(reader), wf = try_flock(writer);
    int first = ofd(writer, F_WRLCK);
    int conflict = -1, retry = -1;
    if (!first) {
        conflict = ofd(other, F_WRLCK);
        if (ofd(writer, F_UNLCK)) return JNI_FALSE;
        retry = ofd(other, F_WRLCK);
        if (!retry && ofd(other, F_UNLCK)) return JNI_FALSE;
    }
    __android_log_print(ANDROID_LOG_INFO, "RetentionCheck",
                        "locks %d %s same=%d,%d flock=%d,%d ofd=%d,%d,%d",
                        getpid(), ABI, read_same, write_same, rf, wf, first, conflict, retry);
    return write_same && rf >= 0 && wf >= 0 && !first
        && (conflict == EAGAIN || conflict == EACCES) && !retry;
}
