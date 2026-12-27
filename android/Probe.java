package dev.note.storageprobe;
import android.app.Activity;
import android.os.Bundle;
import android.os.Process;
import android.system.Os;
import android.system.OsConstants;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;

public final class Probe extends Activity {
    // Android may recreate the Activity while the worker is still saving.
    // onCreate runs on the main thread. Only a new process can start a new phase.
    private static int started;
    private static native void exercise(int phase);
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        final int phase = getIntent().getIntExtra("phase", 0);
        if (phase < 1 || phase > 3 || Process.myUid() < 10000) throw new IllegalStateException();
        if (started == phase) return;
        if (started != 0) throw new IllegalStateException("missing force-stop");
        started = phase;
        new Thread(() -> {
            try {
                File root = getFilesDir();
                Os.setenv("NOTE_PROBE_DIR", root.getCanonicalPath(), true);
                System.loadLibrary("gitnotes_filesystem_tests");
                File info = new File(root, "process" + phase);
                if (!info.createNewFile()) throw new IllegalStateException("duplicate invocation");
                try (FileOutputStream out = new FileOutputStream(info)) {
                    long page = Os.sysconf(OsConstants._SC_PAGESIZE);
                    String identity = Process.myPid() + " " + Process.myUid() + " " + page;
                    out.write(identity.getBytes(StandardCharsets.UTF_8));
                    out.getFD().sync();
                }
                exercise(phase);
            } catch (Exception e) {
                throw new IllegalStateException(e);
            }
        }, "storage-check").start();
    }
}
