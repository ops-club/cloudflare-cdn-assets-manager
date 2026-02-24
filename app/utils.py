"""Shared utilities used across routers and middleware."""

from fastapi import Request


def get_real_ip(request: Request) -> str:
    """Use CF-Connecting-IP when behind Cloudflare, fall back to X-Forwarded-For, then direct TCP IP."""
    cf_ip = request.headers.get("CF-Connecting-IP", "").strip()
    if cf_ip:
        return cf_ip
    forwarded = request.headers.get("X-Forwarded-For", "").strip()
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "0.0.0.0"
