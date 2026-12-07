"""Flask application entry point for the AI Smart Surveillance Dashboard."""

from flask import Flask, jsonify, request

from config import Config
from database.database import init_db
from routes.auth import auth_bp
from routes.camera import camera_bp
from routes.dashboard import dashboard_bp
from routes.events import events_bp
from routes.gateway import gateway_bp
from services.auth_service import get_csrf_token, validate_csrf_token


def create_app(config_object=Config) -> Flask:
    """Create and configure the Flask application instance."""
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_object)

    init_db(app.config["DATABASE_PATH"])

    app.jinja_env.globals["csrf_token"] = get_csrf_token

    @app.before_request
    def enforce_csrf():
        if request.method in {"POST", "PUT", "DELETE", "PATCH"}:
            # Gateway device endpoints authenticate via Bearer token, not browser cookies
            if request.path.startswith("/api/gateway/"):
                return None
            if not validate_csrf_token():
                return jsonify({"error": "Invalid or missing CSRF token."}), 403
        return None

    @app.errorhandler(413)
    def handle_payload_too_large(_err):
        return jsonify({"error": "Request payload exceeds 3MB limit."}), 413

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(camera_bp)
    app.register_blueprint(events_bp)
    app.register_blueprint(gateway_bp)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host=Config.HOST, port=Config.PORT, debug=Config.DEBUG)
