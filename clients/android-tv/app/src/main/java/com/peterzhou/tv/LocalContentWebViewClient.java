package com.peterzhou.tv;

import android.content.res.AssetManager;
import android.net.Uri;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import java.io.ByteArrayInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;

final class LocalContentWebViewClient extends WebViewClient {
    static final String ORIGIN_HOST = "appassets.peterzhou.local";
    static final String CONTENT_PREFIX = "/content/";
    static final String RUNTIME_PREFIX = "/runtime/";

    interface PageListener {
        void onContentReady(String url);
        void onContentError(String message);
    }

    private final BundleVerifier.VerifiedBundle bundle;
    private final AssetManager assets;
    private final PageListener listener;

    LocalContentWebViewClient(
            BundleVerifier.VerifiedBundle bundle,
            AssetManager assets,
            PageListener listener
    ) {
        this.bundle = bundle;
        this.assets = assets;
        this.listener = listener;
    }

    @Override
    public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
        return !isAllowedOrigin(request.getUrl());
    }

    @Override
    public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
        Uri uri = request.getUrl();
        if (!isAllowedOrigin(uri)) {
            return denied();
        }
        String path = uri.getPath();
        try {
            if (path != null && path.startsWith(CONTENT_PREFIX)) {
                String relative = path.substring(CONTENT_PREFIX.length());
                File target = new File(bundle.root, relative).getCanonicalFile();
                String root = bundle.root.getCanonicalPath() + File.separator;
                if (!target.getCanonicalPath().startsWith(root) || !target.isFile()) {
                    return denied();
                }
                String mime = bundle.mimeTypes.get(relative);
                if (mime == null) {
                    return denied();
                }
                return response(mime, new FileInputStream(target));
            }
            if (path != null && path.startsWith(RUNTIME_PREFIX)) {
                String relative = path.substring(1);
                return response(runtimeMime(relative), assets.open(relative));
            }
        } catch (IOException error) {
            listener.onContentError("本地学习资源读取失败");
        }
        return denied();
    }

    @Override
    public void onPageFinished(WebView view, String url) {
        if (isAllowedOrigin(Uri.parse(url))) {
            listener.onContentReady(url);
        }
    }

    private static boolean isAllowedOrigin(Uri uri) {
        return "https".equals(uri.getScheme()) && ORIGIN_HOST.equals(uri.getHost());
    }

    private static WebResourceResponse response(String mime, InputStream input) {
        String encoding = mime.startsWith("text/") || mime.contains("javascript")
                ? "UTF-8"
                : null;
        return new WebResourceResponse(mime, encoding, input);
    }

    private static String runtimeMime(String path) {
        if (path.endsWith(".js")) {
            return "application/javascript";
        }
        if (path.endsWith(".css")) {
            return "text/css";
        }
        return "application/octet-stream";
    }

    private static WebResourceResponse denied() {
        return new WebResourceResponse(
                "text/plain",
                "UTF-8",
                new ByteArrayInputStream("blocked".getBytes(StandardCharsets.UTF_8))
        );
    }
}
