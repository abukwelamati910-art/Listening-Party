from datetime import datetime
from unittest.mock import MagicMock

from server.models import SpotifyAccount, User
from server.repository.auth_repository import AuthRepository


def test_find_user_by_spotify_id_returns_user_and_spotify_account():
    # Use a fake database session so this test does not access the real database.
    db = MagicMock()
    repository = AuthRepository(db)

    # Prepare the two model objects that the joined query should return.
    user = User(
        username="alex",
        profile_image_url="profile.jpg",
        account_status=True,
    )
    spotify_account = SpotifyAccount(
        user_ID=user.user_ID,
        spotify_user_ID="spotify-123",
        access_token="access-token",
        refresh_token="refresh-token",
        token_expiration=datetime.now(),
        scopes="user-read-private user-read-email",
    )
    db.session.execute.return_value.first.return_value = (user, spotify_account)

    # Search by Spotify ID and confirm both linked objects are returned.
    result = repository.find_user_by_spotify_id("spotify-123")

    assert result == (user, spotify_account)
    db.session.execute.assert_called_once()


def test_find_user_by_spotify_id_returns_none_when_not_found():
    # Simulate a query that did not find a linked user/account.
    db = MagicMock()
    repository = AuthRepository(db)
    db.session.execute.return_value.first.return_value = None

    result = repository.find_user_by_spotify_id("unknown-spotify-id")

    assert result is None
    db.session.execute.assert_called_once()


def test_create_user_adds_model_without_committing():
    # The service, not the repository, owns the transaction commit.
    db = MagicMock()
    repository = AuthRepository(db)

    user = repository.create_user(
        username="alex",
        profile_image_url="profile.jpg",
        account_status=True,
    )

    db.session.add.assert_called_once_with(user)
    db.session.commit.assert_not_called()
    assert user.username == "alex"
    assert user.profile_image_url == "profile.jpg"
    assert user.account_status is True


def test_create_spotify_account_adds_model_without_committing():
    # Verify the Spotify record is linked by the user's foreign key.
    db = MagicMock()
    repository = AuthRepository(db)
    expiration = datetime.now()

    account = repository.create_spotify_account(
        user_id="user-123",
        spotify_user_id="spotify-123",
        access_token="access-token",
        refresh_token="refresh-token",
        token_expiration=expiration,
        scopes="user-read-private",
    )

    db.session.add.assert_called_once_with(account)
    db.session.commit.assert_not_called()
    assert account.user_ID == "user-123"
    assert account.spotify_user_ID == "spotify-123"
    assert account.token_expiration == expiration


def test_update_spotify_tokens_updates_existing_account_without_committing():
    # Return a fake existing account from the repository's lookup.
    db = MagicMock()
    repository = AuthRepository(db)
    account = MagicMock()
    db.session.query.return_value.filter_by.return_value.first.return_value = account
    expiration = datetime.now()

    result = repository.update_spotify_tokens(
        spotify_user_id="spotify-123",
        access_token="new-access-token",
        refresh_token="new-refresh-token",
        token_expiration=expiration,
    )

    assert result is account
    assert account.access_token == "new-access-token"
    assert account.refresh_token == "new-refresh-token"
    assert account.token_expiration == expiration
    db.session.commit.assert_not_called()


def test_update_spotify_tokens_returns_none_when_account_missing():
    # Simulate an unsuccessful account lookup.
    db = MagicMock()
    repository = AuthRepository(db)
    db.session.query.return_value.filter_by.return_value.first.return_value = None

    result = repository.update_spotify_tokens(
        spotify_user_id="unknown-spotify-id",
        access_token="new-access-token",
        refresh_token="new-refresh-token",
        token_expiration=datetime.now(),
    )

    assert result is None
    db.session.commit.assert_not_called()
