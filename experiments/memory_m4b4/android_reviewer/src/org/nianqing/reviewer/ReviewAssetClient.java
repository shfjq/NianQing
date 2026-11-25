package org.nianqing.reviewer;

import android.content.res.AssetManager;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.util.Collections;

/** One packaged document, including its styles, script and frozen development materials. */
class ReviewAssetClient extends WebViewClient {
    static final String PAGE = "https://appassets.androidplatform.net/review/index.html";
    private final AssetManager assets;

    ReviewAssetClient(AssetManager assets) {
        this.assets = assets;
    }

    private static boolean isPage(WebResourceRequest request) {
        String url = request.getUrl().toString();
        return request.isForMainFrame() && "GET".equals(request.getMethod())
                && (PAGE.equals(url) || (PAGE + "#history").equals(url));
    }

    @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
        return !isPage(request);
    }

    @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
        if (!isPage(request)) return error(403, "Forbidden");
        try {
            // The request never supplies an asset path. Never return null (network fallback).
            return new WebResourceResponse("text/html", "UTF-8", 200, "OK",
                    Collections.singletonMap("Cache-Control", "no-store"), assets.open("review.html"));
        } catch (IOException e) {
            return error(404, "Not Found");
        }
    }

    private static WebResourceResponse error(int status, String reason) {
        return new WebResourceResponse("text/plain", "UTF-8", status, reason,
                Collections.emptyMap(), new ByteArrayInputStream(new byte[0]));
    }
}
