from urllib.parse import urlencode

from flask import Blueprint, current_app, g, jsonify, redirect, request, session
from server.middleware.authentication_middleware import login_required
from server.services.auth_services import (
    AuthServiceConfigurationError,
    AuthServiceError,
)


# This blueprint gives the authentication routes one shared /auth prefix.
auth_controller = Blueprint("auth", __name__, url_prefix="/auth")


def error_response(code: str, message: str, status: int):
    # Keep API errors in one predictable shape so React can handle them consistently.
    return jsonify({
        "success": False,
        "error": {"code": code, "message": message},
    }), status


def _redirect_to_frontend_error(code: str):
    # React can turn this stable code into a friendly message without seeing internals.
    frontend_url = current_app.config["FRONTEND_URL"].rstrip("/")
    error_url = current_app.config.get(
        "FRONTEND_AUTH_ERROR_URL",
        f"{frontend_url}/auth/error",
    )
    return redirect(f"{error_url}?{urlencode({'code': code})}")


@auth_controller.get("/spotify/login")
def spotify_login():
    # Already signed-in users return to React without replacing an OAuth attempt.
    if session.get("authenticated") and session.get("user_id"):
        return redirect(current_app.config["FRONTEND_URL"])

    try:
        # The service builds Spotify's URL and stores state and the PKCE verifier.
        auth_url = current_app.extensions["auth_service"].generate_spotify_auth_url()
        return redirect(auth_url)
    except AuthServiceConfigurationError:
        current_app.logger.exception("Spotify OAuth configuration is incomplete")
        return error_response(
            "SERVER_CONFIGURATION_ERROR",
            "Spotify sign-in is temporarily unavailable.",
            500,
        )
    except AuthServiceError as error:
        return error_response(error.code, str(error), error.http_status)
    except Exception:
        current_app.logger.exception("Could not start Spotify login")
        return error_response(
            "SERVER_ERROR",
            "We couldn’t start Spotify login. Please try again.",
            500,
        )


@auth_controller.get("/spotify/callback")
def spotify_callback():
    # Spotify returns its authorization result in the callback URL query string.
    code = request.args.get("code")
    returned_state = request.args.get("state")
    spotify_error = request.args.get("error")
    auth_service = current_app.extensions["auth_service"]

    if spotify_error:
        try:
            # The service owns session cleanup as well as OAuth business logic.
            auth_service.clear_oauth_attempt()
        except Exception:
            current_app.logger.exception("Could not clear rejected Spotify OAuth attempt")
            return _redirect_to_frontend_error("server_error")

        # Don't echo Spotify's raw error string into a URL or user-facing page.
        error_code = (
            "spotify_access_denied"
            if spotify_error == "access_denied"
            else "spotify_authorization_failed"
        )
        return _redirect_to_frontend_error(error_code)

    # Missing or whitespace-only parameters are malformed callback requests.
    if (
        not isinstance(code, str)
        or not code.strip()
        or not isinstance(returned_state, str)
        or not returned_state.strip()
    ):
        try:
            auth_service.clear_oauth_attempt()
        except Exception:
            current_app.logger.exception("Could not clear malformed Spotify OAuth attempt")
            return _redirect_to_frontend_error("server_error")
        return _redirect_to_frontend_error("invalid_callback")

    try:
        # State validation, Spotify requests, and local sign-in stay in the service.
        auth_service.handle_spotify_callback(code=code, state=returned_state)
        return redirect(current_app.config["FRONTEND_URL"])
    except AuthServiceError as error:
        current_app.logger.info("Spotify callback rejected (%s): %s", error.code, error)
        return _redirect_to_frontend_error(error.code)
    except Exception:
        current_app.logger.exception("Spotify callback failed unexpectedly")
        return _redirect_to_frontend_error("server_error")


@auth_controller.get("/me")
@login_required
def get_current_user():

    user = g.current_user
   
    

        # Only return public profile fields; Spotify credentials stay server-side.
    return jsonify({
            "success": True,
            "user": {
                "user_id": user.user_ID,
                "username": user.username,
                "profile_image_url": user.profile_image_url,
            },
        }), 200
  

@auth_controller.post("/logout")
def logout():
    # Repeated logout stays harmless, including when the session has already expired.
    if not session.get("authenticated"):
        try:
            session.clear()
            return jsonify({"success": True, "message": "You are already logged out."}), 200
        except Exception:
            current_app.logger.exception("Could not clear an expired application session")
            return error_response(
                "SESSION_ERROR",
                "We couldn’t clear your session. Please try again.",
                500,
            )

    try:
        current_app.extensions["auth_service"].logout()
        return jsonify({"success": True, "message": "You have been logged out."}), 200
    except Exception:
        current_app.logger.exception("Logout failed while clearing the application session")
        return error_response(
            "SESSION_ERROR",
            "We couldn’t clear your session. Please try again.",
            500,
        )
