import hashlib
import hmac
import time

from fastapi import HTTPException, Request

from . import config

COOKIE_NAME = "mt_session"


def _sign(payload: str) -> str:
    key = config.SECRET_KEY.encode()
    return hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()


def make_token() -> str:
    expires = int(time.time()) + config.SESSION_DAYS * 86400
    return f"{expires}.{_sign(str(expires))}"


def token_valid(token: str | None) -> bool:
    if not token or "." not in token or not config.SECRET_KEY:
        return False
    expires, sig = token.split(".", 1)
    if not expires.isdigit() or int(expires) < time.time():
        return False
    return hmac.compare_digest(sig, _sign(expires))


def password_ok(candidate: str) -> bool:
    if not config.APP_PASSWORD:
        return False
    return hmac.compare_digest(candidate.encode(), config.APP_PASSWORD.encode())


def is_authed(request: Request) -> bool:
    return token_valid(request.cookies.get(COOKIE_NAME))


def require_auth(request: Request) -> None:
    if not is_authed(request):
        raise HTTPException(status_code=401, detail="Требуется вход")
