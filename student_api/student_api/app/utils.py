"""Shared helpers: timestamps, query-string parsing, search, sorting, pagination."""
import math
from datetime import datetime, timezone

from flask import current_app, request

from .errors import ApiError
from .validators import parse_iso_date


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------------------------
# Query-string parsing -- every problem becomes a 400 naming the parameter
# --------------------------------------------------------------------------
def _query_error(name, message):
    return ApiError(400, "invalid_query", f"Invalid query parameter '{name}'.", {name: message})


def int_arg(args, name, minimum=None, maximum=None):
    raw = args.get(name)
    if raw is None or raw == "":
        return None
    try:
        value = int(raw)
    except ValueError:
        raise _query_error(name, "Must be an integer.") from None
    if minimum is not None and value < minimum:
        raise _query_error(name, f"Must be at least {minimum}.")
    if maximum is not None and value > maximum:
        raise _query_error(name, f"Must be at most {maximum}.")
    return value


def bool_arg(args, name):
    raw = args.get(name)
    if raw is None or raw == "":
        return None
    lowered = raw.lower()
    if lowered in ("true", "1", "yes"):
        return True
    if lowered in ("false", "0", "no"):
        return False
    raise _query_error(name, "Must be true or false.")


def date_arg(args, name):
    raw = args.get(name)
    if raw is None or raw == "":
        return None
    try:
        return parse_iso_date(raw).isoformat()
    except ValueError as exc:
        raise _query_error(name, str(exc)) from None


# --------------------------------------------------------------------------
# Search
# --------------------------------------------------------------------------
def escape_like(term):
    """Make %, _ and \\ in user input match literally inside a LIKE pattern."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_clause(columns, term):
    """Case-insensitive 'contains' search across several SQL expressions."""
    like = f"%{escape_like(term.lower())}%"
    sql = "(" + " OR ".join(f"LOWER({col}) LIKE ? ESCAPE '\\'" for col in columns) + ")"
    return sql, [like] * len(columns)


# --------------------------------------------------------------------------
# Sorting + pagination
# --------------------------------------------------------------------------
def parse_pagination(args):
    cfg = current_app.config
    page = int_arg(args, "page", minimum=1) or 1
    per_page = int_arg(args, "per_page", minimum=1, maximum=cfg["MAX_PER_PAGE"]) \
        or cfg["DEFAULT_PER_PAGE"]
    return page, per_page


def parse_sorting(args, sortable, default):
    """Return (public_field, 'ASC'|'DESC'); ``sortable`` is the whitelist."""
    field = args.get("sort") or default[0]
    order = (args.get("order") or default[1]).lower()
    if field not in sortable:
        raise _query_error("sort", "Must be one of: " + ", ".join(sortable) + ".")
    if order not in ("asc", "desc"):
        raise _query_error("order", "Must be 'asc' or 'desc'.")
    return field, order.upper()


def paginated_query(db, *, columns, source, where, params, sortable, default_sort, serialize):
    """Run a filtered, sorted, paginated SELECT and build the list envelope.

    ``sortable`` maps public field names to SQL expressions. Because the ORDER BY
    text is taken from this whitelist (never from the request), sorting cannot be
    used for SQL injection. ``id`` is always appended as a tie-breaker so paging
    is stable.
    """
    page, per_page = parse_pagination(request.args)
    sort, direction = parse_sorting(request.args, sortable, default_sort)

    where_sql = f" WHERE {' AND '.join(where)}" if where else ""
    total = db.execute(f"SELECT COUNT(*) FROM {source}{where_sql}", params).fetchone()[0]
    rows = db.execute(
        f"SELECT {columns} FROM {source}{where_sql} "
        f"ORDER BY {sortable[sort]} {direction}, {sortable['id']} ASC LIMIT ? OFFSET ?",
        [*params, per_page, (page - 1) * per_page],
    ).fetchall()

    return {
        "data": [serialize(row) for row in rows],
        "meta": {
            "page": page,
            "per_page": per_page,
            "total": total,
            "total_pages": math.ceil(total / per_page),
            "sort": sort,
            "order": direction.lower(),
        },
    }
