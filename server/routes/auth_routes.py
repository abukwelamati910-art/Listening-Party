from flask import Blueprint

from server.controllers.auth_controller import (
    get_current_user,
    logout,
    spotify_callback,
    spotify_login,
)



# These URL rules connect each HTTP request to the matching controller handler.


auth_routes = Blueprint("auth_routes", __name__, url_prefix="/auth")

auth_routes.add_url_rule(
    "/spotify/login",
    view_func=spotify_login,
    methods=["GET"],
)

auth_routes.add_url_rule(
    "/me",
    view_func=get_current_user,
    methods=["GET"],
)

auth_routes.add_url_rule(
    "/spotify/callback",
    view_func=spotify_callback,
    methods=["GET"],
)

auth_routes.add_url_rule(
    "/logout",
    view_func=logout,
    methods=["POST"],
)

