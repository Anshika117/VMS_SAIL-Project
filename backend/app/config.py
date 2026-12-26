"""Application configuration sourced from environment variables (and optional backend/.env)."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv

    load_dotenv(BASE_DIR / ".env")
except ImportError:
    pass

# Supabase PostgreSQL URI (e.g. postgresql://postgres.<ref>:<pwd>@...supabase.com:5432/postgres?sslmode=require)
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
REQUIRE_POSTGRES = os.getenv("VMS_REQUIRE_POSTGRES", "").strip().lower() in ("1", "true", "yes")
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
