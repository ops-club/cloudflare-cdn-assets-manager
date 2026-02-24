# CDN Asset Manager

A self-hosted image management platform built with FastAPI and Cloudflare R2. Upload images, get instant CDN URLs, manage collections, and monitor traffic. Metadata is stored as JSON on R2 by default, with an optional **Cloudflare D1** (SQLite) backend for SQL-based persistence.

## Features

- **Gallery** — browse, search, filter by collection/date/tags, copy CDN URLs
- **Upload** — drag & drop, multi-file, clipboard paste, auto-generates thumbnail + WebP
- **Dashboard** — Cloudflare zone analytics (requests, bandwidth, cache hit rate, top images, countries)
- **Admin** — R2 bucket scan, catalog reconstruction, missing format generation, audit log
- **Auth** — Google OAuth 2.0, JWT cookie, role-based access (viewer / collection admin / global admin / super-admin)
- **i18n** — French and English, switchable per-session

## Requirements

- Python 3.11+
- Docker (for production)
- Cloudflare R2 bucket with a custom CDN domain
- Google OAuth 2.0 credentials

---

## Local development

### 1. Clone and install

```bash
cd cloudflare/cdn-app
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` with your values (see [Environment variables](#environment-variables) below).

Minimum required for local dev:

```env
CDN_BASE_URL=http://localhost:8000          # or your R2 custom domain
R2_ENDPOINT_URL=https://<account_id>.r2.cloudflarestorage.com
R2_BUCKET_NAME=marketing-assets
R2_ACCESS_KEY_ID=your-key-id
R2_SECRET_ACCESS_KEY=your-secret-key
JWT_SECRET_KEY=any-long-random-string
APP_BASE_URL=http://localhost:8000
GOOGLE_CLIENT_ID=your-client-id
GOOGLE_CLIENT_SECRET=your-client-secret
```

### 3. Run

```bash
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000.

---

## Docker

```bash
# Build
docker build -t cdn-asset-manager .

# Run
docker run -p 8000:8000 --env-file .env cdn-asset-manager
```

Or with `make`:

```bash
make build
make run
```

---

## Kubernetes deployment

Manifests are in `k8s/`. Apply in order:

```bash
kubectl apply -f k8s/secret.yaml      # R2 keys, JWT secret, OAuth credentials
kubectl apply -f k8s/configmap.yaml   # Non-sensitive config
kubectl apply -f k8s/deployment.yaml
kubectl apply -f k8s/service.yaml
kubectl apply -f k8s/ingress.yaml
kubectl apply -f k8s/hpa.yaml
```

The app listens on port `8000`. The ingress should route `images.your-domain.com` → this service.

---

## Cloudflare configuration

### R2 bucket

1. Go to **Cloudflare dashboard → R2 → Create bucket** named `marketing-assets` (or your `R2_BUCKET_NAME`).

2. **Generate R2 API credentials**: R2 → Manage R2 API tokens → Create API token with **Object Read & Write** permission on this bucket. Save the Access Key ID and Secret Access Key.

3. **Add a custom domain**: bucket settings → Custom Domains → Connect Domain → `cdn.your-domain.com`. This makes all objects publicly accessible via that domain.

4. **CORS** (only needed if the app is on a different origin than the CDN):
   - Bucket settings → CORS Policy → add `https://images.your-domain.com`.

### WAF rule — protect `_private/` files

The catalog (`_private/metadata.json`) and audit log (`_private/audit.json`) are stored in R2 but must **never** be served via the public CDN.

**Security → WAF → Custom rules → Create rule:**

| Field | Value |
|---|---|
| Rule name | `Block _private/ path` |
| Field | URI Path |
| Operator | starts with |
| Value | `/_private/` |
| Action | **Block** |

This single rule covers both files and any future additions to the `_private/` prefix.

### Cache Rule — bypass cache for `_private/`

**Caching → Cache Rules → Create rule:**

| Field | Value |
|---|---|
| Condition | URI Path starts with `/_private/` |
| Cache status | **Bypass cache** |

Prevents Cloudflare from caching a 200 response before the WAF rule activates.

### Cloudflare Analytics (optional — enables the dashboard)

Required plan: **Free** for daily totals, **Pro or above** for per-URL breakdown and country stats.

1. **dash.cloudflare.com → My Profile → API Tokens → Create Token**.
2. Use template **"Zone Analytics"**, restrict scope to your CDN zone.
3. Copy the generated token to `CLOUDFLARE_API_TOKEN`.
4. From the zone's **Overview** tab: copy the Zone ID to `CLOUDFLARE_ZONE_ID`.
5. From the right sidebar of the dashboard: copy the Account ID to `CLOUDFLARE_ACCOUNT_ID`.

If these variables are not set, the dashboard page shows a "not configured" state — the rest of the app works normally.

### Cloudflare D1 (optional storage backend)

By default the app stores the image catalog and audit log as JSON files on R2 (`_private/metadata.json`, `_private/audit.json`). You can switch to **Cloudflare D1** (managed SQLite) for proper SQL queries, no in-memory polling, and better concurrency at scale.

#### 1. Create a D1 database

Via the dashboard: **Cloudflare → Workers & Pages → D1 → Create database**. Name it `cloudflare-cdn-asset-manager` (or anything you like).

Or with Wrangler:

```bash
wrangler d1 create cdn-asset-manager
```

Copy the **Database ID** from the output.

#### 2. Apply the schema

```bash
wrangler d1 execute cdn-asset-manager --file=sql/schema.sql
```

This creates the `images` and `audit_log` tables (idempotent — safe to run again).

#### 3. Configure the app

```env
STORAGE_BACKEND=d1
D1_DATABASE_ID=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
CLOUDFLARE_ACCOUNT_ID=your-account-id

# Dedicated D1 API token (recommended):
D1_API_TOKEN=your-d1-api-token        # needs D1:Edit permission
```

Create a dedicated API token at **dash.cloudflare.com → My Profile → API Tokens** with:

- **Account → D1 → Edit** (to read/write records)

If `D1_API_TOKEN` is not set, the app falls back to `CLOUDFLARE_API_TOKEN`.

#### 4. Restart the app

On startup the app calls `_init_schema()` which recreates any missing tables (the `CREATE TABLE IF NOT EXISTS` statements are idempotent), then operates normally against D1.

> **Note:** no automatic data migration from JSON to D1. D1 is intended for fresh installations.

---

### Google OAuth 2.0

1. **console.cloud.google.com → APIs & Services → Credentials → Create credentials → OAuth 2.0 Client ID**.
2. Application type: **Web application**.
3. Add authorized redirect URIs:
   - `https://images.your-domain.com/api/auth/callback` (production)
   - `http://localhost:8000/api/auth/callback` (local dev)
4. Copy Client ID → `GOOGLE_CLIENT_ID`, Client Secret → `GOOGLE_CLIENT_SECRET`.
5. Set `GOOGLE_ALLOWED_DOMAINS=your-domain.com` to restrict access to your company (leave empty to allow all Google accounts).

---

## Environment variables

| Variable | Default | Description |
|---|---|---|
| `CDN_BASE_URL` | — | Public CDN base URL (e.g. `https://cdn.your-domain.com`) |
| `R2_ENDPOINT_URL` | — | R2 S3-compatible endpoint |
| `R2_BUCKET_NAME` | `marketing-assets` | R2 bucket name |
| `R2_ACCESS_KEY_ID` | — | R2 access key **(secret)** |
| `R2_SECRET_ACCESS_KEY` | — | R2 secret key **(secret)** |
| `METADATA_KEY` | `_private/metadata.json` | R2 key for the image catalog |
| `AUDIT_KEY` | `_private/audit.json` | R2 key for the audit log |
| `MAX_FILE_SIZE_MB` | `10` | Maximum file size per upload |
| `THUMBNAIL_MAX_SIZE` | `300` | Thumbnail max dimension (px) |
| `JWT_SECRET_KEY` | — | JWT signing secret **(secret)** |
| `ALLOWED_ORIGINS` | `*` | Comma-separated CORS origins |
| `APP_NAME` | `CDN Asset Manager` | App name shown in the UI |
| `LOGO_PATH` | — | Path to a logo image (generates navbar logo + favicon at startup) |
| `APP_BASE_URL` | `http://localhost:8000` | Base URL used for OAuth redirect |
| `GOOGLE_CLIENT_ID` | — | Google OAuth client ID **(secret)** |
| `GOOGLE_CLIENT_SECRET` | — | Google OAuth client secret **(secret)** |
| `GOOGLE_ALLOWED_DOMAINS` | — | Comma-separated allowed email domains (empty = all Google accounts) |
| `ADMIN_EMAILS` | — | Comma-separated global admin emails (empty = all users are admins) |
| `COLLECTION_ADMINS` | — | `col1:email1,email2;col2:email3` — per-collection admins |
| `SUPER_ADMIN_EMAILS` | — | Comma-separated super-admin emails (empty = inherits from `ADMIN_EMAILS`) |
| `CLOUDFLARE_API_TOKEN` | — | Zone Analytics API token **(secret)** |
| `CLOUDFLARE_ZONE_ID` | — | Cloudflare zone ID for your CDN domain |
| `CLOUDFLARE_ACCOUNT_ID` | — | Cloudflare account ID |
| `STORAGE_BACKEND` | `json` | Storage backend: `json` (R2 JSON files) or `d1` (Cloudflare D1 SQLite) |
| `D1_DATABASE_ID` | — | D1 database UUID — required when `STORAGE_BACKEND=d1` |
| `D1_API_TOKEN` | — | Dedicated D1 API token **(secret)** — falls back to `CLOUDFLARE_API_TOKEN` |

---

## Access control

| Role | Config variable | Edit/Delete images | Dashboard | Admin & Audit |
|---|---|---|---|---|
| **Viewer** | *(all authenticated users)* | — | — | — |
| **Collection admin** | `COLLECTION_ADMINS` | Own collections | Filtered | — |
| **Global admin** | `ADMIN_EMAILS` | All | — | — |
| **Super-admin** | `SUPER_ADMIN_EMAILS` | All | Full | Yes |

**Defaults:**
- `ADMIN_EMAILS` empty → all authenticated users are admins.
- `SUPER_ADMIN_EMAILS` empty → global admins also have super-admin rights.

---

## Storage layout

```
marketing-assets/              ← R2 bucket
├── _private/
│   ├── metadata.json          ← image catalog (blocked from CDN)
│   └── audit.json             ← admin audit log (blocked from CDN)
└── images/
    └── 2026/02/
        ├── <uuid>.jpg         ← original
        ├── <uuid>_thumb.jpg   ← thumbnail (JPEG, max 300px)
        └── <uuid>.webp        ← WebP version
```

All files under `images/` are served publicly via the CDN. Files under `_private/` are blocked by the Cloudflare WAF rule.

---

## Migration from v2.2

If you have `metadata.json` and `audit.json` at the root of the bucket, move them before deploying v2.3:

```bash
# Using AWS CLI with R2 endpoint
export R2=https://<account_id>.r2.cloudflarestorage.com

aws s3 cp s3://marketing-assets/metadata.json \
          s3://marketing-assets/_private/metadata.json \
          --endpoint-url $R2

aws s3 cp s3://marketing-assets/audit.json \
          s3://marketing-assets/_private/audit.json \
          --endpoint-url $R2
```

Then delete the old root-level files.

---

## Tech stack

- **FastAPI** + **Uvicorn** — async Python web server
- **Jinja2** — server-side HTML templates
- **Vanilla JS** — no build step
- **Chart.js 4** — analytics charts (CDN)
- **boto3** — Cloudflare R2 (S3-compatible)
- **Pillow** — thumbnail and WebP generation
- **python-jose** — JWT (HS256)
- **httpx** — Google OAuth + Cloudflare GraphQL API
- **pydantic-settings** — environment-based configuration
- **slowapi** — rate limiting (20 uploads/min per IP)
