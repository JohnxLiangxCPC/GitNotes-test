package dev.note.storageprobe;

import android.app.Activity;
import android.os.Bundle;
import android.content.pm.ActivityInfo;
import android.view.*;
import android.view.inputmethod.InputMethodManager;
import android.webkit.*;
import java.io.IOException;
import java.io.File;
import java.nio.file.Files;
import java.nio.charset.StandardCharsets;
import android.util.Log;
import android.graphics.Insets;
import org.json.JSONObject;

public final class Probe extends Activity {
    private static final String ORIGIN = "https://appassets.androidplatform.net/";
    private WebView web;
    private int stage;
    private boolean triggered;

    private void record(String name, String value) {
        try {
            File file = new File(getFilesDir(), name);
            File tmp = new File(getFilesDir(), name + ".part");
            Files.write(tmp.toPath(), value.getBytes(StandardCharsets.UTF_8));
            if (file.exists() || !tmp.renameTo(file)) throw new IOException("receipt");
        } catch (IOException e) { throw new IllegalStateException(e); }
    }
    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setDecorFitsSystemWindows(false);
        View content = findViewById(android.R.id.content);
        content.setOnApplyWindowInsetsListener((v, insets) -> {
            Insets safe = insets.getInsets(WindowInsets.Type.systemBars() |
                WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
            v.setPadding(safe.left, safe.top, safe.right, safe.bottom);
            return WindowInsets.CONSUMED;
        });
        boolean reopen = getIntent().getBooleanExtra("reopen", false);
        web = new WebView(this);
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
            @Override public boolean onConsoleMessage(ConsoleMessage msg) {
                String line = msg.message();
                if (line.startsWith("metrics:")) receipt(line.substring(8));
                else if (line.equals("event:ready") && !triggered) {
                    triggered = true;
                    start(0);
                } else if (line.equals("event:typed")) start(3);
                else if (line.equals("event:recovered")) record("recovered", Integer.toString(android.os.Process.myPid()));
                else if (line.startsWith("event:failed-")) record("failure", line.substring(6));
                return true;
            }
        });
        setContentView(web);
        web.requestFocus();
        content.requestApplyInsets();
        web.loadUrl(ORIGIN + "index.html#" + (reopen ? "reopen" : "edit"));
    }

    // 0 portrait, 1 portrait with IME, 2 landscape with IME,
    // 3 after typing, 4 landscape without IME, 5 portrait again.
    private void start(int step) {
        stage = step;
        web.post(() -> {
            setRequestedOrientation((step >= 2 && step <= 4) ?
                ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE : ActivityInfo.SCREEN_ORIENTATION_PORTRAIT);
            if (step == 1 || step == 2) web.evaluateJavascript("focusNote()", null);
            web.postDelayed(() -> waitForLayout(step, 0), 750);
        });
    }

    private void waitForLayout(int step, int tries) {
        if (stage != step) return;
        WindowInsets root = web.getRootWindowInsets();
        boolean show = step >= 1 && step <= 3;
        boolean landscape = step >= 2 && step <= 4;
        View decor = getWindow().getDecorView();
        boolean orientation = (decor.getWidth() > decor.getHeight()) == landscape;
        if (orientation && root != null && root.isVisible(WindowInsets.Type.ime()) == show) {
            web.postDelayed(() -> web.evaluateJavascript("measure(" + step + ")", null), 850);
            return;
        }
        if (tries >= 45) { record("failure", "timeout at layout " + step); return; }
        if (orientation && tries % 4 == 0) {
            InputMethodManager imm = getSystemService(InputMethodManager.class);
            if (show) {
                web.evaluateJavascript("focusNote()", null);
                imm.showSoftInput(web, InputMethodManager.SHOW_IMPLICIT);
            } else imm.hideSoftInputFromWindow(web.getWindowToken(), 0);
        }
        web.postDelayed(() -> waitForLayout(step, tries + 1), 350);
    }

    private void receipt(String message) {
        try {
            JSONObject result = new JSONObject(message);
            if (stage != result.getInt("step")) throw new IllegalStateException();
            WindowInsets insets = web.getRootWindowInsets();
            Insets safe = insets.getInsets(WindowInsets.Type.systemBars() |
                WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
            View decor = getWindow().getDecorView();
            result.put("ime", insets.isVisible(WindowInsets.Type.ime()))
                .put("systemKeyboard", insets.getInsets(WindowInsets.Type.ime()).bottom)
                .put("w", decor.getWidth()).put("h", decor.getHeight())
                .put("available", decor.getHeight() - safe.top - safe.bottom)
                .put("web", web.getHeight()).put("pid", android.os.Process.myPid())
                .put("version", WebView.getCurrentWebViewPackage().versionName);
            record("step" + stage, result.toString());
            if (stage != 2 && stage < 5) start(stage + 1);
        } catch (Exception e) { throw new IllegalStateException(e); }
    }
}
