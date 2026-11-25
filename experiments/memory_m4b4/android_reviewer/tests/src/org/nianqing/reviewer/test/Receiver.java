package org.nianqing.reviewer.test;
import android.app.Activity;
import android.os.Bundle;
import android.net.Uri;
import android.content.Intent;
import java.io.*;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;

/** Installed only on the synthetic emulator. Reads the actual Android SEND grant. */
public final class Receiver extends Activity {
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        Intent intent=getIntent();
        if (Intent.ACTION_SEND.equals(intent.getAction()) && "application/zip".equals(intent.getType())) {
            Uri uri=intent.getParcelableExtra(Intent.EXTRA_STREAM);
            if (uri!=null && "org.nianqing.reviewer.results".equals(uri.getAuthority())) {
                try(InputStream in=getContentResolver().openInputStream(uri)) {
                    Files.copy(in,new File(getFilesDir(),"received.zip").toPath(),StandardCopyOption.REPLACE_EXISTING);
                    sendBroadcast(new Intent("org.nianqing.reviewer.test.RECEIVED")
                        .setPackage("org.nianqing.reviewer"));
                } catch(Exception error){throw new IllegalStateException("Synthetic share failed",error);}
            }
        }
        finish();
    }
}
