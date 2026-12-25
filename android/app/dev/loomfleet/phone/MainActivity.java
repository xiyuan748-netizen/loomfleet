package dev.loomfleet.phone;

import android.Manifest;
import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.PersistableBundle;
import android.util.Base64;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import com.google.zxing.BarcodeFormat;
import com.google.zxing.qrcode.QRCodeWriter;
import com.google.zxing.common.BitMatrix;
import org.json.JSONObject;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.util.HashMap;
import java.util.Map;

/** Only app-owned resources enter this WebView. No remote script or web login. */
public final class MainActivity extends Activity {
    static final int READ_CODE = 42;
    static final String HOST = "appassets.androidplatform.net";
    static final String PAGE = "https://" + HOST + "/";
    private WebView web;
    private NativePhone phone;
    private boolean scanning;
    private static final String POLICY =
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; " +
        "connect-src 'none'; object-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'";

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        WebView.setWebContentsDebuggingEnabled(false);
        web = new WebView(this);
        web.setSaveEnabled(false);
        web.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setAllowFileAccessFromFileURLs(false);
        s.setAllowUniversalAccessFromFileURLs(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setGeolocationEnabled(false);
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);
        s.setSupportMultipleWindows(false);
        s.setJavaScriptCanOpenWindowsAutomatically(false);
        CookieManager.getInstance().setAcceptCookie(false);
        phone = new NativePhone(this);
        web.addJavascriptInterface(new Handset(), "Handset");
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView w, WebResourceRequest req) {
                Uri url = req.getUrl();
                return !req.isForMainFrame() || !local(url) || !"/".equals(url.getPath());
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView w, WebResourceRequest r) {
                Uri url = r.getUrl();
                if (!local(url) || !"GET".equals(r.getMethod())) return deny();
                String file = url.getEncodedPath();
                if ("/".equals(file)) file = "/android.html";
                if (file == null || !file.matches("/[a-z-]+\\.(js|html|css|svg|txt)")) return deny();
                if (file.endsWith(".html") && !r.isForMainFrame()) return deny();
                String kind = file.endsWith(".js") ? "text/javascript" :
                    file.endsWith(".css") ? "text/css" : file.endsWith(".svg") ? "image/svg+xml" :
                    file.endsWith(".txt") ? "text/plain" : "text/html";
                Map<String, String> headers = new HashMap<>();
                headers.put("Content-Security-Policy", POLICY);
                headers.put("X-Content-Type-Options", "nosniff");
                headers.put("Cache-Control", "no-store");
                headers.put("Referrer-Policy", "no-referrer");
                try {
                    return new WebResourceResponse(kind, "UTF-8", 200, "OK", headers,
                        getAssets().open(file.substring(1)));
                } catch (IOException e) {
                    return deny();
                }
            }
        });
        web.setOnApplyWindowInsetsListener((v, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets p = insets.getInsets(WindowInsets.Type.systemBars() |
                    WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                v.setPadding(p.left,p.top,p.right,p.bottom);
            }
            return insets;
        });
        setContentView(web);
        tint();
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                android.window.OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::back);
        }
        web.loadUrl(PAGE);
    }
    @Override public void onConfigurationChanged(Configuration conf) {
        super.onConfigurationChanged(conf);
        tint();
    }
    private void tint() {
        boolean dark = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK) ==
            Configuration.UI_MODE_NIGHT_YES;
        int background = dark ? Color.rgb(18,23,36) : Color.rgb(246,247,251);
        web.setBackgroundColor(background);
        getWindow().setStatusBarColor(background);
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            WindowInsetsController controller = getWindow().getInsetsController();
            if (controller != null) {
                int flags=WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS |
                    WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
                getWindow().setNavigationBarColor(background);
                controller.setSystemBarsAppearance(dark ? 0 : flags,flags);
            }
        }
    }
    private static boolean local(Uri u) {
        return "https".equals(u.getScheme()) && HOST.equals(u.getEncodedAuthority());
    }
    private static WebResourceResponse deny() {
        return new WebResourceResponse("text/plain", "UTF-8", 403, "Forbidden",
            new HashMap<>(), new ByteArrayInputStream(new byte[0]));
    }
    private void back() {
        if (web == null) return;
        web.evaluateJavascript("window.loomBack ? window.loomBack() : false", result -> {
            if (!"true".equals(result) && web != null) moveTaskToBack(true);
        });
    }
    @Override public void onBackPressed(){ back(); }
    @Override protected void onDestroy(){
        if (phone != null) phone.destroy();
        if (web!=null) {
            web.removeJavascriptInterface("Handset");
            web.destroy();
            web=null;
        }
        super.onDestroy();
    }
    private void scanned(String value) {
        scanning=false;
        if (web!=null && local(Uri.parse(web.getUrl()))) {
            web.evaluateJavascript("window.loomScan("+JSONObject.quote(value)+")",null);
        }
    }
    private void startCamera() {
        try {
            startActivityForResult(new Intent(this,ScanActivity.class), READ_CODE);
        } catch (RuntimeException e) { scanned(""); }
    }
    @Override public void onRequestPermissionsResult(int request, String[] names, int[] results) {
        super.onRequestPermissionsResult(request,names,results);
        if (request!=READ_CODE) return;
        if (results.length>0 && results[0]==PackageManager.PERMISSION_GRANTED) startCamera();
        else scanned("");
    }
    @Override protected void onActivityResult(int request,int result,Intent data) {
        super.onActivityResult(request,result,data);
        if (request==READ_CODE) {
            String value=(result==RESULT_OK && data!=null) ? data.getStringExtra("code") : null;
            scanned(value==null ? "" : value);
        }
    }

    public final class Handset {
        @JavascriptInterface public boolean remembered() { return phone.remembered(); }
        @JavascriptInterface public boolean forget() { return phone.forget(); }
        @JavascriptInterface public boolean nativeReady() { return phone.available(); }
        @JavascriptInterface public String network() { return phone.network(); }
        @JavascriptInterface public int networkGeneration() { return phone.networkGeneration(); }
        @JavascriptInterface public String direct(String frame) { return phone.invoke(frame); }
        @JavascriptInterface public void scan() {
            runOnUiThread(() -> {
                if (web==null || scanning || !hasWindowFocus()) return;
                scanning=true;
                if (checkSelfPermission(Manifest.permission.CAMERA)==PackageManager.PERMISSION_GRANTED)
                    startCamera();
                else requestPermissions(new String[]{Manifest.permission.CAMERA},READ_CODE);
            });
        }
        @JavascriptInterface public String qr(String reply) {
            if (!valid(reply) || reply.length()>2200) return "";
            try {
                BitMatrix cells=new QRCodeWriter().encode(reply,BarcodeFormat.QR_CODE,680,680);
                int edge=cells.getWidth();
                int[] px=new int[edge*edge];
                for (int y=0;y<edge;y++) for (int x=0;x<edge;x++)
                    px[y*edge+x]=cells.get(x,y)?Color.BLACK:Color.WHITE;
                Bitmap bitmap=Bitmap.createBitmap(px,edge,edge,Bitmap.Config.ARGB_8888);
                ByteArrayOutputStream stream=new ByteArrayOutputStream();
                bitmap.compress(Bitmap.CompressFormat.PNG,100,stream);
                bitmap.recycle();
                return "data:image/png;base64," + Base64.encodeToString(stream.toByteArray(), Base64.NO_WRAP);
            } catch (Exception e) { return ""; }
        }
        @JavascriptInterface public void copy(String reply) {
            if (!valid(reply)) return;
            runOnUiThread(()->{
                ClipData clip=ClipData.newPlainText("Loomfleet",reply);
                PersistableBundle extras=new PersistableBundle();
                extras.putBoolean("android.content.extra.IS_SENSITIVE",true);
                clip.getDescription().setExtras(extras);
                getSystemService(ClipboardManager.class).setPrimaryClip(clip);
            });
        }
        private boolean valid(String text) {
            return text!=null && text.length()<=32768 && text.matches("LFA1\\.[A-Za-z0-9_-]+");
        }
    }
}
