package dev.example.probe;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.DocumentsContract;
import android.webkit.WebView;
import android.webkit.WebChromeClient;
import android.webkit.ConsoleMessage;
import android.os.Bundle;
import android.util.Log;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.security.MessageDigest;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

public final class Check extends Activity {
    static { System.loadLibrary("identity"); }
    private static native boolean checkLocks(int reader, int writer, int other);
    private static native boolean lockReader(int reader, int peer, int writer);
    private static final String STORAGE = "com.android.externalstorage.documents";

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
        final boolean interrupt = getIntent().getBooleanExtra("interrupt", false);
        if (interrupt && (control || nonce != null)) throw new IllegalArgumentException();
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
        if (interrupt) web.setWebViewClient(new android.webkit.WebViewClient() {
            @Override public boolean onRenderProcessGone(WebView view, android.webkit.RenderProcessGoneDetail detail) {
                if (view != web || detail.didCrash()) return false;
                ((android.view.ViewGroup) view.getParent()).removeView(view);
                if (view.getParent() != null) return false;
                view.destroy();
                android.widget.TextView panel = new android.widget.TextView(Check.this);
                panel.setText("renderer stopped " + android.os.Process.myPid());
                panel.setOnClickListener(v -> finish());
                setContentView(panel);
                panel.post(() -> {
                    if (panel.isAttachedToWindow())
                        Log.i("StorageProbe", "fallback " + android.os.Process.myPid());
                });
                return true;
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onConsoleMessage(ConsoleMessage msg) {
                String receipt = msg.message();
                if (interrupt && receipt.equals("pending")) {
                    if (web.getWebViewRenderProcess() == null || !web.getWebViewRenderProcess().terminate())
                        throw new IllegalStateException("Renderer termination refused");
                    Log.i("StorageProbe", "terminated " + android.os.Process.myPid());
                }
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
                control + ";window.seed=" + seed + ";window.interrupt=" + interrupt + ";\n" + page + "</script>";
        web.loadDataWithBaseURL(base, html, "text/html", "utf-8", null);
    }

    private static String digest(byte[] bytes) throws Exception {
        byte[] hash = MessageDigest.getInstance("SHA-256").digest(bytes);
        StringBuilder hex = new StringBuilder();
        for (byte b : hash) hex.append(String.format("%02x", b & 255));
        return hex.toString();
    }

    private void select(String action) {
        Intent picker;
        if ("open".equals(action)) {
            picker = new Intent(Intent.ACTION_GET_CONTENT).setType("*/*")
                    .putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"application/zip", "application/x-zip-compressed"})
                    .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, false);
        } else {
            if (!action.matches("p[0-9a-f]{8}\\.zip")) throw new IllegalArgumentException();
            picker = new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/zip")
                    .putExtra(Intent.EXTRA_TITLE, action);
        }
        String documents = getIntent().getStringExtra("documents");
        if (!"com.android.documentsui".equals(documents) && !"com.google.android.documentsui".equals(documents))
            throw new IllegalArgumentException("Expected system picker");
        picker.setPackage(documents).addCategory(Intent.CATEGORY_OPENABLE);
        if (getIntent().getBooleanExtra("internal", false))
            picker.putExtra(DocumentsContract.EXTRA_INITIAL_URI,
                    DocumentsContract.buildDocumentUri(STORAGE, "primary:Documents"));
        startActivityForResult(picker, "open".equals(action) ? 1 : 2);
    }

    private int pickerPid;

    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        if (pickerPid != 0) state.putInt("pickerPid", pickerPid);
    }

    private void showResult(String result) {
        android.widget.TextView receipt = new android.widget.TextView(this);
        receipt.setText("picker " + getIntent().getStringExtra("operation") + " " + pickerPid + " " + result);
        setContentView(receipt);
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != ("open".equals(getIntent().getStringExtra("picker")) ? 1 : 2))
            throw new IllegalStateException("Unexpected activity result");
        if (result == RESULT_CANCELED) {
            showResult("cancelled");
            return;
        }
        try {
            Uri uri = data.getData();
            if (result != RESULT_OK || !"content".equals(uri.getScheme())) throw new IllegalStateException();
            Path root = getFilesDir().toPath();
            if (request == 2) {
                boolean internal = getIntent().getBooleanExtra("internal", false);
                String provider = internal ? STORAGE : "com.android.providers.downloads.documents";
                if (!provider.equals(uri.getAuthority())) throw new IllegalStateException("Wrong provider");
                byte[] note = Files.readAllBytes(root.resolve("離線 筆記.md"));
                CRC32 crc = new CRC32();
                crc.update(note);
                ZipEntry item = new ZipEntry("日記.md");
                item.setMethod(ZipEntry.STORED);
                item.setSize(note.length);
                item.setCrc(crc.getValue());
                try (ParcelFileDescriptor reader = getContentResolver().openFileDescriptor(uri, "r");
                     ParcelFileDescriptor peer = getContentResolver().openFileDescriptor(uri, internal ? "r" : "rw");
                     ParcelFileDescriptor fd = getContentResolver().openFileDescriptor(uri, "rw")) {
                    boolean held = internal ? lockReader(reader.getFd(), peer.getFd(), fd.getFd())
                                            : checkLocks(reader.getFd(), fd.getFd(), peer.getFd());
                    if (!held) {
                        showResult("lock-failed");
                        return;
                    }
                    if (reader.getStatSize() != 0 || fd.getStatSize() != 0)
                        throw new IllegalStateException("Occupied");
                    try (ZipOutputStream out = new ZipOutputStream(new ParcelFileDescriptor.AutoCloseOutputStream(fd))) {
                        out.putNextEntry(item);
                        out.write(note);
                        out.closeEntry();
                        out.finish();
                        out.flush();
                        fd.getFileDescriptor().sync();
                    }
                }
                showResult("saved");
            } else if (request == 1) {
                if (checkCallingOrSelfUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION) != 0)
                    throw new IllegalStateException("No read grant");
                try (InputStream stream = getContentResolver().openInputStream(uri)) {
                    Files.copy(stream, root.resolve("copy.zip"));
                }
                Files.write(root.resolve("source"), uri.toString().getBytes(StandardCharsets.UTF_8),
                        StandardOpenOption.CREATE_NEW);
                showResult("copied");
            }
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }

    @Override protected void onDestroy() {
        super.onDestroy();
        if (isFinishing() && getIntent().getBooleanExtra("interrupt", false))
            Log.i("StorageProbe", "closed " + android.os.Process.myPid());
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
            String action = getIntent().getStringExtra("picker");
            if (action != null) {
                if (state == null) {
                    pickerPid = android.os.Process.myPid();
                    Log.i("RetentionCheck", "launch " + getIntent().getStringExtra("operation") + " " +
                            android.os.Process.myUid() + " " + pickerPid);
                    select(action);
                } else {
                    pickerPid = state.getInt("pickerPid");
                    if (pickerPid <= 0) throw new IllegalStateException("Missing picker state");
                }
                return;
            }
            String nonce = getIntent().getStringExtra("seed");
            if (nonce != null && state == null) {
                if (!nonce.matches("[0-9a-f]{32}")) throw new IllegalArgumentException();
                String note = "\ufeff# 日記 🌱  \r\n\r\n" + nonce + "\r\ne\u0301\t  ";
                Files.write(file, note.getBytes(StandardCharsets.UTF_8), StandardOpenOption.CREATE_NEW);
            }
            inspect(nonce);
            byte[] bytes = Files.readAllBytes(file);
            Path copy = file.resolveSibling("copy.zip");
            if (Files.exists(copy)) {
                Uri source = Uri.parse(new String(Files.readAllBytes(file.resolveSibling("source")),
                        StandardCharsets.UTF_8));
                if (checkCallingOrSelfUriPermission(source, Intent.FLAG_GRANT_READ_URI_PERMISSION) == 0
                        || !getContentResolver().getPersistedUriPermissions().isEmpty())
                    throw new IllegalStateException("Grant survived stop");
                Log.i("RetentionCheck", "private " + android.os.Process.myPid() + " " + digest(Files.readAllBytes(copy)));
            }
            long first = getPackageManager().getPackageInfo(getPackageName(), 0).firstInstallTime;
            Log.i("RetentionCheck", "observed " + android.os.Process.myPid() + " " + first +
                  " " + bytes.length + " " + digest(bytes));
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }
}
