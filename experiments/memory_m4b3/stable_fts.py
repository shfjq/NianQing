"""Explicit stable FTS doc IDs, only installed in newly made lab databases.

This is a migration candidate, NOT production compatible or enabled. The extra
map must join privacy/recovery registries in any independently approved upgrade.
It is an index identity, never a source of truth or an anti-rollback proof.
"""


def install(conn, *, fail_at=None):
    """Caller owns one BEGIN IMMEDIATE, including rollback on any exception."""
    if not conn.in_transaction:
        raise ValueError("The whole experimental rebuild must be atomic")
    if conn.execute("PRAGMA user_version").fetchone()[0] != 9:
        raise ValueError("Lab only understands the inspected Schema 9")
    # Preserve existing FTS row IDs to avoid changing tie order during rebuild.
    # Never infer a stable identifier from memories.rowid (a TEXT PK table).
    if conn.execute(
        "SELECT memory_id FROM memory_fts GROUP BY memory_id HAVING count(*)!=1 LIMIT 1"
    ).fetchone():
        raise ValueError("Duplicate FTS identity requires quarantine, not guessing")
    if conn.execute(
        "SELECT 1 FROM memory_fts f LEFT JOIN memories m ON m.id=f.memory_id WHERE m.id IS NULL OR m.tokens IS NOT f.tokens LIMIT 1"
    ).fetchone():
        raise ValueError("FTS/source mismatch")
    # With unique FTS memory IDs and no orphan/mismatched row above,
    # equal counts prove a complete bijection without an O(N^2) UNINDEXED lookup.
    if (
        conn.execute("SELECT count(*) FROM memories").fetchone()[0]
        != conn.execute("SELECT count(*) FROM memory_fts").fetchone()[0]
    ):
        raise ValueError("Incomplete FTS mapping")
    conn.execute("""CREATE TABLE lab_fts_docids(
        doc_id INTEGER PRIMARY KEY AUTOINCREMENT,
        memory_id TEXT NOT NULL UNIQUE REFERENCES memories(id) DEFERRABLE INITIALLY DEFERRED)""")
    conn.execute(
        "INSERT INTO lab_fts_docids(doc_id,memory_id) SELECT rowid,memory_id FROM memory_fts"
    )
    if fail_at == "map":
        raise RuntimeError("synthetic migration interruption")
    for name in ("memory_insert", "memory_update", "memory_delete"):
        conn.execute("DROP TRIGGER " + name)
    conn.execute("""CREATE TRIGGER memory_insert AFTER INSERT ON memories BEGIN
        INSERT INTO lab_fts_docids(memory_id) VALUES(new.id);
        INSERT INTO memory_fts(rowid,memory_id,tokens)
            SELECT doc_id,new.id,new.tokens FROM lab_fts_docids WHERE memory_id=new.id;
        END""")
    conn.execute("""CREATE TRIGGER memory_update AFTER UPDATE ON memories BEGIN
        SELECT CASE WHEN old.id IS NOT new.id THEN RAISE(ABORT,'stable_memory_id_changed') END;
        SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM lab_fts_docids d JOIN memory_fts f ON f.rowid=d.doc_id
            WHERE d.memory_id=old.id AND f.memory_id=old.id AND f.tokens IS old.tokens)
            THEN RAISE(ABORT,'unverified_fts_identity') END;
        DELETE FROM memory_fts WHERE rowid=(SELECT doc_id FROM lab_fts_docids WHERE memory_id=old.id);
        INSERT INTO memory_fts(rowid,memory_id,tokens)
            SELECT doc_id,new.id,new.tokens FROM lab_fts_docids WHERE memory_id=new.id;
        END""")
    # Deferred NO ACTION FK: mapping is still present for the AFTER DELETE
    # trigger, unlike ON DELETE CASCADE which would erase it before lookup.
    conn.execute("""CREATE TRIGGER memory_delete AFTER DELETE ON memories BEGIN
        SELECT CASE WHEN NOT EXISTS(SELECT 1 FROM lab_fts_docids d JOIN memory_fts f ON f.rowid=d.doc_id
            WHERE d.memory_id=old.id AND f.memory_id=old.id AND f.tokens IS old.tokens)
            THEN RAISE(ABORT,'unverified_fts_identity') END;
        DELETE FROM memory_fts WHERE rowid=(SELECT doc_id FROM lab_fts_docids WHERE memory_id=old.id);
        DELETE FROM lab_fts_docids WHERE memory_id=old.id;
        END""")
    if fail_at == "triggers":
        raise RuntimeError("synthetic trigger interruption")


def mapping(conn):
    return dict(conn.execute("SELECT memory_id,doc_id FROM lab_fts_docids"))
