"""Application configuration sourced from environment variables with safe dev defaults."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

DB_PATH = Path(os.getenv("VMS_DB_PATH", str(BASE_DIR / "vms.db")))
SECRET_KEY = os.getenv("VMS_SECRET_KEY", "dev-secret-change-in-production-sail-vms")
# Separate key for HMAC QR pass derivation (key separation: rotating JWT key won't break active QR passes)
QR_SECRET_KEY = os.getenv("VMS_QR_SECRET_KEY", "dev-qr-secret-change-in-production-sail-vms")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_HOURS = int(os.getenv("VMS_JWT_EXPIRE_HOURS", "12"))
QR_TTL_HOURS = int(os.getenv("VMS_QR_TTL_HOURS", "12"))
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("VMS_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if origin.strip()
]
