from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from flask import Flask, session

from server.controllers.auth_controller import auth_controller
from server.services.auth_services import (
    AccountConflictError,
    AuthServiceConfigurationError,
    DisabledAccountError,
    InvalidOAuthStateError,
    SpotifyUpstreamError,
)


@pytest.fixture
def client_and_service():
    # Build a small Flask app so the tests exercise the routes through HTTP requests.
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY="test-secret",
        FRONTEND_URL="http://localhost:3000",
        FRONTEND_AUTH_ERROR_URL="http://localhost:3000/auth/error",
    )
    service = MagicMock()

    # Make the mock clear OAuth session values like the real service does.
    def clear_oauth_attempt():
        session.pop("spotify_oauth_state", None)
        session.pop("spotify_pkce_verifier", None)

    service.clear_oauth_attempt.side_effect = clear_oauth_attempt
    app.extensions["auth_service"] = service
    app.register_blueprint(auth_controller)
    return app.test_client(), service


def test_spotify_login_redirects_to_url_from_service(client_and_service):
    client, service = client_and_service
    service.generate_spotify_auth_url.return_value = "https://accounts.spotify.com/authorize?test=1"

    response = client.get("/auth/spotify/login")

    assert response.status_code == 302
    assert response.headers["Location"] == service.generate_spotify_auth_url.return_value
    service.generate_spotify_auth_url.assert_called_once_with()


def test_spotify_login_sends_authenticated_user_back_without_starting_oauth(
    client_and_service,
):
    client, service = client_and_service
    with client.session_transaction() as browser_session:
        # Keep existing OAuth values so we can confirm this route leaves them alone.
        browser_session["authenticated"] = True
        browser_session["user_id"] = "user-1"
        browser_session["spotify_oauth_state"] = "existing-state"
        browser_session["spotify_pkce_verifier"] = "existing-verifier"

    response = client.get("/auth/spotify/login")

    # An already signed-in user goes back to React without another Spotify flow.
    assert response.status_code == 302
    assert response.headers["Location"] == "http://localhost:3000"
    service.generate_spotify_auth_url.assert_not_called()
    with client.session_transaction() as browser_session:
        assert browser_session["spotify_oauth_state"] == "existing-state"
        assert browser_session["spotify_pkce_verifier"] == "existing-verifier"


def test_spotify_login_returns_json_when_service_rejects_request(client_and_service):
    client, service = client_and_service
    service.generate_spotify_auth_url.side_effect = AuthServiceConfigurationError(
        "Spotify is not configured."
    )

    response = client.get("/auth/spotify/login")

    assert response.status_code == 500
    assert response.get_json()["error"]["code"] == "SERVER_CONFIGURATION_ERROR"


def test_spotify_callback_reports_spotify_denial_and_clears_oauth_values(
    client_and_service,
):
    client, service = client_and_service
    with client.session_transaction() as browser_session:
        browser_session["spotify_oauth_state"] = "old-state"
        browser_session["spotify_pkce_verifier"] = "old-verifier"

    response = client.get("/auth/spotify/callback?error=access_denied")

    assert response.status_code == 302
    assert response.headers["Location"] == (
        "http://localhost:3000/auth/error?code=spotify_access_denied"
    )
    service.handle_spotify_callback.assert_not_called()
    service.clear_oauth_attempt.assert_called_once_with()
    with client.session_transaction() as browser_session:
        assert "spotify_oauth_state" not in browser_session
        assert "spotify_pkce_verifier" not in browser_session


@pytest.mark.parametrize("query", ["?state=state-1", "?code=code-1"])
def test_spotify_callback_rejects_missing_code_or_state(client_and_service, query):
    client, service = client_and_service

    response = client.get(f"/auth/spotify/callback{query}")

    assert response.status_code == 302
    assert "code=invalid_callback" in response.headers["Location"]
    service.handle_spotify_callback.assert_not_called()
    service.clear_oauth_attempt.assert_called_once_with()


def test_spotify_callback_calls_service_and_redirects_to_frontend(client_and_service):
    client, service = client_and_service

    response = client.get("/auth/spotify/callback?code=code-1&state=state-1")

    assert response.status_code == 302
    assert response.headers["Location"] == "http://localhost:3000"
    service.handle_spotify_callback.assert_called_once_with(
        code="code-1",
        state="state-1",
    )


def test_spotify_callback_redirects_auth_error_to_react(client_and_service):
    client, service = client_and_service
    service.handle_spotify_callback.side_effect = InvalidOAuthStateError(
        "State check failed."
    )

    response = client.get("/auth/spotify/callback?code=code-1&state=state-1")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("?code=invalid_oauth_state")


@pytest.mark.parametrize(
    ("service_error", "expected_code"),
    [
        (DisabledAccountError("Account unavailable."), "account_disabled"),
        (AccountConflictError("Account conflict."), "account_conflict"),
        (SpotifyUpstreamError("Spotify failed.", 502), "spotify_bad_gateway"),
        (
            SpotifyUpstreamError("Spotify is busy.", 503),
            "spotify_unavailable",
        ),
    ],
)
def test_spotify_callback_redirects_categorized_errors_to_react(
    client_and_service, service_error, expected_code
):
    client, service = client_and_service
    service.handle_spotify_callback.side_effect = service_error

    response = client.get("/auth/spotify/callback?code=code-1&state=state-1")

    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"?code={expected_code}")


def test_get_current_user_requires_authenticated_session(client_and_service):
    client, service = client_and_service

    response = client.get("/auth/me")

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "UNAUTHENTICATED"
    service.get_current_user.assert_not_called()


def test_get_current_user_returns_user_json(client_and_service):
    client, service = client_and_service
    user = SimpleNamespace(
        user_ID="user-1",
        username="Alex",
        profile_image_url=None,
    )
    service.get_current_user.return_value = user
    with client.session_transaction() as browser_session:
        browser_session["user_id"] = "user-1"
        browser_session["authenticated"] = True

    response = client.get("/auth/me")

    assert response.status_code == 200
    assert response.get_json() == {
        "success": True,
        "user": {
            "user_id": "user-1",
            "username": "Alex",
            "profile_image_url": None,
        },
    }
    service.get_current_user.assert_called_once_with("user-1")


def test_get_current_user_clears_invalid_session(client_and_service):
    client, service = client_and_service
    service.get_current_user.return_value = None
    with client.session_transaction() as browser_session:
        browser_session["user_id"] = "deleted-user"
        browser_session["authenticated"] = True

    response = client.get("/auth/me")

    assert response.status_code == 401
    with client.session_transaction() as browser_session:
        assert not browser_session


def test_get_current_user_clears_partially_invalid_session(client_and_service):
    client, service = client_and_service
    with client.session_transaction() as browser_session:
        browser_session["authenticated"] = True
        browser_session["unrelated"] = "stale"

    response = client.get("/auth/me")

    assert response.status_code == 401
    service.get_current_user.assert_not_called()
    with client.session_transaction() as browser_session:
        assert not browser_session


def test_logout_calls_service_and_confirms_success(client_and_service):
    client, service = client_and_service
    # Let the mock perform the same session cleanup as the real logout service.
    service.logout.side_effect = lambda: session.clear()
    with client.session_transaction() as browser_session:
        browser_session["user_id"] = "user-1"
        browser_session["authenticated"] = True

    response = client.post("/auth/logout")

    assert response.status_code == 200
    assert response.get_json()["success"] is True
    service.logout.assert_called_once_with()
    with client.session_transaction() as browser_session:
        assert not browser_session


def test_logout_when_already_logged_out_is_successful(client_and_service):
    client, service = client_and_service

    response = client.post("/auth/logout")

    assert response.status_code == 200
    assert response.get_json()["message"] == "You are already logged out."
    service.logout.assert_not_called()


def test_logout_service_failure_returns_server_error(client_and_service):
    client, service = client_and_service
    service.logout.side_effect = RuntimeError("session backend unavailable")
    with client.session_transaction() as browser_session:
        browser_session["authenticated"] = True
        browser_session["user_id"] = "user-1"

    response = client.post("/auth/logout")

    assert response.status_code == 500
    assert response.get_json()["error"]["code"] == "SESSION_ERROR"
