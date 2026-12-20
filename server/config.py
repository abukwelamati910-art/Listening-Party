from dotenv import load_dotenv
import os
from urllib.parse import urlsplit

load_dotenv()

APP_ENV = os.environ.get("APP_ENV", "development").lower()
SECRET_KEY = os.environ.get("SECRET_KEY")

# Production sessions need a strong stable secret so signed session IDs can't
# be guessed and users don't get silently logged out after each restart.
if APP_ENV == "production" and (
    not SECRET_KEY or SECRET_KEY == "dev-secret-key" or len(SECRET_KEY) < 32
):
    raise RuntimeError(
        "Production requires a SECRET_KEY with at least 32 characters."
    )


class ApplicationConfig:
    APP_ENV = APP_ENV
    SECRET_KEY = SECRET_KEY or "dev-secret-key"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ECHO = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///database.db"

    # Keep Spotify credentials in environment variables, never in source control.
    SPOTIFY_CLIENT_ID = os.environ.get("SPOTIFY_CLIENT_ID")
    SPOTIFY_REDIRECT_URI = os.environ.get("SPOTIFY_REDIRECT_URI")
    SPOTIFY_SCOPES = os.environ.get(
        "SPOTIFY_SCOPES",
        "user-read-private user-read-email",
    )

    # Flask-Session stores OAuth values and the app login session in our SQL database.
    SESSION_TYPE = "sqlalchemy"
    SESSION_SQLALCHEMY_TABLE = "sessions"
    SESSION_PERMANENT = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = os.environ.get("SESSION_COOKIE_SAMESITE", "Lax")
    _secure_cookie_default = "true" if APP_ENV == "production" else "false"
    SESSION_COOKIE_SECURE = (
        os.environ.get("SESSION_COOKIE_SECURE", _secure_cookie_default).lower()
        == "true"
    )

    # React uses this fixed frontend URL for successful login and readable error pages.
    FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:3000")
    _frontend_parts = urlsplit(FRONTEND_URL)
    FRONTEND_ORIGIN = os.environ.get(
        "FRONTEND_ORIGIN",
        f"{_frontend_parts.scheme}://{_frontend_parts.netloc}",
    )
    FRONTEND_AUTH_ERROR_URL = os.environ.get(
        "FRONTEND_AUTH_ERROR_URL",
        f"{FRONTEND_URL.rstrip('/')}/auth/error",
    )
