from __future__ import annotations

import logging

from flask import Blueprint, Response, abort, jsonify, redirect, request, send_file

from backend.config import Config
from backend.services import update_files
from backend.services.app_update_service import AppUpdateService

bp = Blueprint("update", __name__)

config = Config()
logger = logging.getLogger(__name__)
update_service = AppUpdateService(config)


def _parse_build(raw_value: str | None) -> int | None:
    if raw_value is None or str(raw_value).strip() == "":
        return None
    value = int(str(raw_value).strip())
    if value < 0:
        raise ValueError("build must be non-negative")
    return value


@bp.route("/check", methods=["GET"])
def check_update():
    platform = str(request.args.get("platform") or "android").strip().lower()
    if platform != "android":
        return jsonify({"error": "当前仅支持 Android 安装包更新检测"}), 400

    try:
        current_build = _parse_build(request.args.get("build"))
    except ValueError:
        return jsonify({"error": "build 参数无效"}), 400

    current_version = str(request.args.get("version") or "").strip() or None
    payload = update_service.build_android_check_payload(
        current_build=current_build,
        current_version=current_version,
        external_download_url=True,
    )

    response = jsonify(payload)
    response.headers["Cache-Control"] = "no-store"
    return response, 200


@bp.route("/android/apk", methods=["GET"])
def download_android_apk():
    if not update_service.get_android_release().ready:
        abort(404)
    target = update_service.get_android_download_target()
    if target.local_path is not None:
        return send_file(
            target.local_path,
            mimetype="application/vnd.android.package-archive",
            as_attachment=True,
            download_name=target.download_name or target.local_path.name,
            conditional=True,
            max_age=0,
        )

    if target.redirect_url:
        return redirect(target.redirect_url, code=302)

    logger.warning("android apk download requested but no valid target configured")
    return jsonify({"error": "安卓安装包暂未配置"}), 404


@bp.get("/files/<digest>/<name>")
def download_artifact(digest: str, name: str):
    root = config.app_update_android_release_dir
    try:
        path = update_files.artifact_path(root, digest, name)
    except ValueError:
        abort(404)
    if name.lower().endswith(".apk"):
        release = update_service.get_android_release()
        if not release.ready or release.download_url != update_files.download_url(digest, name):
            abort(404)
        mime = "application/vnd.android.package-archive"
    else:
        current = update_files.current_hbc(root)
        if not current or current["digest"] != digest or current["name"] != name:
            abort(404)
        mime = "application/octet-stream"
    if not path.is_file():
        abort(404)
    return send_file(path, mimetype=mime, as_attachment=True, download_name=name, conditional=True)


@bp.get("/ota/assets/<digest>/<name>")
def ota_asset(digest: str, name: str):
    try:
        path = update_files.artifact_path(config.app_update_android_release_dir, digest, name)
    except ValueError:
        abort(404)
    if path.suffix.lower() != ".hbc" or not path.is_file() or not path.with_suffix(path.suffix + ".published").is_file():
        abort(404)
    return send_file(path, mimetype="application/octet-stream", conditional=True)


@bp.get("/ota/manifest")
def ota_manifest():
    release = update_files.current_hbc(config.app_update_android_release_dir)
    headers = {"expo-protocol-version": "1", "expo-sfv-version": "0", "Cache-Control": "no-store"}
    if (not release or not release.get("signed") or request.headers.get("expo-platform") != "android"
            or request.headers.get("expo-runtime-version") != release["runtime"]
            or request.headers.get("expo-current-update-id") == release["id"]):
        return Response(status=204, headers=headers)
    signed = release["signed"]
    headers["expo-signature"] = f'keyid="main", alg="rsa-v1_5-sha256", sig="{signed["signature"]}"'
    return Response(signed["body"], headers=headers, content_type="application/expo+json")
