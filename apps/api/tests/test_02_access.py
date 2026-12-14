from tests import factory as f
from tests.conftest import as_user, login


def world(db):
    a, b = f.tenant(db, "uni-a"), f.tenant(db, "uni-b")
    ch1, ch2 = f.cohort(db, a, "CH1"), f.cohort(db, a, "CH2")
    o1, o2 = f.offering(db, a, "C1", cohort=ch1), f.offering(db, a, "C2", cohort=ch2)
    ob = f.offering(db, b, "CB")
    s1, s2 = f.user(db, a, "s1@a.example.org", "learner"), f.user(db, a, "s2@a.example.org", "learner")
    sb = f.user(db, b, "sb@b.example.org", "learner")
    fac = f.user(db, a, "fac@a.example.org", "faculty", cohort=ch1)
    adm = f.user(db, a, "admin@a.example.org", "admin")
    f.enroll(db, s1, o1), f.enroll(db, s2, o2), f.enroll(db, sb, ob)
    db.commit()
    return locals()


def test_login_logout_and_me(client, db):
    world(db)
    me = login(client, "s1@a.example.org")
    assert me["roles"][0]["role"] == "learner"
    assert client.get("/api/v1/me").status_code == 200
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert client.get("/api/v1/me").status_code == 401


def test_bad_password_and_throttle(client, db):
    world(db)
    for _ in range(5):
        assert client.post("/api/v1/auth/login", json={"email": "s1@a.example.org", "password": "wrong"}).status_code == 401
    r = client.post("/api/v1/auth/login", json={"email": "s1@a.example.org", "password": "demo-pass-123"})
    assert r.status_code == 429


def test_csrf_required_for_writes(client, db):
    world(db)
    login(client, "s1@a.example.org")
    del client.headers["x-csrf-token"]
    assert client.post("/api/v1/auth/logout").json()["error"]["code"] == "csrf_failed"


def test_students_and_tenants_cannot_read_each_other(db):
    w = world(db)
    c1 = as_user("s1@a.example.org")
    assert c1.get(f"/api/v1/users/{w['s2'].id}").status_code == 404
    assert c1.get(f"/api/v1/users/{w['sb'].id}").status_code == 404
    assert c1.get(f"/api/v1/offerings/{w['o2'].id}/roster").status_code == 404
    assert c1.get(f"/api/v1/offerings/{w['o1'].id}/roster").status_code == 403
    assert c1.get("/api/v1/admin/people").status_code == 403
    assert [e["course_code"] for e in c1.get("/api/v1/enrollments").json()] == ["C1"]
    cb = as_user("sb@b.example.org")
    assert cb.get(f"/api/v1/users/{w['s1'].id}").status_code == 404


def test_faculty_only_sees_assigned_cohort(db):
    w = world(db)
    c = as_user("fac@a.example.org")
    assert [r["display_name"] for r in c.get(f"/api/v1/offerings/{w['o1'].id}/roster").json()] == ["s1"]
    assert c.get(f"/api/v1/offerings/{w['o2'].id}/roster").status_code == 404
    assert c.get(f"/api/v1/users/{w['s1'].id}").status_code == 200
    assert c.get(f"/api/v1/users/{w['s2'].id}").status_code == 404
    assert c.post("/api/v1/admin/people", json={"email": "x@a.example.org", "display_name": "x",
                                                "password": "longenough1"}).status_code == 403


def test_admin_manages_people_in_own_tenant_only(db):
    w = world(db)
    c = as_user("admin@a.example.org")
    emails = {p["email"] for p in c.get("/api/v1/admin/people").json()}
    assert "sb@b.example.org" not in emails and "s1@a.example.org" in emails
    r = c.post("/api/v1/admin/people", json={"email": "new@a.example.org", "display_name": "New", "password": "longenough1"})
    assert r.status_code == 201
    uid = r.json()["id"]
    assert c.post(f"/api/v1/admin/people/{uid}/roles", json={"role": "faculty", "offering_id": str(w["o2"].id)}
                  ).status_code == 201
    assert c.post(f"/api/v1/admin/people/{uid}/roles", json={"role": "faculty", "offering_id": str(w["ob"].id)}
                  ).status_code == 404
    assert c.post(f"/api/v1/admin/people/{w['sb'].id}/roles", json={"role": "admin"}).status_code == 404
    assert c.post("/api/v1/admin/enrollments", json={"user_id": uid, "offering_id": str(w["o1"].id)}
                  ).status_code == 201
    assert c.post("/api/v1/admin/people", json={"email": "new@a.example.org", "display_name": "N", "password": "longenough1"}
                  ).status_code == 409


def test_sso_disabled_by_default(client):
    assert client.get("/api/v1/auth/sso").json()["error"]["code"] == "sso_disabled"
