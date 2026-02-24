import logging
import secrets
from datetime import datetime, timedelta
from typing import Optional
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Cookie, Header, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from jose import JWTError, jwt

from app.config import settings
from app.services.store import audit

router = APIRouter()
logger = logging.getLogger(__name__)

JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 8  # 8 hours

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


def create_access_token(data: dict) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode["exp"] = expire
    return jwt.encode(to_encode, settings.jwt_secret_key, algorithm=JWT_ALGORITHM)


async def get_current_user(request: Request) -> dict:
    """Extract user from JWT cookie or Authorization header."""
    token = request.cookies.get("access_token")
    if not token:
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:]
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[JWT_ALGORITHM])
        username: str = payload.get("sub")
        if not username:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)
        email = payload.get("email", "")
        return {
            "username": username,
            "email": email,
            "role": "admin" if is_global_admin(email) else "viewer",
            "is_global_admin": is_global_admin(email),
            "is_super_admin": is_super_admin(email),
            "collection_admin_for": get_collection_admin_for(email),
        }
    except JWTError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")


def _is_allowed(email: str) -> bool:
    allowed_domains = [d.strip() for d in settings.google_allowed_domains.split(",") if d.strip()]
    # No restriction configured → allow all Google users
    if not allowed_domains:
        return True
    domain = email.split("@")[-1] if "@" in email else ""
    return domain in allowed_domains


def is_global_admin(email: str) -> bool:
    """Return True if the email is a configured global admin.
    If admin_emails is not configured, all authenticated users are admins (default)."""
    admins = [e.strip().lower() for e in settings.admin_emails.split(",") if e.strip()]
    if not admins:
        return True  # No restriction configured → everyone is admin
    return email.lower() in admins


def is_super_admin(email: str) -> bool:
    """Return True if the email has super-admin privileges (catalog rebuild, format generation).
    Falls back to admin_emails if super_admin_emails is not configured."""
    supers = [e.strip().lower() for e in settings.super_admin_emails.split(",") if e.strip()]
    if not supers:
        return is_global_admin(email)  # Fall back to global admin list
    return email.lower() in supers


def get_collection_admin_for(email: str) -> list[str]:
    """Return list of collection names this email can administer."""
    result = []
    for entry in settings.collection_admins.split(";"):
        entry = entry.strip()
        if ":" not in entry:
            continue
        col, emails_str = entry.split(":", 1)
        col = col.strip()
        email_list = [e.strip().lower() for e in emails_str.split(",") if e.strip()]
        if col and email.lower() in email_list:
            result.append(col)
    return result


def can_admin_image(user: dict, collection: str | None) -> bool:
    """Return True if the user can edit or delete an image in the given collection."""
    email = user.get("email", "")
    if is_global_admin(email):
        return True
    if collection:
        return collection in get_collection_admin_for(email)
    return False


async def verify_csrf(
    x_csrf_token: Optional[str] = Header(None, alias="X-CSRF-Token"),
    csrf_token: Optional[str] = Cookie(None),
) -> None:
    """Double-submit cookie CSRF check. Applied to all state-mutating endpoints."""
    if not csrf_token or not x_csrf_token:
        raise HTTPException(status_code=403, detail="CSRF token missing")
    if not secrets.compare_digest(csrf_token, x_csrf_token):
        raise HTTPException(status_code=403, detail="CSRF token invalid")


@router.get("/api/auth/google")
async def google_login():
    state = secrets.token_urlsafe(32)
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": f"{settings.app_base_url}/api/auth/callback",
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
    }
    resp = RedirectResponse(f"{GOOGLE_AUTH_URL}?{urlencode(params)}", status_code=302)
    resp.set_cookie("oauth_state", state, httponly=True, samesite="lax", max_age=600)
    return resp


@router.get("/api/auth/callback")
async def google_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    if error:
        logger.warning("Google OAuth error: %s", error)
        return RedirectResponse("/login?error=oauth", status_code=302)

    stored_state = request.cookies.get("oauth_state")
    if not stored_state or stored_state != state:
        raise HTTPException(status_code=400, detail="Invalid OAuth state")

    async with httpx.AsyncClient() as client:
        token_resp = await client.post(GOOGLE_TOKEN_URL, data={
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": f"{settings.app_base_url}/api/auth/callback",
            "grant_type": "authorization_code",
        })
        if token_resp.status_code != 200:
            logger.error("Token exchange failed: %s", token_resp.text)
            return RedirectResponse("/login?error=oauth", status_code=302)

        tokens = token_resp.json()
        userinfo_resp = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )
        if userinfo_resp.status_code != 200:
            return RedirectResponse("/login?error=oauth", status_code=302)
        userinfo = userinfo_resp.json()

    email: str = userinfo.get("email", "")
    name: str = userinfo.get("name", email)

    if not email or not userinfo.get("email_verified"):
        return RedirectResponse("/login?error=unverified", status_code=302)

    if not _is_allowed(email):
        logger.warning("AUDIT: unauthorized Google login attempt email=%s", email)
        return RedirectResponse("/login?error=unauthorized", status_code=302)

    role = "admin" if is_global_admin(email) else "viewer"
    token = create_access_token({"sub": name, "email": email, "role": role})
    csrf_token = secrets.token_hex(32)
    resp = RedirectResponse("/", status_code=302)
    resp.set_cookie("access_token", token, httponly=True, samesite="lax", max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60)
    resp.set_cookie("csrf_token", csrf_token, httponly=False, samesite="lax", max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60)
    resp.delete_cookie("oauth_state")
    await audit.append("login", name, {"email": email, "role": role})
    logger.info("AUDIT: user=%s email=%s role=%s action=login_google", name, email, role)
    return resp


@router.post("/api/auth/logout")
async def logout(response: Response):
    response.delete_cookie("access_token")
    response.delete_cookie("csrf_token")
    return {"message": "Logged out"}
