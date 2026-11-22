"""Bounded reversible JSON factoring, not a semantic summarizer or archive."""

import json
import re
from collections import Counter

VERSION = "nq-context/1"
MAX_NODES = 20000
MAX_CHARS = 200000
MAX_DEPTH = 24


def _parts(value):
    if len(value) < 80:
        return [value]
    parts = [p for p in re.split(r"(?<=[。！？；\n])", value) if p]
    return parts if 1 < len(parts) <= 64 else [value]


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def encode(value):
    raw = {"codec": "nq-context/raw1", "data": value}
    try:
        original = dumps(raw)
    except (RecursionError, TypeError, OverflowError) as exc:
        raise ValueError("Invalid bounded context value") from exc
    if len(original) > MAX_CHARS:
        raise ValueError("Context encoding budget exceeded")
    strings, nodes = Counter(), 0

    def visit(v, depth=0):
        nonlocal nodes
        nodes += 1
        if nodes > MAX_NODES or depth > MAX_DEPTH:
            raise ValueError("Context encoding budget exceeded")
        if isinstance(v, dict):
            if not all(isinstance(k, str) for k in v):
                raise ValueError("Context keys must be strings")
            for child in v.values():
                visit(child, depth + 1)
        elif isinstance(v, list):
            for child in v:
                visit(child, depth + 1)
        elif isinstance(v, str):
            strings.update(_parts(v))
        elif v is not None and type(v) not in (bool, int, float):
            raise ValueError("Not a JSON context value")

    visit(value)
    # Factor metadata as well as long quotations only when its conservative
    # wire cost wins. This uses byte-format arithmetic, not semantic labels.
    reference_cost = len(dumps([2, MAX_NODES]))
    repeated = sorted(
        s
        for s, count in strings.items()
        if count > 1 and count * (len(dumps(s)) - reference_cost) > len(dumps(s)) + 1
    )
    indexes = {s: i for i, s in enumerate(repeated)}
    schemas, schema_ids = [], {}

    def pack(v):
        if isinstance(v, dict):
            keys = tuple(v)
            if keys not in schema_ids:
                schema_ids[keys] = len(schemas)
                schemas.append(list(keys))
            return [0, schema_ids[keys], *[pack(c) for c in v.values()]]
        if isinstance(v, list):
            return [1, *[pack(c) for c in v]]
        if isinstance(v, str):
            parts = _parts(v)
            if len(parts) > 1 and any(p in indexes for p in parts):
                return [3, *[[2, indexes[p]] if p in indexes else p for p in parts]]
            if v in indexes:
                return [2, indexes[v]]
        return v

    packed = pack(value)
    result = {"codec": VERSION, "schemas": schemas, "strings": repeated, "data": packed}
    if len(dumps(result)) >= len(original):
        result = raw
    if decode(result) != value:
        raise ValueError("Context round trip failed")
    return result


def decode(envelope):
    try:
        size = len(dumps(envelope))
    except (RecursionError, TypeError, OverflowError) as exc:
        raise ValueError("Invalid bounded context encoding") from exc
    if size > MAX_CHARS:
        raise ValueError("Context decoding budget exceeded")
    if not isinstance(envelope, dict):
        raise ValueError("Invalid context encoding")
    if envelope.get("codec") == "nq-context/raw1" and set(envelope) == {"codec", "data"}:
        # Walk even uncompressed input, so hostile deep input has no fast path.
        value = envelope["data"]
        budget = [0]

        def walk(v, depth=0):
            budget[0] += 1
            if budget[0] > MAX_NODES or depth > MAX_DEPTH:
                raise ValueError("Context decoding budget exceeded")
            for child in v.values() if isinstance(v, dict) else v if isinstance(v, list) else ():
                walk(child, depth + 1)

        walk(value)
        return value
    if envelope.get("codec") != VERSION or set(envelope) != {"codec", "schemas", "strings", "data"}:
        raise ValueError("Unknown context encoding")
    schemas, strings = envelope["schemas"], envelope["strings"]
    if (
        not isinstance(schemas, list)
        or not isinstance(strings, list)
        or any(not isinstance(s, str) for s in strings)
        or any(
            not isinstance(s, list)
            or any(not isinstance(k, str) for k in s)
            or len(set(s)) != len(s)
            for s in schemas
        )
    ):
        raise ValueError("Invalid context dictionaries")
    nodes, expanded = 0, 0

    def charge(chars):
        nonlocal expanded
        expanded += chars
        if expanded > MAX_CHARS:
            raise ValueError("Expanded context budget exceeded")

    def unpack(v, depth=0):
        nonlocal nodes
        nodes += 1
        charge(2)
        if nodes > MAX_NODES or depth > MAX_DEPTH:
            raise ValueError("Context decoding budget exceeded")
        if not isinstance(v, list):
            if isinstance(v, str):
                charge(len(v))
            return v
        if not v or type(v[0]) is not int:
            raise ValueError("Invalid context node")
        if v[0] == 1:
            return [unpack(c, depth + 1) for c in v[1:]]
        if v[0] == 3:
            parts = [unpack(c, depth + 1) for c in v[1:]]
            if not all(isinstance(p, str) for p in parts):
                raise ValueError("Invalid context text concatenation")
            return "".join(parts)
        if len(v) >= 2 and type(v[1]) is int and v[0] == 0 and 0 <= v[1] < len(schemas):
            keys = schemas[v[1]]
            charge(sum(len(k) for k in keys))
            if len(v) != len(keys) + 2:
                raise ValueError("Invalid context object")
            return dict(zip(keys, (unpack(c, depth + 1) for c in v[2:]), strict=True))
        if len(v) == 2 and v[0] == 2 and type(v[1]) is int and 0 <= v[1] < len(strings):
            charge(len(strings[v[1]]))
            return strings[v[1]]
        raise ValueError("Invalid context reference")

    return unpack(envelope["data"])
