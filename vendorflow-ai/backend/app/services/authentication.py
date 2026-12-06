import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db import models
from app.db.database import get_db

bearer_scheme = HTTPBearer(auto_error=False)
TOKEN_TTL_SECONDS = 8 * 60 * 60
PASSWORD_SCRYPT_N = 2**14


class LoginRateLimiter:
    def __init__(self) -> None:
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._blocked_until: dict[str, float] = {}
        self._lock = threading.Lock()

    def retry_after(self, keys: tuple[str, ...], now: float | None = None) -> int:
        current_time = time.monotonic() if now is None else now
        window = settings.auth_login_rate_limit_window_seconds
        with self._lock:
            retry_seconds = 0
            for key in keys:
                blocked_until = self._blocked_until.get(key, 0)
                if blocked_until > current_time:
                    retry_seconds = max(retry_seconds, int(blocked_until - current_time + 0.999))
                    continue
                self._blocked_until.pop(key, None)
                failures = self._failures.get(key)
                if failures is None:
                    continue
                while failures and failures[0] <= current_time - window:
                    failures.popleft()
                if not failures:
                    self._failures.pop(key, None)
            return retry_seconds

    def record_failure(
        self,
        keys: tuple[str, ...],
        limits: tuple[int, ...],
        now: float | None = None,
    ) -> int:
        current_time = time.monotonic() if now is None else now
        window = settings.auth_login_rate_limit_window_seconds
        with self._lock:
            retry_seconds = 0
            for key, limit in zip(keys, limits):
                failures = self._failures[key]
                while failures and failures[0] <= current_time - window:
                    failures.popleft()
                failures.append(current_time)
                if len(failures) >= limit:
                    blocked_until = current_time + window
                    self._blocked_until[key] = blocked_until
                    retry_seconds = max(retry_seconds, window)
            self._prune(current_time, window)
            return retry_seconds

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()
            self._blocked_until.clear()

    def clear_keys(self, keys: tuple[str, ...]) -> None:
        with self._lock:
            for key in keys:
                self._failures.pop(key, None)
                self._blocked_until.pop(key, None)

    def _prune(self, now: float, window: int) -> None:
        for key in list(self._failures):
            failures = self._failures[key]
            while failures and failures[0] <= now - window:
                failures.popleft()
            if not failures:
                self._failures.pop(key, None)
                self._blocked_until.pop(key, None)
        for key, blocked_until in list(self._blocked_until.items()):
            if blocked_until <= now and key not in self._failures:
                self._blocked_until.pop(key, None)


login_rate_limiter = LoginRateLimiter()


def _secret() -> bytes:
    secret = settings.auth_secret.encode("utf-8")
    if len(secret) < 32:
        raise HTTPException(503, "Configure AUTH_SECRET with at least 32 characters before using authentication")
    return secret


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=PASSWORD_SCRYPT_N,
        r=8,
        p=1,
        dklen=64,
    )
    return f"scrypt${PASSWORD_SCRYPT_N}${_b64encode(salt)}${_b64encode(digest)}"


def initialize_bootstrap_admin(db: Session) -> None:
    if db.query(models.User.id).first():
        return
    email = settings.auth_bootstrap_admin_email.strip().casefold()
    full_name = settings.auth_bootstrap_admin_name.strip()
    password = settings.auth_bootstrap_admin_password
    if len(settings.auth_secret.encode("utf-8")) < 32:
        raise RuntimeError("Set AUTH_SECRET to a random value of at least 32 characters.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise RuntimeError("Set AUTH_BOOTSTRAP_ADMIN_EMAIL to a valid administrator email.")
    if len(full_name) < 2:
        raise RuntimeError("Set AUTH_BOOTSTRAP_ADMIN_NAME to a name of at least two characters.")
    if len(password) < 12:
        raise RuntimeError("Set AUTH_BOOTSTRAP_ADMIN_PASSWORD to a password of at least 12 characters.")
    db.add(models.User(
        email=email,
        full_name=full_name,
        password_hash=hash_password(password),
        role="ADMIN",
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if db.query(models.User.id).first():
            return
        raise


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, n_value, salt_value, digest_value = stored_hash.split("$")
        if algorithm != "scrypt":
            return False
        expected = _b64decode(digest_value)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=_b64decode(salt_value),
            n=int(n_value),
            r=8,
            p=1,
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def create_user_access_token(user: models.User) -> str:
    payload = {
        "sub": str(user.id),
        "ver": user.token_version,
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    return _sign_token(payload)


def _sign_token(payload: dict) -> str:
    encoded = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(_secret(), encoded.encode("ascii"), hashlib.sha256).digest()
    return f"{encoded}.{_b64encode(signature)}"


def _decode_access_token(token: str) -> tuple[int, int]:
    try:
        encoded, signature = token.split(".", 1)
        expected = hmac.new(_secret(), encoded.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _b64decode(signature)):
            raise ValueError("Invalid token signature")
        payload = json.loads(_b64decode(encoded))
        if int(payload["exp"]) <= int(time.time()):
            raise ValueError("Expired token")
        return int(payload["sub"]), int(payload.get("ver", 0))
    except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> models.User:
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user_id, token_version = _decode_access_token(credentials.credentials)
    user = db.query(models.User).filter_by(id=user_id, is_active=True).first()
    if user is None or user.token_version != token_version:
        raise HTTPException(
            status_code=401,
            detail="Account is inactive or no longer exists",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_roles(*roles: str) -> Callable:
    def role_dependency(user: models.User = Depends(get_current_user)) -> models.User:
        if user.role != "ADMIN" and user.role not in roles:
            raise HTTPException(status_code=403, detail="Your account role cannot perform this action")
        return user

    return role_dependency


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
