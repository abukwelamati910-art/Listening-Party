import logging
from functools import wraps

from flask import current_app, g, jsonify, session

from server.services.auth_services import AuthServiceError, DisabledAccountError


logger = logging.getLogger(__name__)


def _error_response(code: str, message: str, status: int):
    # Keep middleware errors in the same predictable shape as the other API errors.
    return jsonify({
        "success": False,
        "error": {"code": code, "message": message},
    }), status


def login_required(view_function):
    """Allow a route to continue only when its application user is active."""

    @wraps(view_function)
    def decorated_function(*args, **kwargs):
        user_id = session.get("user_id")
        is_authenticated = session.get("authenticated") is True

        # Clear partial or malformed sessions so stale values cannot linger.
        if (
            not is_authenticated
            or not isinstance(user_id, str)
            or not user_id.strip()
        ):
            session.clear()
            return _error_response(
                "UNAUTHENTICATED",
                "Please log in to continue.",
                401,
            )

        try:
            auth_service = current_app.extensions["auth_service"]
            user = auth_service.get_current_user(user_id)
        except DisabledAccountError:
            session.clear()
            return _error_response(
                "ACCOUNT_DISABLED",
                "Your account is disabled.",
                403,
            )
        except AuthServiceError:
            logger.exception("Authentication service failed while checking a session.")
            return _error_response(
                "AUTHENTICATION_SERVICE_ERROR",
                "We could not verify your session. Please try again.",
                500,
            )
        except Exception:
            logger.exception("Unexpected error while checking an authenticated session.")
            return _error_response(
                "INTERNAL_SERVER_ERROR",
                "Something went wrong. Please try again.",
                500,
            )

        if user is None:
            # The account may have been deleted after this session was created.
            session.clear()
            return _error_response(
                "UNAUTHENTICATED",
                "Your session is no longer valid. Please log in again.",
                401,
            )

        # The controller can use this verified user without querying a second time.
        g.current_user = user
        return view_function(*args, **kwargs)

    return decorated_function
