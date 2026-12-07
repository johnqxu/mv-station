"""PBKDF2-SHA256 password verification, signed session cookies, and login rate limiting."""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from collections import defaultdict, deque
from collections.abc import Mapping

from mv_studio.config import Settings

SESSION_COOKIE_NAME = "mv_studio_session"
PBKDF2_PREFIX = "pbkdf2_sha256"


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def hash_password(password: str, iterations: int = 260_000) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    if not password:
        raise ValueError("密码不能为空")
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{PBKDF2_PREFIX}${iterations}${_b64url_encode(salt)}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify password against stored pbkdf2_sha256 hash in constant time."""
    if not password or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != PBKDF2_PREFIX:
        return False
    try:
        iterations = int(parts[1])
        salt = _b64url_decode(parts[2])
        expected = bytes.fromhex(parts[3])
    except (ValueError, TypeError):
        return False
    if iterations < 10_000 or not salt or not expected:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def create_session_token(username: str, secret: str, ttl_hours: int = 72) -> str:
    """Create a stateless HMAC-SHA256 signed session token."""
    if not secret:
        raise ValueError("未配置会话密钥 session_secret")
    now = int(time.time())
    payload = {
        "u": username,
        "iat": now,
        "exp": now + max(1, ttl_hours) * 3600,
        "jti": secrets.token_hex(8),
    }
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}"


def verify_session_token(token: str, secret: str) -> str | None:
    """Verify signature and expiry of a session token; return username or None."""
    if not token or not secret or "." not in token:
        return None
    try:
        payload_b64, sig_b64 = token.split(".", 1)
        expected_sig = hmac.new(
            secret.encode("utf-8"),
            payload_b64.encode("ascii"),
            hashlib.sha256,
        ).digest()
        actual_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(actual_sig, expected_sig):
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        return None

    username = payload.get("u")
    exp = payload.get("exp")
    if not isinstance(username, str) or not username or not isinstance(exp, int):
        return None
    if exp <= int(time.time()):
        return None
    return username


def extract_authenticated_user(
    cookies: Mapping[str, str],
    settings: Settings,
) -> str | None:
    """Fail-closed check returning authenticated username from cookie, or None."""
    if not settings.auth_enabled:
        return settings.auth_username
    if not settings.auth_password_hash or not settings.session_secret:
        return None
    token = cookies.get(SESSION_COOKIE_NAME, "")
    username = verify_session_token(token, settings.session_secret)
    if username and hmac.compare_digest(username, settings.auth_username):
        return username
    return None


def resolve_client_ip(headers: Mapping[str, str], client_host: str | None) -> str:
    """Extract real client IP from reverse proxy headers with direct socket fallback."""
    real_ip = headers.get("x-real-ip") or headers.get("X-Real-IP")
    if real_ip:
        return real_ip.strip()
    xff = headers.get("x-forwarded-for") or headers.get("X-Forwarded-For")
    if xff:
        return xff.split(",")[0].strip()
    return client_host or "unknown"


def is_https_request(headers: Mapping[str, str], scheme: str, settings: Settings) -> bool:
    if settings.cookie_secure is not None:
        return settings.cookie_secure
    proto = (headers.get("x-forwarded-proto") or headers.get("X-Forwarded-Proto") or scheme).lower()
    return proto == "https"


class LoginRateLimiter:
    """Sliding-window login failure limiter per client IP."""

    def __init__(self, max_failures: int = 5, window_seconds: int = 300) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, ip: str, now: float) -> deque[float]:
        dq = self._failures[ip]
        cutoff = now - self.window_seconds
        while dq and dq[0] < cutoff:
            dq.popleft()
        return dq

    def is_blocked(self, ip: str) -> bool:
        dq = self._prune(ip, time.monotonic())
        return len(dq) >= self.max_failures

    def record_failure(self, ip: str) -> None:
        now = time.monotonic()
        dq = self._prune(ip, now)
        dq.append(now)

    def reset(self, ip: str) -> None:
        self._failures.pop(ip, None)
