from datetime import timedelta

from fastapi.testclient import TestClient

from app.db import PasswordReset, SessionLocal, utcnow
from app.main import app


def _client(name: str, password: str = "password123") -> TestClient:
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": name, "password": password})
    if r.status_code != 200:
        r = c.post("/api/auth/register", json={"username": name, "password": password})
    assert r.status_code == 200, r.text
    return c


def _admin() -> TestClient:
    c = _client("alice")  # the first account in the test DB, so the admin
    assert c.get("/api/me").json()["is_admin"] is True
    return c


def test_change_password():
    with TestClient(app):
        laptop = _client("pwchange")
        phone = _client("pwchange")
        bad = laptop.post("/api/auth/password", json={"current_password": "wrong", "new_password": "newpassword1"})
        assert bad.status_code == 403
        short = laptop.post("/api/auth/password", json={"current_password": "password123", "new_password": "short"})
        assert short.status_code == 422
        ok = laptop.post("/api/auth/password", json={"current_password": "password123", "new_password": "newpassword1"})
        assert ok.status_code == 200
        assert laptop.get("/api/me").status_code == 200  # this device stays signed in
        assert phone.get("/api/me").status_code == 401  # other devices are signed out
        anon = TestClient(app)
        assert anon.post("/api/auth/login", json={"username": "pwchange", "password": "password123"}).status_code == 401
        assert anon.post("/api/auth/login", json={"username": "pwchange", "password": "newpassword1"}).status_code == 200


def test_reset_link_flow():
    with TestClient(app):
        admin = _admin()
        victim = _client("forgetful")
        assert victim.post("/api/admin/users/alice/reset-link").status_code == 403  # not an admin
        assert admin.post("/api/admin/users/nobody/reset-link").status_code == 404

        first = admin.post("/api/admin/users/FORGETFUL/reset-link").json()
        link = admin.post("/api/admin/users/forgetful/reset-link").json()
        assert link["username"] == "forgetful" and link["path"].startswith("#/reset/")
        old_token, token = first["path"].split("/")[-1], link["path"].split("/")[-1]

        anon = TestClient(app)
        assert anon.get(f"/api/auth/reset/{old_token}").status_code == 404  # replaced by the newer link
        assert anon.get(f"/api/auth/reset/{token}").json()["username"] == "forgetful"
        assert anon.post(f"/api/auth/reset/{token}", json={"new_password": "short"}).status_code == 422
        r = anon.post(f"/api/auth/reset/{token}", json={"new_password": "brandnew123"})
        assert r.status_code == 200 and r.json()["username"] == "forgetful"
        assert anon.get("/api/me").json()["username"] == "forgetful"  # signed in by the reset
        assert victim.get("/api/me").status_code == 401  # old sessions are gone

        # one-time
        assert anon.post(f"/api/auth/reset/{token}", json={"new_password": "another123"}).status_code == 404
        fresh = TestClient(app)
        assert fresh.post("/api/auth/login", json={"username": "forgetful", "password": "password123"}).status_code == 401
        assert fresh.post("/api/auth/login", json={"username": "forgetful", "password": "brandnew123"}).status_code == 200


def test_reset_link_expires():
    with TestClient(app):
        admin = _admin()
        _client("slowpoke")
        token = admin.post("/api/admin/users/slowpoke/reset-link").json()["path"].split("/")[-1]
        with SessionLocal() as db:
            for r in db.query(PasswordReset).all():
                r.expires_at = utcnow() - timedelta(minutes=1)
            db.commit()
        anon = TestClient(app)
        assert anon.get(f"/api/auth/reset/{token}").status_code == 404
        assert anon.post(f"/api/auth/reset/{token}", json={"new_password": "brandnew123"}).status_code == 404


def test_changing_password_spends_pending_link():
    with TestClient(app):
        admin = _admin()
        me = _client("remembered")
        token = admin.post("/api/admin/users/remembered/reset-link").json()["path"].split("/")[-1]
        me.post("/api/auth/password", json={"current_password": "password123", "new_password": "newpassword1"})
        assert TestClient(app).get(f"/api/auth/reset/{token}").status_code == 404
