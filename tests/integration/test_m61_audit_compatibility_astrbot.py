"""Diagnostic metadata is not authoritative privacy or execution evidence."""

import importlib
import json

import pytest
from test_prepare_safety_astrbot import introduce

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]


def privacy_proof(plugin, tea, owner):
    module = importlib.import_module(
        type(plugin.store).__module__.rsplit(".", 1)[0] + ".privacy_proof"
    )
    with plugin.store._connect() as conn:
        conn.execute("BEGIN")
        return module.capture(conn, [tea["id"]], owner, "privacy_deleted")


async def test_diagnostic_audit_does_not_change_authoritative_privacy_proof(loaded_plugin):
    runtime = loaded_plugin.runtime
    plugin = await runtime.load({"data_path": "m61-diagnostic-proof"})
    _, owner, scope, tea = await introduce(runtime, plugin, "m61-diagnostic-proof")
    event_id = "m61-failure-metadata-only"
    assert await plugin.store.claim(event_id, scope, owner, plugin.service.run_id)
    before = privacy_proof(plugin, tea, owner)
    assert before is not None
    await plugin.store.finish(
        event_id,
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
    after = privacy_proof(plugin, tea, owner)
    # Print only the names of changed body-free proof fields on failure.
    changed = sorted(key for key in before if before[key] != after[key])
    assert changed == []
    with plugin.store._connect() as conn:
        audit = conn.execute(
            "SELECT category,outcome FROM audit WHERE event_id=? ORDER BY id", (event_id,)
        ).fetchall()
        assert audit[-1]["outcome"] == "invalid_or_failed_response"
        metadata = [
            json.loads(row["outcome"])["chat_failure_diagnostics_v1"]
            for row in audit
            if row["outcome"].startswith('{"chat_failure_diagnostics_v1":')
        ]
        assert len(metadata) == 1
        assert len(metadata[0]) == 5
        conn.execute(
            "INSERT INTO audit(at,category,event_id,outcome) VALUES('2026-12-03','unverified_writer',?,'synthetic_authoritative_change')",
            (event_id,),
        )
        conn.commit()
    # The original broad authority barrier must still detect other writers.
    changed_authority = privacy_proof(plugin, tea, owner)
    assert changed_authority != after
    assert changed_authority["audit_watermark"] > after["audit_watermark"]
