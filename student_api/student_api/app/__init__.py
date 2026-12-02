"""Student Record Management API -- application factory."""
import os

from flask import Flask, jsonify

from . import db
from .config import Config
from .errors import register_error_handlers


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if config:
        app.config.update(config)

    app.json.sort_keys = False          # keep our field order in responses
    app.url_map.strict_slashes = False  # /api/students and /api/students/ both work

    os.makedirs(os.path.dirname(os.path.abspath(app.config["DATABASE"])), exist_ok=True)
    db.init_app(app)
    register_error_handlers(app)

    from .routes import courses, enrollments, students

    for module in (students, courses, enrollments):
        app.register_blueprint(module.bp)

    @app.get("/api/health")
    def health():
        db.get_db().execute("SELECT 1")
        return jsonify({"status": "ok"})

    @app.get("/api")
    def index():
        return jsonify({
            "name": "Student Record Management API",
            "version": "1.0",
            "resources": ["/api/students", "/api/courses", "/api/enrollments"],
            "health": "/api/health",
        })

    with app.app_context():
        db.init_db()

    return app
