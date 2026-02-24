from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    cdn_base_url: str
    r2_endpoint_url: str
    r2_bucket_name: str = "marketing-assets"
    r2_access_key_id: str
    r2_secret_access_key: str
    metadata_key: str = "_private/metadata.json"
    audit_key: str = "_private/audit.json"
    max_file_size_mb: int = 10
    thumbnail_max_size: int = 300
    jwt_secret_key: str
    # Stored as plain string to avoid pydantic-settings JSON-parsing.
    # Use .allowed_origins_list for the parsed list.
    allowed_origins: str = "*"
    app_name: str = "CDN Asset Manager"
    logo_path: str = ""
    # Google OAuth
    google_client_id: str = ""
    google_client_secret: str = ""
    google_allowed_domains: str = ""  # e.g. "example.com,example.com"
    app_base_url: str = "http://localhost:8000"
    # Access control
    # Comma-separated list of emails that are global admins (can edit/delete any image).
    # If empty, all authenticated users have admin rights (backwards-compatible default).
    admin_emails: str = ""  # e.g. "alice@example.com,bob@example.com"
    # Collection-level admins: semicolon-separated entries of "collection:email1,email2".
    # These users can edit/delete images that belong to their assigned collection(s).
    collection_admins: str = ""  # e.g. "marketing:alice@co.com,bob@co.com;dev:charlie@co.com"
    # Super-admins: can scan/rebuild the R2 catalog and generate missing formats.
    # If empty, falls back to admin_emails. Subset of admin_emails recommended.
    super_admin_emails: str = ""  # e.g. "alice@example.com"
    # Cloudflare Analytics — optional, enables the usage dashboard
    # API token requires "Zone Analytics: Read" permission for the CDN zone.
    cloudflare_api_token: str = ""   # e.g. "your-cloudflare-api-token"
    cloudflare_zone_id: str = ""     # Zone ID for cdn.example.com
    cloudflare_account_id: str = ""  # Account ID (for R2 storage metrics)
    # Storage backend — "json" (default, catalog stored as JSON on R2) | "d1" (Cloudflare D1 SQLite)
    storage_backend: str = "json"    # "json" | "d1"
    d1_database_id: str = ""         # Required when storage_backend = "d1"
    d1_api_token: str = ""           # Dedicated D1 API token; falls back to cloudflare_api_token

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    class Config:
        env_file = ".env"


settings = Settings()
