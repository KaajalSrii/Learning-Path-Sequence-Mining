"""Configuration from environment variables and local .env file. No secrets in code."""
from __future__ import annotations

import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_env_file(path: Path) -> None:
    """Load key-value pairs from a .env file into os.environ if not already present."""
    if not path.is_file():
        return
    try:
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip()
            if len(val) >= 2 and (
                (val.startswith('"') and val.endswith('"')) or
                (val.startswith("'") and val.endswith("'"))
            ):
                val = val[1:-1]
            if key and val and (key not in os.environ or not os.environ[key]):
                os.environ[key] = val
    except Exception:
        pass


def load_config(overrides: dict | None = None) -> dict:
    # Auto-load local .env file from working directory or ROOT if present
    _load_env_file(Path.cwd() / ".env")
    if Path.cwd().resolve() != ROOT.resolve():
        _load_env_file(ROOT / ".env")

    env = os.environ.get("LPS_ENV", "development")
    inst = Path(os.environ.get("LPS_INSTANCE_DIR", ROOT / "instance"))
    if overrides and "INSTANCE_DIR" in overrides:
        inst = Path(overrides["INSTANCE_DIR"])
    inst.mkdir(parents=True, exist_ok=True)
    secret = (overrides or {}).get("SECRET_KEY") or os.environ.get("LPS_SECRET_KEY")
    if not secret:
        if env == "production":
            raise RuntimeError("LPS_SECRET_KEY must be set when LPS_ENV=production")
        key_file = inst / "dev_secret_key"           # dev convenience only; gitignored
        if not key_file.exists():
            key_file.write_text(secrets.token_hex(32))
        secret = key_file.read_text().strip()
    cfg = {
        "ENV": env,
        "SECRET_KEY": secret,
        "INSTANCE_DIR": str(inst),
        "DATABASE": os.environ.get("LPS_DATABASE", str(inst / "lps.sqlite3")),
        "UPLOAD_DIR": os.environ.get("LPS_UPLOAD_DIR", str(inst / "uploads")),
        "RESEARCH_DIR": os.environ.get("LPS_RESEARCH_DIR", str(ROOT / "outputs" / "research")),
        "MAX_CONTENT_LENGTH": int(os.environ.get("LPS_MAX_UPLOAD_MB", "100")) * 1024 * 1024,
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": os.environ.get("LPS_COOKIE_SECURE", "0") == "1",
        "PERMANENT_SESSION_LIFETIME": 60 * 60 * 8,
        "PASSWORD_HASH_METHOD": os.environ.get("LPS_PASSWORD_HASH", "pbkdf2:sha256:600000"),
        "GEMINI_API_KEY": os.environ.get("GEMINI_API_KEY", ""),
        "GEMINI_MODEL": os.environ.get("GEMINI_MODEL", "gemini-2.5-flash"),
        "GEMINI_TIMEOUT": int(os.environ.get("GEMINI_TIMEOUT", "180")),
        "LOGIN_MAX_FAILURES": 5,
        "LOGIN_WINDOW_SECONDS": 600,
        "CHAT_MAX_PER_MINUTE": 20,
        "MAX_CHAT_CHARS": 500,
    }
    cfg.update({k: v for k, v in (overrides or {}).items()})
    Path(cfg["UPLOAD_DIR"]).mkdir(parents=True, exist_ok=True)
    return cfg
