"""Password hashing, JWT session tokens, and QR pass token/image helpers."""

import base64
import hashlib
import hmac
import io
import secrets
from datetime import datetime, timedelta, timezone

import jwt
import qrcode

from .config import JWT_ALGORITHM, JWT_EXPIRE_HOURS, QR_SECRET_KEY, SECRET_KEY


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"pbkdf2_sha256${salt}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, salt, expected_hex = stored_hash.split("$", 2)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return hmac.compare_digest(digest.hex(), expected_hex)


def create_access_token(user_id: int, role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=JWT_EXPIRE_HOURS)).timestamp()),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALGORITHM])


def normalize_phone(raw_phone: str) -> str:
    """Keep digits only; drop leading '91' on 12-digit Indian numbers so formats match consistently."""
    digits = "".join(ch for ch in raw_phone if ch.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    return digits


def generate_qr_token() -> tuple[str, str]:
    """Legacy helper returning (raw_token, sha256_hex_hash). Kept until Step 4 wires HMAC everywhere."""
    raw_token = secrets.token_urlsafe(24)
    return raw_token, hash_qr_token(raw_token)


def derive_qr_token(visit_id: int, pass_nonce: str) -> str:
    """Deterministically derive a QR token using HMAC-SHA256 with the dedicated QR_SECRET_KEY."""
    message = f"vms-qr:{visit_id}:{pass_nonce}".encode("utf-8")
    digest = hmac.new(QR_SECRET_KEY.encode("utf-8"), message, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def generate_qr_pass(visit_id: int) -> tuple[str, str, str]:
    """Return (pass_nonce, raw_token, token_hash). Store pass_nonce + token_hash only (never raw_token)."""
    pass_nonce = secrets.token_hex(16)
    raw_token = derive_qr_token(visit_id, pass_nonce)
    return pass_nonce, raw_token, hash_qr_token(raw_token)


def hash_qr_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def make_qr_data_url(raw_token: str) -> str:
    """Render a PNG QR code for the raw pass token as a base64 data URL."""
    img = qrcode.make(raw_token)
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
