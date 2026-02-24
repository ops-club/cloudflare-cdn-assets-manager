from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime


class ImageMetadata(BaseModel):
    id: str
    original_name: str
    r2_key: str
    thumbnail_key: Optional[str] = None
    webp_key: Optional[str] = None
    cdn_url: str
    thumbnail_cdn_url: Optional[str] = None
    webp_cdn_url: Optional[str] = None
    size_bytes: int
    width: Optional[int] = None
    height: Optional[int] = None
    mime_type: str
    tags: List[str] = []
    collection: Optional[str] = None
    uploaded_at: datetime
    uploaded_by: str


class ImageResponse(BaseModel):
    id: str
    original_name: str
    cdn_url: str
    thumbnail_cdn_url: Optional[str] = None
    webp_cdn_url: Optional[str] = None
    size_bytes: int
    width: Optional[int] = None
    height: Optional[int] = None
    mime_type: str
    tags: List[str] = []
    collection: Optional[str] = None
    uploaded_at: datetime
    uploaded_by: str


class ImagesListResponse(BaseModel):
    images: List[ImageResponse]
    total: int
    page: int
    per_page: int


class ImageUpdateRequest(BaseModel):
    tags: Optional[List[str]] = None
    original_name: Optional[str] = None
    collection: Optional[str] = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
