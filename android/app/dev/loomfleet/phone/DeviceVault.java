package dev.loomfleet.phone;

import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.AtomicFile;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.Arrays;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import org.json.JSONObject;

/** One approved controller per app installation. No transport or token string
 * is returned to the WebView. Android owns the non-exportable wrapping key. */
final class DeviceVault {
    private static final String STORE = "AndroidKeyStore";
    private static final String ALIAS = "loomfleet.returning.v1";
    private static final String AES_GCM = "AES/GCM/NoPadding";
    private static final int MAX = 16384;
    private final AtomicFile file;
    private final byte[] context;

    DeviceVault(Context app) {
        file = new AtomicFile(new File(app.getNoBackupFilesDir(), "controller-v1.bin"));
        context = (app.getPackageName() + ":" + ALIAS).getBytes(StandardCharsets.UTF_8);
    }

    private static KeyStore keyStore() throws Exception {
        KeyStore keys = KeyStore.getInstance(STORE);
        keys.load(null);
        return keys;
    }

    private static SecretKey key(boolean create) throws Exception {
        KeyStore keys = keyStore();
        if (keys.containsAlias(ALIAS)) return (SecretKey) keys.getKey(ALIAS, null);
        if (!create) throw new IllegalStateException();
        KeyGenerator gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE);
        gen.init(new KeyGenParameterSpec.Builder(ALIAS,
            KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
            .setKeySize(256)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setRandomizedEncryptionRequired(true).build());
        return gen.generateKey();
    }

    boolean present() {
        return file.getBaseFile().isFile();
    }

    void save(JSONObject device) throws Exception {
        byte[] plain = device.toString().getBytes(StandardCharsets.UTF_8);
        try {
            if (plain.length > MAX - 32) throw new IllegalArgumentException();
            Cipher cipher = Cipher.getInstance(AES_GCM);
            cipher.init(Cipher.ENCRYPT_MODE, key(true));
            cipher.updateAAD(context);
            byte[] iv = cipher.getIV();
            if (iv.length != 12) throw new IllegalStateException();
            byte[] encrypted = cipher.doFinal(plain);
            FileOutputStream out = file.startWrite();
            try {
                out.write(iv);
                out.write(encrypted);
                file.finishWrite(out);
            } catch (Exception e) {
                file.failWrite(out);
                throw e;
            }
            // AtomicFile can report write failures only via readback.
            if (!device.getString("grant").equals(load().getString("grant")))
                throw new IllegalStateException();
        } finally { Arrays.fill(plain, (byte)0); }
    }

    JSONObject load() throws Exception {
        long size = file.getBaseFile().length();
        if (size <= 28 || size > MAX) throw new IllegalArgumentException();
        byte[] stored = file.readFully();
        Cipher cipher = Cipher.getInstance(AES_GCM);
        cipher.init(Cipher.DECRYPT_MODE, key(false), new GCMParameterSpec(128, stored, 0, 12));
        cipher.updateAAD(context);
        byte[] plain = cipher.doFinal(stored, 12, stored.length - 12);
        try { return new JSONObject(new String(plain, StandardCharsets.UTF_8)); }
        finally { Arrays.fill(plain, (byte)0); }
    }

    boolean forget() {
        file.delete();
        try { keyStore().deleteEntry(ALIAS); } catch (Exception ignored) { }
        return !present();
    }
}
