package dev.example.probe;

import android.app.Activity;
import android.webkit.WebView;
import android.webkit.WebChromeClient;
import android.webkit.ConsoleMessage;
import android.os.Bundle;
import android.util.Log;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.security.MessageDigest;

public final class Check extends Activity {
    private void inspect(String nonce) throws Exception {
        final boolean control = getIntent().getBooleanExtra("control", false);
        if (nonce != null && (control || !nonce.matches("[0-9a-f]{32}"))) throw new IllegalArgumentException();
        final String base = (control ? "https" : "http") + "://tauri.localhost/";
        final String page;
        try (java.io.InputStream stream = getAssets().open("storage.js");
             java.util.Scanner scanner = new java.util.Scanner(stream, "UTF-8")) {
            page = scanner.useDelimiter("\\A").next();
        }
        WebView web = new WebView(this);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setBlockNetworkLoads(true);
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onConsoleMessage(ConsoleMessage msg) {
                String receipt = msg.message();
                if (receipt.matches("isolated|restored [0-9]+ [a-f0-9]{64}|failed [A-Za-z]+")) {
                    Log.i("StorageProbe", android.os.Process.myPid() + " " +
                          WebView.getCurrentWebViewPackage().versionName + " " + receipt);
                }
                return true;
            }
        });
        setContentView(web);
        String seed = nonce == null ? "null" : "'" + nonce + "'";
        String html = "<!doctype html><meta charset=utf-8><script>window.checkOrigin=" +
                control + ";window.seed=" + seed + ";\n" + page + "</script>";
        web.loadDataWithBaseURL(base, html, "text/html", "utf-8", null);
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        try {
            Path file = getFilesDir().toPath().resolve("離線 筆記.md");
            String nonce = getIntent().getStringExtra("seed");
            if (nonce != null && state == null) {
                if (!nonce.matches("[0-9a-f]{32}")) throw new IllegalArgumentException();
                String note = "\ufeff# 日記 🌱  \r\n\r\n" + nonce + "\r\ne\u0301\t  ";
                Files.write(file, note.getBytes(StandardCharsets.UTF_8), StandardOpenOption.CREATE_NEW);
            }
            inspect(nonce);
            byte[] bytes = Files.readAllBytes(file);
            byte[] hash = MessageDigest.getInstance("SHA-256").digest(bytes);
            StringBuilder hex = new StringBuilder();
            for (byte b : hash) hex.append(String.format("%02x", b & 255));
            long first = getPackageManager().getPackageInfo(getPackageName(), 0).firstInstallTime;
            Log.i("RetentionCheck", "observed " + android.os.Process.myPid() + " " + first +
                  " " + bytes.length + " " + hex);
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }
}
