import logging
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from app.config import settings
from app.utils import get_real_ip
from app.routers import pages, images, auth, admin, analytics
from app.services.store import catalog

logging.basicConfig(
    level=logging.INFO,
    format='{"time": "%(asctime)s", "level": "%(levelname)s", "logger": "%(name)s", "message": "%(message)s"}',
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger(__name__)


limiter = Limiter(key_func=get_real_ip)


STATIC_IMG_DIR = Path("app/static/img")
LOGO_OUT = STATIC_IMG_DIR / "logo.png"
FAVICON_OUT = Path("app/static/favicon.png")
LOGO_HEIGHT = 40


def _generate_logo_assets():
    logo_path = settings.logo_path.strip()
    if not logo_path:
        return
    src = Path(logo_path)
    if not src.exists():
        logger.warning("LOGO_PATH %s not found, skipping logo generation", logo_path)
        return
    try:
        from PIL import Image
        STATIC_IMG_DIR.mkdir(parents=True, exist_ok=True)
        with Image.open(src) as img:
            img = img.convert("RGBA")
            # Navbar logo: fixed height, proportional width
            ratio = LOGO_HEIGHT / img.height
            logo_size = (max(1, int(img.width * ratio)), LOGO_HEIGHT)
            img.resize(logo_size, Image.LANCZOS).save(LOGO_OUT, format="PNG")
            # Favicon: 32x32 PNG (more reliable than ICO with Pillow)
            img.resize((32, 32), Image.LANCZOS).save(FAVICON_OUT, format="PNG")
        logger.info("Logo assets generated: %s, %s", LOGO_OUT, FAVICON_OUT)
    except Exception:
        logger.exception("Failed to generate logo assets from %s", logo_path)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _generate_logo_assets()
    if settings.storage_backend == "d1":
        await catalog._init_schema()
        logger.info("D1 schema initialized at startup")
    else:
        await catalog._load()
        logger.info("Metadata catalog loaded at startup")
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    # Auto-provision CSRF cookie for authenticated sessions that pre-date the CSRF feature
    if request.cookies.get("access_token") and not request.cookies.get("csrf_token"):
        response.set_cookie("csrf_token", secrets.token_hex(32), httponly=False, samesite="lax")
    return response


app.mount("/static", StaticFiles(directory="app/static"), name="static")

app.include_router(auth.router)
app.include_router(images.router)
app.include_router(admin.router)
app.include_router(analytics.router)
app.include_router(pages.router)


@app.get("/health")
async def health():
    return {"status": "ok"}
