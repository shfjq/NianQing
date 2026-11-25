package org.nianqing.reviewer;

import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.DatabaseUtils;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import org.json.JSONObject;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.Instant;
import java.time.ZoneId;
import java.util.UUID;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

/** Private to the independent APK. Never opens a NianQing business database. */
final class ReviewStore extends SQLiteOpenHelper {
    static final String SEAL = "1fba8f8d70857c3bfd6a9419cbd9ef0611fbb9fa8b0ed1740710360b61b1cd79";
    static final String VERSION = "1.0.0-test1";
    private final File directory;

    ReviewStore(Context context) {
        super(context, "review-v2.db", null, 1);
        directory = new File(context.getFilesDir(), "exports");
    }

    @Override public void onCreate(SQLiteDatabase db) {
        db.execSQL("CREATE TABLE drafts(id TEXT PRIMARY KEY, started TEXT NOT NULL, rev INTEGER NOT NULL, body TEXT NOT NULL)");
        db.execSQL("CREATE TABLE recent(slot INTEGER PRIMARY KEY CHECK(slot=1), id TEXT NOT NULL)");
        db.execSQL("CREATE TABLE exports(token TEXT PRIMARY KEY, id TEXT NOT NULL, assessment TEXT NOT NULL, name TEXT NOT NULL, digest TEXT NOT NULL, UNIQUE(id,assessment))");
    }

    @Override public void onUpgrade(SQLiteDatabase db, int from, int to) {
        throw new IllegalStateException("Unknown review storage version");
    }

    private static JSONObject object(String key, Object value) throws Exception {
        return new JSONObject().put(key, value);
    }

    private static void validateId(String id) {
        if (id == null || !id.matches("[\\p{L}\\p{N}][\\p{L}\\p{N}_.:-]{0,99}"))
            throw new IllegalArgumentException("评审编号不符合规则。");
    }

    String last() {
        try (Cursor c = getReadableDatabase().rawQuery("SELECT id FROM recent WHERE slot=1", null)) {
            return c.moveToFirst() ? c.getString(0) : "";
        }
    }

    JSONObject open(String id, boolean allowCreate) throws Exception {
        validateId(id);
        SQLiteDatabase db = getWritableDatabase();
        db.beginTransaction();
        try {
            String[] args = {id};
            if (DatabaseUtils.longForQuery(db, "SELECT count(*) FROM drafts WHERE id=?", args) == 0) {
                if (!allowCreate) throw new IllegalArgumentException("这个编号还没有存档。请检查编号，或点「开始评审」。");
                db.execSQL("INSERT INTO drafts VALUES(?,?,0,'')", new Object[]{id, Instant.now().toString()});
            }
            db.execSQL("INSERT OR REPLACE INTO recent VALUES(1,?)", new Object[]{id});
            JSONObject result = object("draft", body(db,id)).put("revision", revision(db,id));
            db.setTransactionSuccessful();
            return result;
        } finally { db.endTransaction(); }
    }

    private static String body(SQLiteDatabase db, String id) {
        return DatabaseUtils.stringForQuery(db,"SELECT body FROM drafts WHERE id=?", new String[]{id});
    }
    private static long revision(SQLiteDatabase db, String id) {
        return DatabaseUtils.longForQuery(db,"SELECT rev FROM drafts WHERE id=?", new String[]{id});
    }

    private static JSONObject checked(String id, String raw) throws Exception {
        JSONObject p = new JSONObject(raw);
        if (!id.equals(p.getString("reviewer")) || !SEAL.equals(p.getString("sourceSeal")) || p.getInt("version") != 1)
            throw new IllegalArgumentException("编号或材料版本不匹配。");
        return p;
    }

    JSONObject save(String id, long rev, String raw) throws Exception {
        checked(id,raw);
        SQLiteDatabase db = getWritableDatabase();
        db.beginTransaction();
        try {
            if (revision(db,id) != rev) throw new IllegalStateException("存档已更新，请重新打开。");
            if (!body(db,id).equals(raw)) {
                ContentValues changes = new ContentValues();
                changes.put("rev", rev + 1);
                changes.put("body", raw);
                if (db.update("drafts",changes,"id=? AND rev=?",new String[]{id,Long.toString(rev)}) != 1)
                    throw new IllegalStateException("存档已更新。");
                rev++;
            }
            db.setTransactionSuccessful();
            return object("revision",rev);
        } finally { db.endTransaction(); }
    }

    static String hash(byte[] bytes) throws Exception {
        byte[] digest = MessageDigest.getInstance("SHA-256").digest(bytes);
        StringBuilder hex = new StringBuilder(64);
        for (byte b : digest) hex.append(Character.forDigit((b >>> 4) & 15,16)).append(Character.forDigit(b & 15,16));
        return hex.toString();
    }
    private static void entry(ZipOutputStream zip, JSONObject hashes, String name, String text) throws Exception {
        byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
        zip.putNextEntry(new ZipEntry(name));
        zip.write(bytes);
        zip.closeEntry();
        if (hashes != null) hashes.put(name,hash(bytes));
    }
    JSONObject finish(String id, long rev, String raw, String annotations, String queries) throws Exception {
        JSONObject draft = checked(id,raw);
        if (draft.getJSONObject("reviewed").length() != 12 || annotations.isEmpty() || queries.isEmpty())
            throw new IllegalStateException("请先完整填写并确认。");
        String assessment = hash((annotations + "\u0000" + queries + "\u0000" + draft.getJSONObject("answers")).getBytes(StandardCharsets.UTF_8));
        SQLiteDatabase db = getWritableDatabase();
        db.beginTransaction();
        File temporary = null;
        try {
            if (revision(db,id) != rev || !body(db,id).equals(raw))
                throw new IllegalStateException("结果与已保存的答卷不一致。");
            try (Cursor c = db.rawQuery("SELECT token,name,digest FROM exports WHERE id=? AND assessment=?",new String[]{id,assessment})) {
                if (c.moveToFirst()) {
                    File file = localFile(c.getString(0));
                    if (!file.isFile() || !hash(java.nio.file.Files.readAllBytes(file.toPath())).equals(c.getString(2)))
                        throw new IllegalStateException("原结果包无法核验。请保留存档并联系协调者。");
                    return object("token",c.getString(0)).put("name",c.getString(1));
                }
            }
            String started = DatabaseUtils.stringForQuery(db,"SELECT started FROM drafts WHERE id=?",new String[]{id});
            Instant now = Instant.now();
            String name = "念晴评审结果_" + id + "_" + now.atZone(ZoneId.systemDefault()).toLocalDate() + ".zip";
            String token = UUID.randomUUID().toString();
            if (!directory.isDirectory() && !directory.mkdirs()) throw new java.io.IOException();
            temporary = File.createTempFile("writing-", ".tmp", directory);
            JSONObject hashes = new JSONObject();
            try (FileOutputStream stream = new FileOutputStream(temporary);
                 ZipOutputStream out = new ZipOutputStream(stream)) {
                entry(out,hashes,"annotations.csv",annotations);
                entry(out,hashes,"query_reviews.csv",queries);
                entry(out,hashes,"progress_backup.json",raw);
                JSONObject manifest = new JSONObject().put("app_version",VERSION).put("batch","development")
                    .put("dataset_version","natural-zh-development / scenario-v2").put("source_seal",SEAL)
                    .put("reviewer_id",id).put("started_at",started).put("completed_at",now.toString())
                    .put("status","complete").put("reviewer_confirmed",true).put("official_scoring",false)
                    .put("sha256",hashes);
                entry(out,null,"manifest.json",manifest.toString(2));
                out.finish();
                stream.getFD().sync();
            }
            String checksum = hash(java.nio.file.Files.readAllBytes(temporary.toPath()));
            java.nio.file.Files.move(temporary.toPath(),localFile(token).toPath(),java.nio.file.StandardCopyOption.ATOMIC_MOVE);
            // Make the rename durable before publishing its read-only handle in SQLite.
            java.io.FileDescriptor dir = android.system.Os.open(directory.getPath(),
                android.system.OsConstants.O_RDONLY, 0);
            try { android.system.Os.fsync(dir); } finally { android.system.Os.close(dir); }
            db.execSQL("INSERT INTO exports VALUES(?,?,?,?,?)",new Object[]{token,id,assessment,name,checksum});
            db.setTransactionSuccessful();
            return object("token",token).put("name",name);
        } finally {
            if (temporary != null && temporary.exists()) temporary.delete();
            db.endTransaction();
        }
    }

    File localFile(String token) {
        if (token == null || !token.matches("[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}"))
            throw new IllegalArgumentException();
        return new File(directory,token + ".zip");
    }
    String publishedName(String token) {
        localFile(token);
        return DatabaseUtils.stringForQuery(getReadableDatabase(),"SELECT name FROM exports WHERE token=?",new String[]{token});
    }
}
