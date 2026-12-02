# ------------------------------------------------------------------- courses
def test_create_course_normalises_code(client):
    resp = client.post("/api/courses", json={
        "code": "cs101", "title": "Intro to CS", "credits": 4, "capacity": 2})
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["code"] == "CS101"
    assert body["enrolled_count"] == 0 and body["seats_available"] == 2


def test_course_validation(client):
    resp = client.post("/api/courses", json={
        "code": "X", "title": "", "credits": True, "capacity": 0})
    assert resp.status_code == 422
    assert set(resp.get_json()["error"]["details"]) == {"code", "title", "credits", "capacity"}
    # floats and numeric strings are not integers
    for bad in (3.5, "3"):
        assert client.post("/api/courses", json={
            "code": "CS999", "title": "T", "credits": bad, "capacity": 5}).status_code == 422


def test_duplicate_course_code_is_409(client, make_course):
    make_course(code="MA101")
    resp = client.post("/api/courses", json={
        "code": "ma101", "title": "Dup", "credits": 3, "capacity": 5})
    assert resp.status_code == 409


def test_course_put_patch_delete(client, make_course):
    c = make_course()
    assert client.patch(f"/api/courses/{c['id']}", json={"title": "Renamed"}).get_json()["title"] == "Renamed"
    put = client.put(f"/api/courses/{c['id']}", json={
        "code": "NEW101", "title": "T", "credits": 2, "capacity": 10})
    assert put.status_code == 200 and put.get_json()["description"] is None
    assert client.delete(f"/api/courses/{c['id']}").status_code == 204
    assert client.get(f"/api/courses/{c['id']}").status_code == 404


def test_course_search_filter_sort(client, make_course):
    make_course(code="CS101", title="Intro Programming", credits=2, capacity=5)
    make_course(code="CS201", title="Data Structures", credits=4, capacity=5)
    make_course(code="MA101", title="Calculus", description="limits and series", credits=3, capacity=5)

    def codes(qs):
        return [c["code"] for c in client.get(f"/api/courses?{qs}").get_json()["data"]]

    assert codes("q=programming") == ["CS101"]
    assert codes("q=series") == ["MA101"]                       # searches description too
    assert codes("min_credits=3&sort=credits&order=desc") == ["CS201", "MA101"]
    assert codes("max_credits=2") == ["CS101"]
    assert codes("sort=title") == ["MA101", "CS201", "CS101"]
    assert codes("sort=title&order=desc") == ["CS101", "CS201", "MA101"]


def test_course_sort_by_title_order(client, make_course):
    make_course(code="CS101", title="Zoology")
    make_course(code="CS102", title="algebra")
    resp = client.get("/api/courses?sort=title").get_json()
    assert [c["title"] for c in resp["data"]] == ["algebra", "Zoology"]


def test_delete_course_with_enrollments_needs_force(client, make_student, make_course, enroll):
    s, c = make_student(), make_course()
    enroll(s, c)
    resp = client.delete(f"/api/courses/{c['id']}")
    assert resp.status_code == 409
    assert client.delete(f"/api/courses/{c['id']}?force=true").status_code == 204
    assert client.get("/api/enrollments").get_json()["meta"]["total"] == 0   # cascaded


# --------------------------------------------------------------- enrollments
def test_enroll_student(client, make_student, make_course, enroll):
    s, c = make_student(first_name="Asha", last_name="Verma"), make_course(code="CS101", title="Intro")
    resp = enroll(s, c)
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["status"] == "enrolled" and body["grade"] is None
    assert body["student_name"] == "Asha Verma" and body["course_code"] == "CS101"
    assert resp.headers["Location"].endswith(f"/api/enrollments/{body['id']}")
    course = client.get(f"/api/courses/{c['id']}").get_json()
    assert course["enrolled_count"] == 1 and course["seats_available"] == c["capacity"] - 1


def test_enroll_errors(client, make_student, make_course, enroll):
    s, c = make_student(), make_course()
    assert enroll(s, c).status_code == 201
    assert enroll(s, c).status_code == 409                                    # duplicate
    assert client.post("/api/enrollments", json={"student_id": 999, "course_id": c["id"]}).status_code == 404
    assert client.post("/api/enrollments", json={"student_id": s["id"], "course_id": 999}).status_code == 404
    assert client.post("/api/enrollments", json={"student_id": "1", "course_id": c["id"]}).status_code == 422
    assert client.post("/api/enrollments", json={}).status_code == 422


def test_capacity_is_enforced_and_dropping_frees_a_seat(client, make_student, make_course, enroll):
    c = make_course(capacity=1)
    a, b = make_student(), make_student()
    first = enroll(a, c)
    full = enroll(b, c)
    assert full.status_code == 409 and full.get_json()["error"]["code"] == "course_full"

    client.patch(f"/api/enrollments/{first.get_json()['id']}", json={"status": "dropped"})
    assert enroll(b, c).status_code == 201
    # a can't silently re-enroll into the now-full course
    back = client.patch(f"/api/enrollments/{first.get_json()['id']}", json={"status": "enrolled"})
    assert back.status_code == 409


def test_cannot_shrink_capacity_below_enrolled(client, make_student, make_course, enroll):
    c = make_course(capacity=5)
    for _ in range(3):
        enroll(make_student(), c)
    assert client.patch(f"/api/courses/{c['id']}", json={"capacity": 2}).status_code == 409
    assert client.patch(f"/api/courses/{c['id']}", json={"capacity": 3}).status_code == 200


def test_grade_rules(client, make_student, make_course, enroll):
    s, c = make_student(), make_course()
    eid = enroll(s, c).get_json()["id"]
    assert client.patch(f"/api/enrollments/{eid}", json={"grade": 90}).status_code == 422   # not completed
    done = client.patch(f"/api/enrollments/{eid}", json={"status": "completed", "grade": 91.456})
    assert done.status_code == 200 and done.get_json()["grade"] == 91.46
    assert client.patch(f"/api/enrollments/{eid}", json={"grade": 120}).status_code == 422
    # leaving "completed" while a grade is set is rejected until grade is cleared
    assert client.patch(f"/api/enrollments/{eid}", json={"status": "dropped"}).status_code == 422
    ok = client.patch(f"/api/enrollments/{eid}", json={"status": "dropped", "grade": None})
    assert ok.status_code == 200 and ok.get_json()["grade"] is None


def test_enrollment_put_and_immutable_fields(client, make_student, make_course, enroll):
    s, c = make_student(), make_course()
    eid = enroll(s, c).get_json()["id"]
    assert client.put(f"/api/enrollments/{eid}", json={}).status_code == 422             # status required
    assert client.patch(f"/api/enrollments/{eid}", json={"student_id": 2}).status_code == 422
    assert client.put(f"/api/enrollments/{eid}", json={"status": "completed", "grade": 70}).status_code == 200
    assert client.put(f"/api/enrollments/{eid}", json={"status": "completed"}).get_json()["grade"] is None


def test_enrollment_list_filters_and_nested_routes(client, make_student, make_course, enroll):
    s1, s2 = make_student(first_name="Asha"), make_student(first_name="Ravi")
    c1, c2 = make_course(code="CS101"), make_course(code="CS102")
    enroll(s1, c1); enroll(s1, c2); enroll(s2, c1, status="completed", grade=80)

    def total(url):
        return client.get(url).get_json()["meta"]["total"]

    assert total("/api/enrollments") == 3
    assert total(f"/api/enrollments?student_id={s1['id']}") == 2
    assert total(f"/api/enrollments?course_id={c1['id']}&status=completed") == 1
    assert total("/api/enrollments?q=ravi") == 1
    assert total(f"/api/students/{s1['id']}/enrollments") == 2
    assert total(f"/api/courses/{c1['id']}/enrollments") == 2
    assert client.get("/api/enrollments?status=bogus").status_code == 400
    assert client.get("/api/students/999/enrollments").status_code == 404
    assert client.get("/api/courses/999/enrollments").status_code == 404
    by_grade = client.get("/api/enrollments?sort=grade&order=desc&per_page=1").get_json()
    assert by_grade["data"][0]["grade"] == 80 and by_grade["meta"]["total_pages"] == 3


def test_course_availability_filter(client, make_student, make_course, enroll):
    full, open_ = make_course(capacity=1, code="CS301"), make_course(capacity=5, code="CS302")
    enroll(make_student(), full)
    codes = lambda qs: [c["code"] for c in client.get(f"/api/courses?{qs}").get_json()["data"]]
    assert codes("available=true") == ["CS302"]
    assert codes("available=false") == ["CS301"]


def test_deleting_a_student_cascades_and_frees_seat(client, make_student, make_course, enroll):
    s, c = make_student(), make_course(capacity=1)
    enroll(s, c)
    client.delete(f"/api/students/{s['id']}")
    assert client.get("/api/enrollments").get_json()["meta"]["total"] == 0
    assert client.get(f"/api/courses/{c['id']}").get_json()["seats_available"] == 1


def test_delete_enrollment(client, make_student, make_course, enroll):
    eid = enroll(make_student(), make_course()).get_json()["id"]
    assert client.delete(f"/api/enrollments/{eid}").status_code == 204
    assert client.get(f"/api/enrollments/{eid}").status_code == 404
