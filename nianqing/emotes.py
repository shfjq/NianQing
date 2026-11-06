"""Small read-only adapter for an explicitly authorized emote export manifest.

It does not scan collections, own semantic indexes, upload data or send images.
Tags are authorized resource metadata, never facts inferred about a person.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from pathlib import Path
from typing import Literal

import jieba
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .images import ImagePolicy, ImageRejected, SafeImage, _local_bytes, _verify

MAX_MANIFEST = 128 * 1024
MAX_IMAGE = 5 * 1024 * 1024


class EmoteEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    file: str = Field(min_length=1, max_length=300)
    tags: list[str] = Field(min_length=1, max_length=20)
    aliases: list[str] = Field(default_factory=list, max_length=20)
    actors: list[str] = Field(min_length=1, max_length=50)
    scopes: list[str] = Field(min_length=1, max_length=100)
    source: str = Field(min_length=1, max_length=300)
    license: str = Field(min_length=1, max_length=200)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")

    @field_validator("tags", "aliases", "actors", "scopes")
    @classmethod
    def bounded_values(cls, values):
        if any(not value.strip() or len(value) > 4000 for value in values):
            raise ValueError("Invalid emote metadata")
        return list(dict.fromkeys(values))


class EmoteManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    version: Literal[1]
    items: list[EmoteEntry] = Field(max_length=128)

    @field_validator("items")
    @classmethod
    def unique_ids(cls, items):
        if len({item.id for item in items}) != len(items):
            raise ValueError("Duplicate emote ID")
        return items


class EmoteHit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    id: str
    tags: list[str]
    score: float
    source: str
    license: str
    sha256: str


class ResolvedEmote(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    hit: EmoteHit
    image: SafeImage


def _read_bounded(path: Path, limit: int) -> bytes:
    return _local_bytes(str(path.absolute()), [path.parent], limit)


def _tokens(value: str) -> set[str]:
    return {
        token.casefold()
        for token in jieba.lcut_for_search(value[:500])
        if re.search(r"\w", token) and token not in {"的", "了", "一个", "我", "你", "表情"}
    }


class EmoteCatalog:
    def __init__(self, manifest_path: Path, root: Path):
        self.manifest_path, self.root = Path(manifest_path), Path(root)

    def _load(self):
        if any(part.is_symlink() for part in (self.root, *self.root.parents)):
            raise ValueError("Symlink resource root is not authorized")
        root = self.root.resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Missing resource root")
        manifest = EmoteManifest.model_validate_json(
            _read_bounded(self.manifest_path, MAX_MANIFEST)
        )
        return root, manifest

    @staticmethod
    def _raw(item: EmoteEntry, root: Path):
        relative = Path(item.file)
        if (
            relative.is_absolute()
            or any(part in {"..", "."} for part in relative.parts)
            or "\\" in item.file
        ):
            raise ValueError("Resource path is not authorized")
        path = root / relative
        if path.suffix.casefold() not in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
            raise ValueError("Resource format is not authorized")
        raw = _local_bytes(str(path), [root], MAX_IMAGE)
        if hashlib.sha256(raw).hexdigest() != item.sha256:
            raise ValueError("Resource changed")
        return raw

    @staticmethod
    def _hit(item: EmoteEntry, score: float):
        return EmoteHit(
            id=item.id,
            tags=item.tags,
            score=score,
            source=item.source,
            license=item.license,
            sha256=item.sha256,
        )

    def _search(self, query: str, actor: str, scope: str, limit: int) -> list[EmoteHit]:
        if not isinstance(query, str) or not query.strip() or len(query) > 500:
            return []
        if type(limit) is not int or not 1 <= limit <= 3:
            raise ValueError("Emote result limit must be 1 to 3")
        terms = _tokens(query)
        if not terms:
            return []
        try:
            root, manifest = self._load()
        except (OSError, ValueError, TypeError):
            return []
        found = []
        for item in manifest.items:
            # Both authorizations are required; "*" and @shared never expand scope.
            if actor not in item.actors or scope not in item.scopes:
                continue
            words = _tokens(" ".join([*item.tags, *item.aliases]))
            overlap = terms & words
            if not overlap:
                continue
            try:
                raw = self._raw(item, root)
                header_ok = (
                    raw.startswith(b"\x89PNG\r\n\x1a\n")
                    or raw.startswith(b"\xff\xd8\xff")
                    or raw.startswith((b"GIF87a", b"GIF89a"))
                    or (raw.startswith(b"RIFF") and raw[8:12] == b"WEBP")
                )
                if not header_ok:
                    continue
            except (OSError, ValueError):
                continue
            found.append(self._hit(item, round(len(overlap) / len(terms), 4)))
        return sorted(found, key=lambda item: (-item.score, item.id))[:limit]

    async def search(self, query: str, actor: str, scope: str, limit: int = 3) -> list[EmoteHit]:
        # Reload each time: withdrawing manifest authorization takes effect immediately.
        return await asyncio.to_thread(self._search, query, actor, scope, limit)

    def _resolve(self, emote_id: str, actor: str, scope: str, expected_sha256: str | None):
        try:
            root, manifest = self._load()
            item = next((item for item in manifest.items if item.id == emote_id), None)
            if item is None or actor not in item.actors or scope not in item.scopes:
                return None
            if expected_sha256 is not None and expected_sha256 != item.sha256:
                return None
            raw = self._raw(item, root)
            safe = _verify(raw, ImagePolicy(enabled=True, max_bytes=MAX_IMAGE)).model_copy(
                update={"source": "authorized-emote:" + item.id + ":sha256:" + item.sha256}
            )
            return ResolvedEmote(hit=self._hit(item, 1.0), image=safe)
        except (OSError, ValueError, TypeError, ImageRejected):
            return None

    async def resolve(
        self, emote_id: str, actor: str, scope: str, expected_sha256: str | None = None
    ) -> ResolvedEmote | None:
        """Revalidate authorization and bytes immediately before a trusted send.

        The manifest digest identifies the authorized original file; the returned
        image digest identifies its verified, metadata-free first-frame PNG.
        """
        return await asyncio.to_thread(self._resolve, emote_id, actor, scope, expected_sha256)
