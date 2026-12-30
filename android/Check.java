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
    // Both apps use the same Java class name. Authorities must remain private
    // and unique across installations or Android rejects the second APK.
    public static final class Local extends android.content.ContentProvider {
        @Override public boolean onCreate() { return true; }
        @Override public String getType(android.net.Uri uri) { return null; }
        @Override public android.database.Cursor query(android.net.Uri uri, String[] columns,
                String where, String[] args, String order) { return null; }
        @Override public android.net.Uri insert(android.net.Uri uri, android.content.ContentValues v) { return null; }
        @Override public int delete(android.net.Uri uri, String where, String[] args) { return 0; }
        @Override public int update(android.net.Uri uri, android.content.ContentValues v,
                String where, String[] args) { return 0; }
    }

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
            android.content.pm.ProviderInfo provider =
                    getPackageManager().resolveContentProvider(getPackageName() + ".files", 0);
            if (provider == null || provider.exported || !getPackageName().equals(provider.packageName)
                    || provider.applicationInfo.uid != android.os.Process.myUid())
                throw new IllegalStateException("Unexpected provider owner");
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
