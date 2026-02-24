# Spécifications Projet — CDN Asset Manager

**Version :** 2.4
**Date :** 22 février 2026
**Statut :** Implémenté

---

## 1. Contexte et objectif

L'équipe marketing a besoin d'une interface simple et autonome pour uploader des images, les stocker dans un bucket Cloudflare R2, et obtenir immédiatement une URL CDN publique sur le domaine de l'entreprise. L'application est hébergée sur le cluster Kubernetes existant.

**Contraintes techniques :**
- Code intégralement en **Python**.
- **Une seule image Docker** qui sert à la fois le frontend (interface web) et le backend (API).
- **Backend de stockage configurable** : JSON sur R2 par défaut (sans dépendance externe), ou **Cloudflare D1** (SQLite managé) activé via `STORAGE_BACKEND=d1`.

---

## 2. Périmètre fonctionnel

### 2.1 Pages de l'interface

L'application comporte cinq pages, servies par le serveur Python via des templates Jinja2 :

**Page Galerie (`/`) — page par défaut**
- Affichage en grille des miniatures (thumbnails) de toutes les images uploadées.
- Chaque vignette affiche : la miniature, le nom original, la date d'upload, les tags, le badge collection (coloré de façon déterministe par hachage du nom).
- Clic sur une vignette → modal avec :
  1. **URLs CDN en haut** (Original, WebP, Thumbnail) — action principale
  2. Nom + bouton renommer *(admin uniquement)*
  3. Collection + bouton modifier *(admin uniquement)*
  4. Tags + bouton éditer *(admin uniquement)*
  5. Méta (date, taille, dimensions, uploader)
  6. Télécharger + Supprimer *(admin uniquement)*
- **Navigation clavier** entre images dans le modal (`←` / `→`), boutons Préc/Suiv dans le modal.
- Recherche par nom ou tags (avec debounce 350 ms).
- Filtrage par collection (select dynamique).
- Filtrage par date (date_from / date_to) avec contraintes mutuelles (min/max automatiques).
- Tri (plus récent, plus ancien, nom A→Z).
- **Indicateur visuel de filtres actifs** sur la barre de filtres.
- Pagination avec fenêtre de pages.
- **États vides différenciés** : galerie vierge vs filtres sans résultat.
- Boutons de modification/suppression — réservés au rôle **admin** (global ou collection).
- **Toasts** pour toutes les notifications (remplace les `alert()`).

**Page Upload (`/upload`)**
- Zone d'upload par drag & drop, sélecteur de fichier classique, et **collage depuis le presse-papier** (`Ctrl+V` / `Cmd+V`).
- Upload multiple simultané (jusqu'à 10 fichiers en parallèle).
- **Compteur de slots dynamique** dans le sous-titre (ex. « 7 emplacements disponibles »).
- Barre de progression par fichier (via XHR avec événement `progress`).
- Prévisualisation des images avant envoi avec bouton de retrait par fichier.
- Champ de saisie pour ajouter des **tags** à l'upload (séparés par des virgules).
- Champ de saisie pour une **collection** (optionnel, avec autocomplétion via `<datalist>` alimenté par `GET /api/collections`).
- Après upload réussi : affichage des URLs CDN (Original, WebP, Thumbnail) avec boutons « Copier », et **défilement automatique** vers les résultats. **Toast** de confirmation affiché.

**Page Dashboard (`/dashboard`) — super-admin et admins de collection**

Accès :
- **Super-admins** : voient toutes les métriques sans restriction.
- **Admins de collection** : voient les métriques globales de zone (requêtes totales, bande passante, cache hit rate) + le top images **filtré sur leurs collections uniquement** (les images hors de leurs collections sont masquées).
- Les admins globaux qui ne sont ni super-admin ni admin de collection n'ont **pas** accès au dashboard.

Fonctionnalités :
- Sélecteur de période : **7 / 30 / 90 jours**.
- **4 cartes de métriques** : requêtes totales, bande passante, cache hit rate, nombre de pays.
- **Graphique linéaire** (Chart.js) : trafic quotidien — deux séries (total vs. servi depuis cache).
- **Top 10 images** : tableau avec miniature, nom, collection, nombre de requêtes.
- **Trafic par pays** : liste avec barres de progression proportionnelles.
- Alimenté par la **Cloudflare Analytics GraphQL API** (`httpRequests1dGroups` + `httpRequestsAdaptiveGroups`).
- Si `CLOUDFLARE_API_TOKEN` ou `CLOUDFLARE_ZONE_ID` ne sont pas configurés, affiche un écran "non configuré" avec les instructions de setup.
- `httpRequestsAdaptiveGroups` requiert un plan **Pro ou supérieur** ; en cas d'échec, graceful fallback (sections top images et pays vides).

**Page Login (`/login`)**
- Bouton « Continuer avec Google » (Google OAuth 2.0).
- Affichage d'un message d'erreur si accès non autorisé, email non vérifié, ou erreur OAuth.

**Page Admin (`/admin`) — super-admin uniquement**

Deux sections :

*Section « Maintenance »* :
- Bouton **« Lancer le scan »** : interroge R2 + catalogue, retourne les statistiques et les incohérences.
- **Barre de stats** après scan : objets R2 total, entrées catalogue, formats manquants, reconstructibles, orphelins.
- **Section Formats manquants** : images du catalogue sans thumbnail ou WebP. Cases à cocher + bouton « Générer ».
- **Section Fichiers orphelins R2** : originaux présents dans R2 mais absents du catalogue. Cases à cocher + bouton « Reconstruire ».
- **Section Entrées catalogue orphelines** : entrées dont l'original R2 a disparu (lecture seule).

*Section « Journal d'audit »* :
- Tableau des 100 dernières actions (configurable jusqu'à 500) : horodatage, utilisateur, action, détails.
- Actions tracées : scan bucket, generate-formats, reconstruct (et upload, edit, delete via logger).
- Données persistées dans `_private/audit.json` sur R2.
- Bouton « Actualiser ».

### 2.2 Backend (API)

| Méthode | Endpoint | Description | Auth requise |
|---|---|---|---|
| `POST` | `/api/images` | Upload d'une ou plusieurs images (multipart/form-data) | Tout utilisateur |
| `GET` | `/api/images` | Liste paginée avec filtres (tags, collection, date, nom) | Tout utilisateur |
| `GET` | `/api/images/{id}` | Détail d'une image (métadonnées + URLs CDN) | Tout utilisateur |
| `PATCH` | `/api/images/{id}` | Mise à jour (tags, nom, collection) | Admin (global ou collection) |
| `DELETE` | `/api/images/{id}` | Suppression sur R2 + dans le catalogue | Admin (global ou collection) |
| `GET` | `/api/collections` | Liste des collections (pour autocomplétion) | Tout utilisateur |
| `GET` | `/api/auth/google` | Initie le flux Google OAuth | — |
| `GET` | `/api/auth/callback` | Callback Google OAuth → JWT + cookie httponly | — |
| `POST` | `/api/auth/logout` | Suppression du cookie JWT | — |
| `GET` | `/api/analytics` | Métriques Cloudflare zone (`?days=7\|30\|90`) | Super-admin ou admin de collection |
| `GET` | `/api/admin/scan` | Scan R2 vs catalogue : incohérences et statistiques | Super-admin |
| `POST` | `/api/admin/generate-formats` | Génère thumbnails/WebP manquants pour une liste d'IDs | Super-admin |
| `POST` | `/api/admin/reconstruct` | Crée des entrées catalogue pour des UUIDs R2 orphelins | Super-admin |
| `GET` | `/api/admin/audit` | Journal d'audit des actions (`?limit=100`) | Super-admin |
| `GET` | `/api/admin/deleted` | Liste des images soft-deletées | Super-admin |
| `POST` | `/api/admin/hard-delete` | Purge R2 et/ou suppression définitive du catalogue | Super-admin |
| `GET` | `/health` | Healthcheck | — |

Comportement du backend à l'upload :
1. Valide le fichier (type MIME, taille).
2. Génère un UUID v4 comme identifiant.
3. Génère un **thumbnail** via Pillow (JPEG, qualité 85, max 300 px).
4. Génère une version **WebP** via Pillow (qualité 85).
5. Upload l'image originale, le thumbnail et la version WebP vers R2.
6. Met à jour `_private/metadata.json` sur R2.
7. Retourne les URLs CDN publiques (original, thumbnail, WebP).

**Types MIME acceptés :** `image/jpeg`, `image/png`, `image/gif`, `image/webp`.

### 2.3 Stockage

#### Backend JSON (défaut — `STORAGE_BACKEND=json`)

```
marketing-assets/
├── _private/
│   ├── metadata.json           # Catalogue des métadonnées (protégé CDN)
│   └── audit.json              # Journal d'audit (500 dernières entrées, protégé CDN)
└── images/
    └── 2026/02/
        ├── <uuid>.jpg          # Image originale
        ├── <uuid>_thumb.jpg    # Thumbnail
        └── <uuid>.webp         # Version WebP
```

Les fichiers `_private/` sont bloqués par une règle WAF Cloudflare et bypassent le cache.

#### Backend D1 (`STORAGE_BACKEND=d1`)

Les métadonnées et le journal d'audit sont stockés dans une base **Cloudflare D1** (SQLite managé) plutôt que dans des fichiers JSON sur R2. Les images elles-mêmes restent toujours sur R2.

**Schéma SQL** (`sql/schema.sql`) :

| Table | Rôle |
|---|---|
| `images` | Catalogue des images (1 ligne = 1 image, soft-delete via `deleted_at`) |
| `audit_log` | Journal d'audit (append-only, `id` AUTOINCREMENT) |

**Variables d'environnement requises pour D1 :**

| Variable | Description |
|---|---|
| `STORAGE_BACKEND` | `d1` pour activer ce backend |
| `D1_DATABASE_ID` | UUID de la base D1 (depuis le dashboard Cloudflare) |
| `CLOUDFLARE_ACCOUNT_ID` | ID du compte Cloudflare |
| `D1_API_TOKEN` | Token API dédié avec permission **D1 : Edit** (fallback sur `CLOUDFLARE_API_TOKEN`) |

**Initialisation :** au démarrage, l'application appelle `CREATE TABLE IF NOT EXISTS` pour créer les tables si elles n'existent pas. La commande wrangler pour appliquer le schéma manuellement :

```bash
wrangler d1 execute <DB_NAME> --file=sql/schema.sql
```

> **Aucune migration automatique** depuis le backend JSON. D1 est destiné aux nouvelles installations.

- Domaine CDN : `cdn.example.com`.
- `Cache-Control: public, max-age=31536000, immutable` (images uniquement).
- **Règle Cloudflare WAF** : bloquer tout accès à `/_private/*` via le CDN (voir §9).

### 2.4 Stockage des métadonnées — JSON sur R2

**Gestion de la concurrence :** `asyncio.Lock` + retry (3 tentatives). Adapté jusqu'à quelques milliers d'images.

Schéma d'une entrée dans `metadata.json` :

```json
{
  "images": [
    {
      "id": "uuid-v4",
      "original_name": "banner.jpg",
      "r2_key": "images/2026/02/<uuid>.jpg",
      "thumbnail_key": "images/2026/02/<uuid>_thumb.jpg",
      "webp_key": "images/2026/02/<uuid>.webp",
      "cdn_url": "https://cdn.example.com/images/2026/02/<uuid>.jpg",
      "thumbnail_cdn_url": "https://cdn.example.com/images/2026/02/<uuid>_thumb.jpg",
      "webp_cdn_url": "https://cdn.example.com/images/2026/02/<uuid>.webp",
      "size_bytes": 204800,
      "width": 1920,
      "height": 1080,
      "mime_type": "image/jpeg",
      "tags": ["campaign", "hero"],
      "collection": "marketing",
      "uploaded_at": "2026-02-21T14:32:00Z",
      "uploaded_by": "Alice"
    }
  ]
}
```

### 2.5 Audit log — JSON sur R2

Le fichier `_private/audit.json` contient les 500 dernières entrées (ring buffer, tableau JSON plat) :

```json
[
  {
    "ts": "2026-02-21T14:32:00Z",
    "action": "scan_bucket",
    "user": "Alice",
    "r2_total": 142,
    "catalog_total": 140,
    "missing_formats": 2
  },
  {
    "ts": "2026-02-21T14:35:00Z",
    "action": "generate_formats",
    "user": "Alice",
    "image_id": "uuid...",
    "name": "banner.jpg",
    "generated": "thumbnail,webp"
  }
]
```

**Actions tracées :**

| Action | Déclencheur |
|---|---|
| `scan_bucket` | `GET /api/admin/scan` |
| `generate_formats` | `POST /api/admin/generate-formats` |
| `reconstruct` | `POST /api/admin/reconstruct` |

Géré par `app/services/audit.py` avec son propre `asyncio.Lock`. La clé R2 est configurable via `AUDIT_KEY` (défaut : `_private/audit.json`).

### 2.6 Authentification et autorisation

#### Authentification

- JWT stocké dans un cookie `httponly` / `samesite=lax` (durée 8 h).
- Login via **Google OAuth 2.0** (Authorization Code flow).
- Contrôle d'accès par domaine email (`GOOGLE_ALLOWED_DOMAINS`).

#### Modèle de rôles

| Rôle | Variable de config | Modifier / Supprimer | Dashboard | Admin + Audit |
|---|---|---|---|---|
| **Viewer** | *(tout utilisateur authentifié)* | ❌ | ❌ | ❌ |
| **Admin collection** | `COLLECTION_ADMINS` | ✅ (sa collection) | ✅ (filtré) | ❌ |
| **Admin global** | `ADMIN_EMAILS` | ✅ (toutes) | ❌ | ❌ |
| **Super-admin** | `SUPER_ADMIN_EMAILS` | ✅ (toutes) | ✅ (tout) | ✅ |

**Comportements par défaut :**
- `ADMIN_EMAILS` vide → tous les utilisateurs ont les droits admin.
- `SUPER_ADMIN_EMAILS` vide → les admins globaux ont aussi les droits super-admin.

**Accès au dashboard :** un utilisateur a accès si `is_super_admin(email) OR len(get_collection_admin_for(email)) > 0`.

#### Filtrage analytics pour les admins de collection

Lorsqu'un admin de collection (non super-admin) interroge `GET /api/analytics` :
- Les métriques globales de zone (requêtes, bande passante, cache hit rate) sont affichées sans filtre.
- `top_paths` est filtré en post-traitement Python : seules les images dont la collection est dans `user.collection_admin_for` sont conservées.
- `countries` est affiché sans filtre (métriques de zone).

#### Résolution des permissions

```python
def can_admin_image(user: dict, collection: str | None) -> bool:
    email = user.get("email", "")
    if is_global_admin(email): return True
    if collection: return collection in get_collection_admin_for(email)
    return False

def can_view_dashboard(user: dict) -> bool:
    email = user.get("email", "")
    return is_super_admin(email) or len(get_collection_admin_for(email)) > 0

def is_super_admin(email: str) -> bool:
    supers = [e.strip().lower() for e in settings.super_admin_emails.split(",") if e.strip()]
    if not supers: return is_global_admin(email)
    return email.lower() in supers
```

### 2.7 Internationalisation (i18n)

Français (défaut) et anglais, avec switch de langue persistant (cookie `lang`, 1 an).

| Couche | Fichier | Technologie |
|---|---|---|
| Strings des templates Jinja2 | `app/i18n/fr.toml`, `app/i18n/en.toml` | Python `tomllib` (stdlib 3.11+) |
| Strings dynamiques JS | `app/static/js/translations.js` | Objet JS avec `t('key', count)` |

**Sections TOML :** `[nav]`, `[login]`, `[gallery]`, `[upload]`, `[dashboard]`, `[admin]`

### 2.8 Logo et favicon

- `LOGO_PATH` : chemin local vers l'image source du logo.
- Pillow génère au démarrage : `app/static/img/logo.png` (hauteur 40 px) + `app/static/favicon.png` (32×32 px).

---

## 3. Architecture technique

```
┌──────────────────────────────────────────────────────────┐
│                      Utilisateur                         │
└────────────────────────┬─────────────────────────────────┘
                         │ HTTPS
                         ▼
             Ingress K8s — images.example.com
                         │
                         ▼
┌──────────────────────────────────────────────────────────┐
│  FastAPI + Uvicorn (:8000)                               │
│  ├── GET  /              → Page Galerie                  │
│  ├── GET  /upload        → Page Upload                   │
│  ├── GET  /login         → Page Login                    │
│  ├── GET  /dashboard     → Dashboard (super/col-admin)   │
│  ├── GET  /admin         → Admin (super-admin)           │
│  ├── GET  /api/auth/*    → OAuth, JWT                    │
│  ├── POST /api/images    → Upload → R2                   │
│  ├── GET  /api/images    → Liste (JSON R2)               │
│  ├── PATCH/DELETE        → CRUD + metadata.json          │
│  ├── GET  /api/analytics → CF GraphQL                    │
│  ├── GET  /api/admin/scan        → R2 vs catalog         │
│  ├── POST /api/admin/generate-formats                    │
│  ├── POST /api/admin/reconstruct                         │
│  └── GET  /api/admin/audit       → audit.json R2        │
│                                                          │
│  En mémoire (chargé au démarrage) :                      │
│  _private/metadata.json  ←──→  R2                        │
│  _private/audit.json     ←──→  R2  (lazy + Lock)         │
└──────────────────────────────────────────────────────────┘
         │                              │
         │ S3-compatible API (HTTPS)    │ Cloudflare Analytics GraphQL
         ▼                              ▼
  Cloudflare R2 Bucket          api.cloudflare.com
  cdn.example.com                (httpRequests1dGroups +
                                 httpRequestsAdaptiveGroups)
```

### Structure du projet

```
cdn-app/
├── app/
│   ├── main.py              # FastAPI, CORS, security headers, lifespan
│   ├── config.py            # Settings pydantic-settings
│   ├── schemas.py           # Schémas Pydantic
│   ├── i18n.py              # Chargeur TOML avec @lru_cache
│   ├── i18n/
│   │   ├── fr.toml          # nav, login, gallery, upload, dashboard, admin
│   │   └── en.toml
│   ├── routers/
│   │   ├── pages.py         # /, /upload, /login, /dashboard, /admin
│   │   ├── images.py        # CRUD /api/images + /api/collections
│   │   ├── analytics.py     # GET /api/analytics
│   │   ├── admin.py         # scan, generate-formats, reconstruct, audit
│   │   └── auth.py          # OAuth, JWT, helpers de permission
│   ├── services/
│   │   ├── r2.py            # upload/delete/get/list vers R2
│   │   ├── catalog.py       # metadata.json : load, save, search, Lock
│   │   ├── audit.py         # audit.json : append, load, ring buffer 500
│   │   ├── processing.py    # thumbnails + WebP (Pillow)
│   │   └── cloudflare_analytics.py  # GraphQL + asyncio.gather
│   ├── templates/
│   │   ├── base.html        # navbar, i18n switch, toasts
│   │   ├── upload.html
│   │   ├── gallery.html
│   │   ├── login.html
│   │   ├── dashboard.html   # Chart.js, stats, top images filtrés, pays
│   │   └── admin.html       # Scan R2 + Journal d'audit
│   └── static/
│       ├── css/style.css
│       └── js/
│           ├── upload.js
│           ├── gallery.js
│           ├── translations.js
│           ├── dashboard.js     # Chart.js, fetch /api/analytics
│           └── admin.js         # Scan, generate, reconstruct, audit log
├── requirements.txt
├── Dockerfile
├── Makefile
├── .env.example
└── k8s/
    ├── deployment.yaml
    ├── service.yaml
    ├── ingress.yaml
    ├── configmap.yaml
    ├── secret.yaml
    └── hpa.yaml
```

---

## 4. Stack technologique

| Composant | Technologie | Justification |
|---|---|---|
| Framework web | **FastAPI** | Async natif, validation Pydantic |
| Serveur ASGI | **Uvicorn** | Production-ready |
| Templates | **Jinja2** | Rendu côté serveur |
| Frontend JS | **Vanilla JS** | Léger, pas de build step |
| Charts | **Chart.js 4** (CDN) | Dashboard analytics |
| Fonts | **Geist + Geist Mono** (Google Fonts) | |
| Client R2 | **boto3** | R2 S3-compatible |
| Traitement images | **Pillow** | Thumbnails, WebP, dimensions |
| Métadonnées | **JSON sur R2** | Zéro dépendance DB |
| Auth | **python-jose** + **httpx** | JWT HS256, Google OAuth 2.0 |
| i18n serveur | **tomllib** (stdlib 3.11+) | TOML natif, zéro dépendance |
| Rate limiting | **slowapi** | 20 uploads/min par IP |
| Conteneurisation | **Docker multi-stage** | `python:3.12-slim` |

---

## 5. Configuration

### Variables d'environnement

| Variable | Défaut | Description |
|---|---|---|
| `CDN_BASE_URL` | — | Base URL du CDN public (ex: `https://cdn.example.com`) |
| `R2_ENDPOINT_URL` | — | Endpoint S3-compatible R2 |
| `R2_BUCKET_NAME` | `marketing-assets` | Nom du bucket R2 |
| `R2_ACCESS_KEY_ID` | — | Clé d'accès R2 *(secret)* |
| `R2_SECRET_ACCESS_KEY` | — | Clé secrète R2 *(secret)* |
| `METADATA_KEY` | `_private/metadata.json` | Clé R2 du catalogue (sous `_private/`) |
| `AUDIT_KEY` | `_private/audit.json` | Clé R2 du journal d'audit (sous `_private/`) |
| `MAX_FILE_SIZE_MB` | `10` | Taille max par fichier |
| `THUMBNAIL_MAX_SIZE` | `300` | Dimension max des miniatures (px) |
| `JWT_SECRET_KEY` | — | Clé secrète JWT *(secret)* |
| `ALLOWED_ORIGINS` | `*` | Origines CORS autorisées (CSV) |
| `APP_NAME` | `CDN Asset Manager` | Nom affiché dans l'interface |
| `LOGO_PATH` | — | Chemin vers l'image source du logo |
| `APP_BASE_URL` | `http://localhost:8000` | URL de base (callback OAuth) |
| `GOOGLE_CLIENT_ID` | — | Client ID Google OAuth *(secret)* |
| `GOOGLE_CLIENT_SECRET` | — | Client Secret Google OAuth *(secret)* |
| `GOOGLE_ALLOWED_DOMAINS` | — | Domaines autorisés (vide = tous les comptes Google) |
| `ADMIN_EMAILS` | — | Admins globaux CSV (vide = tous les utilisateurs) |
| `COLLECTION_ADMINS` | — | `collection:email1,email2;collection2:email3` |
| `SUPER_ADMIN_EMAILS` | — | Super-admins CSV (vide = hérite de `ADMIN_EMAILS`) |
| `CLOUDFLARE_API_TOKEN` | — | Token Zone Analytics Read *(secret)* |
| `CLOUDFLARE_ZONE_ID` | — | Zone ID de `cdn.example.com` |
| `CLOUDFLARE_ACCOUNT_ID` | — | Account ID Cloudflare |
| `STORAGE_BACKEND` | `json` | Backend de stockage : `json` (R2) ou `d1` (Cloudflare D1) |
| `D1_DATABASE_ID` | — | UUID de la base D1 — requis si `STORAGE_BACKEND=d1` |
| `D1_API_TOKEN` | — | Token API D1 dédié *(secret)* — fallback sur `CLOUDFLARE_API_TOKEN` |

---

## 6. Dockerfile

*(inchangé — voir version 2.0)*

---

## 7. Makefile

*(inchangé — voir version 2.0)*

---

## 8. Manifestes Kubernetes

### 8.1 Ressources à déployer

**ConfigMap** : `CDN_BASE_URL`, `R2_ENDPOINT_URL`, `R2_BUCKET_NAME`, `METADATA_KEY`, `AUDIT_KEY`, `MAX_FILE_SIZE_MB`, `THUMBNAIL_MAX_SIZE`, `APP_NAME`, `APP_BASE_URL`, `GOOGLE_ALLOWED_DOMAINS`, `ADMIN_EMAILS`, `COLLECTION_ADMINS`, `SUPER_ADMIN_EMAILS`, `CLOUDFLARE_ZONE_ID`, `CLOUDFLARE_ACCOUNT_ID`

**Secret** : `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `JWT_SECRET_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `CLOUDFLARE_API_TOKEN`

### 8.2 Ressources recommandées

| Pod | CPU request | CPU limit | RAM request | RAM limit |
|---|---|---|---|---|
| cdn-asset-manager | 200m | 500m | 256Mi | 512Mi |

---

## 9. Configuration Cloudflare

### 9.1 Bucket R2

1. Créer un bucket R2 nommé `marketing-assets`.
2. Générer une paire de clés R2 avec permissions lecture/écriture.
3. Configurer le domaine personnalisé `cdn.example.com`.
4. Configurer les règles CORS pour autoriser `images.example.com`.
5. Activer le « public access » via le custom domain.

### 9.2 Règle WAF — protection `_private/`

Les fichiers `_private/metadata.json` et `_private/audit.json` ne doivent **jamais** être servis via le CDN public.

**Security → WAF → Custom rules → Create rule :**

| Champ | Valeur |
|---|---|
| Name | `Block _private/ path` |
| Field | URI Path |
| Operator | starts with |
| Value | `/_private/` |
| Action | **Block** |

Une seule règle protège tous les fichiers sous ce préfixe.

### 9.3 Cache Rule — exclusion des fichiers privés

**Caching → Cache Rules → Create rule :**

| Champ | Valeur |
|---|---|
| Condition | URI Path starts with `/_private/` |
| Cache status | **Bypass cache** |

Évite que Cloudflare mette en cache un éventuel 200 avant l'activation de la règle WAF.

### 9.4 Cloudflare Analytics (dashboard)

1. **dash.cloudflare.com → My Profile → API Tokens → Create Token**.
2. Template **« Zone Analytics »**, restreint à la zone `cdn.example.com`.
3. `CLOUDFLARE_API_TOKEN` ← token généré.
4. `CLOUDFLARE_ZONE_ID` ← Zone ID (onglet Overview de la zone).
5. `CLOUDFLARE_ACCOUNT_ID` ← Account ID (sidebar droite).

**Datasets GraphQL :**

| Dataset | Plan requis | Usage |
|---|---|---|
| `httpRequests1dGroups` | Tous plans | Trafic quotidien (requêtes, bande passante, cache hit rate) |
| `httpRequestsAdaptiveGroups` | Pro et supérieur | Top images par chemin, trafic par pays |

Les deux requêtes sont exécutées en parallèle (`asyncio.gather`). `httpRequestsAdaptiveGroups` dégrade gracieusement si indisponible.

### 9.5 Google OAuth 2.0

1. **console.cloud.google.com → APIs & Services → Credentials → Create OAuth 2.0 Client ID**.
2. Type : **Web application**.
3. Authorized redirect URIs : `https://images.example.com/api/auth/callback` (+ `http://localhost:8000/api/auth/callback` pour le dev).
4. `GOOGLE_CLIENT_ID` et `GOOGLE_CLIENT_SECRET` ← valeurs générées.
5. `GOOGLE_ALLOWED_DOMAINS=example.com` pour restreindre au domaine de l'entreprise.

---

## 10. Sécurité

- HTTPS obligatoire.
- Validation stricte MIME + taille côté serveur.
- Rate limiting upload (20/min par IP via `slowapi`).
- JWT en cookie `httponly` + `samesite=lax`.
- **Permissions calculées à chaque requête** depuis la config (pas depuis le JWT).
- Logs d'audit structurés persistés sur R2 — visibles uniquement par les super-admins.
- `CLOUDFLARE_API_TOKEN` stocké en Secret K8s.
- Fichiers `_private/*.json` inaccessibles via CDN (règle WAF Cloudflare).
- Headers de sécurité HTTP : `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`.

---

## 11. Workflows utilisateur

### Viewer
1. Se connecte via Google OAuth → Page Galerie.
2. Parcourt, filtre, copie URLs CDN, télécharge.
3. Uploade ses images avec tags et collection.

### Admin collection
- Mêmes droits + renommer / re-tagger / supprimer les images de **ses collections**.
- Accès au **Dashboard** filtré sur ses collections.

### Admin global (non super-admin)
- Droits complets sur toutes les images.
- **Pas d'accès** au Dashboard ni à la page Admin.

### Super-admin
- Droits admin global + Dashboard (toutes collections) + page Admin (scan, reconstruct, journal d'audit).

---

## 12. Endpoints API — Détail

### GET /api/analytics

```
Query: ?days=7|30|90  (défaut: 30)
Auth: is_super_admin(email) OR len(collection_admin_for) > 0

→ 200 OK
{
  "days": 30,
  "daily": [{ "date", "requests", "bytes", "cached_requests", "cached_bytes" }],
  "top_paths": [{ "path", "requests", "name"?, "collection"?, "thumbnail_cdn_url"? }],
  "countries": [{ "country", "requests" }],
  "summary": { "total_requests", "cached_requests", "total_bytes", "cache_hit_rate" }
}
→ 503 — CLOUDFLARE_API_TOKEN ou CLOUDFLARE_ZONE_ID non configuré
```

### GET /api/admin/audit

```
Auth: super-admin
Query: ?limit=100  (max 500)

→ 200 OK
{
  "total": 247,
  "entries": [
    { "ts": "2026-02-21T14:32:00Z", "action": "scan_bucket", "user": "Alice", ... }
  ]
}
```

---

## 13. Livrables

| Livrable | Statut |
|---|---|
| Code source Python (app/) | ✅ Implémenté |
| Templates Jinja2 (login, upload, gallery, dashboard, admin) | ✅ Implémenté |
| Fichiers de traduction TOML (fr.toml, en.toml) | ✅ Implémenté |
| CSS + JS vanilla (upload, gallery, translations, dashboard, admin) | ✅ Implémenté |
| Gestion des droits (4 niveaux) | ✅ Implémenté |
| Dashboard analytics Cloudflare (filtré par collection) | ✅ Implémenté |
| Page Admin super-admin (scan R2, reconstruct, generate formats) | ✅ Implémenté |
| Journal d'audit (persisté R2, visible dans page Admin) | ✅ Implémenté |
| Protection `_private/` (WAF Cloudflare + préfixe R2) | ✅ Implémenté |
| Dockerfile multi-stage | ✅ Implémenté |
| Makefile | ✅ Implémenté |
| Manifestes K8s | ✅ Implémenté |
| `.env.example` documenté | ✅ Implémenté |
| README de setup | ✅ Implémenté |

---

## 14. Notes d'implémentation

### `ALLOWED_ORIGINS` — type `str`

pydantic-settings v2 appelle `json.loads()` sur les champs `List`. Déclarer en `str` + property `allowed_origins_list`. Même principe pour `admin_emails`, `collection_admins`, `super_admin_emails`.

### `tomllib` — mode binaire

```python
with open(path, "rb") as f:
    data = tomllib.load(f)
```
Pour Python < 3.11 : `pip install tomli`.

### `crypto.randomUUID()` — fallback HTTP

```js
function randomId() {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) return crypto.randomUUID();
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c => {
    const r = Math.random() * 16 | 0;
    return (c === 'x' ? r : (r & 0x3 | 0x8)).toString(16);
  });
}
```

### Scan R2 — classification par UUID regex

```python
_UUID_RE = re.compile(
    r"([0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})",
    re.IGNORECASE,
)
```
Suffixe `_thumb` → thumbnail. Extension `.webp` → WebP généré. Autres → original.
Le scan ignore `_private/metadata.json` et `_private/audit.json`.

### Cloudflare Analytics — parallélisation et fallback

```python
daily_r, adaptive_r = await asyncio.gather(
    _gql(client, _DAILY_QUERY, {...}),
    _gql(client, _ADAPTIVE_QUERY, {...}),
    return_exceptions=True,
)
```
`return_exceptions=True` → l'échec de l'une n'annule pas l'autre.

### Audit log — ring buffer R2

Le service `audit.py` maintient `_private/audit.json` sur R2 (tableau JSON plat, max 500 entrées). Chaque écriture :
1. Lit les entrées existantes (ou `[]` si première fois).
2. Ajoute la nouvelle entrée.
3. Tronque à 500 entrées.
4. Persiste sur R2 via `put_metadata`.
5. Protégé par `asyncio.Lock`.

### Migration depuis v2.2

Si tu avais `metadata.json` et `audit.json` à la racine du bucket, copie-les vers `_private/` avant de redéployer :

```bash
# Via AWS CLI compatible R2
aws s3 cp s3://marketing-assets/metadata.json \
          s3://marketing-assets/_private/metadata.json \
          --endpoint-url https://<account_id>.r2.cloudflarestorage.com

aws s3 cp s3://marketing-assets/audit.json \
          s3://marketing-assets/_private/audit.json \
          --endpoint-url https://<account_id>.r2.cloudflarestorage.com
```

---

## 15. Dépendances Python (requirements.txt)

```
fastapi>=0.110
uvicorn[standard]>=0.29
jinja2>=3.1
python-multipart>=0.0.9
boto3>=1.34
Pillow>=10.2
python-jose[cryptography]>=3.3
httpx>=0.27
pydantic-settings>=2.1
slowapi>=0.1
```

> `tomllib` est stdlib Python 3.11+. Pour Python < 3.11, ajouter `tomli>=2.0`.
