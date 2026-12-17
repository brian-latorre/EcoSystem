import base64
import hashlib
import hmac
import json
import time
import re
import secrets
from typing import Any, Dict
from app.core.config import get_settings
from app.modules.auth.models import UserRole


PASSWORD_ITERATIONS = 600_000


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_ITERATIONS)
    return f"pbkdf2_sha256${PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}"


def is_legacy_password_hash(stored: str) -> bool:
    return bool(re.fullmatch(r"[a-f0-9]{64}", stored))


def verify_password(password: str, stored: str) -> bool:
    if is_legacy_password_hash(stored):
        return hmac.compare_digest(hashlib.sha256(password.encode()).hexdigest(), stored)
    try:
        algorithm, rounds, salt_hex, digest_hex = stored.split("$")
        if algorithm != "pbkdf2_sha256" or rounds != str(PASSWORD_ITERATIONS):
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        if len(salt) != 16 or len(expected) != 32:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, int(rounds))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", segment):
        raise ValueError("Token JWT inválido")
    padding = "=" * (-len(segment) % 4)
    decoded = base64.b64decode(segment + padding, altchars=b"-_", validate=True)
    if _b64url_encode(decoded) != segment:
        raise ValueError("Token JWT inválido")
    return decoded


def create_access_token(user_id: int, role: str, email: str) -> str:
    settings = get_settings()
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user_id),
        "role": role,
        "email": email,
        "iat": now,
        "exp": now + settings.JWT_EXPIRE_MINUTES * 60,
    }
    h_seg = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_seg = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_seg}.{p_seg}".encode("ascii")
    sig = hmac.new(settings.JWT_SECRET_KEY.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{h_seg}.{p_seg}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> Dict[str, Any]:
    settings = get_settings()
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Token JWT inválido")
    h_seg, p_seg, sig_seg = parts
    header = json.loads(_b64url_decode(h_seg))
    if header != {"alg": "HS256", "typ": "JWT"}:
        raise ValueError("Cabecera JWT inválida")
    payload_bytes = _b64url_decode(p_seg)
    signing_input = f"{h_seg}.{p_seg}".encode("ascii")
    expected_sig = hmac.new(settings.JWT_SECRET_KEY.encode("utf-8"), signing_input, hashlib.sha256).digest()
    if not hmac.compare_digest(_b64url_decode(sig_seg), expected_sig):
        raise ValueError("Firma JWT inválida")
    payload = json.loads(payload_bytes)
    if not isinstance(payload, dict):
        raise ValueError("Token JWT inválido")
    sub = payload.get("sub")
    if (
        not isinstance(sub, str)
        or not re.fullmatch(r"[1-9][0-9]{0,18}", sub)
        or payload.get("role") not in tuple(role.value for role in UserRole)
        or not isinstance(payload.get("email"), str)
        or not payload["email"]
        or type(payload.get("iat")) is not int
        or type(payload.get("exp")) is not int
        or payload["iat"] > int(time.time())
        or payload["exp"] <= payload["iat"]
    ):
        raise ValueError("Claims JWT inválidos")
    if payload["exp"] <= int(time.time()):
        raise ValueError("Token JWT expirado")
    return payload
