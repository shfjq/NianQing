"""Cross-platform synthetic storage for the unchanged privacy authority barrier."""

import json

from nianqing.config import Settings
from nianqing.privacy_proof import capture
from nianqing.service import ChatService
from nianqing.storage import Storage


def proof(store, memory_id):
    conn = store._connect()
    try:
        conn.execute("BEGIN")
        return capture(conn, [memory_id], "synthetic-reviewer", "privacy_deleted")
    finally:
        conn.close()


async def test_model_diagnostic_envelope_preserves_real_privacy_precondition(tmp_path):
    store = Storage.for_synthetic_test(tmp_path / "nianqing.sqlite3")
    service = ChatService(Settings(), store)
    await service.start()
    try:

        async def reply(_context):
            return "独立合成回复。"

        assert await service.respond(
            event_id="m61-source",
            actor="synthetic-reviewer",
            scope="synthetic-private",
            prompt="我喜欢喝乌龙茶",
            generate_contextual=reply,
        )
        memory = (await service.memory.list("synthetic-reviewer", "synthetic-private"))[0]
        assert await store.claim(
            "m61-metadata", "synthetic-private", "synthetic-reviewer", service.run_id
        )
        before = proof(store, memory["id"])
        assert before is not None
        await store.finish(
            "m61-metadata",
            "failed",
            "invalid_or_failed_response",
            diagnostics={
                "exception_type": "RuntimeError",
                "failure_stage": "prompt",
                "primary_failure": "PROMPT_FAILED",
                "dispatch_started": False,
                "provider_request_count": 0,
            },
        )
        after = proof(store, memory["id"])
        assert after == before
        with store._connect() as conn:
            rows = conn.execute(
                "SELECT category,outcome FROM audit WHERE event_id='m61-metadata' ORDER BY id"
            ).fetchall()
            assert rows[-1]["outcome"] == "invalid_or_failed_response"
            metadata = [
                json.loads(row["outcome"])["chat_failure_diagnostics_v1"]
                for row in rows
                if row["outcome"].startswith('{"chat_failure_diagnostics_v1":')
            ]
            assert len(metadata) == 1 and len(metadata[0]) == 5
            conn.execute(
                "INSERT INTO audit(at,category,outcome) VALUES('2026-12-03','unverified_writer','synthetic-state-change')"
            )
            conn.commit()
        state_changed = proof(store, memory["id"])
        assert state_changed["audit_watermark"] > after["audit_watermark"]
        assert state_changed != after
    finally:
        await service.close()
