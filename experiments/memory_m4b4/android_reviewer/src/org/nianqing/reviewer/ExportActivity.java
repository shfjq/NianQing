package org.nianqing.reviewer;

import android.app.Activity;
import android.content.ClipData;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.file.Files;

/** Native handoff remains independent of the WebView and of external receiving apps. */
public final class ExportActivity extends Activity {
    private static final int CREATE_RESULT = 41;
    private ReviewStore store;
    private String pendingCopy;

    static Intent intent(Context context, String token) {
        return new Intent(context, ExportActivity.class).putExtra("token", token);
    }

    @Override public void onCreate(Bundle bundle) {
        super.onCreate(bundle);
        store = new ReviewStore(this);
        String token = getIntent().getStringExtra("token");
        String name;
        try {
            name = store.publishedName(token);
        } catch (RuntimeException error) {
            Toast.makeText(this,"无法打开这个结果包，请回到评审总结。",Toast.LENGTH_LONG).show();
            finish();
            return;
        }
        if (bundle != null) pendingCopy = bundle.getString("pendingCopy");
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        int inset = Math.round(24 * getResources().getDisplayMetrics().density);
        panel.setPadding(inset,inset,inset,inset);
        panel.setGravity(Gravity.CENTER_VERTICAL);
        TextView title = new TextView(this);
        title.setText("交回这一个文件");
        title.setTextSize(24);
        panel.addView(title);
        TextView filename = new TextView(this);
        filename.setText(name);
        filename.setTextSize(17);
        filename.setPadding(0,inset,0,inset);
        panel.addView(filename);
        addButton(panel,"分享结果包",() -> share(token,name));
        addButton(panel,"保存到文件夹",() -> saveToFolder(token,name));
        addButton(panel,"返回评审",this::finish);
        setContentView(panel);
    }

    private void addButton(LinearLayout panel, String text, Runnable action) {
        Button button = new Button(this);
        button.setText(text);
        button.setOnClickListener(v -> action.run());
        panel.addView(button);
    }
    private void share(String token,String name) {
        Uri uri=ResultProvider.uri(token);
        Intent send=new Intent(Intent.ACTION_SEND).setType("application/zip")
            .putExtra(Intent.EXTRA_STREAM,uri).putExtra(Intent.EXTRA_TITLE,name)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        send.setClipData(ClipData.newRawUri(name,uri));
        try {startActivity(Intent.createChooser(send,"选择接收结果的应用"));}
        catch (android.content.ActivityNotFoundException ex) {saveToFolder(token,name);}
    }
    private void saveToFolder(String token,String name) {
        pendingCopy=token;
        try { startActivityForResult(new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
            .setType("application/zip").putExtra(Intent.EXTRA_TITLE,name),CREATE_RESULT); }
        catch(android.content.ActivityNotFoundException e) {
            pendingCopy=null;
            Toast.makeText(this,"系统文件选择器不可用，原结果已保留。",Toast.LENGTH_LONG).show();
        }
    }
    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);state.putString("pendingCopy",pendingCopy);
    }
    @Override protected void onActivityResult(int request,int result,Intent data) {
        super.onActivityResult(request,result,data);
        if(request!=CREATE_RESULT) return;
        String token=pendingCopy;pendingCopy=null;
        if(result!=RESULT_OK || token==null || data==null || data.getData()==null) return;
        try(InputStream in=Files.newInputStream(store.localFile(token).toPath());
            OutputStream out=getContentResolver().openOutputStream(data.getData(),"wt")) {
            if(out==null) throw new java.io.IOException();
            byte[] buffer=new byte[8192];int n;
            while ((n=in.read(buffer))!=-1) out.write(buffer,0,n);
        } catch(Exception e) {
            Toast.makeText(this,"保存未完成，原结果仍在应用中，请重新导出。",Toast.LENGTH_LONG).show();
            return;
        }
        Toast.makeText(this,"已保存结果包。",Toast.LENGTH_LONG).show();
    }

    @Override protected void onDestroy() {
        if (store != null) store.close();
        super.onDestroy();
    }
}
