"""Student endpoints: CRUD plus search, filtering, sorting and pagination.

    POST   /api/students          create
    GET    /api/students          list (q, last_name, born_after, born_before,
                                        course_id, sort, order, page, per_page)
    GET    /api/students/<id>     retrieve
    PUT    /api/students/<id>     replace (all fields required)
    PATCH  /api/students/<id>     partial update
    DELETE /api/students/<id>     delete (also removes the student's enrollments)
"""
import sqlite3

from flask import Blueprint, jsonify, request, url_for

from ..db import get_db, update_row, write_transaction
from ..errors import ApiError
from ..utils import date_arg, int_arg, paginated_query, search_clause, utcnow
from ..validators import STUDENT_SPEC, get_json_body, validate

bp = Blueprint("students", __name__, url_prefix="/api/students")

# public sort field -> SQL expression (whitelist)
SORTABLE = {
    "id": "id",
    "first_name": "LOWER(first_name)",
    "last_name": "LOWER(last_name)",
    "email": "email",
    "date_of_birth": "date_of_birth",
    "created_at": "created_at",
}


def _get_or_404(db, student_id):
    row = db.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
    if row is None:
        raise ApiError(404, "not_found", f"Student {student_id} not found.")
    return dict(row)


def _duplicate_email():
    return ApiError(409, "conflict", "A student with this email already exists.",
                    {"email": "Already in use."})


@bp.get("")
def list_students():
    args = request.args
    where, params = [], []

    q = args.get("q", "").strip()
    if q:
        sql, like_params = search_clause(
            ["first_name", "last_name", "email", "first_name || ' ' || last_name"], q)
        where.append(sql)
        params += like_params

    last_name = args.get("last_name", "").strip()
    if last_name:
        where.append("LOWER(last_name) = ?")
        params.append(last_name.lower())

    born_after = date_arg(args, "born_after")
    if born_after:
        where.append("date_of_birth >= ?")
        params.append(born_after)

    born_before = date_arg(args, "born_before")
    if born_before:
        where.append("date_of_birth <= ?")
        params.append(born_before)

    course_id = int_arg(args, "course_id", minimum=1)
    if course_id is not None:  # students having an enrollment record in this course
        where.append("EXISTS (SELECT 1 FROM enrollments e "
                     "WHERE e.student_id = students.id AND e.course_id = ?)")
        params.append(course_id)

    return jsonify(paginated_query(
        get_db(), columns="*", source="students", where=where, params=params,
        sortable=SORTABLE, default_sort=("id", "asc"), serialize=dict))


@bp.post("")
def create_student():
    data = validate(get_json_body(), STUDENT_SPEC)
    data.setdefault("phone", None)
    now = utcnow()
    try:
        with write_transaction() as db:
            cur = db.execute(
                "INSERT INTO students (first_name, last_name, email, date_of_birth, phone, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (data["first_name"], data["last_name"], data["email"],
                 data["date_of_birth"], data["phone"], now, now))
            new_id = cur.lastrowid
    except sqlite3.IntegrityError:
        raise _duplicate_email() from None

    response = jsonify(_get_or_404(get_db(), new_id))
    response.status_code = 201
    response.headers["Location"] = url_for("students.get_student", student_id=new_id)
    return response


@bp.get("/<int:student_id>")
def get_student(student_id):
    return jsonify(_get_or_404(get_db(), student_id))


def _update(student_id, partial):
    data = validate(get_json_body(), STUDENT_SPEC, partial=partial)
    if not partial:
        data.setdefault("phone", None)  # PUT replaces the whole record
    try:
        with write_transaction() as db:
            _get_or_404(db, student_id)
            update_row(db, "students", student_id, data)
    except sqlite3.IntegrityError:
        raise _duplicate_email() from None
    return jsonify(_get_or_404(get_db(), student_id))


@bp.put("/<int:student_id>")
def replace_student(student_id):
    return _update(student_id, partial=False)


@bp.patch("/<int:student_id>")
def update_student(student_id):
    return _update(student_id, partial=True)


@bp.delete("/<int:student_id>")
def delete_student(student_id):
    with write_transaction() as db:
        _get_or_404(db, student_id)
        db.execute("DELETE FROM students WHERE id = ?", (student_id,))  # cascades
    return "", 204
