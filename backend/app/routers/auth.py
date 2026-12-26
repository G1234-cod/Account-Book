from __future__ import annotations

from fastapi import APIRouter, Body, Depends, Request, Response

from ..auth import COOKIE_NAME, make_session, require_auth, verify_password
from ..config import get_config
from ..errors import ApiError

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login")
def login(response: Response, payload: dict = Body(...)):
    if not isinstance(payload, dict):
        raise ApiError(400, "INVALID_REQUEST", "invalid request body")
    password = payload.get("password")
    if not isinstance(password, str) or not password:
        raise ApiError(400, "INVALID_REQUEST", "password is required")
    if not verify_password(password):
        raise ApiError(401, "UNAUTHENTICATED", "invalid password")
    token, expires_at = make_session()
    cfg = get_config()
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=cfg.session_days * 86400,
        httponly=True,
        secure=cfg.cookie_secure,
        samesite="strict",
        path="/",
    )
    return {"ok": True, "expires_at": expires_at}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(key=COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/me")
def me(auth: dict = Depends(require_auth)):
    return auth
