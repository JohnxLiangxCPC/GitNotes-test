package example.tint;

import android.app.Activity;
import android.os.Bundle;
import android.util.Log;
import android.webkit.ConsoleMessage;
import android.webkit.WebChromeClient;
import android.webkit.WebView;
import java.util.Scanner;

public class Tint extends Activity {
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        WebView page = new WebView(this);
        page.getSettings().setBlockNetworkLoads(true);
        page.getSettings().setJavaScriptEnabled(true);
        page.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onConsoleMessage(ConsoleMessage msg) {
                Log.i("TintCheck", "WebView " + WebView.getCurrentWebViewPackage().versionName +
                      " " + msg.message());
                return true;
            }
        });
        setContentView(page);
        page.setFocusableInTouchMode(true);
        page.requestFocus();
        try (Scanner input = new Scanner(getAssets().open("tint.js"), "UTF-8")) {
            String js = input.useDelimiter("\\A").next();
            page.loadDataWithBaseURL("https://example.invalid/", "<!doctype html><meta name=viewport content='width=device-width'><body><script>" +
                js + "</script>", "text/html", "UTF-8", null);
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }
}
