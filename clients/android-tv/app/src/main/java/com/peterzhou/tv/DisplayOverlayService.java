package com.peterzhou.tv;

import android.app.Service;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.provider.Settings;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.widget.FrameLayout;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import org.json.JSONObject;

public final class DisplayOverlayService extends Service {
    private static final String EXTRA_BUNDLE_ID = "bundle_id";
    private static final String EXTRA_SESSION_SECONDS = "session_seconds";
    private WindowManager windowManager;
    private OverlayRoot overlay;
    private WebView webView;
    private BundleVerifier.VerifiedBundle activeBundle;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable expireDisplay = new Runnable() {
        @Override
        public void run() {
            stopSelf();
        }
    };

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String bundleId = intent == null ? null : intent.getStringExtra(EXTRA_BUNDLE_ID);
        if (bundleId == null || bundleId.isEmpty()) {
            writeStatus("bundle_rejected", "missing bundle id");
            stopSelf();
            return START_NOT_STICKY;
        }
        int sessionSeconds = Math.max(30, Math.min(
                intent.getIntExtra(EXTRA_SESSION_SECONDS, 1800),
                86400
        ));
        handler.removeCallbacks(expireDisplay);
        handler.postDelayed(expireDisplay, sessionSeconds * 1000L);
        showBundle(bundleId);
        return START_NOT_STICKY;
    }

    private void showBundle(String bundleId) {
        removeOverlay();
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M
                    && !Settings.canDrawOverlays(this)) {
                throw new IllegalStateException("TV display overlay permission is unavailable");
            }
            File files = getExternalFilesDir(null);
            if (files == null) {
                throw new IllegalStateException("television storage is unavailable");
            }
            activeBundle = BundleCache.prepare(files, bundleId);
            windowManager = (WindowManager) getSystemService(WINDOW_SERVICE);
            webView = new WebView(this);
            webView.setBackgroundColor(Color.rgb(248, 248, 242));
            webView.setFocusable(true);
            webView.setFocusableInTouchMode(true);
            configureWebView(webView.getSettings());
            webView.setWebViewClient(new LocalContentWebViewClient(
                    activeBundle,
                    getAssets(),
                    new LocalContentWebViewClient.PageListener() {
                        @Override
                        public void onContentReady(String url) {
                            writeStatus("display_ready", null);
                        }

                        @Override
                        public void onContentError(String message) {
                            writeStatus("display_error", message);
                        }
                    }
            ));
            overlay = new OverlayRoot();
            overlay.setBackgroundColor(Color.rgb(248, 248, 242));
            overlay.addView(webView, new FrameLayout.LayoutParams(
                    FrameLayout.LayoutParams.MATCH_PARENT,
                    FrameLayout.LayoutParams.MATCH_PARENT
            ));
            WindowManager.LayoutParams params = new WindowManager.LayoutParams(
                    WindowManager.LayoutParams.MATCH_PARENT,
                    WindowManager.LayoutParams.MATCH_PARENT,
                    Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                            ? WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
                            : WindowManager.LayoutParams.TYPE_PHONE,
                    WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN
                            | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS
                            | WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON,
                    PixelFormat.OPAQUE
            );
            params.gravity = Gravity.TOP | Gravity.START;
            windowManager.addView(overlay, params);
            webView.requestFocus();
            webView.loadUrl(
                    "https://" + LocalContentWebViewClient.ORIGIN_HOST
                            + LocalContentWebViewClient.CONTENT_PREFIX
                            + activeBundle.entrypoint
            );
        } catch (Exception error) {
            removeOverlay();
            writeStatus("bundle_rejected", error.getMessage());
            stopSelf();
        }
    }

    private void configureWebView(WebSettings settings) {
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setAllowFileAccessFromFileURLs(false);
        settings.setAllowUniversalAccessFromFileURLs(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setMediaPlaybackRequiresUserGesture(true);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            settings.setSafeBrowsingEnabled(true);
        }
    }

    private void writeStatus(String state, String message) {
        try {
            File files = getExternalFilesDir(null);
            if (files == null) {
                return;
            }
            JSONObject payload = new JSONObject();
            payload.put("schema_version", "peter_zhou_tv_client_status.v1");
            payload.put("state", state);
            payload.put("bundle_id", activeBundle == null ? JSONObject.NULL : activeBundle.bundleId);
            if (message != null) {
                payload.put("message", message);
            }
            File target = new File(files, "current-status.json");
            File temporary = new File(files, ".current-status.json.tmp");
            try (FileOutputStream output = new FileOutputStream(temporary)) {
                output.write(payload.toString().getBytes(StandardCharsets.UTF_8));
                output.getFD().sync();
            }
            if (!temporary.renameTo(target)) {
                throw new IllegalStateException("status publish failed");
            }
        } catch (Exception ignored) {
            // Host-side status verification reports missing or stale status.
        }
    }

    private void removeOverlay() {
        if (overlay != null && windowManager != null) {
            try {
                windowManager.removeView(overlay);
            } catch (IllegalArgumentException ignored) {
                // The system may already have detached the overlay.
            }
        }
        if (webView != null) {
            webView.stopLoading();
            webView.destroy();
            webView = null;
        }
        overlay = null;
        activeBundle = null;
    }

    @Override
    public void onDestroy() {
        handler.removeCallbacks(expireDisplay);
        if (activeBundle != null) {
            writeStatus("stopped", null);
        }
        removeOverlay();
        super.onDestroy();
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    private final class OverlayRoot extends FrameLayout {
        OverlayRoot() {
            super(DisplayOverlayService.this);
            setFocusable(true);
            setFocusableInTouchMode(true);
        }

        @Override
        public boolean dispatchKeyEvent(KeyEvent event) {
            if (event.getKeyCode() == KeyEvent.KEYCODE_BACK
                    && event.getAction() == KeyEvent.ACTION_UP) {
                if (webView != null && webView.canGoBack()) {
                    webView.goBack();
                } else {
                    stopSelf();
                }
                return true;
            }
            return super.dispatchKeyEvent(event);
        }
    }
}
