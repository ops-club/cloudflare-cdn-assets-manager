"""store.py — Storage backend selector.

Exports `catalog` and `audit` based on STORAGE_BACKEND env var.
All routers should import from here instead of directly from catalog/audit.

  STORAGE_BACKEND=json (default)  →  MetadataCatalog + audit.py  (JSON on R2)
  STORAGE_BACKEND=d1              →  D1Catalog + audit_d1.py     (Cloudflare D1)
"""

from app.config import settings

_backend = settings.storage_backend.lower()

if _backend == "d1":
    if not settings.cloudflare_account_id:
        raise RuntimeError(
            "STORAGE_BACKEND=d1 requires CLOUDFLARE_ACCOUNT_ID to be set."
        )
    if not settings.d1_api_token and not settings.cloudflare_api_token:
        raise RuntimeError(
            "STORAGE_BACKEND=d1 requires D1_API_TOKEN (or CLOUDFLARE_API_TOKEN) to be set."
        )
    if not settings.d1_database_id:
        raise RuntimeError(
            "STORAGE_BACKEND=d1 requires D1_DATABASE_ID to be set."
        )
    from app.services.catalog_d1 import D1Catalog
    from app.services import audit_d1 as audit  # noqa: F401  (re-exported)
    catalog = D1Catalog()
elif _backend == "json":
    from app.services.catalog import MetadataCatalog
    from app.services import audit  # noqa: F401  (re-exported)
    catalog = MetadataCatalog()
else:
    raise RuntimeError(
        f"Unknown STORAGE_BACKEND={_backend!r}. Valid values: 'json', 'd1'."
    )
