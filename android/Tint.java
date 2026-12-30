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
                String line = msg.message();
                if (line.matches("TAP [0-9]+ [0-9]+")) {
                    // Translate WebView pixels past the system and activity bars.
                    int[] origin = new int[2];
                    page.getLocationOnScreen(origin);
                    String[] parts = line.split(" ");
                    line = "TAP " + (origin[0] + Integer.parseInt(parts[1])) +
                           " " + (origin[1] + Integer.parseInt(parts[2]));
                }
                Log.i("TintCheck", "WebView " + WebView.getCurrentWebViewPackage().versionName + " " + line);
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
