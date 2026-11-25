package org.nianqing.reviewer;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.File;
import java.io.FileNotFoundException;
import java.util.ArrayList;
import java.util.List;

/** Each temporary read grant resolves one committed immutable result, never a supplied file path. */
public final class ResultProvider extends ContentProvider {
    static final String AUTH = "org.nianqing.reviewer.results";
    private ReviewStore store;
    @Override public boolean onCreate() { store = new ReviewStore(getContext()); return true; }

    static Uri uri(String token) {
        return new Uri.Builder().scheme("content").authority(AUTH).appendPath(token).build();
    }
    private String token(Uri uri) {
        List<String> parts = uri.getPathSegments();
        if (!AUTH.equals(uri.getAuthority()) || parts.size()!=1) throw new IllegalArgumentException();
        String token = parts.get(0);
        if (!uri.equals(uri(token))) throw new IllegalArgumentException();
        return token;
    }

    @Override public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        if (!"r".equals(mode)) throw new FileNotFoundException();
        try {
            String token = token(uri);
            store.publishedName(token);
            return ParcelFileDescriptor.open(store.localFile(token),ParcelFileDescriptor.MODE_READ_ONLY);
        } catch (RuntimeException e) { throw new FileNotFoundException(); }
    }
    @Override public String getType(Uri uri) { token(uri); return "application/zip"; }
    @Override public Cursor query(Uri uri,String[] projection,String where,String[] args,String sort) {
        String token=token(uri), name=store.publishedName(token);
        File file=store.localFile(token);
        if (projection == null) projection = new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE};
        List<String> names=new ArrayList<>();
        List<Object> values=new ArrayList<>();
        for (String column:projection) {
            if (OpenableColumns.DISPLAY_NAME.equals(column)) { names.add(column); values.add(name); }
            if (OpenableColumns.SIZE.equals(column)) { names.add(column); values.add(file.length()); }
        }
        MatrixCursor cursor=new MatrixCursor(names.toArray(new String[0]));
        cursor.addRow(values);
        return cursor;
    }
    @Override public Uri insert(Uri u,ContentValues v){throw new UnsupportedOperationException();}
    @Override public int update(Uri u,ContentValues v,String w,String[] args){throw new UnsupportedOperationException();}
    @Override public int delete(Uri u,String w,String[] args){throw new UnsupportedOperationException();}
}
