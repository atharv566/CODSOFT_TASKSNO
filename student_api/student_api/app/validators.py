"""Input validation.

Each resource has a *spec*: ``{field: (required, check_function)}``.  A check
function takes the raw JSON value and returns the cleaned value (trimmed,
normalised) or raises ``ValueError`` with a human-readable message.
``validate`` runs a whole payload through a spec and reports **all** problems
at once as a 422 response, so clients can fix everything in one round trip.
"""
import re
from datetime import date

from flask import request

from .errors import ApiError

ENROLLMENT_STATUSES = ("enrolled", "completed", "dropped")

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")
NAME_RE = re.compile(r"^[^\W\d_]+(?:[ '.\-][^\W\d_]+)*$")  # letters, with ' . - and spaces between
PHONE_RE = re.compile(r"^\+?[0-9][0-9 ()\-]{5,19}$")
COURSE_CODE_RE = re.compile(r"^[A-Z]{2,5}[0-9]{3}$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# --------------------------------------------------------------------------
# Request body
# --------------------------------------------------------------------------
def get_json_body():
    """Return the request body as a dict or raise 400 for malformed JSON."""
    data = request.get_json(silent=True, force=True)
    if data is None:
        raise ApiError(400, "invalid_json", "Request body must be valid JSON.")
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_json", "Request body must be a JSON object.")
    return data


# --------------------------------------------------------------------------
# Field-level checks (factories returning check functions)
# --------------------------------------------------------------------------
def text(min_len=1, max_len=100, pattern=None, pattern_msg="Has an invalid format.",
         nullable=False, lower=False, upper=False):
    def check(value):
        if value is None:
            if nullable:
                return None
            raise ValueError("Must not be null.")
        if not isinstance(value, str):
            raise ValueError("Must be a string.")
        value = " ".join(value.split())  # trim + collapse inner whitespace
        if value == "" and nullable:
            return None
        if len(value) < min_len:
            raise ValueError("Must not be empty." if min_len == 1
                             else f"Must be at least {min_len} characters.")
        if len(value) > max_len:
            raise ValueError(f"Must be at most {max_len} characters.")
        if lower:
            value = value.lower()
        if upper:
            value = value.upper()
        if pattern is not None and not pattern.match(value):
            raise ValueError(pattern_msg)
        return value
    return check


def email(value):
    value = text(max_len=254, pattern=EMAIL_RE,
                 pattern_msg="Must be a valid email address.", lower=True)(value)
    return value


def phone(value):
    value = text(max_len=20, pattern=PHONE_RE, nullable=True,
                 pattern_msg="Must be a valid phone number, e.g. +91 98765 43210.")(value)
    if value is not None and not 7 <= sum(c.isdigit() for c in value) <= 15:
        raise ValueError("Must contain between 7 and 15 digits.")
    return value


def integer(minimum, maximum):
    def check(value):
        # bool is a subclass of int in Python; reject it explicitly.
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("Must be an integer.")
        if not minimum <= value <= maximum:
            raise ValueError(f"Must be between {minimum} and {maximum}.")
        return value
    return check


def grade(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("Must be a number between 0 and 100, or null.")
    if not 0 <= value <= 100:
        raise ValueError("Must be between 0 and 100.")
    return round(float(value), 2)


def parse_iso_date(value):
    """Parse a strict YYYY-MM-DD string into a date (raises ValueError)."""
    if not isinstance(value, str) or not ISO_DATE_RE.match(value):
        raise ValueError("Must be a date in YYYY-MM-DD format.")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("Must be a real calendar date in YYYY-MM-DD format.") from None


def date_of_birth(value):
    born = parse_iso_date(value)
    today = date.today()
    if born > today:
        raise ValueError("Cannot be in the future.")
    age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    if age < 5:
        raise ValueError("Student must be at least 5 years old.")
    if age > 120:
        raise ValueError("Must be a plausible date of birth.")
    return born.isoformat()


def choice(options):
    def check(value):
        if value not in options:
            raise ValueError("Must be one of: " + ", ".join(options) + ".")
        return value
    return check


# --------------------------------------------------------------------------
# Resource specs:  field -> (required_on_create, check_function)
# --------------------------------------------------------------------------
STUDENT_SPEC = {
    "first_name": (True, text(max_len=50, pattern=NAME_RE,
                              pattern_msg="Must contain only letters, spaces, apostrophes, dots or hyphens.")),
    "last_name": (True, text(max_len=50, pattern=NAME_RE,
                             pattern_msg="Must contain only letters, spaces, apostrophes, dots or hyphens.")),
    "email": (True, email),
    "date_of_birth": (True, date_of_birth),
    "phone": (False, phone),
}

COURSE_SPEC = {
    "code": (True, text(max_len=8, pattern=COURSE_CODE_RE, upper=True,
                        pattern_msg="Must be 2-5 letters followed by 3 digits, e.g. CS101.")),
    "title": (True, text(max_len=100)),
    "description": (False, text(max_len=1000, nullable=True)),
    "credits": (True, integer(1, 10)),
    "capacity": (True, integer(1, 1000)),
}

ENROLLMENT_CREATE_SPEC = {
    "student_id": (True, integer(1, 2**63 - 1)),
    "course_id": (True, integer(1, 2**63 - 1)),
    "status": (False, choice(ENROLLMENT_STATUSES)),
    "grade": (False, grade),
}

# Only status and grade can change after creation; to move a student to a
# different course, delete the enrollment and create a new one.
ENROLLMENT_UPDATE_SPEC = {
    "status": (True, choice(ENROLLMENT_STATUSES)),
    "grade": (False, grade),
}


def validate(data, spec, partial=False):
    """Validate ``data`` against ``spec`` and return the cleaned dict.

    ``partial=True`` (PATCH) makes every field optional but still requires at
    least one valid field.  Unknown fields are rejected rather than silently
    ignored so typos don't go unnoticed.
    """
    errors, clean = {}, {}
    for field in data:
        if field not in spec:
            errors[field] = "Unknown field."
    for field, (required, check) in spec.items():
        if field not in data:
            if required and not partial:
                errors[field] = "This field is required."
            continue
        try:
            clean[field] = check(data[field])
        except ValueError as exc:
            errors[field] = str(exc)
    if errors:
        raise ApiError(422, "validation_error", "Invalid input.", errors)
    if partial and not clean:
        raise ApiError(422, "validation_error", "Invalid input.",
                       {"_": "Provide at least one field to update."})
    return clean
