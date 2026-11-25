package org.nianqing.reviewer;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.ViewGroup;
import android.webkit.*;
import org.json.JSONObject;
import java.io.ByteArrayInputStream;
import java.util.Collections;

/** This WebView has one bundled document, no file chooser, popup handler or network permission. */
public final class ReviewActivity extends Activity {
    private static final String PAGE = "https://appassets.androidplatform.net/review/index.html";
    private WebView web;
    private ReviewStore store;
    private volatile boolean active = true;

    @Override public void onCreate(Bundle bundle) {
        super.onCreate(bundle);
        getWindow().setStatusBarColor(Color.rgb(23,86,72));
        android.content.pm.PackageInfo engine = WebView.getCurrentWebViewPackage();
        if (engine == null || engine.versionName == null ||
                !modernEngine(engine.versionName)) {
            android.widget.TextView message = new android.widget.TextView(this);
            message.setPadding(30,50,30,30);
            message.setText("本机的 Android System WebView 版本过旧或不可用。请从手机系统提供的正规更新渠道更新 WebView 后重开，原存档可保留。");
            setContentView(message);
            return;
        }
        store = new ReviewStore(this);
        web = new WebView(this);
        if (android.os.Build.VERSION.SDK_INT >= 35) {
            web.setOnApplyWindowInsetsListener((v,insets)->{
                android.graphics.Insets bars = insets.getInsets(android.view.WindowInsets.Type.systemBars()
                    | android.view.WindowInsets.Type.displayCutout() | android.view.WindowInsets.Type.ime());
                v.setPadding(bars.left,bars.top,bars.right,bars.bottom);
                return insets;
            });
        }
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setBlockNetworkLoads(true);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        WebView.setWebContentsDebuggingEnabled(false);
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri u=request.getUrl();
                return !(request.isForMainFrame() && PAGE.equals(u.buildUpon().fragment(null).build().toString())
                    && u.getFragment()!=null);
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return new WebResourceResponse("text/plain","UTF-8",403,"Forbidden",
                    Collections.emptyMap(),new ByteArrayInputStream(new byte[0]));
            }
            @Override public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                active=false;
                detachWeb();
                android.widget.Button retry = new android.widget.Button(ReviewActivity.this);
                retry.setText("页面已中断 · 点此重新打开已保存的进度");
                retry.setOnClickListener(v -> recreate());
                setContentView(retry);
                return true;
            }
        });
        web.addJavascriptInterface(new Bridge(),"Reviewer");
        setContentView(web);
        // Initial document comes from the APK. No HTTP request (even to a loopback server).
        try (java.io.BufferedReader reader = new java.io.BufferedReader(new java.io.InputStreamReader(
                getAssets().open("review.html"), java.nio.charset.StandardCharsets.UTF_8))) {
            StringBuilder html = new StringBuilder();
            char[] chunk = new char[4096];
            int length;
            while ((length = reader.read(chunk)) != -1) html.append(chunk,0,length);
            web.loadDataWithBaseURL(PAGE,html.toString(),"text/html","UTF-8",PAGE);
        } catch (java.io.IOException e) {
            detachWeb();
            android.widget.TextView error=new android.widget.TextView(this);
            error.setText("未能读取安装包中的试题，请核对安装包后重开。");
            setContentView(error);
        }
    }

    private static boolean modernEngine(String version) {
        try { return Integer.parseInt(version.split("\\.",2)[0]) >= 93; }
        catch (NumberFormatException e) { return false; }
    }
    private interface Operation { JSONObject run() throws Exception; }
    private final class Bridge {
        private String owner;
        private String call(Operation action) {
            try {
                if (!active) throw new IllegalStateException();
                return action.run().toString();
            } catch(Exception e) {
                String message=e instanceof IllegalArgumentException || e instanceof IllegalStateException
                    ? e.getMessage() : null;
                // Do not expose SQLite errors, paths or private payloads to the UI.
                if (message == null || !message.matches("[\\p{IsHan}，。]+")) message="操作未完成，请检查剩余空间并重新打开。";
                return "{\"error\":" + JSONObject.quote(message) + "}";
            }
        }
        private void requireOwner(String id) {
            if (!id.equals(owner)) throw new IllegalStateException("请先核对评审编号。");
        }
        @JavascriptInterface public String lastReviewer(){return call(()->new JSONObject().put("id",store.last()));}
        @JavascriptInterface public String openSession(String id,boolean create) {
            return call(()->{ owner=null; JSONObject row=store.open(id,create); owner=id; return row; });
        }
        @JavascriptInterface public String closeSession(){owner=null; return "{}";}
        @JavascriptInterface public String saveDraft(String id,int rev,String raw) {
            return call(()->{requireOwner(id);return store.save(id,rev,raw);});
        }
        @JavascriptInterface public String offerExport(String id,int rev,String raw,String a,String q) {
            return call(()->{
                requireOwner(id);
                JSONObject result=store.finish(id,rev,raw,a,q);
                String token=result.getString("token");
                runOnUiThread(()->{ if (active && !isFinishing()) startActivity(ExportActivity.intent(ReviewActivity.this,token)); });
                return result;
            });
        }
    }

    @Override public void onBackPressed() {
        if (web == null) {finish();return;}
        web.evaluateJavascript("window.reviewBack && window.reviewBack()",v->{ if (!"true".equals(v)) finish(); });
    }
    private void detachWeb() {
        if (web == null) return;
        web.removeJavascriptInterface("Reviewer");
        if (web.getParent() instanceof ViewGroup) ((ViewGroup)web.getParent()).removeView(web);
        web.destroy();
        web = null;
    }
    @Override protected void onDestroy() {
        active=false;
        detachWeb();
        if (store != null) store.close();
        super.onDestroy();
    }
}
