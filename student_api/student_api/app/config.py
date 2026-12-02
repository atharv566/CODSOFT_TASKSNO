"""Application configuration.

Values can be overridden with environment variables or by passing a dict to
``create_app(config)`` (the test-suite does the latter).
"""
import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Config:
    # Path to the SQLite database file.
    DATABASE = os.environ.get(
        "DATABASE_PATH", os.path.join(BASE_DIR, "instance", "students.db")
    )
    # Pagination limits applied to every list endpoint.
    DEFAULT_PER_PAGE = 10
    MAX_PER_PAGE = 100
