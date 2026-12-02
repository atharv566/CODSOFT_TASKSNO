import itertools

import pytest

from app import create_app

_counter = itertools.count(1)


@pytest.fixture
def client(tmp_path):
    """A test client backed by a fresh, throw-away SQLite file."""
    app = create_app({"DATABASE": str(tmp_path / "test.db"), "TESTING": True})
    return app.test_client()


@pytest.fixture
def make_student(client):
    def _make(**overrides):
        n = next(_counter)
        payload = {"first_name": "Asha", "last_name": "Verma",
                   "email": f"student{n}@example.com", "date_of_birth": "2003-05-14"}
        payload.update(overrides)
        resp = client.post("/api/students", json=payload)
        assert resp.status_code == 201, resp.get_json()
        return resp.get_json()
    return _make


@pytest.fixture
def make_course(client):
    def _make(**overrides):
        n = next(_counter)
        payload = {"code": f"CS{100 + n}", "title": f"Course {n}", "credits": 3, "capacity": 30}
        payload.update(overrides)
        resp = client.post("/api/courses", json=payload)
        assert resp.status_code == 201, resp.get_json()
        return resp.get_json()
    return _make


@pytest.fixture
def enroll(client):
    def _enroll(student, course, **extra):
        return client.post("/api/enrollments",
                           json={"student_id": student["id"], "course_id": course["id"], **extra})
    return _enroll
