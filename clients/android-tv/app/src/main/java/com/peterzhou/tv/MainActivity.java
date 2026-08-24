package com.peterzhou.tv;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import org.json.JSONObject;

public final class MainActivity extends Activity {
    static final String EXTRA_BUNDLE_ID = "bundle_id";
    private FrameLayout root;
    private LinearLayout home;
    private TextView status;
    private Button reopenButton;
    private WebView webView;
    private BundleVerifier.VerifiedBundle activeBundle;

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().setFlags(
                WindowManager.LayoutParams.FLAG_FULLSCREEN,
                WindowManager.LayoutParams.FLAG_FULLSCREEN
        );
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        buildShell();
        handleLaunchIntent(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleLaunchIntent(intent);
    }

    private void handleLaunchIntent(Intent intent) {
        String requested = intent.getStringExtra(EXTRA_BUNDLE_ID);
        if (requested != null && !requested.isEmpty()) {
            startDisplayService(
                    requested,
                    intent.getIntExtra("session_seconds", 1800)
            );
            finish();
        } else {
            showHome("等待 Peter Zhou 推送学习内容");
        }
    }

    private void buildShell() {
        root = new FrameLayout(this);
        root.setBackgroundColor(Color.rgb(18, 35, 28));

        home = new LinearLayout(this);
        home.setOrientation(LinearLayout.VERTICAL);
        home.setGravity(Gravity.CENTER);
        home.setPadding(dp(96), dp(64), dp(96), dp(64));

        TextView title = new TextView(this);
        title.setText("Peter Zhou 超级老师");
        title.setTextColor(Color.rgb(248, 245, 226));
        title.setTextSize(48);
        title.setGravity(Gravity.CENTER);
        home.addView(title, fullWidthWrap());

        status = new TextView(this);
        status.setTextColor(Color.rgb(186, 211, 193));
        status.setTextSize(26);
        status.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams statusParams = fullWidthWrap();
        statusParams.setMargins(0, dp(24), 0, dp(36));
        home.addView(status, statusParams);

        reopenButton = new Button(this);
        reopenButton.setText("继续上次学习");
        reopenButton.setTextSize(24);
        reopenButton.setAllCaps(false);
        reopenButton.setFocusable(true);
        reopenButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View view) {
                String previous = getPreferences(MODE_PRIVATE).getString("last_bundle_id", "");
                if (previous.isEmpty()) {
                    showHome("还没有已验证的学习内容");
                } else {
                    startDisplayService(previous, 1800);
                    finish();
                }
            }
        });
        reopenButton.setOnFocusChangeListener(new View.OnFocusChangeListener() {
            @Override
            public void onFocusChange(View view, boolean focused) {
                view.setScaleX(focused ? 1.08f : 1.0f);
                view.setScaleY(focused ? 1.08f : 1.0f);
            }
        });
        home.addView(reopenButton, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
        ));

        webView = new WebView(this);
        webView.setBackgroundColor(Color.rgb(248, 248, 242));
        webView.setFocusable(true);
        webView.setFocusableInTouchMode(true);
        configureWebView(webView.getSettings());

        root.addView(home, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT
        ));
        root.addView(webView, new FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.MATCH_PARENT
        ));
        setContentView(root);
    }

    private void startDisplayService(String bundleId, int sessionSeconds) {
        Intent display = new Intent(this, DisplayOverlayService.class);
        display.putExtra(EXTRA_BUNDLE_ID, bundleId);
        display.putExtra("session_seconds", sessionSeconds);
        startService(display);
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

    private void openBundle(String bundleId) {
        try {
            File files = getExternalFilesDir(null);
            if (files == null) {
                throw new IllegalStateException("电视存储不可用");
            }
            activeBundle = BundleCache.prepare(files, bundleId);
            webView.setWebViewClient(new LocalContentWebViewClient(
                    activeBundle,
                    getAssets(),
                    new LocalContentWebViewClient.PageListener() {
                        @Override
                        public void onContentReady(String url) {
                            getPreferences(MODE_PRIVATE)
                                    .edit()
                                    .putString("last_bundle_id", activeBundle.bundleId)
                                    .apply();
                            writeStatus("display_ready", null);
                        }

                        @Override
                        public void onContentError(String message) {
                            writeStatus("display_error", message);
                        }
                    }
            ));
            home.setVisibility(View.GONE);
            webView.setVisibility(View.VISIBLE);
            webView.requestFocus();
            webView.loadUrl(
                    "https://" + LocalContentWebViewClient.ORIGIN_HOST
                            + LocalContentWebViewClient.CONTENT_PREFIX
                            + activeBundle.entrypoint
            );
        } catch (Exception error) {
            activeBundle = null;
            showHome("内容校验失败，请在 MacBook 重新投放");
            writeStatus("bundle_rejected", error.getMessage());
        }
    }

    private void showHome(String message) {
        webView.setVisibility(View.GONE);
        home.setVisibility(View.VISIBLE);
        status.setText(message);
        reopenButton.requestFocus();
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
            // Host-side status verification will report a missing or stale status file.
        }
    }

    private LinearLayout.LayoutParams fullWidthWrap() {
        return new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
        );
    }

    @Override
    public void onBackPressed() {
        if (webView.getVisibility() == View.VISIBLE) {
            if (webView.canGoBack()) {
                webView.goBack();
            } else {
                showHome("已返回 Peter Zhou 首页");
            }
            return;
        }
        super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        if (webView != null) {
            webView.stopLoading();
            webView.destroy();
        }
        super.onDestroy();
    }
}
