"""Strip only new companions while constructing genuinely old test databases.

Never used by production migration or rollback. Legacy tables/data stay intact.
"""


def remove_v2_extensions_for_legacy_fixture(conn):
    for name in ("memory_v2_legacy_insert", "memory_v2_legacy_update"):
        conn.execute(f"DROP TRIGGER {name}")
    for name in (
        "dialogue_memory_reads",
        "dialogue_history_reads",
        "dialogue_read_receipts",
        "memory_turn_receipts",
        "memory_write_receipts",
        "memory_revision_provenance",
        "memory_associations",
        "memory_v2_meta",
        "memory_revisions",
    ):
        conn.execute(f"DROP TABLE {name}")
