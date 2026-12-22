"""Optional demo gate. Active only when DEMO_PASSWORD is set; the password is never stored or logged."""

import hashlib
import hmac
import os
import secrets
import time
from collections import defaultdict, deque
from functools import lru_cache

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

COOKIE = "macrodelta_session"
SESSION_S = 12 * 3600
MAX_FAILURES, FAILURE_WINDOW_S = 10, 60
EPHEMERAL_SECRET = secrets.token_hex(32)  # used when SESSION_SECRET is unset: sessions then end with the process

router = APIRouter(prefix="/api/auth", tags=["auth"])
failures = defaultdict(deque)


def password():
    return os.environ.get("DEMO_PASSWORD") or None


def session_secret():
    return os.environ.get("SESSION_SECRET") or None


@lru_cache(maxsize=4)
def signing_key(secret, session):
    # Both values feed the key, so changing either one ends every session.
    return hashlib.pbkdf2_hmac("sha256", secret.encode(), b"macrodelta-session" + session.encode(), 200_000)


def sign(secret, expires):
    return hmac.new(signing_key(secret, session_secret() or EPHEMERAL_SECRET), str(expires).encode(), hashlib.sha256).hexdigest()


def same(a, b):
    return hmac.compare_digest(a.encode(), b.encode())


def is_authorized(request: Request):
    secret = password()
    if secret is None:
        return True
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and not throttled(request):
        if same(token.strip(), secret):
            return True
        failures[client(request)].append(time.monotonic())
    expires, _, signature = request.cookies.get(COOKIE, "").partition(".")
    if not (expires.isascii() and expires.isdigit()) or len(expires) > 12 or int(expires) < time.time():
        return False
    return same(signature, sign(secret, int(expires)))


def client(request: Request):
    # Behind Fly Proxy request.client is the proxy itself, shared by every visitor. Fly-Client-IP is the visitor.
    return request.headers.get("fly-client-ip") or (request.client.host if request.client else "unknown")


def throttled(request: Request):
    recent, now = failures[client(request)], time.monotonic()
    while recent and now - recent[0] > FAILURE_WINDOW_S:
        recent.popleft()
    if not recent:
        failures.pop(client(request), None)
    return len(recent) >= MAX_FAILURES


class Login(BaseModel):
    password: str = Field(max_length=256)


@router.post("/login")
def login(body: Login, request: Request, response: Response):
    secret = password()
    if secret is None:
        return {"authenticated": True, "auth_required": False}
    if throttled(request):
        raise HTTPException(429, "Too many attempts. Try again in a minute.")
    if not same(body.password, secret):
        failures[client(request)].append(time.monotonic())
        raise HTTPException(401, "Wrong password.")
    expires = int(time.time()) + SESSION_S
    https = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip().lower() == "https"
    response.set_cookie(COOKIE, f"{expires}.{sign(secret, expires)}", max_age=SESSION_S, httponly=True, secure=https, samesite="lax", path="/api")
    return {"authenticated": True, "auth_required": True}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/api")
    return {"authenticated": password() is None, "auth_required": password() is not None}


@router.get("/status")
def auth_status(request: Request):
    return {"authenticated": is_authorized(request), "auth_required": password() is not None}
