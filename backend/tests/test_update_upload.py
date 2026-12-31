"""应用更新的上传、发布和撤销使用独立临时目录及内存配置。"""

import hashlib
import io
from zipfile import ZipFile

import pytest
from flask import Flask


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.delenv("OTA_PUBLIC_ORIGIN", raising=False)
    monkeypatch.delenv("OTA_SIGNING_KEY", raising=False)
    monkeypatch.setenv("AUTH_JWT_SECRET", "test-only-nonpersistent-local-auth-fixture")
    monkeypatch.setenv("AUTH_REFRESH_HASH_KEY", "test-only-nonpersistent-refresh-fixture")
    from backend.routes import admin, auth, update
    from backend.services import update_files

    app = Flask(__name__)
    app.config["TESTING"] = True
    app.register_blueprint(admin.bp, url_prefix="/api/admin")
    app.register_blueprint(update.bp, url_prefix="/api/update")
    row = {"latest_build": 0}
    for module in (admin, update):
        monkeypatch.setattr(module.config, "app_update_android_release_dir", tmp_path)
    for service in (admin.app_update_service, update.update_service):
        monkeypatch.setattr(service.repository, "get_current", lambda: row.copy())
        monkeypatch.setattr(service.repository, "upsert_current", lambda **data: row.update(data))
    monkeypatch.setattr(auth.auth_service, "parse_access_token",
                        lambda token, **kwargs: {"roles": ["admin"] if token == "test" else []})
    monkeypatch.setattr(update_files.shutil, "which", lambda name: None)
    with app.test_client() as test_client:
        test_client.environ_base["HTTP_AUTHORIZATION"] = "Bearer test"
        yield test_client


ADMIN = "/api/admin/app-update"


def upload(client, name, data):
    return client.post(ADMIN + "/upload", data={"file": (io.BytesIO(data), name)})


def apk(content):
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("AndroidManifest.xml", b"manifest")
        archive.writestr("classes.dex", content)
    return data.getvalue()


def test_upload_guards(client):
    assert client.post(ADMIN + "/upload", headers={"Origin": "https://other.invalid"}).status_code == 403
    assert client.post(ADMIN + "/upload", headers={"Authorization": "Bearer guest"}).status_code == 403
    for name in ("../evil.apk", "app.exe", "fake.apk", "fake.hbc"):
        assert upload(client, name, b"invalid").status_code == 400
    assert client.put(ADMIN, json={"android_apk_path": "/etc/passwd", "latest_version": "1", "latest_build": 2}).status_code == 400


def test_release_lifecycle(client):
    name = "SNCP-1.5.0-110.apk"
    first = apk(b"first")
    draft = upload(client, name, first).get_json()
    assert draft["version"] == "1.5.0" and draft["build"] == 110
    assert client.get(draft["url"]).status_code == 404
    payload = dict(draft, latest_version="1.5.0", latest_build=110, min_supported_build=105)
    assert client.put(ADMIN, json=dict(payload, min_supported_build=111)).status_code == 400
    assert client.put(ADMIN, json=payload).status_code == 200
    second = upload(client, name, apk(b"second")).get_json()
    assert second["url"] != draft["url"]
    assert client.get(second["url"]).status_code == 404
    assert client.get(draft["url"]).data == first
    check = client.get("/api/update/check?build=103").get_json()
    assert check["must_update"] and check["download_url"].endswith(draft["url"])
    header = bytes.fromhex("c61fbc03c103191f60000000") + bytes(20) + (128).to_bytes(4, "little")
    code = header.ljust(108, b"\0")
    hbc = code + hashlib.sha1(code, usedforsecurity=False).digest()
    hot = upload(client, "更新 1.hbc", hbc).get_json()
    assert hot["bytecode"] == 96
    assert client.put(ADMIN + "/hbc", json=hot).status_code == 400
    assert client.put(ADMIN + "/hbc", json=dict(hot, runtime="rt-1")).status_code == 200
    assert client.get(hot["url"]).data == hbc
    assert client.get(draft["url"]).data == first
    assert client.delete(ADMIN + "/hbc").status_code == 200
    assert client.get(hot["url"]).status_code == 404
    assert client.post(ADMIN + "/revoke").status_code == 200
    assert client.get(draft["url"]).status_code == 404
    assert not client.get("/api/update/check?build=103").get_json()["should_update"]
    assert client.get("/api/update/android/apk").status_code == 404


def test_signed_manifest(client, monkeypatch, tmp_path):
    import base64
    import json
    from urllib.parse import urlsplit

    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = tmp_path / "test.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    monkeypatch.setenv("OTA_SIGNING_KEY", str(private))
    monkeypatch.setenv("OTA_PUBLIC_ORIGIN", "https://example.org")
    header = bytes.fromhex("c61fbc03c103191f60000000") + bytes(20) + (128).to_bytes(4, "little")
    code = header.ljust(108, b"\0")
    hbc = code + hashlib.sha1(code, usedforsecurity=False).digest()
    assert upload(client, "entry.hbc", code + bytes(20)).status_code == 400
    draft = upload(client, "entry.hbc", hbc).get_json()
    assert client.put(ADMIN + "/hbc", json=dict(draft, runtime="rt-1")).status_code == 200
    endpoint = "/api/update/ota/manifest"
    assert client.get(endpoint, headers={"expo-platform": "android", "expo-runtime-version": "old"}).status_code == 204
    headers = {"expo-platform": "android", "expo-runtime-version": "rt-1"}
    response = client.get(endpoint, headers=headers)
    signature = response.headers["expo-signature"].split('sig="')[1].rstrip('"')
    key.public_key().verify(base64.b64decode(signature), response.data, padding.PKCS1v15(), hashes.SHA256())
    manifest = json.loads(response.data)
    asset_url = urlsplit(manifest["launchAsset"]["url"]).path
    assert client.get(asset_url).data == hbc
    assert client.delete(ADMIN + "/hbc").status_code == 200
    assert client.get(endpoint, headers=headers).status_code == 204
    assert client.get(asset_url).data == hbc


def test_apk_metadata_and_signature(client, monkeypatch):
    from backend.services import update_files

    monkeypatch.setattr(update_files.shutil, "which", lambda name: name)
    monkeypatch.setattr(update_files.subprocess, "run", lambda *a, **kw: None)
    manifest = b"package: name='top.handywote.sncpfoodmate' versionCode='156' versionName='1.8.0'"
    monkeypatch.setattr(update_files.subprocess, "check_output", lambda *a, **kw: manifest)
    draft = upload(client, "1.0.0-10.apk", apk(b"classes")).get_json()
    assert draft["verified"] and draft["build"] == 156 and draft["version"] == "1.8.0"
    assert client.put(ADMIN, json=dict(draft, latest_version="1.8.0", latest_build=200)).status_code == 400
    monkeypatch.setattr(update_files.subprocess, "check_output", lambda *a, **kw: manifest.replace(b"sncp", b"other"))
    assert upload(client, "wrong.apk", apk(b"classes")).status_code == 400

    def reject(*args, **kwargs):
        raise update_files.subprocess.CalledProcessError(1, "apksigner")

    monkeypatch.setattr(update_files.subprocess, "run", reject)
    assert upload(client, "unsigned.apk", apk(b"classes")).status_code == 400
