"""Uniform JSON error responses.

Every error returned by the API has the same shape::

    {"error": {"status": 422, "code": "validation_error",
               "message": "Invalid input.", "details": {"email": "..."}}}
"""
from flask import jsonify
from werkzeug.exceptions import HTTPException


class ApiError(Exception):
    """Raise anywhere in a request to produce a clean JSON error response."""

    def __init__(self, status, code, message, details=None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details


def error_response(status, code, message, details=None):
    body = {"error": {"status": status, "code": code, "message": message}}
    if details:
        body["error"]["details"] = details
    return jsonify(body), status


def register_error_handlers(app):
    @app.errorhandler(ApiError)
    def handle_api_error(err):
        return error_response(err.status, err.code, err.message, err.details)

    @app.errorhandler(HTTPException)
    def handle_http_error(err):
        # 404 unknown route, 405 wrong method, 413, etc. -- keep them JSON too.
        code = err.name.lower().replace(" ", "_")
        return error_response(err.code, code, err.description)

    @app.errorhandler(Exception)
    def handle_unexpected(err):
        app.logger.exception("Unhandled error: %s", err)
        return error_response(500, "internal_error", "An unexpected error occurred.")
