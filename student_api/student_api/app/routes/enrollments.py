"""Enrollment endpoints (link table between students and courses).

    POST   /api/enrollments                     enroll a student in a course
    GET    /api/enrollments                     list (q, student_id, course_id, status,
                                                      sort, order, page, per_page)
    GET    /api/enrollments/<id>                retrieve
    PUT    /api/enrollments/<id>                replace mutable fields (status required)
    PATCH  /api/enrollments/<id>                partial update (status and/or grade)
    DELETE /api/enrollments/<id>                remove the enrollment
    GET    /api/students/<id>/enrollments       a student's enrollments
    GET    /api/courses/<id>/enrollments        a course's roster

Rules: a student can enroll in a course once (409), a course cannot exceed its
capacity (409), and a grade may only be set on a "completed" enrollment (422).
"""
import sqlite3

from flask import Blueprint, jsonify, request, url_for

from ..db import get_db, update_row, write_transaction
from ..errors import ApiError
from ..utils import int_arg, paginated_query, search_clause, utcnow
from ..validators import (ENROLLMENT_CREATE_SPEC, ENROLLMENT_STATUSES,
                          ENROLLMENT_UPDATE_SPEC, get_json_body, validate)

bp = Blueprint("enrollments", __name__, url_prefix="/api")

COLUMNS = ("e.id, e.student_id, e.course_id, e.status, e.grade, e.enrolled_at, e.updated_at, "
           "s.first_name || ' ' || s.last_name AS student_name, "
           "c.code AS course_code, c.title AS course_title")
SOURCE = ("enrollments e JOIN students s ON s.id = e.student_id "
          "JOIN courses c ON c.id = e.course_id")

SORTABLE = {
    "id": "e.id",
    "enrolled_at": "e.enrolled_at",
    "status": "e.status",
    "grade": "e.grade",
    "student_name": "LOWER(student_name)",
    "course_code": "course_code",
}


def _get_or_404(db, enrollment_id):
    row = db.execute(f"SELECT {COLUMNS} FROM {SOURCE} WHERE e.id = ?",
                     (enrollment_id,)).fetchone()
    if row is None:
        raise ApiError(404, "not_found", f"Enrollment {enrollment_id} not found.")
    return dict(row)


def _require(db, table, row_id, label):
    """404 unless the referenced student/course exists (``table`` is a fixed literal)."""
    if db.execute(f"SELECT 1 FROM {table} WHERE id = ?", (row_id,)).fetchone() is None:
        raise ApiError(404, "not_found", f"{label} {row_id} not found.",
                       {f"{label.lower()}_id": "No record with this id."})


def _ensure_seat(db, course_id):
    row = db.execute(
        "SELECT capacity, (SELECT COUNT(*) FROM enrollments "
        "WHERE course_id = courses.id AND status = 'enrolled') AS taken "
        "FROM courses WHERE id = ?", (course_id,)).fetchone()
    if row["taken"] >= row["capacity"]:
        raise ApiError(409, "course_full",
                       f"Course is full ({row['taken']}/{row['capacity']} seats taken).")


def _check_grade_rule(status, grade):
    if grade is not None and status != "completed":
        raise ApiError(422, "validation_error", "Invalid input.",
                       {"grade": "A grade can only be set when status is 'completed'."})


def _list(extra_where=(), extra_params=()):
    args = request.args
    where, params = list(extra_where), list(extra_params)

    q = args.get("q", "").strip()
    if q:
        sql, like_params = search_clause(
            ["s.first_name || ' ' || s.last_name", "s.email", "c.code", "c.title"], q)
        where.append(sql)
        params += like_params

    for name, column in (("student_id", "e.student_id"), ("course_id", "e.course_id")):
        value = int_arg(args, name, minimum=1)
        if value is not None:
            where.append(f"{column} = ?")
            params.append(value)

    status = args.get("status")
    if status:
        if status not in ENROLLMENT_STATUSES:
            raise ApiError(400, "invalid_query", "Invalid query parameter 'status'.",
                           {"status": "Must be one of: " + ", ".join(ENROLLMENT_STATUSES) + "."})
        where.append("e.status = ?")
        params.append(status)

    return jsonify(paginated_query(
        get_db(), columns=COLUMNS, source=SOURCE, where=where, params=params,
        sortable=SORTABLE, default_sort=("id", "asc"), serialize=dict))


@bp.get("/enrollments")
def list_enrollments():
    return _list()


@bp.get("/students/<int:student_id>/enrollments")
def list_student_enrollments(student_id):
    _require(get_db(), "students", student_id, "Student")
    return _list(["e.student_id = ?"], [student_id])


@bp.get("/courses/<int:course_id>/enrollments")
def list_course_enrollments(course_id):
    _require(get_db(), "courses", course_id, "Course")
    return _list(["e.course_id = ?"], [course_id])


@bp.post("/enrollments")
def create_enrollment():
    data = validate(get_json_body(), ENROLLMENT_CREATE_SPEC)
    status = data.get("status", "enrolled")
    grade = data.get("grade")
    _check_grade_rule(status, grade)
    now = utcnow()
    try:
        with write_transaction() as db:
            _require(db, "students", data["student_id"], "Student")
            _require(db, "courses", data["course_id"], "Course")
            if status == "enrolled":
                _ensure_seat(db, data["course_id"])
            cur = db.execute(
                "INSERT INTO enrollments (student_id, course_id, status, grade, "
                "enrolled_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (data["student_id"], data["course_id"], status, grade, now, now))
            new_id = cur.lastrowid
    except sqlite3.IntegrityError:
        raise ApiError(409, "conflict",
                       "This student already has an enrollment record for this course.") from None

    response = jsonify(_get_or_404(get_db(), new_id))
    response.status_code = 201
    response.headers["Location"] = url_for("enrollments.get_enrollment", enrollment_id=new_id)
    return response


@bp.get("/enrollments/<int:enrollment_id>")
def get_enrollment(enrollment_id):
    return jsonify(_get_or_404(get_db(), enrollment_id))


def _update(enrollment_id, partial):
    data = validate(get_json_body(), ENROLLMENT_UPDATE_SPEC, partial=partial)
    with write_transaction() as db:
        current = _get_or_404(db, enrollment_id)
        status = data.get("status", current["status"])
        if "grade" in data:
            grade = data["grade"]
        else:
            grade = current["grade"] if partial else None  # PUT replaces the record
        _check_grade_rule(status, grade)
        if status == "enrolled" and current["status"] != "enrolled":
            _ensure_seat(db, current["course_id"])  # e.g. re-enrolling after a drop
        update_row(db, "enrollments", enrollment_id, {"status": status, "grade": grade})
    return jsonify(_get_or_404(get_db(), enrollment_id))


@bp.put("/enrollments/<int:enrollment_id>")
def replace_enrollment(enrollment_id):
    return _update(enrollment_id, partial=False)


@bp.patch("/enrollments/<int:enrollment_id>")
def update_enrollment(enrollment_id):
    return _update(enrollment_id, partial=True)


@bp.delete("/enrollments/<int:enrollment_id>")
def delete_enrollment(enrollment_id):
    with write_transaction() as db:
        _get_or_404(db, enrollment_id)
        db.execute("DELETE FROM enrollments WHERE id = ?", (enrollment_id,))
    return "", 204
