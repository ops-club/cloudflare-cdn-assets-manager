from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from app.config import settings
from app.i18n import get_translations
from app.routers.auth import get_current_user, is_global_admin, is_super_admin

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")
templates.env.globals["app_name"] = settings.app_name
templates.env.globals["has_logo"] = bool(settings.logo_path.strip())

SUPPORTED_LANGS = {"fr", "en"}
DEFAULT_LANG = "fr"


def get_lang(request: Request) -> str:
    lang = request.cookies.get("lang", DEFAULT_LANG)
    return lang if lang in SUPPORTED_LANGS else DEFAULT_LANG


def _ctx(request: Request, lang: str, **extra) -> dict:
    """Build the common template context."""
    return {"request": request, "lang": lang, "tr": get_translations(lang), **extra}


@router.post("/set-lang")
async def set_lang(request: Request):
    body = await request.json()
    lang = body.get("lang", DEFAULT_LANG)
    if lang not in SUPPORTED_LANGS:
        lang = DEFAULT_LANG
    response = JSONResponse({"lang": lang})
    response.set_cookie("lang", lang, max_age=60 * 60 * 24 * 365, samesite="lax")
    return response


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, error: str | None = None):
    lang = get_lang(request)
    return templates.TemplateResponse(
        "login.html",
        _ctx(request, lang, user=None, error=error),
    )


@router.get("/", response_class=HTMLResponse)
async def gallery_page(request: Request):
    lang = get_lang(request)
    try:
        user = await get_current_user(request)
    except Exception:
        return RedirectResponse("/login", status_code=302)
    return templates.TemplateResponse(
        "gallery.html",
        _ctx(request, lang, user=user),
    )


@router.get("/upload", response_class=HTMLResponse)
async def upload_page(request: Request):
    lang = get_lang(request)
    try:
        user = await get_current_user(request)
    except Exception:
        return RedirectResponse("/login", status_code=302)
    return templates.TemplateResponse(
        "upload.html",
        _ctx(request, lang, user=user),
    )


@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard_page(request: Request):
    lang = get_lang(request)
    try:
        user = await get_current_user(request)
    except Exception:
        return RedirectResponse("/login", status_code=302)
    if not is_global_admin(user.get("email", "")):
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(
        "dashboard.html",
        _ctx(request, lang, user=user),
    )


@router.get("/admin", response_class=HTMLResponse)
async def admin_page(request: Request):
    lang = get_lang(request)
    try:
        user = await get_current_user(request)
    except Exception:
        return RedirectResponse("/login", status_code=302)
    if not is_super_admin(user.get("email", "")):
        return RedirectResponse("/", status_code=302)
    return templates.TemplateResponse(
        "admin.html",
        _ctx(request, lang, user=user),
    )
