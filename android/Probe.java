package dev.note.storageprobe;

import android.app.Activity;
import android.content.MutableContextWrapper;
import android.view.ViewGroup;
import android.os.Bundle;
import android.system.Os;
import android.util.Base64;
import java.io.File;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import android.util.Log;
import android.webkit.ConsoleMessage;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import java.io.IOException;

public final class Probe extends Activity {
    private static final String ORIGIN = "https://appassets.androidplatform.net/";


    private static native void exercise(int phase);
    private static int started;
    private WebView current;

    @Override public Object onRetainNonConfigurationInstance() {
        if (current == null) return null;
        if (current.getParent() instanceof ViewGroup) ((ViewGroup)current.getParent()).removeView(current);
        ((MutableContextWrapper)current.getContext()).setBaseContext(getApplicationContext());
        return current;
    }

    private boolean received;
    private boolean requested;

    private void fail(String reason) {
        try {
            Files.write(new File(getFilesDir(), "failure").toPath(), reason.getBytes(StandardCharsets.UTF_8));
        } catch (IOException e) { throw new IllegalStateException(e); }
    }
    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        final int phase = getIntent().getIntExtra("phase", 0);
        if (phase < 1 || phase > 3) throw new IllegalStateException("unknown phase");
        Object retained = getLastNonConfigurationInstance();
        if (started != 0) {
            if (started != phase || !(retained instanceof WebView))
                throw new IllegalStateException("new phase without a new process");
            current = (WebView) retained;
            ((MutableContextWrapper)current.getContext()).setBaseContext(this);
            setContentView(current);
            current.requestFocus();
            Log.i("EditorFixture", "reattached existing WebView");
            return;
        }
        started = phase;
        final File dir = getFilesDir();
        final String input;
        try {
            Os.setenv("NOTE_PROBE_DIR", dir.getCanonicalPath(), true);
            System.loadLibrary("gitnotes_filesystem_tests");
            exercise(phase * 2 - 1);
            input = Base64.encodeToString(Files.readAllBytes(new File(dir, "input").toPath()), Base64.NO_WRAP);
        } catch (Exception e) { throw new IllegalStateException(e); }
        WebView web = new WebView(new MutableContextWrapper(this));
        current = web;
        Log.i("EditorFixture", WebView.getCurrentWebViewPackage().versionName);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setAllowContentAccess(false);
        web.getSettings().setAllowFileAccess(false);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest req) {
                // Fragments select the test phase, not an asset path.
                String url = req.getUrl().buildUpon().fragment(null).build().toString();
                if (url.equals(ORIGIN + "index.html") || url.equals(ORIGIN + "probe.js")
                        || url.equals(ORIGIN + "editor.js")) {
                    Log.i("EditorProgress", url.substring(ORIGIN.length()));
                    String mime = url.endsWith(".js") ? "text/javascript" : "text/html";
                    try {
                        return new WebResourceResponse(mime, "utf-8",
                                getAssets().open(url.substring(ORIGIN.length())));
                    } catch (IOException ignored) {
                        Log.i("EditorFixture", "failed-asset");
                    }
                }
                if (req.isForMainFrame()) Log.i("EditorFixture", "failed-main-url");
                return new WebResourceResponse("text/plain", "utf-8", null);
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                Log.i("EditorProgress", "finished");
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest req,
                                        android.webkit.WebResourceError error) {
                if (req.isForMainFrame()) {
                    Log.i("EditorFixture", "failed-load-" + error.getErrorCode());
                }
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onConsoleMessage(ConsoleMessage msg) {
                String value = msg.message();

                if (value.equals("input-ready:context") || value.equals("input-ready:dom")) {
                    if (phase == 3 || requested) {
                        fail("unexpected input request");
                        return true;
                    }
                    requested = true;
                    Log.i("EditorFixture", value);
                    web.post(new Runnable() {
                        int tries;
                        @Override public void run() {
                            // DOM focus can precede Chromium publishing its native InputConnection.
                            // Wait only before sending text. Never retry a commit, even on failure.
                            android.view.inputmethod.InputConnection connection =
                                web.hasWindowFocus() && web.hasFocus()
                                ? web.onCreateInputConnection(new android.view.inputmethod.EditorInfo()) : null;
                            if (connection == null) {
                                if (++tries < 100) web.postDelayed(this, 80);
                                else fail("missing input connection");
                                return;
                            }
                            Log.i("EditorFixture", "commit after " + tries + " waits");
                            Runnable commit = () -> {
                                if (!connection.commitText(phase == 1 ? "新版" : "草稿", 1))
                                    fail("input connection refused commit");
                            };
                            android.os.Handler handler = connection.getHandler();
                            if (handler == null) commit.run();
                            else if (!handler.post(commit)) fail("input queue closed");
                        }
                    });
                } else if (value.startsWith("test-result:")) {
                    if (received) throw new IllegalStateException("repeated editor reply");
                    received = true;
                    String result = new String(Base64.decode(value.substring(12), Base64.DEFAULT),
                                               StandardCharsets.UTF_8);
                    if (!result.startsWith("ok:")) { fail(result); return true; }
                    try {
                        Files.write(new File(dir, "reply").toPath(), result.substring(3).getBytes(StandardCharsets.UTF_8));
                        exercise(phase * 2);
                        Files.write(new File(dir, "done" + phase).toPath(),
                            Integer.toString(android.os.Process.myPid()).getBytes(StandardCharsets.UTF_8));
                    } catch (IOException e) { throw new IllegalStateException(e); }
                } else if (msg.messageLevel() == ConsoleMessage.MessageLevel.ERROR) {
                    Log.e("EditorFixture", "failed-script-" + msg.lineNumber());
                }
                return true;
            }
        });
        setContentView(web);
        web.requestFocus();
        String mode = new String[]{"save", "draft", "rescue"}[phase-1];
        web.loadUrl(ORIGIN + "index.html#" + mode + ":" + input);
    }
}
