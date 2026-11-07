"""Frozen media permissions and bounded source checks in the existing SQLite store.

These helpers never grant sharing, return raw media, or contact a Provider. An
unmarked legacy media record has no established permission for history or cloud
reuse. Current policy may narrow a capture's permission, never broaden it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping

_MEDIA = {"vision": "vision.analyze", "speech": "speech.transcribe"}


def media_policy(local: object) -> dict:
    """Only an explicitly Cloud capture can later qualify for Cloud reuse."""
    return {"version": 1, "cloud_allowed": local is False}


def validate_media_source(source: object, kind: str, digest: object = None) -> str:
    prefix = {"vision": "qq-image", "speech": "qq-audio"}.get(kind)
    if not isinstance(source, str) or prefix is None:
        raise ValueError("Invalid media source metadata")
    match = re.fullmatch(re.escape(prefix) + r":sha256:([a-f0-9]{64})", source)
    if match is None or (digest is not None and digest != match[1]):
        raise ValueError("Invalid media source metadata")
    return source


def validate_provider_id(value: object) -> str:
    # Provider labels are identifiers, never endpoint URLs or local paths.
    if (
        not isinstance(value, str)
        or value != value.strip()
        or not re.fullmatch(r"[\w .:@-]{1,200}", value)
    ):
        raise ValueError("Invalid media provider identifier")
    return value


def _payload(content: object) -> dict | None:
    if not isinstance(content, str):
        return None
    try:
        result = json.loads(content)
    except (TypeError, ValueError):
        return None
    return result if isinstance(result, dict) else None


def _recorded_policy(content: object) -> dict | None:
    payload = _payload(content)
    policy = payload.get("media_policy") if payload else None
    if (
        not isinstance(policy, dict)
        or set(policy) != {"version", "cloud_allowed"}
        or type(policy.get("version")) is not int
        or policy["version"] != 1
        or type(policy.get("cloud_allowed")) is not bool
    ):
        return None
    return policy


def _kind(memory) -> str | None:
    if memory["kind"] == "context":
        for kind in _MEDIA:
            if memory["key"].startswith(kind + ":"):
                return kind
    return None


def _current_policy(settings, kind: str, scope: str, cloud: bool) -> bool:
    if settings is None:
        # Used solely to freeze the intersection of already recorded sources.
        # Public/history callers supply settings as an additional narrowing check.
        return True
    tool = settings.tools
    policy = getattr(settings, kind)
    if (
        not tool.enabled
        or not policy.enabled
        or _MEDIA[kind] not in tool.allowed_names
        or scope not in tool.allowed_scopes
    ):
        return False
    if cloud and not (
        tool.allow_side_effects
        and policy.cloud_authorized
        and (policy.mode == "Cloud" or (policy.mode == "Auto" and policy.allow_cloud_fallback))
    ):
        return False
    return True


def _generated(conn, event_id: str, owner: str, origin_scope: str) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM events WHERE id=? AND actor=? AND scope=? AND status='generated'",
            (event_id, owner, origin_scope),
        ).fetchone()
        is not None
    )


def _walk(conn, memory_id, owner, scope, cloud, settings, path, remaining) -> bool:
    if memory_id in path or len(path) >= 16 or remaining[0] <= 0:
        return False
    remaining[0] -= 1
    memory = conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
    if memory is None or memory["owner"] != owner or memory["scope"] not in (scope, "@shared"):
        return False
    # Sharing a current projection does not grant its original media/history.
    if memory["origin_scope"] != scope:
        return False
    kind = _kind(memory)
    if kind is None or not _current_policy(settings, kind, scope, cloud):
        return False
    policy = _recorded_policy(memory["content"])
    if policy is None or (cloud and not policy["cloud_allowed"]):
        return False
    if not _generated(conn, memory["source_event"], owner, memory["origin_scope"]):
        return False
    revision = conn.execute(
        """SELECT r.* FROM memory_v2_meta m JOIN memory_revisions r
        ON r.id=m.current_revision_id WHERE m.memory_id=?""",
        (memory_id,),
    ).fetchone()
    if revision is None or revision["status"] != "current":
        return False
    if (
        revision["owner_snapshot"] != owner
        or revision["origin_scope_snapshot"] != scope
        or revision["content"] != memory["content"]
        or _recorded_policy(revision["content"]) is None
        or revision["privacy_caps"] == "legacy_unknown_restrictive"
        or (cloud and revision["privacy_caps"] != "explicit_policy_required")
    ):
        return False
    children = conn.execute(
        "SELECT source_id FROM memory_links WHERE derived_id=?", (memory_id,)
    ).fetchall()
    return all(
        _walk(conn, child[0], owner, scope, cloud, settings, path | {memory_id}, remaining)
        for child in children
    )


def source_access(conn, memory_id, owner, scope, *, cloud=False, settings=None) -> bool:
    """Check current ACL, frozen media cap and every real dependency, fail closed."""
    return _walk(conn, memory_id, owner, scope, cloud, settings, frozenset(), [128])


def revision_access(conn, revision, owner, scope, *, cloud=False, settings=None) -> bool:
    """Narrow a trusted historical read; does not validate the caller's identity."""
    memory = conn.execute("SELECT * FROM memories WHERE id=?", (revision["memory_id"],)).fetchone()
    if memory is None:
        return False
    kind = _kind(memory)
    if kind is None:
        return False
    policy = _recorded_policy(revision["content"])
    if (
        revision["owner_snapshot"] != owner
        or revision["origin_scope_snapshot"] != scope
        or revision["scope_at_capture"] not in (scope, "@shared")
        or revision["status"] in {"retracted", "legacy_invalidated"}
        or not _generated(conn, revision["source_event"], owner, scope)
        or policy is None
        or revision["privacy_caps"] == "legacy_unknown_restrictive"
        or (
            cloud
            and (
                not policy["cloud_allowed"]
                or revision["privacy_caps"] != "explicit_policy_required"
            )
        )
    ):
        return False
    return source_access(conn, memory["id"], owner, scope, cloud=cloud, settings=settings)


def history_content(revision: Mapping) -> str:
    """Display only media interpretation/transcript, never provider/source labels."""
    content = revision["content"]
    payload = _payload(content)
    if not payload or "media_policy" not in payload:
        return content
    result = {
        key: payload[key] for key in ("interpretation", "transcript", "notice") if key in payload
    }
    return json.dumps(result, ensure_ascii=False)
