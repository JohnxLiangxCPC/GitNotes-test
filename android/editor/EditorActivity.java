package dev.gitnotes.test.editor;

import android.app.Activity;
import android.os.Bundle;
import android.view.KeyEvent;
import android.util.Log;
import android.webkit.ConsoleMessage;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import java.io.IOException;

public final class EditorActivity extends Activity {
    private static final String ORIGIN = "https://appassets.androidplatform.net/";

    @Override
    public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        Log.i("EditorProgress", focused ? "focused" : "blurred");
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent event) {
        if (event.getAction() == KeyEvent.ACTION_DOWN) {
            Log.i("EditorProgress", "key-down");
        }
        return super.dispatchKeyEvent(event);
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        Log.i("EditorProgress", "activity");
        WebView web = new WebView(this);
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
                if (value.matches("fixture:[a-z0-9-]{1,128}")) {
                    Log.i("EditorFixture", value.substring(8));
                } else if (value.matches("input:[a-z]+")) {
                    Log.i("EditorProgress", value);
                } else if (msg.messageLevel() == ConsoleMessage.MessageLevel.ERROR) {
                    Log.i("EditorFixture", "failed-script-" + msg.lineNumber());
                }
                return true;
            }
        });
        setContentView(web);
        web.requestFocus();
        boolean recover = getIntent().getBooleanExtra("recover", false);
        String mode = getIntent().getBooleanExtra("stall", false) && !recover ? "merge-stall"
                : getIntent().getBooleanExtra("merge", false) ? (recover ? "resume" : "merge")
                : recover ? "recover"
                : getIntent().getBooleanExtra("quota", false) ? "quota" : "edit";
        web.loadUrl(ORIGIN + "index.html#" + mode);
    }
}
