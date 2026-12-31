package dev.gitnotes.test.editor;

import android.app.Activity;
import android.app.AlertDialog;
import android.os.Bundle;
import android.os.Handler;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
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

    // Drive only this fixture's focused WebView, through the connection it
    // supplied to Android. No keyboard installation or system IME changes.
    private InputConnection connection;
    private WebView editorWebView;
    private AlertDialog dialog;
    private WebView interruptedView;

    private void compose(WebView view, String mark, String mode) {
        String text;
        switch (mark) {
            case "fixture:field-focused": text = "ni"; break;
            case "fixture:phonetic-action": text = "你"; break;
            case "fixture:candidate-action":
                text = mode.endsWith("-cancel") ? "" : "妳📝";
                break;
            case "fixture:saved-1": text = "ni"; break;
            case "fixture:held-phonetic": text = "你"; break;
            case "fixture:held-candidate":
                if ("ime-stop".equals(mode) || "ime-home".equals(mode)
                        || "merge-ime-home".equals(mode) || "ime-resume-cancel".equals(mode)) return;
                if ("ime-focus".equals(mode)) {
                    interruptedView = view;
                    dialog = new AlertDialog.Builder(this).setMessage("Pause input").create();
                    dialog.show();
                    return;
                }
                text = "ime-cancel".equals(mode) ? "" : "妳📝";
                break;
            case "fixture:dom-blurred":
            case "fixture:dom-retained":
                if (dialog == null || !dialog.getWindow().getDecorView().hasWindowFocus()
                        || view.hasWindowFocus()) {
                    Log.i("EditorFixture", "failed-dialog-focus");
                    return;
                }
                dialog.dismiss();
                dialog = null;
                return;
            case "fixture:finish-undone":
            case "fixture:finish-redone":
            case "fixture:finish-typed-undone":
            case "fixture:finish-typed":
                if (!"ime-resume-cancel".equals(mode)) return;
                text = null;
                break;
            case "fixture:finish-composition":
                text = null;
                break;
            case "fixture:resumed-candidate":
                if (!"ime-resume-cancel".equals(mode)) return;
                text = "";
                break;
            default: return;
        }
        InputConnection target = connection;
        if (target == null || !view.hasWindowFocus() || !view.hasFocus()) {
            Log.i("EditorFixture", "failed-input-target");
            return;
        }
        Handler handler = target.getHandler();
        if (handler == null) handler = view.getHandler();
        if (!handler.post(() -> {
            if (text == null) {
                if (!target.finishComposingText()) Log.i("EditorFixture", "failed-finish");
                return;
            }
            boolean commit = (mark.equals("fixture:held-candidate") && "ime".equals(mode))
                    || (mark.equals("fixture:candidate-action") && mode.endsWith("-commit"));
            boolean ok = commit ? target.commitText(text, 1) : target.setComposingText(text, 1);
            if (!ok) Log.i("EditorFixture", "failed-input-operation");
        })) Log.i("EditorFixture", "failed-input-handler");
    }

    // Forward the lifecycle to the WebView as the Android app host does.
    @Override
    protected void onPause() {
        editorWebView.evaluateJavascript(
                "window.dispatchEvent(new Event('gitnotes-android-pause'))", null);
        super.onPause();
        Log.i("EditorProgress", "paused");
        editorWebView.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        Log.i("EditorProgress", "resumed");
        editorWebView.onResume();
        editorWebView.evaluateJavascript(
                "window.dispatchEvent(new Event('gitnotes-android-resume'))", null);
    }

    @Override
    public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        Log.i("EditorProgress", focused ? "focused" : "blurred");
        // Window focus belongs to Android. The WebView can retain DOM focus
        // when a native dialog takes the input window.
        if (interruptedView == null) return;
        if (!focused && dialog != null) {
            Log.i("EditorFixture", "window-blurred");
            interruptedView.evaluateJavascript("window.nativeBlur = true", null);
        } else if (focused && dialog == null) {
            Log.i("EditorFixture", "window-refocused");
            interruptedView.evaluateJavascript("window.nativeFocus = true", null);
            interruptedView = null;
        }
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
        String scenario = getIntent().getStringExtra("ime");
        boolean ime = "ime".equals(scenario) || "ime-cancel".equals(scenario)
                || "ime-stop".equals(scenario) || "ime-focus".equals(scenario)
                || "ime-home".equals(scenario) || "ime-resume-cancel".equals(scenario)
                || "merge-ime-home".equals(scenario)
                || (scenario != null && scenario.matches("field-(input|textarea|email)-(commit|cancel)"));
        WebView web = new WebView(this) {
            @Override
            public InputConnection onCreateInputConnection(EditorInfo info) {
                InputConnection input = super.onCreateInputConnection(info);
                if (ime) connection = input;
                return input;
            }
        };
        editorWebView = web;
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
                    if (ime) compose(web, value, scenario);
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
        String mode = getIntent().getBooleanExtra("inspect", false) ? "inspect"
                : getIntent().getBooleanExtra("stall", false) && !recover ? "merge-stall"
                : getIntent().getBooleanExtra("merge", false) ? (recover ? "resume" : "merge")
                : recover && "merge-ime-home".equals(scenario) ? "resume-ime"
                : recover ? "recover"
                : getIntent().getBooleanExtra("clipboard", false) ? "clipboard"
                : "wrapped".equals(scenario) ? "wrapped"
                : scenario != null && scenario.matches("hidden-(input|textarea)-(undo|redo)") ? scenario
                : "dismiss-escape".equals(scenario) || "dismiss-button".equals(scenario) ? scenario
                : scenario != null && scenario.matches("large-(100000|1000000|10000000)") ? scenario
                : ime ? scenario
                : getIntent().getBooleanExtra("quota", false) ? "quota" : "edit";
        web.loadUrl(ORIGIN + "index.html#" + mode);
    }
}
