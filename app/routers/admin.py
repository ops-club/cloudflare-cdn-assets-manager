"""admin.py — Super-admin endpoints: R2 bucket scan, catalog reconstruction, format generation.

Access is restricted to users listed in SUPER_ADMIN_EMAILS (falls back to ADMIN_EMAILS).
"""

import logging
import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.config import settings
from app.routers.auth import get_current_user, is_super_admin, verify_csrf
from app.schemas import ImageMetadata
from app.services.store import audit, catalog
from app.services.processing import create_thumbnail, create_webp, get_image_dimensions
from app.services.r2 import delete_file, get_object, list_objects, upload_file

router = APIRouter(prefix="/api/admin")
logger = logging.getLogger(__name__)

# UUID v4 pattern
_UUID_RE = re.compile(
    r"([0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})",
    re.IGNORECASE,
)
_MIME_BY_EXT = {
    "jpg": "image/jpeg", "jpeg": "image/jpeg",
    "png": "image/png", "gif": "image/gif", "webp": "image/webp",
}


def _require_super_admin(user: dict) -> None:
    if not is_super_admin(user.get("email", "")):
        raise HTTPException(status_code=403, detail="Super-admin access required")


def _classify_key(key: str) -> tuple[Optional[str], str]:
    """Return (uuid, variant) — variant: 'original' | 'thumbnail' | 'webp'."""
    m = _UUID_RE.search(key)
    if not m:
        return None, "unknown"
    uuid = m.group(1).lower()
    stem = key.rsplit(".", 1)[0]
    if stem.endswith("_thumb"):
        return uuid, "thumbnail"
    ext = key.rsplit(".", 1)[-1].lower() if "." in key else ""
    if ext == "webp":
        return uuid, "webp"
    return uuid, "original"


# ── Scan ──────────────────────────────────────────────────────────────────────

@router.get("/scan")
async def scan_bucket(user: dict = Depends(get_current_user)):
    """Scan R2 bucket and compare with the metadata catalog.

    Returns:
    - missing_formats: catalog entries that lack a thumbnail or WebP
    - orphaned_catalog: catalog entries whose original R2 file is gone
    - reconstructible: R2 originals not referenced in the catalog (can be reconstructed)
    - orphaned_derived: thumbnails/WebPs in R2 with no matching original (stale)
    """
    _require_super_admin(user)

    r2_objects = list_objects("images/")
    r2_by_key = {obj["key"]: obj for obj in r2_objects}

    catalog_images = await catalog.get_all()

    # ── Collect all R2 keys referenced by the catalog ────────────────────────
    catalog_keys: set[str] = set()
    missing_formats: list[dict] = []
    orphaned_catalog: list[dict] = []

    for img in catalog_images:
        r2_key = img.get("r2_key", "")
        thumb_key = img.get("thumbnail_key") or ""
        webp_key = img.get("webp_key") or ""

        for k in (r2_key, thumb_key, webp_key):
            if k:
                catalog_keys.add(k)

        # Is the original file still in R2?
        if r2_key and r2_key not in r2_by_key:
            orphaned_catalog.append({
                "id": img["id"],
                "name": img.get("original_name", ""),
                "collection": img.get("collection"),
                "r2_key": r2_key,
            })
            continue

        # Which derived formats are missing?
        missing: list[str] = []
        if not thumb_key or thumb_key not in r2_by_key:
            missing.append("thumbnail")
        can_have_webp = img.get("mime_type", "") not in ("image/webp", "image/gif")
        if can_have_webp and (not webp_key or webp_key not in r2_by_key):
            missing.append("webp")
        if missing:
            missing_formats.append({
                "id": img["id"],
                "name": img.get("original_name", ""),
                "collection": img.get("collection"),
                "missing": missing,
            })

    # ── Find R2 objects not referenced in the catalog ────────────────────────
    orphaned_r2: dict[str, dict] = {}
    for key, obj in r2_by_key.items():
        if key in (settings.metadata_key, settings.audit_key) or key in catalog_keys:
            continue
        uuid, variant = _classify_key(key)
        if not uuid:
            continue
        entry = orphaned_r2.setdefault(uuid, {"original": None, "thumbnail": None, "webp": None})
        if variant in entry:
            entry[variant] = {"key": key, "size": obj["size"]}

    reconstructible = [
        {"uuid": uid, **v}
        for uid, v in orphaned_r2.items()
        if v.get("original")
    ]
    orphaned_derived = [
        {"uuid": uid, **v}
        for uid, v in orphaned_r2.items()
        if not v.get("original")
    ]

    await audit.append("scan_bucket", user["username"], {
        "r2_total": len(r2_objects),
        "catalog_total": len(catalog_images),
        "orphaned_catalog": len(orphaned_catalog),
        "reconstructible": len(reconstructible),
        "missing_formats": len(missing_formats),
    })
    logger.info(
        "AUDIT action=scan_bucket user=%s r2_total=%d catalog_total=%d "
        "orphaned_catalog=%d reconstructible=%d missing_formats=%d",
        user["username"], len(r2_objects), len(catalog_images),
        len(orphaned_catalog), len(reconstructible), len(missing_formats),
    )

    return {
        "r2_total": len(r2_objects),
        "catalog_total": len(catalog_images),
        "missing_formats": missing_formats,
        "orphaned_catalog": orphaned_catalog,
        "reconstructible": reconstructible,
        "orphaned_derived": orphaned_derived,
    }


# ── Generate missing formats ──────────────────────────────────────────────────

class GenerateFormatsRequest(BaseModel):
    image_ids: list[str]


@router.post("/generate-formats")
async def generate_missing_formats(
    body: GenerateFormatsRequest,
    user: dict = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    """Download originals from R2 and generate missing thumbnail / WebP."""
    _require_super_admin(user)

    results = []
    for image_id in body.image_ids:
        img = await catalog.get_by_id(image_id)
        if not img:
            results.append({"id": image_id, "status": "not_found"})
            continue

        try:
            data, _ = get_object(img["r2_key"])
        except Exception as exc:
            results.append({"id": image_id, "name": img.get("original_name"),
                            "status": "error", "message": f"Unable to fetch original: {exc}"})
            continue

        # Derive year/month from uploaded_at stored in metadata
        uploaded_at = img.get("uploaded_at", "")
        year = uploaded_at[:4] if uploaded_at else datetime.now(timezone.utc).strftime("%Y")
        month = uploaded_at[5:7] if len(uploaded_at) > 6 else datetime.now(timezone.utc).strftime("%m")

        updates: dict = {}
        generated: list[str] = []

        # Thumbnail
        if not img.get("thumbnail_key"):
            try:
                thumb_key = f"images/{year}/{month}/{image_id}_thumb.jpg"
                upload_file(thumb_key, create_thumbnail(data), "image/jpeg")
                updates["thumbnail_key"] = thumb_key
                updates["thumbnail_cdn_url"] = f"{settings.cdn_base_url}/{thumb_key}"
                generated.append("thumbnail")
            except Exception as exc:
                logger.warning("Thumbnail generation failed for %s: %s", image_id, exc)

        # WebP
        can_have_webp = img.get("mime_type", "") not in ("image/webp", "image/gif")
        if can_have_webp and not img.get("webp_key"):
            try:
                webp_key = f"images/{year}/{month}/{image_id}.webp"
                upload_file(webp_key, create_webp(data), "image/webp")
                updates["webp_key"] = webp_key
                updates["webp_cdn_url"] = f"{settings.cdn_base_url}/{webp_key}"
                generated.append("webp")
            except Exception as exc:
                logger.warning("WebP generation failed for %s: %s", image_id, exc)

        if updates:
            await catalog.update(image_id, updates)

        await audit.append("generate_formats", user["username"], {
            "image_id": image_id,
            "name": img.get("original_name"),
            "generated": ",".join(generated),
        })
        logger.info("AUDIT action=generate_formats user=%s image_id=%s generated=%s",
                    user["username"], image_id, generated)
        results.append({
            "id": image_id,
            "name": img.get("original_name"),
            "status": "ok",
            "generated": generated,
        })

    return {"results": results}


# ── Reconstruct catalog from R2 ───────────────────────────────────────────────

class ReconstructRequest(BaseModel):
    uuids: list[str]


@router.post("/reconstruct")
async def reconstruct_catalog(
    body: ReconstructRequest,
    user: dict = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    """Create catalog entries for R2 originals not referenced in metadata.json.

    Downloads each original to extract dimensions and file size.
    Existing thumbnail/WebP variants are linked automatically if found in R2.
    """
    _require_super_admin(user)

    # Build uuid → keys map from all R2 objects
    r2_objects = list_objects("images/")
    uuid_map: dict[str, dict] = {}
    for obj in r2_objects:
        key = obj["key"]
        uuid, variant = _classify_key(key)
        if not uuid or variant not in ("original", "thumbnail", "webp"):
            continue
        entry = uuid_map.setdefault(uuid, {"original": None, "thumbnail": None, "webp": None})
        if entry[variant] is None:
            entry[variant] = {"key": key, "size": obj["size"]}

    results = []
    for uuid in body.uuids:
        info = uuid_map.get(uuid)
        if not info or not info.get("original"):
            results.append({"uuid": uuid, "status": "no_original"})
            continue

        orig_key: str = info["original"]["key"]
        ext = orig_key.rsplit(".", 1)[-1].lower() if "." in orig_key else "jpg"
        mime_type = _MIME_BY_EXT.get(ext, "image/jpeg")

        # Extract year/month from path: images/YYYY/MM/...
        parts = orig_key.split("/")
        year = parts[1] if len(parts) > 2 else datetime.now(timezone.utc).strftime("%Y")
        month = parts[2] if len(parts) > 3 else datetime.now(timezone.utc).strftime("%m")

        # Download original to get real dimensions and size
        try:
            data, _ = get_object(orig_key)
            width, height = get_image_dimensions(data)
            size_bytes = len(data)
        except Exception as exc:
            results.append({"uuid": uuid, "status": "error", "message": str(exc)})
            continue

        thumb_key = info["thumbnail"]["key"] if info.get("thumbnail") else None
        webp_key = info["webp"]["key"] if info.get("webp") else None

        metadata = ImageMetadata(
            id=uuid,
            original_name=orig_key.rsplit("/", 1)[-1],
            r2_key=orig_key,
            thumbnail_key=thumb_key,
            webp_key=webp_key,
            cdn_url=f"{settings.cdn_base_url}/{orig_key}",
            thumbnail_cdn_url=f"{settings.cdn_base_url}/{thumb_key}" if thumb_key else None,
            webp_cdn_url=f"{settings.cdn_base_url}/{webp_key}" if webp_key else None,
            size_bytes=size_bytes,
            width=width or None,
            height=height or None,
            mime_type=mime_type,
            tags=[],
            collection=None,
            uploaded_at=datetime.now(timezone.utc),
            uploaded_by=f"[reconstructed by {user['username']}]",
        )
        await catalog.add(metadata)

        await audit.append("reconstruct", user["username"], {
            "uuid": uuid,
            "r2_key": orig_key,
        })
        logger.info("AUDIT action=reconstruct user=%s uuid=%s key=%s",
                    user["username"], uuid, orig_key)
        results.append({"uuid": uuid, "name": metadata.original_name, "status": "ok"})

    return {"results": results}


# ── Hard delete ───────────────────────────────────────────────────────────────

@router.get("/deleted")
async def list_deleted_images(user: dict = Depends(get_current_user)):
    """Return all soft-deleted catalog entries."""
    _require_super_admin(user)
    images = await catalog.list_deleted()
    return {"images": images, "total": len(images)}


class HardDeleteRequest(BaseModel):
    image_ids: list[str]
    purge_catalog: bool = False


@router.post("/hard-delete")
async def hard_delete_images(
    body: HardDeleteRequest,
    user: dict = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    """Hard-delete soft-deleted images.

    purge_catalog=False  → attempt to delete R2 files; keep the catalog entry (for analytics).
    purge_catalog=True   → attempt to delete R2 files AND permanently remove catalog entry.
    """
    _require_super_admin(user)

    results = []
    for image_id in body.image_ids:
        img = await catalog.get_by_id_any(image_id)
        if not img:
            results.append({"id": image_id, "status": "not_found"})
            continue

        # Try to delete R2 files (may already be gone from the soft-delete workflow)
        for key_field in ("r2_key", "thumbnail_key", "webp_key"):
            key = img.get(key_field)
            if key:
                try:
                    delete_file(key)
                except Exception as e:
                    logger.debug("R2 deletion skipped %s=%s: %s", key_field, key, e)

        if body.purge_catalog:
            await catalog.hard_delete(image_id)

        await audit.append("hard_delete", user["username"], {
            "image_id": image_id,
            "name": img.get("original_name"),
            "collection": img.get("collection"),
            "purge_catalog": body.purge_catalog,
        })
        logger.info(
            "AUDIT action=hard_delete user=%s image_id=%s purge_catalog=%s",
            user["username"], image_id, body.purge_catalog,
        )
        results.append({"id": image_id, "status": "ok"})

    return {"results": results}


# ── Audit log ─────────────────────────────────────────────────────────────────

@router.get("/audit")
async def get_audit_log(
    limit: int = Query(default=100, ge=1, le=500),
    user: dict = Depends(get_current_user),
):
    """Return the most recent audit log entries (newest first)."""
    _require_super_admin(user)
    entries = audit.get_recent(limit)
    return {"entries": entries, "total": len(entries)}
