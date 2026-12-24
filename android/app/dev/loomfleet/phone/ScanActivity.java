package dev.loomfleet.phone;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.ImageFormat;
import android.hardware.Camera;
import android.os.Bundle;
import android.view.Gravity;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.TextView;

import com.google.zxing.BinaryBitmap;
import com.google.zxing.DecodeHintType;
import com.google.zxing.PlanarYUVLuminanceSource;
import com.google.zxing.ReaderException;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;

import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/** One on-device QR scan. Frames never leave memory or reach the WebView. */
@SuppressWarnings("deprecation")
public final class ScanActivity extends Activity implements SurfaceHolder.Callback {
    private SurfaceView preview;
    private Camera camera;
    private final AtomicBoolean busy=new AtomicBoolean(false);
    private final ExecutorService decoder=Executors.newSingleThreadExecutor();
    private boolean resumed;
    private boolean ready;
    private int selected;
    private int dp(int value) {return Math.round(value * getResources().getDisplayMetrics().density);}

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        boolean cn=Locale.getDefault().getLanguage().equals("zh");
        FrameLayout root=new FrameLayout(this);
        root.setBackgroundColor(Color.rgb(18,23,36));
        preview=new SurfaceView(this);
        preview.getHolder().addCallback(this);
        root.addView(preview,new FrameLayout.LayoutParams(-1,-1, Gravity.CENTER));
        TextView help=new TextView(this);
        help.setText(cn?"对准电脑上的安卓直连二维码":"Scan the Android QR code on your hub");
        help.setTextColor(Color.WHITE);
        help.setTextSize(18);
        help.setGravity(Gravity.CENTER);
        help.setPadding(dp(16),dp(52),dp(16),dp(22));
        help.setBackgroundColor(0xB0141928);
        root.addView(help,new FrameLayout.LayoutParams(-1,-2,Gravity.TOP));
        Button cancel=new Button(this);
        cancel.setText(cn?"取消":"Cancel");
        cancel.setOnClickListener(v->finish());
        FrameLayout.LayoutParams layout=new FrameLayout.LayoutParams(dp(180),dp(56),Gravity.BOTTOM|Gravity.CENTER_HORIZONTAL);
        layout.bottomMargin=dp(52);
        root.addView(cancel,layout);
        setContentView(root);
    }
    @Override public void onResume() {super.onResume();resumed=true;start();}
    @Override public void onPause() {resumed=false;stop();super.onPause();}
    @Override public void onDestroy(){stop();decoder.shutdownNow();super.onDestroy();}
    @Override public void surfaceCreated(SurfaceHolder holder){ready=true;start();}
    @Override public void surfaceChanged(SurfaceHolder holder,int f,int width,int height){}
    @Override public void surfaceDestroyed(SurfaceHolder holder){ready=false;stop();}
    private void stop() {
        Camera old=camera;
        camera=null;
        if (old==null)return;
        try {
            old.setPreviewCallback(null);
            old.stopPreview();
        } catch (RuntimeException ignored) {
        } finally {old.release();}
    }
    private void start() {
        if (!resumed || !ready || camera!=null || isFinishing())return;
        try {
            Camera.CameraInfo info=new Camera.CameraInfo();
            selected=-1;
            for(int id=0;id<Camera.getNumberOfCameras();id++) {
                Camera.getCameraInfo(id,info);
                if (info.facing==Camera.CameraInfo.CAMERA_FACING_BACK){selected=id;break;}
            }
            if (selected<0){finish();return;}
            camera=Camera.open(selected);
            int rotation=getWindowManager().getDefaultDisplay().getRotation();
            int degrees=rotation==Surface.ROTATION_90?90:rotation==Surface.ROTATION_180?180:
                rotation==Surface.ROTATION_270?270:0;
            int turn=(info.orientation-degrees+360)%360;
            camera.setDisplayOrientation(turn);
            camera.setPreviewDisplay(preview.getHolder());
            Camera.Parameters p=camera.getParameters();
            p.setPreviewFormat(ImageFormat.NV21);
            Camera.Size best=p.getPreviewSize();
            for(Camera.Size size:p.getSupportedPreviewSizes()){
                if(Math.abs(size.width-1280)<Math.abs(best.width-1280))best=size;
            }
            p.setPreviewSize(best.width,best.height);
            List<String> modes=p.getSupportedFocusModes();
            if (modes!=null && modes.contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE))
                p.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
            camera.setParameters(p);
            int w=best.width, h=best.height;
            int displayWidth=turn%180==0?w:h, displayHeight=turn%180==0?h:w;
            int width=getResources().getDisplayMetrics().widthPixels;
            preview.setLayoutParams(new FrameLayout.LayoutParams(width,Math.round((float)width*displayHeight/displayWidth),Gravity.CENTER));
            camera.setPreviewCallback((data,cam)->{
                if (data==null || data.length<w*h || !busy.compareAndSet(false,true)) return;
                byte[] luminance=java.util.Arrays.copyOf(data,w*h);
                decoder.execute(()->decode(luminance,w,h));
            });
            camera.startPreview();
        } catch (Exception ignored) {stop();finish();}
    }
    private void decode(byte[] y,int w,int h) {
        try {
            PlanarYUVLuminanceSource src=new PlanarYUVLuminanceSource(y,w,h,0,0,w,h,false);
            BinaryBitmap bitmap=new BinaryBitmap(new HybridBinarizer(src));
            String result=new QRCodeReader().decode(bitmap, Collections.singletonMap(DecodeHintType.TRY_HARDER,true)).getText();
            if (result.length()<=32768 && result.matches("LF1\\.[A-Za-z0-9_-]+")) {
                runOnUiThread(()->{
                    if (!isFinishing() && resumed) {
                        setResult(RESULT_OK,new Intent().putExtra("code",result));
                        finish();
                    }
                });
            }
        } catch (ReaderException | RuntimeException ignored) {
            // An ordinary camera frame rarely contains a complete code.
        } finally {busy.set(false);}
    }
}
