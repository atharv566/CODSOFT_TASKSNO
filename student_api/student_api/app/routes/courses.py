"""Course endpoints: CRUD plus search, filtering, sorting and pagination.

    POST   /api/courses           create
    GET    /api/courses           list (q, min_credits, max_credits, available,
                                        sort, order, page, per_page)
    GET    /api/courses/<id>      retrieve
    PUT    /api/courses/<id>      replace (all required fields)
    PATCH  /api/courses/<id>      partial update
    DELETE /api/courses/<id>      delete; 409 if enrollments exist unless ?force=true

Responses include ``enrolled_count`` (students with status "enrolled") and
``seats_available``.
"""
import sqlite3

from flask import Blueprint, jsonify, request, url_for

from ..db import get_db, update_row, write_transaction
from ..errors import ApiError
from ..utils import bool_arg, int_arg, paginated_query, search_clause, utcnow
from ..validators import COURSE_SPEC, get_json_body, validate

bp = Blueprint("courses", __name__, url_prefix="/api/courses")

ENROLLED_SQL = ("(SELECT COUNT(*) FROM enrollments e "
                "WHERE e.course_id = courses.id AND e.status = 'enrolled')")
COLUMNS = f"courses.*, {ENROLLED_SQL} AS enrolled_count"

SORTABLE = {
    "id": "courses.id",
    "code": "courses.code",
    "title": "LOWER(courses.title)",
    "credits": "courses.credits",
    "capacity": "courses.capacity",
    "enrolled_count": "enrolled_count",
    "created_at": "courses.created_at",
}


def _serialize(row):
    course = dict(row)
    course["seats_available"] = course["capacity"] - course["enrolled_count"]
    return course


def _get_or_404(db, course_id):
    row = db.execute(f"SELECT {COLUMNS} FROM courses WHERE id = ?", (course_id,)).fetchone()
    if row is None:
        raise ApiError(404, "not_found", f"Course {course_id} not found.")
    return _serialize(row)


def _duplicate_code():
    return ApiError(409, "conflict", "A course with this code already exists.",
                    {"code": "Already in use."})


@bp.get("")
def list_courses():
    args = request.args
    where, params = [], []

    q = args.get("q", "").strip()
    if q:
        sql, like_params = search_clause(
            ["courses.code", "courses.title", "courses.description"], q)
        where.append(sql)
        params += like_params

    min_credits = int_arg(args, "min_credits", minimum=1)
    if min_credits is not None:
        where.append("courses.credits >= ?")
        params.append(min_credits)

    max_credits = int_arg(args, "max_credits", minimum=1)
    if max_credits is not None:
        where.append("courses.credits <= ?")
        params.append(max_credits)

    available = bool_arg(args, "available")  # true = has seats left, false = full
    if available is not None:
        where.append(f"{ENROLLED_SQL} {'<' if available else '>='} courses.capacity")

    return jsonify(paginated_query(
        get_db(), columns=COLUMNS, source="courses", where=where, params=params,
        sortable=SORTABLE, default_sort=("id", "asc"), serialize=_serialize))


@bp.post("")
def create_course():
    data = validate(get_json_body(), COURSE_SPEC)
    data.setdefault("description", None)
    now = utcnow()
    try:
        with write_transaction() as db:
            cur = db.execute(
                "INSERT INTO courses (code, title, description, credits, capacity, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (data["code"], data["title"], data["description"], data["credits"],
                 data["capacity"], now, now))
            new_id = cur.lastrowid
    except sqlite3.IntegrityError:
        raise _duplicate_code() from None

    response = jsonify(_get_or_404(get_db(), new_id))
    response.status_code = 201
    response.headers["Location"] = url_for("courses.get_course", course_id=new_id)
    return response


@bp.get("/<int:course_id>")
def get_course(course_id):
    return jsonify(_get_or_404(get_db(), course_id))


def _update(course_id, partial):
    data = validate(get_json_body(), COURSE_SPEC, partial=partial)
    if not partial:
        data.setdefault("description", None)
    try:
        with write_transaction() as db:
            current = _get_or_404(db, course_id)
            new_capacity = data.get("capacity")
            if new_capacity is not None and new_capacity < current["enrolled_count"]:
                raise ApiError(
                    409, "conflict",
                    "Capacity cannot be lower than the number of enrolled students.",
                    {"capacity": f"{current['enrolled_count']} students are currently enrolled."})
            update_row(db, "courses", course_id, data)
    except sqlite3.IntegrityError:
        raise _duplicate_code() from None
    return jsonify(_get_or_404(get_db(), course_id))


@bp.put("/<int:course_id>")
def replace_course(course_id):
    return _update(course_id, partial=False)


@bp.patch("/<int:course_id>")
def update_course(course_id):
    return _update(course_id, partial=True)


@bp.delete("/<int:course_id>")
def delete_course(course_id):
    force = bool_arg(request.args, "force") or False
    with write_transaction() as db:
        _get_or_404(db, course_id)
        records = db.execute("SELECT COUNT(*) FROM enrollments WHERE course_id = ?",
                             (course_id,)).fetchone()[0]
        if records and not force:
            raise ApiError(
                409, "conflict",
                f"Course has {records} enrollment record(s). "
                "Retry with ?force=true to delete the course and its enrollments.",
                {"enrollments": records})
        db.execute("DELETE FROM courses WHERE id = ?", (course_id,))  # cascades
    return "", 204
