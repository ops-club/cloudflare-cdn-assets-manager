import os
import json
import uuid
import logging
from datetime import datetime, timezone
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Form, Request, status
from slowapi import Limiter

from app.utils import get_real_ip
from app.routers.auth import get_current_user, can_admin_image, verify_csrf
from app.schemas import ImagesListResponse, ImageResponse, ImageUpdateRequest, ImageMetadata
from app.services.store import audit, catalog
from app.services.r2 import upload_file, delete_file
from app.services.processing import (
    validate_file, get_image_dimensions, create_thumbnail, create_webp, MIME_TO_EXT
)
from app.config import settings

router = APIRouter(prefix="/api")

_SAFE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
_VALID_SORT_BY = {
    "-uploaded_at", "uploaded_at",
    "-original_name", "original_name",
    "-size_bytes", "size_bytes",
}
limiter = Limiter(key_func=get_real_ip)
logger = logging.getLogger(__name__)


def _r2_key(image_id: str, ext: str, year: str, month: str) -> str:
    return f"images/{year}/{month}/{image_id}{ext}"


def _cdn_url(r2_key: str) -> str:
    return f"{settings.cdn_base_url}/{r2_key}"


@router.post("/images", status_code=status.HTTP_201_CREATED)
@limiter.limit("20/minute")
async def upload_images(
    request: Request,
    files: List[UploadFile] = File(...),
    tags: Optional[str] = Form(None),
    collection: Optional[str] = Form(None),
    user: dict = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    if len(files) > 10:
        raise HTTPException(status_code=400, detail="Maximum 10 files per upload")

    # Reject obviously oversized requests before reading any file data
    content_length = request.headers.get("Content-Length")
    max_total = settings.max_file_size_mb * 1024 * 1024 * 10  # 10 files × limit
    if content_length and int(content_length) > max_total:
        raise HTTPException(status_code=413, detail=f"Request too large: max {settings.max_file_size_mb * 10} MB")

    tag_list: List[str] = []
    if tags:
        try:
            tag_list = json.loads(tags)
        except Exception:
            tag_list = [t.strip() for t in tags.split(",") if t.strip()]

    collection_name = collection.strip() if collection and collection.strip() else None

    now = datetime.now(timezone.utc)
    year, month = now.strftime("%Y"), now.strftime("%m")
    results = []

    for file in files:
        data = await file.read()
        content_type = file.content_type or "application/octet-stream"

        try:
            validate_file(data, file.filename or "", content_type)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))

        fallback_ext = os.path.splitext(file.filename or "")[1].lower()
        ext = MIME_TO_EXT.get(content_type) or (fallback_ext if fallback_ext in _SAFE_EXTENSIONS else ".jpg")
        image_id = str(uuid.uuid4())
        r2_key = _r2_key(image_id, ext, year, month)

        width, height = get_image_dimensions(data)

        # Thumbnail (JPEG)
        thumb_key: Optional[str] = None
        thumb_cdn: Optional[str] = None
        try:
            thumb_data = create_thumbnail(data)
            thumb_key = _r2_key(image_id + "_thumb", ".jpg", year, month)
            upload_file(thumb_key, thumb_data, "image/jpeg")
            thumb_cdn = _cdn_url(thumb_key)
        except Exception as e:
            logger.warning(f"Thumbnail creation failed for {file.filename}: {e}")

        # WebP version (skip if source is already WebP or GIF)
        webp_key: Optional[str] = None
        webp_cdn: Optional[str] = None
        if content_type not in ("image/webp", "image/gif"):
            try:
                webp_data = create_webp(data)
                webp_key = _r2_key(image_id, ".webp", year, month)
                upload_file(webp_key, webp_data, "image/webp")
                webp_cdn = _cdn_url(webp_key)
            except Exception as e:
                logger.warning(f"WebP conversion failed for {file.filename}: {e}")

        # Original
        upload_file(r2_key, data, content_type)
        cdn_url = _cdn_url(r2_key)

        metadata = ImageMetadata(
            id=image_id,
            original_name=file.filename or "unknown",
            r2_key=r2_key,
            thumbnail_key=thumb_key,
            webp_key=webp_key,
            cdn_url=cdn_url,
            thumbnail_cdn_url=thumb_cdn,
            webp_cdn_url=webp_cdn,
            size_bytes=len(data),
            width=width or None,
            height=height or None,
            mime_type=content_type,
            tags=tag_list,
            collection=collection_name,
            uploaded_at=now,
            uploaded_by=user["username"],
        )
        await catalog.add(metadata)
        await audit.append("upload", user["username"], {
            "image_id": image_id,
            "name": file.filename,
            "collection": collection_name,
            "size_bytes": len(data),
        })
        logger.info(
            "AUDIT action=upload user=%s image_id=%s name=%s collection=%s",
            user["username"], image_id, file.filename, collection_name,
        )
        results.append(metadata.model_dump(mode="json"))

    return {"images": results}


@router.get("/images", response_model=ImagesListResponse)
async def list_images(
    request: Request,
    page: int = Query(default=1, ge=1),
    per_page: int = Query(default=20, ge=1, le=100),
    search: Optional[str] = Query(default=None, max_length=200),
    tags: Optional[str] = Query(default=None, max_length=500),
    collection: Optional[str] = Query(default=None, max_length=200),
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    sort_by: str = Query(default="-uploaded_at"),
    user: dict = Depends(get_current_user),
):
    if sort_by not in _VALID_SORT_BY:
        sort_by = "-uploaded_at"
    tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else None
    images, total = await catalog.search(
        search=search,
        tags=tag_list,
        collection=collection or None,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        page=page,
        per_page=per_page,
    )
    return ImagesListResponse(
        images=[ImageResponse(**img) for img in images],
        total=total,
        page=page,
        per_page=per_page,
    )


@router.get("/images/{image_id}")
async def get_image(image_id: str, user: dict = Depends(get_current_user)):
    img = await catalog.get_by_id(image_id)
    if not img:
        raise HTTPException(status_code=404, detail="Image not found")
    return img


@router.patch("/images/{image_id}")
async def update_image(
    image_id: str,
    body: ImageUpdateRequest,
    user: dict = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    img = await catalog.get_by_id(image_id)
    if not img:
        raise HTTPException(status_code=404, detail="Image not found")
    if not can_admin_image(user, img.get("collection")):
        raise HTTPException(status_code=403, detail="Insufficient permissions to edit this image")
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    result = await catalog.update(image_id, updates)
    if not result:
        raise HTTPException(status_code=404, detail="Image not found")
    await audit.append("update_image", user["username"], {
        "image_id": image_id,
        "name": img.get("original_name"),
        "changes": {k: {"from": img.get(k), "to": v} for k, v in updates.items()},
    })
    logger.info(
        "AUDIT action=update_image user=%s image_id=%s fields=%s",
        user["username"], image_id, list(updates.keys()),
    )
    return result


@router.delete("/images/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_image(
    image_id: str,
    user: dict = Depends(get_current_user),
    _csrf: None = Depends(verify_csrf),
):
    img = await catalog.get_by_id(image_id)
    if not img:
        raise HTTPException(status_code=404, detail="Image not found")
    if not can_admin_image(user, img.get("collection")):
        raise HTTPException(status_code=403, detail="Insufficient permissions to delete this image")

    for key_field in ("r2_key", "thumbnail_key", "webp_key"):
        key = img.get(key_field)
        if key:
            try:
                delete_file(key)
            except Exception as e:
                logger.error(f"R2 deletion error for {key_field}={key}: {e}")

    await catalog.delete(image_id)
    await audit.append("soft_delete_image", user["username"], {
        "image_id": image_id,
        "name": img.get("original_name"),
        "collection": img.get("collection"),
    })
    logger.info(
        "AUDIT action=soft_delete_image user=%s image_id=%s name=%s",
        user["username"], image_id, img.get("original_name"),
    )


@router.get("/collections")
async def list_collections(user: dict = Depends(get_current_user)):
    """Return sorted list of all distinct collection names."""
    images = await catalog.get_all()
    cols = sorted({img["collection"] for img in images if img.get("collection")})
    return {"collections": cols}
