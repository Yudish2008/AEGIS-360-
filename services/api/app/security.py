"""Authentication, signed bearer tokens, and role-based access control."""

import base64
import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from services.api.app.config import Settings, get_settings
from services.api.app.schemas import SessionUser, UserRole

_BEARER_SCHEME = HTTPBearer(auto_error=False)
_PBKDF2_ITERATIONS = 120_000


@dataclass(frozen=True)
class StoredUser:
    """In-memory hackathon user record with salted PBKDF2 password hash."""

    username: str
    display_name: str
    role: UserRole
    salt_hex: str
    password_hash_hex: str


def _hash_password(password: str, salt_bytes: bytes) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_bytes,
        _PBKDF2_ITERATIONS,
    ).hex()


def _make_user(username: str, display_name: str, role: UserRole, default_pw: str) -> StoredUser:
    salt = hashlib.sha256(f"aegis-salt:{username}".encode("utf-8")).digest()[:16]
    env_pw = os.environ.get(f"AEGIS_USER_{username.upper()}_PASSWORD", default_pw)
    return StoredUser(
        username=username,
        display_name=display_name,
        role=role,
        salt_hex=salt.hex(),
        password_hash_hex=_hash_password(env_pw, salt),
    )


def _load_users() -> dict[str, StoredUser]:
    """Load hackathon demo roles (passwords overrideable via environment variables)."""
    users = (
        _make_user("operator", "UAV Field Operator", "operator", "operator-demo-2026"),
        _make_user("reviewer", "Incident Reviewer", "reviewer", "reviewer-demo-2026"),
        _make_user("admin", "Mission Administrator", "admin", "admin-demo-2026"),
    )
    return {user.username: user for user in users}


def hash_new_password(password: str) -> tuple[str, str]:
    """Generate a random 16-byte salt and PBKDF2-HMAC-SHA256 hash hex pair."""
    salt = secrets.token_bytes(16)
    return salt.hex(), _hash_password(password, salt)


def verify_stored_password(password: str, salt_hex: str, password_hash_hex: str) -> bool:
    """Verify plaintext password against stored salt and digest in constant time."""
    candidate_hex = _hash_password(password, bytes.fromhex(salt_hex))
    return hmac.compare_digest(candidate_hex, password_hash_hex)


def is_builtin_username(username: str) -> bool:
    """Return True if username is reserved by built-in dev accounts."""
    return username.strip().lower() in _load_users()


def authenticate_user(username: str, password: str) -> SessionUser | None:
    """Verify username and password against built-in accounts using constant-time digest comparison."""
    user = _load_users().get(username.strip().lower())
    if user is None:
        return None
    if not verify_stored_password(password, user.salt_hex, user.password_hash_hex):
        return None
    return SessionUser(username=user.username, role=user.role, display_name=user.display_name)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def issue_access_token(user: SessionUser, settings: Settings) -> tuple[str, datetime]:
    """Create an HMAC-SHA256 signed bearer token with explicit expiry."""
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=settings.token_ttl_minutes)
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "AEGIS"}).encode("utf-8"))
    payload_dict = {
        "sub": user.username,
        "role": user.role,
        "name": user.display_name,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    payload = _b64url_encode(json.dumps(payload_dict, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = hmac.new(settings.auth_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(sig)}", expires_at


def verify_access_token(token: str, settings: Settings) -> SessionUser:
    """Validate token signature and expiration, returning the authenticated user."""
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed bearer token.",
        )
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(
        settings.auth_secret.encode("utf-8"), signing_input, hashlib.sha256
    ).digest()

    try:
        actual_sig = _b64url_decode(sig_b64)
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid bearer token encoding.",
        ) from exc

    if not hmac.compare_digest(actual_sig, expected_sig):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid bearer token signature.",
        )

    exp = payload.get("exp")
    if not isinstance(exp, int) or datetime.now(timezone.utc).timestamp() >= exp:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer token has expired.",
        )

    role = payload.get("role")
    username = payload.get("sub")
    display_name = payload.get("name")
    if role not in ("operator", "reviewer", "admin") or not isinstance(username, str):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer token claims are invalid.",
        )

    return SessionUser(
        username=username,
        role=role,
        display_name=display_name if isinstance(display_name, str) else username,
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_BEARER_SCHEME),
    settings: Settings = Depends(get_settings),
) -> SessionUser:
    """FastAPI dependency enforcing authenticated bearer token presence."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return verify_access_token(credentials.credentials, settings)


def require_roles(*allowed_roles: UserRole) -> Callable[[SessionUser], SessionUser]:
    """Build a FastAPI dependency requiring one of the specified roles."""

    def _dependency(user: SessionUser = Depends(get_current_user)) -> SessionUser:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not permitted for this operation.",
            )
        return user

    return _dependency
