from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from flask import Flask, session

from server.services.auth_services import AuthService, AuthServiceError


@pytest.fixture
def app():
    # Provide Flask request contexts for testing session behavior.
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "test-secret"
    return app


@pytest.fixture
def repository():
    # Mock repository methods and its SQLAlchemy session.
    repo = MagicMock()
    repo.db.session = MagicMock()
    return repo


@pytest.fixture
def service(repository):
    # Inject the fake repository into the service under test.
    return AuthService(repository)


def test_authenticate_existing_user_starts_session(app, service, repository):
    # The repository finds a matching, active user and Spotify account.
    user = SimpleNamespace(user_ID="user-1", account_status=True)
    spotify_account = SimpleNamespace(spotify_user_ID="spotify-1")
    repository.find_user_by_spotify_id.return_value = (user, spotify_account)

    with app.test_request_context():
        result = service.authenticate_existing_user("spotify-1")

        # Confirm both records are returned and the user session is established.
        assert result == (user, spotify_account)
        assert session["user_id"] == "user-1"
        assert session["authenticated"] is True

    repository.find_user_by_spotify_id.assert_called_once_with("spotify-1")


def test_authenticate_rejects_blank_spotify_id(service, repository):
    # Blank identifiers should be rejected before querying the repository.
    with pytest.raises(AuthServiceError, match="Spotify user ID is required"):
        service.authenticate_existing_user(" ")

    repository.find_user_by_spotify_id.assert_not_called()


def test_authenticate_rejects_missing_account(service, repository):
    # No linked account is an expected authentication failure.
    repository.find_user_by_spotify_id.return_value = None

    with pytest.raises(AuthServiceError, match="No account is linked"):
        service.authenticate_existing_user("spotify-1")


def test_authenticate_rejects_inactive_user(service, repository):
    # An inactive user must not receive an application session.
    user = SimpleNamespace(user_ID="user-1", account_status=False)
    spotify_account = SimpleNamespace(spotify_user_ID="spotify-1")
    repository.find_user_by_spotify_id.return_value = (user, spotify_account)

    with pytest.raises(AuthServiceError, match="not available"):
        service.authenticate_existing_user("spotify-1")


def test_register_creates_user_and_spotify_account_in_one_commit(
    app, service, repository
):
    # Configure repository results for each new database record.
    user = SimpleNamespace(user_ID="user-1")
    spotify_account = SimpleNamespace(spotify_user_ID="spotify-1")
    repository.create_user.return_value = user
    repository.create_spotify_account.return_value = spotify_account
    expiration = datetime.now()

    with app.test_request_context():
        result = service.register_new_user(
            username=" Alex ",
            profile_image_url=" image.jpg ",
            spotify_user_id=" spotify-1 ",
            access_token=" access ",
            refresh_token=" refresh ",
            token_expiration=expiration,
            scopes="user-read-private user-read-email",
        )

        # Confirm the records are returned and the application session is set.
        assert result == (user, spotify_account)
        assert session["user_id"] == "user-1"
        assert session["authenticated"] is True

    # Inputs with surrounding spaces are trimmed before repository calls.
    repository.create_user.assert_called_once_with(
        username="Alex",
        profile_image_url="image.jpg",
        account_status=True,
    )
    repository.create_spotify_account.assert_called_once_with(
        user_id="user-1",
        spotify_user_id="spotify-1",
        access_token="access",
        refresh_token="refresh",
        token_expiration=expiration,
        scopes="user-read-private user-read-email",
    )
    repository.db.session.commit.assert_called_once()
    repository.db.session.rollback.assert_not_called()


def test_register_rolls_back_if_spotify_account_creation_fails(service, repository):
    # Simulate failure after the user has been added to the pending transaction.
    repository.create_user.return_value = SimpleNamespace(user_ID="user-1")
    repository.create_spotify_account.side_effect = RuntimeError("database failure")

    with pytest.raises(RuntimeError, match="database failure"):
        service.register_new_user(
            username="Alex",
            profile_image_url="image.jpg",
            spotify_user_id="spotify-1",
            access_token="access",
            refresh_token="refresh",
            token_expiration=datetime.now(),
            scopes="user-read-private",
        )

    repository.db.session.rollback.assert_called_once()
    repository.db.session.commit.assert_not_called()


def test_register_rejects_invalid_inputs_before_database_calls(service, repository):
    # Invalid required text should fail validation without touching persistence.
    with pytest.raises(AuthServiceError, match="username is required"):
        service.register_new_user(
            username=" ",
            profile_image_url="image.jpg",
            spotify_user_id="spotify-1",
            access_token="access",
            refresh_token="refresh",
            token_expiration=datetime.now(),
            scopes="user-read-private",
        )

    repository.create_user.assert_not_called()


def test_register_rejects_non_datetime_expiration(service, repository):
    # Token expiration must be a datetime before it reaches SQLAlchemy.
    with pytest.raises(AuthServiceError, match="expiration must be a datetime"):
        service.register_new_user(
            username="Alex",
            profile_image_url="image.jpg",
            spotify_user_id="spotify-1",
            access_token="access",
            refresh_token="refresh",
            token_expiration="tomorrow",
            scopes="user-read-private",
        )

    repository.create_user.assert_not_called()


def test_refresh_updates_tokens_and_commits(service, repository):
    # The repository returns the updated Spotify account.
    account = SimpleNamespace(spotify_user_ID="spotify-1")
    repository.update_spotify_tokens.return_value = account
    expiration = datetime.now()

    result = service.refresh_spotify_tokens(
        spotify_user_id="spotify-1",
        access_token="new-access",
        refresh_token="new-refresh",
        token_expiration=expiration,
    )

    assert result is account
    repository.db.session.commit.assert_called_once()
    repository.db.session.rollback.assert_not_called()


def test_refresh_missing_account_raises_and_rolls_back(service, repository):
    # A missing account is reported as a safe service error.
    repository.update_spotify_tokens.return_value = None

    with pytest.raises(AuthServiceError, match="No Spotify account"):
        service.refresh_spotify_tokens(
            spotify_user_id="spotify-1",
            access_token="new-access",
            refresh_token="new-refresh",
            token_expiration=datetime.now(),
        )

    repository.db.session.rollback.assert_called_once()
    repository.db.session.commit.assert_not_called()


def test_refresh_rolls_back_on_repository_error(service, repository):
    # Unexpected persistence errors are rolled back and propagated.
    repository.update_spotify_tokens.side_effect = RuntimeError("database failure")

    with pytest.raises(RuntimeError, match="database failure"):
        service.refresh_spotify_tokens(
            spotify_user_id="spotify-1",
            access_token="new-access",
            refresh_token="new-refresh",
            token_expiration=datetime.now(),
        )

    repository.db.session.rollback.assert_called_once()


def test_establish_session_requires_request_context(service):
    # Flask session access outside a request should return a clear service error.
    user = SimpleNamespace(user_ID="user-1")

    with pytest.raises(AuthServiceError, match="request context"):
        service.establish_application_session(user)


def test_establish_session_and_logout(app, service):
    # Verify login session keys and that logout clears all session data.
    user = SimpleNamespace(user_ID="user-1")

    with app.test_request_context():
        service.establish_application_session(user)
        assert session["user_id"] == "user-1"
        assert session["authenticated"] is True

        service.logout()
        assert not session


def test_logout_requires_request_context(service):
    # Calling logout without Flask's request context is an expected error.
    with pytest.raises(AuthServiceError, match="request context"):
        service.logout()
