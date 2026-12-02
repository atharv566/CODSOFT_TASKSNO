def test_health_and_index(client):
    assert client.get("/api/health").get_json() == {"status": "ok"}
    assert client.get("/api").status_code == 200


# ---------------------------------------------------------------- create / read
def test_create_student(client):
    resp = client.post("/api/students", json={
        "first_name": "  Asha ", "last_name": "Verma", "email": "ASHA@Example.com",
        "date_of_birth": "2003-05-14", "phone": "+91 98765 43210"})
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["email"] == "asha@example.com"       # normalised
    assert body["first_name"] == "Asha"               # trimmed
    assert resp.headers["Location"].endswith(f"/api/students/{body['id']}")
    assert client.get(f"/api/students/{body['id']}").get_json() == body


def test_create_reports_all_validation_errors_at_once(client):
    resp = client.post("/api/students", json={
        "first_name": "", "last_name": "R2D2", "email": "not-an-email",
        "date_of_birth": "2999-01-01", "phone": "abc", "extra": 1})
    assert resp.status_code == 422
    err = resp.get_json()["error"]
    assert err["code"] == "validation_error"
    assert set(err["details"]) == {"first_name", "last_name", "email",
                                   "date_of_birth", "phone", "extra"}


def test_missing_required_fields(client):
    resp = client.post("/api/students", json={})
    assert resp.status_code == 422
    assert set(resp.get_json()["error"]["details"]) == {
        "first_name", "last_name", "email", "date_of_birth"}


def test_invalid_dates_and_types(client, make_student):
    for bad in ("2003-02-30", "14-05-2003", "20030514", 20030514, None):
        resp = client.post("/api/students", json={
            "first_name": "A", "last_name": "B", "email": "a@b.co", "date_of_birth": bad})
        assert resp.status_code == 422, bad


def test_malformed_json_is_400(client):
    resp = client.post("/api/students", data="{oops", content_type="application/json")
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "invalid_json"
    assert client.post("/api/students", json=[1, 2]).status_code == 400


def test_duplicate_email_is_409_case_insensitive(client, make_student):
    make_student(email="dup@example.com")
    resp = client.post("/api/students", json={
        "first_name": "B", "last_name": "C", "email": "DUP@example.com",
        "date_of_birth": "2000-01-01"})
    assert resp.status_code == 409


def test_get_unknown_student_is_404(client):
    resp = client.get("/api/students/999")
    assert resp.status_code == 404
    assert resp.get_json()["error"]["code"] == "not_found"


# ---------------------------------------------------------------- update / delete
def test_put_replaces_and_requires_all_fields(client, make_student):
    s = make_student(phone="+91 98765 43210")
    payload = {"first_name": "New", "last_name": "Name", "email": "new@example.com",
               "date_of_birth": "2001-01-01"}
    resp = client.put(f"/api/students/{s['id']}", json=payload)
    assert resp.status_code == 200
    assert resp.get_json()["phone"] is None            # omitted field is reset
    assert client.put(f"/api/students/{s['id']}", json={"first_name": "X"}).status_code == 422


def test_patch_partial_update(client, make_student):
    s = make_student()
    resp = client.patch(f"/api/students/{s['id']}", json={"last_name": "Sharma"})
    body = resp.get_json()
    assert resp.status_code == 200
    assert body["last_name"] == "Sharma" and body["first_name"] == s["first_name"]
    assert client.patch(f"/api/students/{s['id']}", json={}).status_code == 422
    assert client.patch(f"/api/students/{s['id']}", json={"id": 5}).status_code == 422


def test_update_to_taken_email_is_409(client, make_student):
    a, b = make_student(), make_student()
    resp = client.patch(f"/api/students/{b['id']}", json={"email": a["email"]})
    assert resp.status_code == 409


def test_update_unknown_student_is_404(client):
    assert client.patch("/api/students/42", json={"first_name": "X"}).status_code == 404


def test_delete_student(client, make_student):
    s = make_student()
    assert client.delete(f"/api/students/{s['id']}").status_code == 204
    assert client.get(f"/api/students/{s['id']}").status_code == 404
    assert client.delete(f"/api/students/{s['id']}").status_code == 404


# ---------------------------------------------------------------- list features
def test_pagination(client, make_student):
    for _ in range(25):
        make_student()
    body = client.get("/api/students?page=3&per_page=10").get_json()
    assert len(body["data"]) == 5
    assert body["meta"] == {"page": 3, "per_page": 10, "total": 25,
                            "total_pages": 3, "sort": "id", "order": "asc"}
    assert client.get("/api/students?page=99").get_json()["data"] == []


def test_sorting(client, make_student):
    for name in ("Charlie", "alice", "Bob"):
        make_student(first_name=name)
    names = lambda qs: [s["first_name"] for s in client.get(f"/api/students?{qs}").get_json()["data"]]
    assert names("sort=first_name") == ["alice", "Bob", "Charlie"]    # case-insensitive
    assert names("sort=first_name&order=desc") == ["Charlie", "Bob", "alice"]


def test_search_and_filters(client, make_student):
    make_student(first_name="Asha", last_name="Verma", date_of_birth="2001-03-01")
    make_student(first_name="Ravi", last_name="Kumar", date_of_birth="2004-07-09")
    make_student(first_name="Meera", last_name="Verma", date_of_birth="2006-11-30")

    def total(qs):
        return client.get(f"/api/students?{qs}").get_json()["meta"]["total"]

    assert total("q=verma") == 2
    assert total("q=asha%20verma") == 1                 # full-name search
    assert total("last_name=KUMAR") == 1
    assert total("born_after=2004-01-01") == 2
    assert total("born_after=2004-01-01&born_before=2005-01-01") == 1
    assert total("q=verma&born_after=2005-01-01") == 1  # filters combine


def test_filter_by_course(client, make_student, make_course, enroll):
    a, b, course = make_student(), make_student(), make_course()
    enroll(a, course)
    body = client.get(f"/api/students?course_id={course['id']}").get_json()
    assert [s["id"] for s in body["data"]] == [a["id"]]


def test_search_wildcards_are_literal(client, make_student):
    make_student(first_name="Asha")
    assert client.get("/api/students?q=%25").get_json()["meta"]["total"] == 0   # "%"
    assert client.get("/api/students?q=_").get_json()["meta"]["total"] == 0     # "_"


def test_invalid_query_params_are_400(client):
    for qs in ("page=0", "page=abc", "per_page=1000", "sort=password",
               "order=sideways", "born_after=yesterday", "course_id=x"):
        resp = client.get(f"/api/students?{qs}")
        assert resp.status_code == 400, qs
        assert resp.get_json()["error"]["code"] == "invalid_query"


def test_sort_param_cannot_inject_sql(client, make_student):
    make_student()
    resp = client.get("/api/students?sort=id;DROP TABLE students")
    assert resp.status_code == 400
    assert client.get("/api/students").get_json()["meta"]["total"] == 1


# ---------------------------------------------------------------- generic errors
def test_unknown_route_and_method_are_json(client):
    r404 = client.get("/api/nope")
    assert r404.status_code == 404 and "error" in r404.get_json()
    r405 = client.post("/api/students/1")
    assert r405.status_code == 405 and r405.get_json()["error"]["code"] == "method_not_allowed"
    assert client.get("/api/students/abc").status_code == 404
