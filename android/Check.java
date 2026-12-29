package dev.example.probe;

import android.app.Activity;
import android.os.Bundle;
import android.util.Log;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.security.MessageDigest;

public final class Check extends Activity {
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
