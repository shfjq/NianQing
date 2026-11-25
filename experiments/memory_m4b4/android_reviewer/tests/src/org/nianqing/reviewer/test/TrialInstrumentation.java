package org.nianqing.reviewer.test;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Intent;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebView;
import android.view.accessibility.AccessibilityNodeInfo;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.Scanner;
import org.json.JSONObject;

public final class TrialInstrumentation extends Instrumentation {
    private String mode;
    private volatile String mainResponse = "no main request observed";
    private volatile String renderer = "no renderer failure observed";

    @Override public void callActivityOnCreate(Activity activity, Bundle state) {
        super.callActivityOnCreate(activity, state);
        if (!"org.nianqing.reviewer.ReviewActivity".equals(activity.getClass().getName())) return;
        WebView page = find(activity.getWindow().getDecorView());
        if (page == null) return;
        android.webkit.WebViewClient actual = page.getWebViewClient();
        page.setWebViewClient(new android.webkit.WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, android.webkit.WebResourceRequest req) {
                return actual.shouldOverrideUrlLoading(v, req);
            }
            @Override public android.webkit.WebResourceResponse shouldInterceptRequest(
                    WebView v, android.webkit.WebResourceRequest req) {
                android.webkit.WebResourceResponse res = actual.shouldInterceptRequest(v,req);
                if (req.isForMainFrame()) {
                    mainResponse = req.getUrl() + " " + res.getStatusCode() + " " + res.getMimeType();
                    android.util.Log.i("OfflineReviewTest", mainResponse);
                }
                return res;
            }
            @Override public boolean onRenderProcessGone(WebView v, android.webkit.RenderProcessGoneDetail detail) {
                renderer = "renderer gone, didCrash=" + detail.didCrash();
                android.util.Log.i("OfflineReviewTest", renderer);
                return actual.onRenderProcessGone(v,detail);
            }
        });
    }

    private WebView web;
    private static final String A="TEST_ONLY_UI", B="TEST_ONLY_OTHER";
    @Override public void onCreate(Bundle args){super.onCreate(args);mode=args.getString("mode","partial");start();}

    private WebView find(View v) {
        if(v instanceof WebView)return (WebView)v;
        if(v instanceof ViewGroup) {
            ViewGroup group=(ViewGroup)v;
            for(int i=0;i<group.getChildCount();i++){ WebView found=find(group.getChildAt(i));if(found!=null)return found; }
        }
        return null;
    }
    private String js(String expression) throws Exception {
        ArrayBlockingQueue<String> box=new ArrayBlockingQueue<>(1);
        runOnMainSync(()->web.evaluateJavascript("(()=>{try{return {v:("+expression+")}}catch(e){return {error:String(e)}}})()",box::offer));
        String value=box.poll(120,TimeUnit.SECONDS);
        if(value==null)throw new AssertionError("WebView timeout: " + mainResponse + ", " + renderer);
        JSONObject result=new JSONObject(value);
        if(result.has("error"))throw new AssertionError(result.toString());
        return result.optString("v","");
    }
    private void check(String expr) throws Exception {
        if(!"true".equals(js(expr))) throw new AssertionError(expr+" | "+ js("document.body.innerText.slice(0,400)"));
    }
    private void click(String id) throws Exception {js("document.querySelector('#"+id+"').click()");}
    private void enter(String id,String action) throws Exception {
        js("document.querySelector('#reviewer').value='"+id+"'"); click(action);
        check("!document.querySelector('#review').hidden");
    }

    private AccessibilityNodeInfo locate(AccessibilityNodeInfo node,String text) {
        if(node==null)return null;
        if (node.getText() != null && text.equalsIgnoreCase(node.getText().toString())) return node;
        if (node.getContentDescription() != null && text.equalsIgnoreCase(node.getContentDescription().toString())) return node;
        for(int i=0;i<node.getChildCount();i++) {
            AccessibilityNodeInfo match=locate(node.getChild(i),text);
            if(match!=null)return match;
        }
        return null;
    }
    private void tapSystem(String text) {
        long deadline=SystemClock.elapsedRealtime()+90000;
        while(SystemClock.elapsedRealtime()<deadline) {
            AccessibilityNodeInfo found=locate(getUiAutomation().getRootInActiveWindow(),text);
            while(found!=null){
                if(found.isClickable() && found.performAction(AccessibilityNodeInfo.ACTION_CLICK))return;
                found=found.getParent();
            }
            SystemClock.sleep(500);
        }
        throw new AssertionError("System control not found: "+text);
    }
    private void selectReceiver() throws Exception {
        java.util.concurrent.CountDownLatch received = new java.util.concurrent.CountDownLatch(1);
        android.content.BroadcastReceiver receiver = new android.content.BroadcastReceiver() {
            @Override public void onReceive(android.content.Context context, Intent intent) {
                received.countDown();
            }
        };
        android.content.IntentFilter filter = new android.content.IntentFilter("org.nianqing.reviewer.test.RECEIVED");
        android.content.Context context = getTargetContext();
        if (android.os.Build.VERSION.SDK_INT >= 33) {
            context.registerReceiver(receiver,filter,android.content.Context.RECEIVER_EXPORTED);
        } else {
            context.registerReceiver(receiver,filter);
        }
        try {
            tapSystem("分享结果包");
            tapSystem("Synthetic ZIP receiver");
            if (!received.await(60,TimeUnit.SECONDS)) throw new AssertionError("No receipt from independent test app");
        } finally {
            context.unregisterReceiver(receiver);
        }
    }
    private String asset(String name) throws Exception {
        try(Scanner input=new Scanner(getContext().getAssets().open(name),"UTF-8")){
            return input.useDelimiter("\\A").next();
        }
    }
    // Independent native component checks, not reported as a WebView UI run.
    private void nativeCheck() throws Exception {
        android.content.Context context=getTargetContext();
        Class<?> cls=context.getClassLoader().loadClass("org.nianqing.reviewer.ReviewStore");
        java.lang.reflect.Constructor<?> ctor=cls.getDeclaredConstructor(android.content.Context.class);
        ctor.setAccessible(true);
        Object store=ctor.newInstance(context);
        java.lang.reflect.Method open=cls.getDeclaredMethod("open",String.class,boolean.class);
        java.lang.reflect.Method save=cls.getDeclaredMethod("save",String.class,long.class,String.class);
        java.lang.reflect.Method finish=cls.getDeclaredMethod("finish",String.class,long.class,String.class,String.class,String.class);
        for(java.lang.reflect.Method m:new java.lang.reflect.Method[]{open,save,finish})m.setAccessible(true);
        try {
            String owner=A;
            JSONObject row=(JSONObject)open.invoke(store,owner,true);
            String raw=asset("progress_backup.json");
            JSONObject draft=new JSONObject(raw);
            if(!owner.equals(draft.getString("reviewer")))throw new AssertionError("Wrong synthetic owner");
            if("nativePartial".equals(mode)) {
                draft.put("reviewed",new JSONObject());
                draft.put("answers",new JSONObject().put(draft.getJSONObject("answers").keys().next(),
                    new JSONObject().put("value","0")));
                draft.put("caseIndex",0);draft.put("stepIndex",1);
                JSONObject wrote=(JSONObject)save.invoke(store,owner,row.getLong("revision"),draft.toString());
                if(wrote.getLong("revision")<=0)throw new AssertionError("No committed draft");
                try {
                    save.invoke(store,owner,-1L,raw);
                    throw new AssertionError("Stale write accepted");
                } catch(java.lang.reflect.InvocationTargetException expected){
                    if(!(expected.getCause() instanceof IllegalStateException))throw expected;
                }
                JSONObject next=(JSONObject)open.invoke(store,B,true);
                if(next.getString("draft").contains(owner))throw new AssertionError("Cross-ID leak");
            } else if("nativeRecover".equals(mode)) {
                JSONObject actual=new JSONObject(row.getString("draft"));
                if(actual.getInt("stepIndex")!=1 || actual.getJSONObject("answers").length()!=1 ||
                    actual.getJSONObject("reviewed").length()!=0)throw new AssertionError("Partial restore mismatch");
            } else {
                long rev=((JSONObject)save.invoke(store,owner,row.getLong("revision"),raw)).getLong("revision");
                String a=asset("annotations.csv"),q=asset("query_reviews.csv");
                JSONObject result=(JSONObject)finish.invoke(store,owner,rev,raw,a,q);
                JSONObject repeat=(JSONObject)finish.invoke(store,owner,rev,raw,a,q);
                if(!repeat.toString().equals(result.toString()))throw new AssertionError("Repeat export changed");
                if ("nativeArchive".equals(mode)) {
                    java.lang.reflect.Method local=cls.getDeclaredMethod("localFile",String.class);
                    local.setAccessible(true);
                    java.io.File file=(java.io.File)local.invoke(store,result.getString("token"));
                    Bundle payload=new Bundle();
                    payload.putString("synthetic_zip",android.util.Base64.encodeToString(
                        java.nio.file.Files.readAllBytes(file.toPath()),android.util.Base64.NO_WRAP));
                    sendStatus(1,payload);
                    return;
                }
                Intent preview=new Intent().setClassName("org.nianqing.reviewer","org.nianqing.reviewer.ExportActivity")
                    .putExtra("token",result.getString("token")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                startActivitySync(preview);
                if ("nativeFolder".equals(mode)) {
                    tapSystem("保存到文件夹");
                    tapSystem("Save");
                } else {
                    selectReceiver();
                }
                SystemClock.sleep(3000);
            }
        } finally { ((android.database.sqlite.SQLiteOpenHelper)store).close(); }
    }

    @Override public void onStart() {
        Bundle report=new Bundle();
        try {
            if ("routes".equals(mode)) {
                LocalRouteTest.run(getTargetContext());
                report.putString("result","PASS routes");
                finish(Activity.RESULT_OK,report);
                return;
            }
            if(mode.startsWith("native")){
                nativeCheck();report.putString("result","PASS "+mode);finish(Activity.RESULT_OK,report);return;
            }
            Intent launch=getTargetContext().getPackageManager().getLaunchIntentForPackage("org.nianqing.reviewer");
            if(launch==null)throw new AssertionError("No launch activity");
            launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK|Intent.FLAG_ACTIVITY_CLEAR_TASK);
            Activity activity=startActivitySync(launch);
            runOnMainSync(()->web=find(activity.getWindow().getDecorView()));
            long deadline=SystemClock.elapsedRealtime()+120000;
            while(!"true".equals(js("!!document.querySelector('#begin') && !document.querySelector('#start').hidden"))){
                if(SystemClock.elapsedRealtime()>deadline) throw new AssertionError("Homepage unavailable: "+js("document.body?.innerText"));
                SystemClock.sleep(500);
            }
            check("location.href==='https://appassets.androidplatform.net/review/index.html'");
            check("document.characterSet==='UTF-8'");
            if (!"https://appassets.androidplatform.net/review/index.html 200 text/html".equals(mainResponse))
                throw new AssertionError("Unexpected main document response: " + mainResponse);
            check("(()=>{const f=JSON.parse(document.querySelector('#review-data').textContent).files;"
                +"return ['cases.jsonl','evidence.jsonl','candidates.jsonl'].every((k,i)=>"
                +"f[k].trim().split('\\n').length===[12,34,24][i]);})()");
            if("partial".equals(mode)) {
                enter(A,"begin"); js("document.querySelector('#task input[value=\"0\"]').click()");click("next");
                check("document.querySelector('#progressText').textContent.includes('本题 2 /')");
                click("home");enter(B,"begin");check("!document.querySelector('#task input:checked')");
                click("home");enter(A,"resume");check("document.querySelector('#progressText').textContent.includes('本题 2 /')");
                click("back");check("document.querySelector('#task input:checked').value==='0'");click("next");
            } else if("recover".equals(mode)){
                enter(A,"resume");check("document.querySelector('#progressText').textContent.includes('本题 2 /')");
                click("back");check("document.querySelector('#task input:checked').value==='0'");click("next");
                click("check");check("!document.querySelector('#attest')");
            } else if("complete".equals(mode)) {
                enter(A,"resume");
                js("document.querySelector('#cases [data-case=\"0\"]').click()");
                js("document.querySelector('#stepLinks [data-step=\"0\"]').click()");
                String driver;
                try(Scanner input=new Scanner(getContext().getAssets().open("drive.js"),"UTF-8")){
                    driver=input.useDelimiter("\\A").next();
                }
                int steps=0;
                while("true".equals(js("document.querySelector('#finish').hidden"))) {
                    js("(()=>{for(let n=0;n<5 && document.querySelector('#finish').hidden;n++){"+driver+";}})()");
                    if((steps+=5)>1000)throw new AssertionError("Completion bound exceeded");
                }
                check("document.querySelector('#progress').value===12");
                check("document.querySelector('[data-export]').disabled");
                click("attest");js("document.querySelector('[data-export]').click()");
            } else if("export".equals(mode)) {
                enter(A,"exportHome");check("document.querySelector('#progress').value===12");
                click("attest");js("document.querySelector('[data-export]').click()");
            } else if("share".equals(mode) || "folder".equals(mode)) {
                enter(A,"exportHome");check("document.querySelector('#progress').value===12");
                click("attest");js("document.querySelector('[data-export]').click()");
                if("share".equals(mode)) {
                    selectReceiver();
                    SystemClock.sleep(3000);
                } else {
                    tapSystem("保存到文件夹");
                    tapSystem("SAVE");
                    SystemClock.sleep(3000);
                }
            } else throw new AssertionError("Unknown test mode");
            report.putString("result","PASS "+mode);
            finish(Activity.RESULT_OK,report);
        } catch(Throwable e){
            report.putString("error",android.util.Log.getStackTraceString(e));
            finish(Activity.RESULT_CANCELED,report);
        }
    }
}
