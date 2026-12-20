from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from flask import Flask, g, jsonify, session

from server.middleware.authentication_middleware import login_required
from server.services.auth_services import AuthServiceError, DisabledAccountError


@pytest.fixture
def client_and_service():
    # This small app exercises the decorator through normal Flask requests.
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret"
    service = MagicMock()
    app.extensions["auth_service"] = service

    @app.get("/protected")
    @login_required
    def protected_route():
        # The route should only run after middleware attaches the verified user.
        return jsonify({"user_id": g.current_user.user_ID})

    return app.test_client(), service


def _set_session(client, *, user_id="user-1", authenticated=True):
    # These are the application-session values the middleware checks.
    with client.session_transaction() as browser_session:
        browser_session["user_id"] = user_id
        browser_session["authenticated"] = authenticated


def test_missing_session_returns_401_without_calling_service(client_and_service):
    client, service = client_and_service

    response = client.get("/protected")

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "UNAUTHENTICATED"
    service.get_current_user.assert_not_called()


@pytest.mark.parametrize(
    ("user_id", "authenticated"),
    [("", True), (None, True), ("user-1", False)],
)
def test_invalid_session_is_cleared(client_and_service, user_id, authenticated):
    client, service = client_and_service
    _set_session(client, user_id=user_id, authenticated=authenticated)
    with client.session_transaction() as browser_session:
        browser_session["stale_value"] = "remove me"

    response = client.get("/protected")

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "UNAUTHENTICATED"
    service.get_current_user.assert_not_called()
    with client.session_transaction() as browser_session:
        assert not browser_session


def test_valid_session_attaches_user_and_runs_protected_route(client_and_service):
    client, service = client_and_service
    service.get_current_user.return_value = SimpleNamespace(user_ID="user-1")
    _set_session(client)

    response = client.get("/protected")

    assert response.status_code == 200
    assert response.get_json() == {"user_id": "user-1"}
    service.get_current_user.assert_called_once_with("user-1")


def test_missing_database_user_clears_session_and_returns_401(client_and_service):
    client, service = client_and_service
    service.get_current_user.return_value = None
    _set_session(client)

    response = client.get("/protected")

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "UNAUTHENTICATED"
    with client.session_transaction() as browser_session:
        assert not browser_session


def test_disabled_account_clears_session_and_returns_403(client_and_service):
    client, service = client_and_service
    service.get_current_user.side_effect = DisabledAccountError(
        "This account is disabled."
    )
    _set_session(client)

    response = client.get("/protected")

    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "ACCOUNT_DISABLED"
    with client.session_transaction() as browser_session:
        assert not browser_session


def test_auth_service_error_returns_generic_500(client_and_service):
    client, service = client_and_service
    service.get_current_user.side_effect = AuthServiceError("Private database detail")
    _set_session(client)

    response = client.get("/protected")

    assert response.status_code == 500
    body = response.get_json()
    assert body["error"]["code"] == "AUTHENTICATION_SERVICE_ERROR"
    assert "Private database detail" not in body["error"]["message"]


def test_unexpected_error_returns_generic_500(client_and_service):
    client, service = client_and_service
    service.get_current_user.side_effect = RuntimeError("Private internal detail")
    _set_session(client)

    response = client.get("/protected")

    assert response.status_code == 500
    body = response.get_json()
    assert body["error"]["code"] == "INTERNAL_SERVER_ERROR"
    assert "Private internal detail" not in body["error"]["message"]


def test_malformed_non_string_user_id_is_rejected(client_and_service):
    client, service = client_and_service
    _set_session(client, user_id={"unexpected": "object"})

    response = client.get("/protected")

    assert response.status_code == 401
    service.get_current_user.assert_not_called()
