from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import Session
from sqlalchemy import select
from server.models import User , SpotifyAccount






class AuthRepository:
    def __init__(self, db: SQLAlchemy):
        self.db = db


    def find_user_by_spotify_id(self, spotify_id: str):
        # Select the user and their linked Spotify account.
        statement = (

            select(User, SpotifyAccount)

            # Perform an INNER JOIN between users and spotify_accounts.
            # The records are linked through the shared user_ID value.
            .join(SpotifyAccount, User.user_ID == SpotifyAccount.user_ID)

            # Find the Spotify account with the requested Spotify user ID.
            .where(SpotifyAccount.spotify_user_ID == spotify_id)
        )

        # Execute the query and return the first matching result.
        result = self.db.session.execute(statement).first()

        # Return None when no matching user is found.
        if result is None:
            return None

        # Unpack and return both linked model objects.
        user, spotify_account = result
        return user, spotify_account

    def find_user_by_id(self, user_id: str):
        # Look up the internal Listening Party user referenced by the session.
        return self.db.session.get(User, user_id)



    ## Create a new user in the database.
    def create_user(self,
                    username:str,
                    account_status:bool,
                    profile_image_url: str | None,
                    
                ):
  ##create a new User object with the provided details.
        user = User(
            username=username,
            account_status=account_status,
            profile_image_url=profile_image_url
        )

    

        # Add the new user to the session and commit to save it in the database.
        self.db.session.add(user)
        

       ##Return the newly created user object.
        return user
   
    def create_spotify_account(

            self,
            user_id: str,
            spotify_user_id: str,
            access_token: str,
            refresh_token: str ,

            token_expiration ,
            scopes: str
    ):

    
        # Create a new SpotifyAccount object with the provided details.
        spotify_account = SpotifyAccount(
            user_ID=user_id,
            spotify_user_ID=spotify_user_id,
            access_token=access_token,
            refresh_token=refresh_token,
            token_expiration=token_expiration,
            scopes=scopes
        )

        # Add the new account; the service controls the transaction commit.
        self.db.session.add(spotify_account)
      

        # Return the newly created Spotify account object.
        return spotify_account

    def update_spotify_tokens(
        self,
        spotify_user_id: str,

        access_token: str,
        refresh_token: str,
        token_expiration
    ):
        # Find the Spotify account associated with the provided Spotify user ID.
        spotify_account = self.db.session.query(SpotifyAccount).filter_by(spotify_user_ID=spotify_user_id).first()

        # If no matching Spotify account is found, return None.
        if spotify_account is None:
            return None

        # Update the access token, refresh token, and token expiration fields.
        spotify_account.access_token = access_token
        spotify_account.refresh_token = refresh_token
        spotify_account.token_expiration = token_expiration

        # Return the updated Spotify account object.
        return spotify_account


    
