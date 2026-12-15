"""Google Play Developer API track & release status inspector.

Pure Python standard library only. Uses the app's Play service account JSON
to read track releases (internal / alpha / beta / production) and flag classic
pitfalls such as releases stuck in `draft` status.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

import credentials
from metadata.release_notes import default_identifier

from .jwt_signer import JwtSigningError, build_play_access_token

PLAY_API_BASE = "https://androidpublisher.googleapis.com/androidpublisher/v3"


def _play_request(
    method: str,
    path: str,
    access_token: str,
    *,
    body: dict[str, Any] | None = None,
    timeout: int = 15,
) -> dict[str, Any]:
    url = f"{PLAY_API_BASE}{path}"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
    }
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")

    req = urllib.request.Request(url, data=data, method=method.upper(), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        err_raw = exc.read().decode("utf-8", errors="replace")
        msg = err_raw[:300]
        try:
            err_json = json.loads(err_raw)
            msg = str((err_json.get("error") or {}).get("message") or msg)
        except Exception:
            pass
        raise RuntimeError(f"Google Play API error ({exc.code}): {msg}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Network error contacting Google Play API: {exc.reason}") from exc


def inspect_play_tracks(
    app_id: str,
    flavor: str = "prod",
    package_name: str = "",
) -> dict[str, Any]:
    """Inspect Google Play tracks and release states for an Android app."""
    cred_status = credentials.get_credentials_status(app_id, flavor)
    play_info = cred_status.get("play") if isinstance(cred_status, dict) else None
    if not play_info or not play_info.get("exists") or not play_info.get("valid"):
        return {
            "success": True,
            "configured": False,
            "appId": app_id,
            "flavor": flavor,
            "message": "Google Play service account JSON is not configured for this app.",
        }

    resolved_pkg = (package_name or default_identifier(app_id, "android", flavor) or "").strip()
    if not resolved_pkg:
        return {
            "success": True,
            "configured": True,
            "appId": app_id,
            "flavor": flavor,
            "serviceAccountEmail": play_info.get("client_email", ""),
            "error": "Could not determine Android package name for this app/flavor.",
        }

    try:
        token = build_play_access_token(play_info["path"])
    except JwtSigningError as exc:
        return {
            "success": False,
            "configured": True,
            "appId": app_id,
            "packageName": resolved_pkg,
            "error": str(exc),
        }

    edit_id = ""
    warnings: list[str] = [
        "Google Play Developer API does not expose individual tester email lists; testers are "
        "managed via Play Console email lists or Google Groups."
    ]
    tracks_out: list[dict[str, Any]] = []
    try:
        edit = _play_request(
            "POST",
            f"/applications/{resolved_pkg}/edits",
            token,
            body={},
        )
        edit_id = str(edit.get("id") or "")
        if not edit_id:
            return {
                "success": False,
                "configured": True,
                "appId": app_id,
                "packageName": resolved_pkg,
                "error": "Google Play did not return an edit ID.",
            }
        tracks_resp = _play_request(
            "GET",
            f"/applications/{resolved_pkg}/edits/{edit_id}/tracks",
            token,
        )
        for tr in tracks_resp.get("tracks") or []:
            track_name = str(tr.get("track") or "")
            releases = []
            for rel in tr.get("releases") or []:
                status = str(rel.get("status") or "")
                version_codes = [str(v) for v in (rel.get("versionCodes") or [])]
                if status == "draft":
                    warnings.append(
                        f"Track '{track_name}' has a DRAFT release (versions: {', '.join(version_codes) or 'n/a'}) — "
                        "testers cannot see draft releases until rolled out/completed in Play Console."
                    )
                releases.append({
                    "name": str(rel.get("name") or ""),
                    "status": status,
                    "versionCodes": version_codes,
                    "userFraction": rel.get("userFraction"),
                })
            tracks_out.append({"track": track_name, "releases": releases})
    except RuntimeError as exc:
        return {
            "success": False,
            "configured": True,
            "appId": app_id,
            "packageName": resolved_pkg,
            "serviceAccountEmail": play_info.get("client_email", ""),
            "error": str(exc),
        }
    finally:
        if edit_id:
            try:
                _play_request("DELETE", f"/applications/{resolved_pkg}/edits/{edit_id}", token)
            except Exception:
                pass

    return {
        "success": True,
        "configured": True,
        "appId": app_id,
        "flavor": flavor,
        "packageName": resolved_pkg,
        "serviceAccountEmail": play_info.get("client_email", ""),
        "tracks": tracks_out,
        "warnings": warnings,
    }
