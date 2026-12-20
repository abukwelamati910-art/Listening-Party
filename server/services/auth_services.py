from datetime import datetime, timedelta, timezone
import base64
import hashlib
import hmac
import json
import secrets
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flask import current_app, has_request_context, session
from sqlalchemy.exc import IntegrityError


class AuthServiceError(Exception):
    """An expected authentication or registration error safe to report to a user."""

    code = "authentication_error"
    http_status = 400


class AuthServiceConfigurationError(AuthServiceError):
    code = "server_configuration_error"
    http_status = 500


class InvalidOAuthCallbackError(AuthServiceError):
    code = "invalid_oauth_callback"
    http_status = 400


class InvalidOAuthStateError(InvalidOAuthCallbackError):
    code = "invalid_oauth_state"


class DisabledAccountError(AuthServiceError):
    code = "account_disabled"
    http_status = 403


class AccountConflictError(AuthServiceError):
    code = "account_conflict"
    http_status = 409


class SpotifyUpstreamError(AuthServiceError):
    def __init__(self, message: str, http_status: int = 502):
        super().__init__(message)
        self.http_status = http_status
        self.code = "spotify_unavailable" if http_status == 503 else "spotify_bad_gateway"


class AuthService:
    """Application-level authentication and session operations."""

    def __init__(self, auth_repository):
        self.auth_repository = auth_repository

    def generate_spotify_auth_url(self) -> str:
        """Build Spotify's authorization URL and keep OAuth secrets server-side."""
        if not has_request_context():
            raise AuthServiceError(
                "A request context is required to start Spotify authorization."
            )

        client_id = current_app.config.get("SPOTIFY_CLIENT_ID")
        redirect_uri = current_app.config.get("SPOTIFY_REDIRECT_URI")
        scopes = current_app.config.get("SPOTIFY_SCOPES")

        if not client_id or not redirect_uri:
            raise AuthServiceConfigurationError(
                "Spotify authorization is not configured. Please contact support."
            )
        if not isinstance(scopes, str) or not scopes.strip():
            raise AuthServiceConfigurationError(
                "Spotify authorization scopes are not configured."
            )

        # Generate a one-time state and PKCE verifier so callbacks can be checked
        # and an intercepted authorization code is harder to exchange.
        state = secrets.token_urlsafe(32)
        code_verifier = secrets.token_urlsafe(64)
        code_challenge = base64.urlsafe_b64encode(
            hashlib.sha256(code_verifier.encode("ascii")).digest()
        ).rstrip(b"=").decode("ascii")

        session["spotify_oauth_state"] = state
        session["spotify_pkce_verifier"] = code_verifier

        # Encode the authorization parameters so special characters in the
        # redirect URI and scopes are transmitted correctly.
        parameters = urlencode({
            "client_id": client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "scope": scopes.strip(),
            "state": state,
            "code_challenge_method": "S256",
            "code_challenge": code_challenge,
        })
        return f"https://accounts.spotify.com/authorize?{parameters}"

    def handle_spotify_callback(self, code: str, state: str):
        """Validate Spotify's callback, exchange its code, and sign in/register."""
        if not has_request_context():
            raise AuthServiceError(
                "A request context is required to finish Spotify authorization."
            )

        # Take these values out of the session immediately so the callback
        # attempt can only be used once, including when validation fails.
        expected_state = session.pop("spotify_oauth_state", None)
        code_verifier = session.pop("spotify_pkce_verifier", None)

        if not isinstance(code, str) or not code.strip():
            raise InvalidOAuthCallbackError("Spotify did not return an authorization code.")
        if (
            not isinstance(state, str)
            or not state
            or not isinstance(expected_state, str)
            or not hmac.compare_digest(state, expected_state)
        ):
            raise InvalidOAuthStateError("Spotify authorization state could not be verified.")
        if not code_verifier:
            raise InvalidOAuthStateError(
                "The Spotify authorization attempt expired. Please try again."
            )

        client_id = current_app.config.get("SPOTIFY_CLIENT_ID")
        redirect_uri = current_app.config.get("SPOTIFY_REDIRECT_URI")
        if not client_id or not redirect_uri:
            raise AuthServiceConfigurationError(
                "Spotify authorization is not configured. Please contact support."
            )

        # Spotify requires the original redirect URI and PKCE verifier when the
        # one-time authorization code is exchanged for tokens.
        token_payload = urlencode({
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": code.strip(),
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
        }).encode("utf-8")
        token_request = Request(
            "https://accounts.spotify.com/api/token",
            data=token_payload,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
            method="POST",
        )

        try:
            with urlopen(token_request, timeout=10) as response:
                token_data = json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            current_app.logger.warning("Spotify token exchange failed: %s", error)
            if error.code == 400:
                raise InvalidOAuthCallbackError(
                    "Spotify rejected this authorization attempt. Please sign in again."
                ) from error
            if error.code == 401:
                raise AuthServiceConfigurationError(
                    "Spotify rejected the app configuration. Please contact support."
                ) from error
            if error.code == 429 or error.code >= 500:
                raise SpotifyUpstreamError(
                    "Spotify is temporarily unavailable. Please try again.", 503
                ) from error
            raise SpotifyUpstreamError(
                "Spotify could not complete sign-in. Please try again.", 502
            ) from error
        except (URLError, TimeoutError, OSError) as error:
            current_app.logger.warning("Spotify token exchange failed: %s", error)
            raise SpotifyUpstreamError(
                "Spotify is temporarily unavailable. Please try again.", 503
            ) from error
        except ValueError as error:
            current_app.logger.warning("Spotify returned an invalid token response: %s", error)
            raise SpotifyUpstreamError(
                "Spotify returned an unexpected response. Please try again.", 502
            ) from error

        access_token = token_data.get("access_token")
        refresh_token = token_data.get("refresh_token")
        expires_in = token_data.get("expires_in")
        if (
            not isinstance(access_token, str)
            or not access_token
            or not isinstance(refresh_token, str)
            or not refresh_token
            or not isinstance(expires_in, (int, float))
        ):
            raise SpotifyUpstreamError(
                "Spotify returned incomplete sign-in information.", 502
            )

        # Use the access token only on the server to retrieve Spotify identity.
        profile_request = Request(
            "https://api.spotify.com/v1/me",
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
            method="GET",
        )
        try:
            with urlopen(profile_request, timeout=10) as response:
                profile = json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            current_app.logger.warning("Spotify profile request failed: %s", error)
            if error.code == 429 or error.code >= 500:
                raise SpotifyUpstreamError(
                    "Spotify is temporarily unavailable. Please try again.", 503
                ) from error
            raise SpotifyUpstreamError(
                "Spotify could not verify your account. Please try again.", 502
            ) from error
        except (URLError, TimeoutError, OSError) as error:
            current_app.logger.warning("Spotify profile request failed: %s", error)
            raise SpotifyUpstreamError(
                "Spotify is temporarily unavailable. Please try again.", 503
            ) from error
        except ValueError as error:
            current_app.logger.warning("Spotify returned an invalid profile response: %s", error)
            raise SpotifyUpstreamError(
                "Spotify returned an unexpected response. Please try again.", 502
            ) from error

        spotify_user_id = profile.get("id")
        if not isinstance(spotify_user_id, str) or not spotify_user_id:
            raise SpotifyUpstreamError(
                "Spotify did not return a usable account identity.", 502
            )

        # Existing Spotify identities sign in; new identities get local records.
        existing = self.auth_repository.find_user_by_spotify_id(spotify_user_id)
        expiration = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
            seconds=expires_in
        )
        if existing is not None:
            user, spotify_account = existing
            if not user.account_status:
                raise DisabledAccountError("This account is not available for sign-in.")

            # Keep the newest tokens after a successful OAuth exchange.
            spotify_account.access_token = access_token
            spotify_account.refresh_token = refresh_token
            spotify_account.token_expiration = expiration
            try:
                self.auth_repository.db.session.commit()
            except Exception:
                self.auth_repository.db.session.rollback()
                raise
            self.establish_application_session(user)
            return user, spotify_account

        display_name = profile.get("display_name") or spotify_user_id
        images = profile.get("images") or []
        profile_image_url = (
            images[0].get("url")
            if images and isinstance(images[0], dict)
            else None
        )

        # Keep the actual scope names so the app can check specific permissions later.
        granted_scopes = token_data.get("scope") or ""
        return self.register_new_user(
            username=display_name,
            profile_image_url=profile_image_url,
            spotify_user_id=spotify_user_id,
            access_token=access_token,
            refresh_token=refresh_token,
            token_expiration=expiration,
            scopes=granted_scopes,
        )

    def clear_oauth_attempt(self):
        """Clear one-time OAuth values after a rejected callback."""
        if not has_request_context():
            raise AuthServiceError("A request context is required to clear OAuth state.")
        session.pop("spotify_oauth_state", None)
        session.pop("spotify_pkce_verifier", None)

    def get_current_user(self, user_id: str):
        """Return the active Listening Party user associated with a session ID."""
        if not has_request_context():
            raise AuthServiceError("A request context is required to check your session.")
        if not isinstance(user_id, str) or not user_id.strip():
            return None

        user = self.auth_repository.find_user_by_id(user_id.strip())
        if user is None:
            return None
        if not user.account_status:
            raise DisabledAccountError("This account is not available for sign-in.")
        return user

    def authenticate_existing_user(self, spotify_user_id: str):
        """Find an active user through their linked Spotify account."""
        spotify_user_id = self._required_text(spotify_user_id, "A Spotify user ID is required.")

        result = self.auth_repository.find_user_by_spotify_id(spotify_user_id)
        if result is None:
            raise AuthServiceError("No account is linked to this Spotify user.")

        user, spotify_account = result
        if not user.account_status:
            raise DisabledAccountError("This account is not available for sign-in.")

        self.establish_application_session(user)
        return user, spotify_account

    def register_new_user(
        self,
        username: str,
        profile_image_url: str | None,
        spotify_user_id: str,
        access_token: str,
        refresh_token: str,
        token_expiration: datetime,
        scopes: str,
        account_status: bool = True,
    ):
        """Create a user and linked Spotify account in one transaction."""
        username = self._required_text(username, "A username is required.")
        if profile_image_url is not None:
            profile_image_url = self._required_text(
                profile_image_url, "The profile image URL must be valid text."
            )
        spotify_user_id = self._required_text(
            spotify_user_id, "A Spotify user ID is required."
        )
        access_token = self._required_text(access_token, "A Spotify access token is required.")
        refresh_token = self._required_text(refresh_token, "A Spotify refresh token is required.")
        self._validate_token_expiration(token_expiration)
        if not isinstance(scopes, str):
            raise AuthServiceError("Spotify scopes must be provided as text.")
        if not isinstance(account_status, bool):
            raise AuthServiceError("Account status must be provided as a boolean.")

        try:
            user = self.auth_repository.create_user(
                username=username,
                profile_image_url=profile_image_url,
                account_status=account_status,
            )
            spotify_account = self.auth_repository.create_spotify_account(
                user_id=user.user_ID,
                spotify_user_id=spotify_user_id,
                access_token=access_token,
                refresh_token=refresh_token,
                token_expiration=token_expiration,
                scopes=scopes,
            )
            self.auth_repository.db.session.commit()
        except IntegrityError as error:
            self.auth_repository.db.session.rollback()
            raise AccountConflictError(
                "This Spotify account or profile is already registered."
            ) from error
        except Exception:
            self.auth_repository.db.session.rollback()
            raise

        self.establish_application_session(user)
        return user, spotify_account

    def refresh_spotify_tokens(
        self,
        spotify_user_id: str,
        access_token: str,
        refresh_token: str,
        token_expiration: datetime,
    ):
        """Update tokens for an existing Spotify account."""
        spotify_user_id = self._required_text(
            spotify_user_id, "A Spotify user ID is required."
        )
        access_token = self._required_text(access_token, "A Spotify access token is required.")
        refresh_token = self._required_text(refresh_token, "A Spotify refresh token is required.")
        self._validate_token_expiration(token_expiration)

        try:
            spotify_account = self.auth_repository.update_spotify_tokens(
                spotify_user_id=spotify_user_id,
                access_token=access_token,
                refresh_token=refresh_token,
                token_expiration=token_expiration,
            )
            if spotify_account is None:
                raise AuthServiceError("No Spotify account was found to update.")

            self.auth_repository.db.session.commit()
            return spotify_account
        except AuthServiceError:
            self.auth_repository.db.session.rollback()
            raise
        except Exception:
            self.auth_repository.db.session.rollback()
            raise

    def establish_application_session(self, user):
        """Start a Flask session for the given user."""
        if not has_request_context():
            raise AuthServiceError("A request context is required to start a session.")

        session.clear()
        session["user_id"] = user.user_ID
        session["authenticated"] = True

    def logout(self):
        """Clear the current Flask session."""
        if not has_request_context():
            raise AuthServiceError("A request context is required to log out.")
        session.clear()

    @staticmethod
    def _required_text(value, message: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise AuthServiceError(message)
        return value.strip()

    @staticmethod
    def _validate_token_expiration(value):
        if not isinstance(value, datetime):
            raise AuthServiceError("The token expiration must be a datetime.")
