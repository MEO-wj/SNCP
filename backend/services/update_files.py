"""按内容隔离上传文件，发布时只切换引用，避免同名上传覆盖线上版本。"""

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from flask import url_for
from werkzeug.datastructures import FileStorage

MAX_FILE = 512 * 1024 * 1024
HBC_MAGIC = bytes.fromhex("c61fbc03c103191f")


def validate_name(name: str) -> str:
    if not re.fullmatch(r"[\w][\w .()+-]*\.(apk|hbc)", name, re.I) or len(name.encode()) > 200:
        raise ValueError("请使用字母、数字、中文、空格或 ._()+- 命名 APK / HBC 文件")
    return name


def artifact_path(root: Path, digest: str, name: str) -> Path:
    validate_name(name)
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("无效的文件标识")
    path = root.resolve() / "uploads" / digest / name
    if path.resolve() != path:
        raise ValueError("文件路径无效")
    return path


def download_url(digest: str, name: str) -> str:
    return url_for("update.download_artifact", digest=digest, name=name)


def inspect_apk(path: Path) -> dict:
    try:
        with ZipFile(path) as archive:
            if not all(archive.getinfo(n).file_size > 0 for n in ("AndroidManifest.xml", "classes.dex")):
                raise ValueError("安装包内容为空")
    except (KeyError, BadZipFile) as exc:
        raise ValueError("无法读取 Android 安装包") from exc

    # 容器使用 Android 官方工具，本地未安装工具时仅提供文件名建议。
    if not shutil.which("aapt") or not shutil.which("apksigner"):
        return {}
    try:
        subprocess.run(["apksigner", "verify", str(path)], check=True, timeout=60,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        info = subprocess.check_output(["aapt", "dump", "badging", str(path)],
                                       stderr=subprocess.DEVNULL, timeout=30).decode(errors="replace")
    except subprocess.SubprocessError as exc:
        raise ValueError("APK 签名验证或清单解析失败，请上传正式签名包") from exc
    package = re.search(r"package: name='([^']+)' versionCode='(\d+)' versionName='([^']+)'", info)
    if not package or package[1] != "top.handywote.sncpfoodmate":
        raise ValueError("请上传 SNCP 的 Android 安装包")
    return {"version": package[3], "build": int(package[2]), "verified": True}


def check_bytecode(path: Path) -> int:
    # Hermes 文件尾为格式内置的校验值，仅判断传输完整性，发布信任由清单签名提供。
    size = path.stat().st_size
    with path.open("rb") as stream:
        header = stream.read(36)
        if (size < 128 or header[:8] != HBC_MAGIC or int.from_bytes(header[32:36], "little") != size):
            raise ValueError("Hermes 字节码格式无效或文件不完整")
        stream.seek(0)
        checksum = hashlib.sha1(usedforsecurity=False)
        remaining = size - 20
        while remaining:
            chunk = stream.read(min(1024 * 1024, remaining))
            if not chunk:
                raise ValueError("字节码文件不完整")
            checksum.update(chunk)
            remaining -= len(chunk)
        if stream.read() != checksum.digest():
            raise ValueError("Hermes 字节码校验失败，请重新导出")
    return int.from_bytes(header[8:12], "little")


def inspect_file(path: Path, name: str) -> dict:
    if name.lower().endswith(".hbc"):
        return {"bytecode": check_bytecode(path)}
    fields = inspect_apk(path)
    if not fields:
        match = re.search(r"(\d+\.\d+(?:\.\d+)?)(?:[-_+ ](?:build[-_]?)?(\d+))?", name, re.I)
        if match:
            fields = {"version": match[1], "build": int(match[2]) if match[2] else None}
    return fields


def store_upload(root: Path, file: FileStorage) -> dict:
    name = validate_name(file.filename or "")
    root.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=root) as tmp:
        while chunk := file.stream.read(1024 * 1024):
            if tmp.tell() + len(chunk) > MAX_FILE:
                raise ValueError("单个文件不能超过 512 MB")
            digest.update(chunk)
            tmp.write(chunk)
        tmp.flush()
        key = digest.hexdigest()
        path = artifact_path(root, key, name)
        fields = inspect_file(Path(tmp.name), name)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            if not path.is_file():
                raise
    if path.suffix.lower() == ".hbc":
        fields["signing"] = bool(os.environ.get("OTA_SIGNING_KEY") and os.environ.get("OTA_PUBLIC_ORIGIN"))
    return dict(fields, name=name, digest=key, size=path.stat().st_size, path=str(path),
                url=download_url(key, name), kind=path.suffix.lower()[1:])


def uploaded_file(root: Path, payload: dict, suffix: str) -> Path:
    path = artifact_path(root, str(payload.get("digest", "")), str(payload.get("name", "")))
    if path.suffix.lower() != suffix or not path.is_file():
        raise ValueError("上传文件不存在或类型不符，请重新上传")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != path.parent.name:
            raise ValueError("上传后的文件已变化，请检查发布目录")
    return path


def current_hbc(root: Path) -> dict | None:
    try:
        return json.loads((root / "current-hbc.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def hbc_status(root: Path) -> dict | None:
    release = current_hbc(root)
    if release:
        release["signed"] = bool(release.get("signed"))
    return release


def publish_hbc(root: Path, payload: dict | None) -> dict | None:
    target = root / "current-hbc.json"
    if payload is None:
        target.unlink(missing_ok=True)
        return None
    path = uploaded_file(root, payload, ".hbc")
    runtime = str(payload.get("runtime") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._+-]{1,128}", runtime):
        raise ValueError("请填写目标 APK 的 runtimeVersion")
    release = dict(id=str(uuid4()), runtime=runtime, name=path.name, digest=path.parent.name,
                   url=download_url(path.parent.name, path.name), path=str(path),
                   notes=str(payload.get("notes") or "")[:500],
                   published_at=datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"))
    if os.environ.get("OTA_SIGNING_KEY") or os.environ.get("OTA_PUBLIC_ORIGIN"):
        release["signed"] = signed_manifest(release)
        # 签名清单对应的资源应长期保留，撤销仅停止分发清单。
        path.with_suffix(path.suffix + ".published").touch()
    with tempfile.NamedTemporaryFile(dir=root, delete=False, mode="w", encoding="utf-8") as tmp:
        try:
            json.dump(release, tmp, ensure_ascii=False)
            tmp.flush()
            os.replace(tmp.name, target)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    return release


def signed_manifest(release: dict) -> dict:
    origin = os.environ.get("OTA_PUBLIC_ORIGIN", "").rstrip("/")
    key_path = os.environ.get("OTA_SIGNING_KEY")
    if not origin.startswith("https://") or not key_path:
        raise ValueError("请同时配置 HTTPS 公网地址和 OTA 签名密钥")
    try:
        key = serialization.load_pem_private_key(Path(key_path).read_bytes(), password=None)
    except (ValueError, TypeError, OSError) as exc:
        raise ValueError("无法加载 OTA 签名密钥") from exc
    if not isinstance(key, rsa.RSAPrivateKey) or key.key_size < 2048:
        raise ValueError("OTA 签名需要至少 2048 位 RSA 密钥")
    digest = release["digest"]
    url = url_for("update.ota_asset", digest=digest, name=release["name"])
    asset = {
        "url": origin + url,
        "key": digest,
        "hash": base64.urlsafe_b64encode(bytes.fromhex(digest)).decode().rstrip("="),
        "contentType": "application/javascript",
    }
    body = json.dumps({
        "id": release["id"], "createdAt": release["published_at"],
        "runtimeVersion": release["runtime"], "launchAsset": asset,
        "assets": [], "metadata": {}, "extra": {},
    }, separators=(",", ":"))
    signature = key.sign(body.encode(), padding.PKCS1v15(), hashes.SHA256())
    return {"body": body, "signature": base64.b64encode(signature).decode()}
