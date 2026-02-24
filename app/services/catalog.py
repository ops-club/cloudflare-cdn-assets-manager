import json
import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Optional
from app.config import settings
from app.schemas import ImageMetadata
from app.services.r2 import get_object, put_metadata

logger = logging.getLogger(__name__)

RELOAD_INTERVAL = 30  # seconds


class MetadataCatalog:
    def __init__(self):
        self._images: list[dict] = []
        self._etag: str = ""
        self._last_loaded: float = 0
        self._lock = asyncio.Lock()

    async def _load(self) -> None:
        """Load metadata.json from R2."""
        try:
            body, meta = get_object(settings.metadata_key)
            data = json.loads(body)
            self._images = data.get("images", [])
            self._etag = meta.get("etag", "")
            self._last_loaded = time.monotonic()
            logger.debug(f"Metadata loaded: {len(self._images)} images, etag={self._etag}")
        except Exception as e:
            error_code = getattr(getattr(e, "response", None), "Error", {}).get("Code", str(e))
            if "NoSuchKey" in str(e) or "404" in str(e) or error_code == "NoSuchKey":
                logger.info("metadata.json not found on R2, starting with empty catalog")
                self._images = []
                self._etag = ""
                self._last_loaded = time.monotonic()
            else:
                logger.error(f"Failed to load metadata: {e}")
                raise

    async def _save(self) -> None:
        """Save metadata.json to R2 with optimistic locking retry."""
        max_retries = 3
        for attempt in range(max_retries):
            try:
                data = json.dumps(
                    {"images": self._images}, default=str, ensure_ascii=False, indent=2
                ).encode()
                new_etag = put_metadata(settings.metadata_key, data)
                self._etag = new_etag
                self._last_loaded = time.monotonic()
                return
            except Exception as e:
                if attempt < max_retries - 1:
                    logger.warning(f"Metadata save attempt {attempt + 1} failed, retrying: {e}")
                    await self._load()
                else:
                    raise

    async def _ensure_fresh(self) -> None:
        if time.monotonic() - self._last_loaded > RELOAD_INTERVAL:
            await self._load()

    async def get_all(self) -> list[dict]:
        """Return all non-deleted images."""
        async with self._lock:
            await self._ensure_fresh()
            return [img for img in self._images if not img.get("deleted_at")]

    async def add(self, image: ImageMetadata) -> None:
        async with self._lock:
            await self._load()  # always reload before write
            self._images.append(image.model_dump(mode="json"))
            await self._save()

    async def get_by_id(self, image_id: str) -> Optional[dict]:
        """Return image by ID, excluding soft-deleted entries."""
        async with self._lock:
            await self._ensure_fresh()
            return next(
                (img for img in self._images if img["id"] == image_id and not img.get("deleted_at")),
                None,
            )

    async def get_by_id_any(self, image_id: str) -> Optional[dict]:
        """Return image by ID including soft-deleted (used for analytics enrichment)."""
        async with self._lock:
            await self._ensure_fresh()
            return next((img for img in self._images if img["id"] == image_id), None)

    async def update(self, image_id: str, updates: dict) -> Optional[dict]:
        async with self._lock:
            await self._load()
            for i, img in enumerate(self._images):
                if img["id"] == image_id:
                    self._images[i].update(updates)
                    await self._save()
                    return self._images[i]
            return None

    async def delete(self, image_id: str) -> Optional[dict]:
        """Soft-delete: mark with deleted_at timestamp, keep entry for analytics enrichment."""
        async with self._lock:
            await self._load()
            for i, img in enumerate(self._images):
                if img["id"] == image_id and not img.get("deleted_at"):
                    self._images[i]["deleted_at"] = datetime.now(timezone.utc).isoformat()
                    await self._save()
                    return self._images[i]
            return None

    async def list_deleted(self) -> list[dict]:
        """Return all soft-deleted images."""
        async with self._lock:
            await self._ensure_fresh()
            return [img for img in self._images if img.get("deleted_at")]

    async def hard_delete(self, image_id: str) -> Optional[dict]:
        """Permanently remove an entry from the catalog JSON (regardless of deleted_at)."""
        async with self._lock:
            await self._load()
            for i, img in enumerate(self._images):
                if img["id"] == image_id:
                    removed = self._images.pop(i)
                    await self._save()
                    return removed
            return None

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
        async with self._lock:
            await self._ensure_fresh()
            results = [img for img in self._images if not img.get("deleted_at")]

        if search:
            s = search.lower()
            results = [
                img for img in results
                if s in img.get("original_name", "").lower()
                or any(s in tag.lower() for tag in img.get("tags", []))
            ]

        if tags:
            results = [
                img for img in results
                if any(t in img.get("tags", []) for t in tags)
            ]

        if collection:
            results = [img for img in results if img.get("collection") == collection]

        if date_from:
            results = [img for img in results if img.get("uploaded_at", "") >= date_from]
        if date_to:
            results = [img for img in results if img.get("uploaded_at", "") <= date_to]

        _ALLOWED_SORT_KEYS = {"uploaded_at", "original_name", "size_bytes"}
        sort_key = sort_by.lstrip("-")
        if sort_key not in _ALLOWED_SORT_KEYS:
            sort_key = "uploaded_at"
        reverse = sort_by.startswith("-") or sort_key == "uploaded_at"
        results.sort(key=lambda x: (x.get(sort_key) is None, x.get(sort_key, "")), reverse=reverse)

        total = len(results)
        start = (page - 1) * per_page
        return results[start:start + per_page], total


catalog = MetadataCatalog()
