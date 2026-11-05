import base64
import hashlib
import json

import pytest

from nianqing.emotes import EmoteCatalog

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jr3sAAAAASUVORK5CYII="
)


@pytest.fixture
def catalog(tmp_path):
    root = tmp_path / "authorized"
    root.mkdir()
    (root / "happy.png").write_bytes(PNG)
    path = root / "manifest.json"
    data = {
        "version": 1,
        "items": [
            {
                "id": "happy",
                "file": "happy.png",
                "tags": ["开心", "庆祝"],
                "aliases": ["高兴"],
                "actors": ["qq-person"],
                "scopes": ["private"],
                "source": "用户授权资源包",
                "license": "用户自有",
                "sha256": hashlib.sha256(PNG).hexdigest(),
            }
        ],
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    return EmoteCatalog(path, root), data, path


async def search(catalog, query="开心", actor="qq-person", scope="private"):
    return await catalog.search(query, actor, scope)


async def test_authorized_tags_and_aliases_return_source_without_file_paths(catalog):
    service, _, _ = catalog
    hits = await search(service, "高兴")
    assert len(hits) == 1 and hits[0].id == "happy"
    assert hits[0].source == "用户授权资源包" and hits[0].license == "用户自有"
    assert hits[0].score > 0 and len(hits[0].sha256) == 64
    assert "path" not in hits[0].model_dump() and "happy.png" not in hits[0].model_dump_json()


@pytest.mark.parametrize(
    "actor,scope",
    [("other", "private"), ("qq-person", "group:7"), ("*", "private"), ("qq-person", "@shared")],
)
async def test_actor_and_scope_must_each_be_explicitly_authorized(catalog, actor, scope):
    service, _, _ = catalog
    assert await search(service, actor=actor, scope=scope) == []


async def test_authorization_revocation_is_visible_without_restart(catalog):
    service, data, path = catalog
    assert await search(service)
    data["items"] = []
    path.write_text(json.dumps(data), encoding="utf-8")
    assert await search(service) == []


@pytest.mark.parametrize(
    "file", ["../private.png", "/tmp/private.png", "..\\private.png", "secret.svg"]
)
async def test_paths_outside_authorized_pack_and_unsupported_formats_are_never_returned(
    catalog, file
):
    service, data, path = catalog
    data["items"][0]["file"] = file
    path.write_text(json.dumps(data), encoding="utf-8")
    assert await search(service) == []


async def test_symlink_and_changed_file_hash_do_not_reuse_authorization(catalog):
    service, data, path = catalog
    original = service.root / "happy.png"
    target = service.root.parent / "private.png"
    target.write_bytes(PNG)
    original.unlink()
    original.symlink_to(target)
    assert await search(service) == []
    original.unlink()
    original.write_bytes(PNG + b"changed")
    assert await search(service) == []


async def test_malformed_or_empty_manifest_and_unmatched_query_fail_closed(catalog):
    service, _, path = catalog
    assert await search(service, query="完全无关的内容") == []
    path.write_text('{"items": []}', encoding="utf-8")
    assert await search(service) == []
    path.write_text("not json", encoding="utf-8")
    assert await search(service) == []


async def test_catalog_is_read_only_and_results_are_bounded(catalog):
    service, data, path = catalog
    data["items"] = [{**data["items"][0], "id": f"happy-{i}"} for i in range(6)]
    path.write_text(json.dumps(data), encoding="utf-8")
    before = path.read_bytes()
    hits = await search(service)
    assert len(hits) == 3 and [hit.id for hit in hits] == ["happy-0", "happy-1", "happy-2"]
    assert path.read_bytes() == before
