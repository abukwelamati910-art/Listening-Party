from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from flask import Flask, session

from server.routes.auth_routes import auth_routes


@pytest.fixture
def client_and_service():
    # Create a lightweight app that registers the route blueprint under test.
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY="test-secret",
        FRONTEND_URL="http://localhost:3000",
        FRONTEND_AUTH_ERROR_URL="http://localhost:3000/auth/error",
    )
    service = MagicMock()

    # This mock clears OAuth session data just like the real service method.
    def clear_oauth_attempt():
        session.pop("spotify_oauth_state", None)
        session.pop("spotify_pkce_verifier", None)

    service.clear_oauth_attempt.side_effect = clear_oauth_attempt
    app.extensions["auth_service"] = service
    app.register_blueprint(auth_routes)
    return app.test_client(), service


def test_auth_routes_register_expected_paths_and_methods(client_and_service):
    client, _ = client_and_service
    rules = {
        (rule.rule, method)
        for rule in client.application.url_map.iter_rules()
        for method in rule.methods
    }

    # Check each endpoint exposes only the HTTP method from its route design.
    assert ("/auth/spotify/login", "GET") in rules
    assert ("/auth/spotify/callback", "GET") in rules
    assert ("/auth/me", "GET") in rules
    assert ("/auth/logout", "POST") in rules
    assert ("/auth/logout", "GET") not in rules


def test_login_route_dispatches_to_controller(client_and_service):
    client, service = client_and_service
    service.generate_spotify_auth_url.return_value = "https://accounts.spotify.com/authorize"

    response = client.get("/auth/spotify/login")

    assert response.status_code == 302
    assert response.headers["Location"] == "https://accounts.spotify.com/authorize"
    service.generate_spotify_auth_url.assert_called_once_with()


def test_callback_route_dispatches_code_and_state(client_and_service):
    client, service = client_and_service

    response = client.get("/auth/spotify/callback?code=sample-code&state=sample-state")

    assert response.status_code == 302
    assert response.headers["Location"] == "http://localhost:3000"
    service.handle_spotify_callback.assert_called_once_with(
        code="sample-code",
        state="sample-state",
    )


def test_current_user_route_returns_controller_response(client_and_service):
    client, service = client_and_service
    service.get_current_user.return_value = SimpleNamespace(
        user_ID="user-123",
        username="Alex",
        profile_image_url=None,
    )
    with client.session_transaction() as browser_session:
        browser_session["user_id"] = "user-123"
        browser_session["authenticated"] = True

    response = client.get("/auth/me")

    assert response.status_code == 200
    assert response.get_json()["user"]["user_id"] == "user-123"
    service.get_current_user.assert_called_once_with("user-123")


def test_logout_route_dispatches_to_controller(client_and_service):
    client, service = client_and_service
    service.logout.side_effect = lambda: session.clear()
    with client.session_transaction() as browser_session:
        browser_session["user_id"] = "user-123"
        browser_session["authenticated"] = True

    response = client.post("/auth/logout")

    assert response.status_code == 200
    assert response.get_json()["success"] is True
    service.logout.assert_called_once_with()
