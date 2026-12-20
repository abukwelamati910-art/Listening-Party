from flask_sqlalchemy import SQLAlchemy
from uuid import uuid4

db = SQLAlchemy()


def get_uuid():
    return uuid4().hex


class User(db.Model):
    __tablename__ = 'users'
    user_ID = db.Column(db.String(32), primary_key=True, default=get_uuid)
    username = db.Column(db.Text, nullable=False)
    # Spotify profiles may not include an image, so this value can be empty.
    profile_image_url = db.Column(db.String(2048), nullable=True, index=True)
    account_status = db.Column(db.Boolean, nullable=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, server_default=db.func.now())
    updated_at = db.Column(db.DateTime, nullable=False, server_default=db.func.now(), onupdate=db.func.now())



class SpotifyAccount(db.Model):
    __tablename__ = 'spotify_accounts'
    spotify_account_ID = db.Column(db.String(32), primary_key=True, default=get_uuid)
    user_ID = db.Column(db.String(32), db.ForeignKey('users.user_ID'), nullable=False)
    spotify_user_ID = db.Column(db.Text, unique=True, nullable=False, index=True)
    access_token = db.Column(db.Text, nullable=False)
    refresh_token = db.Column(db.Text, nullable=False)
    token_expiration = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, server_default=db.func.now())
    updated_at = db.Column(db.DateTime, nullable=False, server_default=db.func.now(), onupdate=db.func.now())
    # Spotify returns granted scopes as a space-separated string.
    scopes = db.Column(db.Text, nullable=False)
    connected_at = db.Column(db.DateTime, nullable=False, server_default=db.func.now())
