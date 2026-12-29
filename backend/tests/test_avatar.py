from base64 import b64decode
from io import BytesIO
from uuid import UUID

from PIL import Image

from backend.utils.avatar import resolve_avatar


def test_default_portraits_are_stable_and_distinct():
    portraits = set()
    for index in range(3):
        uid = UUID(int=index)
        for gender, alias in (("男", "male"), ("女", "female"), ("其他", None)):
            portrait = resolve_avatar(uid, gender, None)
            assert resolve_avatar(str(uid), alias, "") == portrait
            assert portrait.startswith("data:image/jpeg;base64,")
            assert Image.open(BytesIO(b64decode(portrait.split(",")[1]))).size == (160, 160)
            portraits.add(portrait)
    assert len(portraits) == 9


def test_custom_avatar_takes_priority():
    for gender in ("男", "女", None):
        assert resolve_avatar(UUID(int=1), gender, "custom") == "custom"


def test_registration_matches_login_and_admin_portraits(monkeypatch):
    from unittest.mock import MagicMock

    from backend.repository import user_repository
    from backend.routes.admin_auth import _admin_payload
    from backend.routes.auth import _user_payload

    db = MagicMock()
    monkeypatch.setattr(user_repository, "db_session", db)
    conn = db.return_value.__enter__.return_value
    cursor = conn.cursor.return_value.__enter__.return_value
    repo = user_repository.UserRepository()
    uid = UUID(int=4)
    monkeypatch.setattr(user_repository, "uuid4", lambda: uid)
    for gender in (None, "男", "女", "其他"):
        cursor.reset_mock()
        row = dict(id=uid, display_name="测试", phone="13800000000",
                   password_hash="", password_algo="", password_cost=0, created_at=None)
        cursor.fetchone.return_value = row.copy()
        registered = repo.create_with_password(row["phone"], "", "", 0, gender=gender)
        if gender:
            assert cursor.execute.call_args.args[1] == (uid, gender)
        else:
            assert cursor.execute.call_count == 1
        cursor.fetchone.return_value = {**row, "gender": gender}
        logged_in = repo.get_by_id(uid)
        avatar = _user_payload(registered, include_avatar=True)["avatar_url"]
        assert avatar == _admin_payload(logged_in)["avatar_url"] == resolve_avatar(uid, gender, None)


def test_profile_response_syncs_avatar_without_leaking_storage_field(monkeypatch):
    from flask import Flask
    from backend.routes import auth, profile

    app = Flask(__name__)
    app.register_blueprint(profile.bp, url_prefix="/api/profile")
    uid = UUID(int=5)
    monkeypatch.setattr(auth.auth_service, "parse_access_token", lambda *a, **kw: {"sub": str(uid)})
    monkeypatch.setattr(profile, "bump_user_state_version", lambda _: None)
    for upload in (None, "custom"):
        def save(user_id, data):
            return {"user_id": user_id, "gender": data["gender"], "avatar_data": upload}

        monkeypatch.setattr(profile.profile_repo, "upsert_profile", save)
        response = app.test_client().put("/api/profile", json={"gender": "女"})
        assert response.status_code == 200
        assert response.json["profile"] == {"gender": "女", "user_id": str(uid)}
        assert response.json["avatar_url"] == resolve_avatar(uid, "女", upload)
