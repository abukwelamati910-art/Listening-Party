from flask import Flask
from flask_cors import CORS
from flask_migrate import Migrate
from flask_session import Session

from server.config import ApplicationConfig
from server.models import db
from server.repository.auth_repository import AuthRepository
from server.services.auth_services import AuthService
from server.routes.auth_routes import auth_routes


def create_app(config_object=ApplicationConfig):
    # Keep app setup in one place so extensions and routes share this Flask instance.
    app = Flask(__name__)
    app.config.from_object(config_object)

    # Initialize database and server-side sessions before constructing the service.
    db.init_app(app)
    # Flask-Session stores its session rows through the same database extension.
    app.config["SESSION_SQLALCHEMY"] = db
    Session(app)
    Migrate(app, db, render_as_batch=True)

    # Let the configured React origin send and receive the session cookie.
    CORS(
        app,
        resources={r"/auth/*": {"origins": [app.config["FRONTEND_ORIGIN"]]}},
        supports_credentials=True,
    )

    auth_repository = AuthRepository(db)
    app.extensions["auth_service"] = AuthService(auth_repository)

    # Register the HTTP route mappings; their blueprint supplies the /auth prefix.
    app.register_blueprint(auth_routes)

    # Keep the existing simple schema setup for development databases.
    with app.app_context():
        db.create_all()

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
