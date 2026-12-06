"""Flask application entry point for the AI Smart Surveillance Dashboard."""

from flask import Flask

from config import Config
from database.database import init_db
from routes.camera import camera_bp
from routes.dashboard import dashboard_bp
from routes.events import events_bp


def create_app(config_object=Config) -> Flask:
    """Create and configure the Flask application instance."""
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_object)

    init_db(app.config["DATABASE_PATH"])

    app.register_blueprint(dashboard_bp)
    app.register_blueprint(camera_bp)
    app.register_blueprint(events_bp)

    if not app.config.get("TESTING"):
        from services.ai_worker import start_ai_worker

        start_ai_worker()

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host=Config.HOST, port=Config.PORT, debug=Config.DEBUG)
