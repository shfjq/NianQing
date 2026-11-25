package org.nianqing.reviewer.test;

import android.content.Context;
import android.net.Uri;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebViewClient;
import java.io.InputStream;
import java.security.MessageDigest;
import java.util.Arrays;
import java.util.Collections;
import java.util.Map;

/** Calls the installed APK's actual client against its own AssetManager. No renderer or server. */
final class LocalRouteTest {
    private static final String PAGE = "https://appassets.androidplatform.net/review/index.html";

    private static WebResourceRequest request(String url, String method, boolean main) {
        return new WebResourceRequest() {
            public Uri getUrl() { return Uri.parse(url); }
            public boolean isForMainFrame() { return main; }
            public boolean isRedirect() { return false; }
            public boolean hasGesture() { return false; }
            public String getMethod() { return method; }
            public Map<String,String> getRequestHeaders() { return Collections.emptyMap(); }
        };
    }

    private static byte[] digest(InputStream source) throws Exception {
        try (InputStream in = source) {
            MessageDigest hash = MessageDigest.getInstance("SHA-256");
            byte[] buf = new byte[4096];
            int n;
            while ((n = in.read(buf)) != -1) hash.update(buf, 0, n);
            return hash.digest();
        }
    }

    private static void rejected(WebViewClient client, WebResourceRequest req) throws Exception {
        WebResourceResponse response = client.shouldInterceptRequest(null, req);
        try (InputStream body = response.getData()) {
            if (!client.shouldOverrideUrlLoading(null, req) || response.getStatusCode() != 403
                    || body.read() != -1) throw new AssertionError("Denied route passed");
        }
    }

    static void run(Context target) throws Exception {
        Class<?> type = target.getClassLoader().loadClass("org.nianqing.reviewer.ReviewAssetClient");
        java.lang.reflect.Constructor<?> init = type.getDeclaredConstructor(android.content.res.AssetManager.class);
        init.setAccessible(true);
        WebViewClient client = (WebViewClient)init.newInstance(target.getAssets());
        byte[] expected = digest(target.getAssets().open("review.html"));
        for (String url : new String[]{PAGE, PAGE + "#history"}) {
            WebResourceRequest req = request(url, "GET", true);
            WebResourceResponse response = client.shouldInterceptRequest(null, req);
            if (client.shouldOverrideUrlLoading(null, req) || response.getStatusCode() != 200
                    || !"text/html".equals(response.getMimeType()) || !"UTF-8".equals(response.getEncoding())
                    || !Arrays.equals(expected, digest(response.getData()))) throw new AssertionError("Wrong APK page");
        }
        rejected(client, request(PAGE,"POST",true));
        rejected(client, request(PAGE,"GET",false));
        for (String url : new String[]{PAGE + "?other", PAGE + ".js",
                PAGE.replace("/review/", "/review/%2e%2e/"), PAGE.replace("https:", "http:"),
                PAGE.replace(".net/", ".net.invalid/"), PAGE.replace(".net/", ".net:8443/"),
                PAGE.replace(".net/", ".net@example.invalid/"), "data:text/html,example",
                "file:///android_asset/review.html", "content://example/asset", "about:blank"}) {
            rejected(client, request(url,"GET",true));
        }
    }
}
