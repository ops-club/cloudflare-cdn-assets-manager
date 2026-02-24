-- CDN Asset Manager — Cloudflare D1 schema
-- Apply with:  wrangler d1 execute <DB_NAME> --file=sql/schema.sql

-- ── Images catalog ────────────────────────────────────────────────────────────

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
    tags              TEXT NOT NULL DEFAULT '[]',   -- JSON array, e.g. '["hero","summer"]'
    collection        TEXT,
    uploaded_at       TEXT NOT NULL,                -- ISO 8601 UTC
    uploaded_by       TEXT NOT NULL,
    deleted_at        TEXT                          -- NULL = active; set = soft-deleted
);

CREATE INDEX IF NOT EXISTS idx_images_collection  ON images(collection);
CREATE INDEX IF NOT EXISTS idx_images_uploaded_at ON images(uploaded_at);
CREATE INDEX IF NOT EXISTS idx_images_deleted_at  ON images(deleted_at);

-- ── Audit log ─────────────────────────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS audit_log (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      TEXT NOT NULL,      -- ISO 8601 UTC
    action  TEXT NOT NULL,      -- e.g. "upload", "soft_delete_image", "hard_delete"
    actor   TEXT NOT NULL,      -- username
    details TEXT NOT NULL DEFAULT '{}'  -- JSON object with action-specific fields
);

CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts);
