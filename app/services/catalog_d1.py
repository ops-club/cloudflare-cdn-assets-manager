"""catalog_d1.py — Cloudflare D1-backed metadata catalog.

Drop-in replacement for MetadataCatalog (catalog.py). The public API is
identical; all persistence goes to D1 (managed SQLite) instead of
_private/metadata.json on R2.

Run _init_schema() once at startup to ensure tables and indexes exist.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Optional

from app.schemas import ImageMetadata
from app.services import d1_client as d1
from app.services import audit_d1

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS images (
    id                TEXT PRIMARY KEY,
    original_name     TEXT NOT NULL,
    r2_key            TEXT NOT NULL,
    thumbnail_key     TEXT,
    webp_key          TEXT,
    cdn_url           TEXT NOT NULL,
    thumbnail_cdn_url TEXT,
    webp_cdn_url      TEXT,
    size_bytes        INTEGER NOT NULL,
    width             INTEGER,
    height            INTEGER,
    mime_type         TEXT NOT NULL,
    tags              TEXT NOT NULL DEFAULT '[]',
    collection        TEXT,
    uploaded_at       TEXT NOT NULL,
    uploaded_by       TEXT NOT NULL,
    deleted_at        TEXT
);
CREATE INDEX IF NOT EXISTS idx_images_collection  ON images(collection);
CREATE INDEX IF NOT EXISTS idx_images_uploaded_at ON images(uploaded_at);
CREATE INDEX IF NOT EXISTS idx_images_deleted_at  ON images(deleted_at);
"""

_COLUMNS = [
    "id", "original_name", "r2_key", "thumbnail_key", "webp_key",
    "cdn_url", "thumbnail_cdn_url", "webp_cdn_url",
    "size_bytes", "width", "height", "mime_type",
    "tags", "collection", "uploaded_at", "uploaded_by", "deleted_at",
]

_ALLOWED_SORT = {
    "-uploaded_at": "uploaded_at DESC",
    "uploaded_at": "uploaded_at ASC",
    "-original_name": "original_name DESC",
    "original_name": "original_name ASC",
    "-size_bytes": "size_bytes DESC",
    "size_bytes": "size_bytes ASC",
}


def _row_to_dict(row: dict) -> dict:
    """Convert a raw D1 row to a catalog dict (parse JSON tags field)."""
    out = dict(row)
    try:
        out["tags"] = json.loads(out.get("tags") or "[]")
    except Exception:
        out["tags"] = []
    return out


class D1Catalog:
    """Cloudflare D1-backed image metadata catalog."""

    async def _init_schema(self) -> None:
        """Create tables and indexes if they don't exist. Call once at startup."""
        for stmt in _SCHEMA.strip().split(";"):
            stmt = stmt.strip()
            if stmt:
                await d1.execute(stmt)
        await audit_d1.init_schema()
        logger.info("D1 schema initialized (images + audit_log tables ready)")

    async def get_all(self) -> list[dict]:
        rows = await d1.query("SELECT * FROM images WHERE deleted_at IS NULL")
        return [_row_to_dict(r) for r in rows]

    async def add(self, image: ImageMetadata) -> None:
        data = image.model_dump(mode="json")
        placeholders = ", ".join("?" * len(_COLUMNS))
        cols = ", ".join(_COLUMNS)
        params = [
            data.get("id"),
            data.get("original_name"),
            data.get("r2_key"),
            data.get("thumbnail_key"),
            data.get("webp_key"),
            data.get("cdn_url"),
            data.get("thumbnail_cdn_url"),
            data.get("webp_cdn_url"),
            data.get("size_bytes"),
            data.get("width"),
            data.get("height"),
            data.get("mime_type"),
            json.dumps(data.get("tags") or []),
            data.get("collection"),
            str(data.get("uploaded_at") or ""),
            data.get("uploaded_by"),
            data.get("deleted_at"),
        ]
        await d1.execute(
            f"INSERT INTO images ({cols}) VALUES ({placeholders})",
            params,
        )

    async def get_by_id(self, image_id: str) -> Optional[dict]:
        rows = await d1.query(
            "SELECT * FROM images WHERE id = ? AND deleted_at IS NULL",
            [image_id],
        )
        return _row_to_dict(rows[0]) if rows else None

    async def get_by_id_any(self, image_id: str) -> Optional[dict]:
        """Return image by ID including soft-deleted (used for analytics enrichment)."""
        rows = await d1.query("SELECT * FROM images WHERE id = ?", [image_id])
        return _row_to_dict(rows[0]) if rows else None

    async def update(self, image_id: str, updates: dict) -> Optional[dict]:
        if not updates:
            return await self.get_by_id(image_id)
        # Serialize tags if present
        if "tags" in updates and isinstance(updates["tags"], list):
            updates = {**updates, "tags": json.dumps(updates["tags"])}
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        params = list(updates.values()) + [image_id]
        await d1.execute(f"UPDATE images SET {set_clause} WHERE id = ?", params)
        return await self.get_by_id_any(image_id)

    async def delete(self, image_id: str) -> Optional[dict]:
        """Soft-delete: set deleted_at timestamp."""
        now = datetime.now(timezone.utc).isoformat()
        await d1.execute(
            "UPDATE images SET deleted_at = ? WHERE id = ? AND deleted_at IS NULL",
            [now, image_id],
        )
        return await self.get_by_id_any(image_id)

    async def list_deleted(self) -> list[dict]:
        rows = await d1.query("SELECT * FROM images WHERE deleted_at IS NOT NULL")
        return [_row_to_dict(r) for r in rows]

    async def hard_delete(self, image_id: str) -> Optional[dict]:
        """Permanently remove a catalog entry."""
        img = await self.get_by_id_any(image_id)
        if img:
            await d1.execute("DELETE FROM images WHERE id = ?", [image_id])
        return img

    async def search(
        self,
        search: Optional[str] = None,
        tags: Optional[list[str]] = None,
        collection: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        sort_by: str = "-uploaded_at",
        page: int = 1,
        per_page: int = 20,
    ) -> tuple[list[dict], int]:
        conditions = ["deleted_at IS NULL"]
        params: list = []

        if search:
            conditions.append("(original_name LIKE ? OR tags LIKE ?)")
            params.extend([f"%{search}%", f"%{search}%"])

        if collection:
            conditions.append("collection = ?")
            params.append(collection)

        if date_from:
            conditions.append("uploaded_at >= ?")
            params.append(date_from)

        if date_to:
            conditions.append("uploaded_at <= ?")
            params.append(date_to)

        # Tag filter: each required tag must appear as a JSON string value
        if tags:
            for tag in tags:
                conditions.append(
                    "id IN (SELECT images.id FROM images, json_each(images.tags)"
                    " WHERE json_each.value = ?)"
                )
                params.append(tag)

        where = " AND ".join(conditions)
        order = _ALLOWED_SORT.get(sort_by, "uploaded_at DESC")

        count_rows = await d1.query(
            f"SELECT COUNT(*) AS n FROM images WHERE {where}", params
        )
        total = count_rows[0]["n"] if count_rows else 0

        offset = (page - 1) * per_page
        rows = await d1.query(
            f"SELECT * FROM images WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?",
            params + [per_page, offset],
        )
        return [_row_to_dict(r) for r in rows], total
