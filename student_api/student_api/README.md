# Student Record Management API

A REST backend for managing **students**, **courses** and **enrollments**, built with
**Flask** and **SQLite** (standard-library `sqlite3`, parameterized SQL, no ORM).

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python run.py                      # http://127.0.0.1:5000/api
pytest                             # run the test suite
```

Environment variables: `DATABASE_PATH` (default `instance/students.db`), `PORT` (default `5000`),
`FLASK_DEBUG=1`.

## Project layout

```
app/
  __init__.py        application factory, blueprint registration
  config.py          settings (DB path, pagination limits)
  schema.sql         tables, constraints, indexes
  db.py              connection handling, atomic write transactions
  errors.py          ApiError + JSON handlers for every error type
  validators.py      field checks and per-resource specs
  utils.py           query-string parsing, search, sorting, pagination
  routes/            students.py, courses.py, enrollments.py
tests/               pytest suite (38 tests)
run.py               dev entry point
```

## Data model

```
students (id, first_name, last_name, email UNIQUE, date_of_birth, phone, created_at, updated_at)
courses  (id, code UNIQUE, title, description, credits 1-10, capacity 1-1000, created_at, updated_at)
enrollments (id, student_id -> students, course_id -> courses, status, grade, enrolled_at, updated_at,
             UNIQUE(student_id, course_id))
```

Deleting a student cascades to their enrollments. Foreign keys are enabled on every connection.

## Endpoints

| Method | Path | Description |
|---|---|---|
| POST | `/api/students` | Create a student (201 + `Location`) |
| GET | `/api/students` | List: search, filter, sort, paginate |
| GET | `/api/students/{id}` | Retrieve |
| PUT | `/api/students/{id}` | Replace (all required fields) |
| PATCH | `/api/students/{id}` | Partial update |
| DELETE | `/api/students/{id}` | Delete (204) |
| GET | `/api/students/{id}/enrollments` | A student's enrollments |
| POST / GET | `/api/courses` | Create / list courses |
| GET / PUT / PATCH / DELETE | `/api/courses/{id}` | Retrieve / replace / update / delete |
| GET | `/api/courses/{id}/enrollments` | A course's roster |
| POST / GET | `/api/enrollments` | Enroll a student / list enrollments |
| GET / PUT / PATCH / DELETE | `/api/enrollments/{id}` | Retrieve / update / remove |
| GET | `/api/health` | Liveness check |

### Query parameters (list endpoints)

All lists accept `page` (default 1), `per_page` (default 10, max 100), `sort` and `order` (`asc`/`desc`).

| Resource | `q` searches | Filters | Sortable fields |
|---|---|---|---|
| students | first/last/full name, email | `last_name`, `born_after`, `born_before`, `course_id` | id, first_name, last_name, email, date_of_birth, created_at |
| courses | code, title, description | `min_credits`, `max_credits`, `available` (true = seats left) | id, code, title, credits, capacity, enrolled_count, created_at |
| enrollments | student name/email, course code/title | `student_id`, `course_id`, `status` | id, enrolled_at, status, grade, student_name, course_code |

List responses:

```json
{"data": [ ... ],
 "meta": {"page": 1, "per_page": 10, "total": 25, "total_pages": 3, "sort": "id", "order": "asc"}}
```

Single-resource responses are the object itself. Courses include computed `enrolled_count` and
`seats_available`.

### Validation rules

| Field | Rule |
|---|---|
| student names | 1-50 letters; spaces, `'`, `.`, `-` allowed between letters |
| email | valid format, max 254, stored lower-case, unique (case-insensitive) |
| date_of_birth | real `YYYY-MM-DD` date, not in the future, age 5-120 |
| phone | optional, 7-15 digits, optional `+`, spaces, `()`, `-` |
| course code | 2-5 letters + 3 digits (`cs101` is stored as `CS101`), unique |
| credits / capacity | integers (not strings, floats or booleans): 1-10 / 1-1000 |
| enrollment status | `enrolled`, `completed` or `dropped` |
| grade | number 0-100 or `null`; only allowed when status is `completed` |

Strings are trimmed, unknown fields are rejected, and **all** errors are reported in one response.

### Business rules

- A student can have only one enrollment record per course (409).
- A course cannot exceed its capacity; only `enrolled` records take a seat (409 `course_full`).
  Re-enrolling after a drop re-checks capacity.
- Capacity cannot be lowered below the current `enrolled_count` (409).
- Deleting a course that has enrollments returns 409 unless `?force=true` (then they are deleted too).
- Only `status` and `grade` of an enrollment can change; to move a student, delete and re-create.
- Writes run in `BEGIN IMMEDIATE` transactions so capacity checks cannot race.

## Status codes and errors

| Code | When |
|---|---|
| 200 / 201 / 204 | success / created / deleted |
| 400 | malformed JSON body, or invalid query parameter (`page`, `sort`, filters, ...) |
| 404 | unknown resource or route; a referenced student/course in an enrollment does not exist |
| 405 | method not allowed |
| 409 | duplicate email / course code / enrollment, course full, capacity or delete conflict |
| 422 | body is valid JSON but fails validation |
| 500 | unexpected error (logged; details are not leaked) |

Every error has the same shape:

```json
{"error": {"status": 422, "code": "validation_error", "message": "Invalid input.",
           "details": {"email": "Must be a valid email address."}}}
```

## Examples

```bash
curl -X POST localhost:5000/api/students -H 'Content-Type: application/json' \
  -d '{"first_name":"Asha","last_name":"Verma","email":"asha@example.com","date_of_birth":"2003-05-14"}'

curl -X POST localhost:5000/api/courses -H 'Content-Type: application/json' \
  -d '{"code":"CS101","title":"Intro to Programming","credits":4,"capacity":30}'

curl -X POST localhost:5000/api/enrollments -H 'Content-Type: application/json' \
  -d '{"student_id":1,"course_id":1}'

curl 'localhost:5000/api/students?q=verma&sort=date_of_birth&order=desc&page=1&per_page=5'
curl 'localhost:5000/api/courses?available=true&min_credits=3'
curl -X PATCH localhost:5000/api/enrollments/1 -H 'Content-Type: application/json' \
  -d '{"status":"completed","grade":88.5}'
```

## Design notes

- **SQL safety:** every value is a bound parameter; `sort` is checked against a per-resource
  whitelist, and `LIKE` wildcards in search terms are escaped so `%` and `_` match literally.
- **Moving to PostgreSQL/MySQL or an ORM:** SQL is confined to `routes/` and `db.py`; the schema is
  standard SQL apart from SQLite's `AUTOINCREMENT`.
- **Not included (out of scope):** authentication, rate limiting, CORS. For production, run behind
  gunicorn/waitress rather than `run.py`.
