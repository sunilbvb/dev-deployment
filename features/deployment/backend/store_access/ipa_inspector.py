"""In-memory iOS .ipa provisioning profile and UDID inspector.

Pure Python standard library only (uses macOS `security cms -D` when available,
with an embedded XML plist fallback for cross-platform and test execution).
"""

from __future__ import annotations

import plistlib
import re
import subprocess
import zipfile
from pathlib import Path
from typing import Any, Optional, Union

from artifacts.scanner import find_ipa_artifact, resolve_safe_ipa_path
from config import _get_allowed_workspace_roots, get_workspace_root


def extract_plist_from_mobileprovision(raw_cms: bytes) -> dict[str, Any]:
    """Decode an embedded.mobileprovision CMS blob into its plist dictionary."""
    if not raw_cms:
        return {}
    try:
        proc = subprocess.run(
            ["security", "cms", "-D"],
            input=raw_cms,
            capture_output=True,
            timeout=5,
        )
        if proc.returncode == 0 and proc.stdout:
            parsed = plistlib.loads(proc.stdout)
            if isinstance(parsed, dict):
                return parsed
    except (OSError, subprocess.SubprocessError, ValueError):
        pass

    # Fallback: extract XML plist payload directly from the PKCS#7 wrapper.
    start = raw_cms.find(b"<?xml")
    if start == -1:
        start = raw_cms.find(b"<plist")
    end = raw_cms.find(b"</plist>")
    if start != -1 and end != -1 and end > start:
        xml_slice = raw_cms[start:end + len(b"</plist>")]
        try:
            parsed = plistlib.loads(xml_slice)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
    return {}


def _resolve_ipa_target(
    ipa_path: Union[str, Path, None] = None,
    app_id: str = "",
    flavor: str = "",
) -> Optional[Path]:
    if ipa_path:
        cand = Path(ipa_path).resolve()
        if not cand.is_file() or cand.suffix.lower() != ".ipa":
            return None
        allowed = _get_allowed_workspace_roots()
        cur = get_workspace_root().resolve()
        if cur not in allowed:
            allowed.append(cur)
        if any(cand == a or a in cand.parents for a in allowed):
            return cand
        return None

    if app_id:
        safe = resolve_safe_ipa_path(app_id)
        if safe and safe.is_file() and not flavor:
            return safe
    art = find_ipa_artifact(app_id=app_id or None, flavor=flavor)
    if art and art.get("path"):
        p = Path(art["path"]).resolve()
        if p.is_file():
            return p
    return None


def _classify_profile_type(plist: dict[str, Any]) -> str:
    entitlements = plist.get("Entitlements") or {}
    if plist.get("ProvisionsAllDevices"):
        return "enterprise"
    devices = plist.get("ProvisionedDevices")
    if isinstance(devices, list):
        if entitlements.get("get-task-allow"):
            return "development"
        return "ad-hoc"
    return "app-store"


def _iso_date(val: Any) -> str:
    if hasattr(val, "isoformat"):
        return val.isoformat()
    return str(val or "")


def inspect_ipa_provisioning(
    app_id: str = "",
    flavor: str = "",
    ipa_path: Union[str, Path, None] = None,
) -> dict[str, Any]:
    """Inspect an .ipa archive's Info.plist and embedded.mobileprovision UDIDs."""
    target = _resolve_ipa_target(ipa_path=ipa_path, app_id=app_id, flavor=flavor)
    if not target:
        return {
            "success": True,
            "hasIpa": False,
            "appId": app_id,
            "flavor": flavor,
            "message": "No built .ipa artifact found for this app/flavor.",
        }

    try:
        with zipfile.ZipFile(target, "r") as zf:
            names = zf.namelist()
            prov_entry = next(
                (n for n in names if re.match(r"^Payload/[^/]+\.app/embedded\.mobileprovision$", n)),
                None,
            )
            info_entry = next(
                (n for n in names if re.match(r"^Payload/[^/]+\.app/Info\.plist$", n)),
                None,
            )

            app_meta: dict[str, Any] = {}
            if info_entry:
                try:
                    info_plist = plistlib.loads(zf.read(info_entry))
                    if isinstance(info_plist, dict):
                        app_meta = {
                            "bundleId": str(info_plist.get("CFBundleIdentifier") or ""),
                            "version": str(info_plist.get("CFBundleShortVersionString") or ""),
                            "buildNumber": str(info_plist.get("CFBundleVersion") or ""),
                            "displayName": str(
                                info_plist.get("CFBundleDisplayName")
                                or info_plist.get("CFBundleName")
                                or ""
                            ),
                        }
                except Exception:
                    app_meta = {}

            if not prov_entry:
                return {
                    "success": True,
                    "hasIpa": True,
                    "ipaPath": str(target),
                    "filename": target.name,
                    "app": app_meta,
                    "hasProvisioningProfile": False,
                    "provisionedDevices": [],
                    "deviceCount": 0,
                    "message": "IPA does not contain embedded.mobileprovision (e.g. simulator or stripped archive).",
                }

            prov_plist = extract_plist_from_mobileprovision(zf.read(prov_entry))
    except (OSError, zipfile.BadZipFile) as exc:
        return {
            "success": False,
            "hasIpa": True,
            "ipaPath": str(target),
            "error": f"Could not read .ipa archive: {exc}",
        }

    if not prov_plist:
        return {
            "success": False,
            "hasIpa": True,
            "ipaPath": str(target),
            "error": "Could not decode embedded.mobileprovision inside .ipa.",
        }

    entitlements = prov_plist.get("Entitlements") or {}
    team_ids = prov_plist.get("TeamIdentifier") or []
    team_id = str(team_ids[0]) if isinstance(team_ids, list) and team_ids else ""
    app_identifier = str(entitlements.get("application-identifier") or "")
    bundle_id_from_profile = app_identifier
    if team_id and app_identifier.startswith(f"{team_id}."):
        bundle_id_from_profile = app_identifier[len(team_id) + 1:]

    raw_devices = prov_plist.get("ProvisionedDevices") or []
    devices = [str(d).strip() for d in raw_devices if str(d).strip()]
    profile_type = _classify_profile_type(prov_plist)

    return {
        "success": True,
        "hasIpa": True,
        "ipaPath": str(target),
        "filename": target.name,
        "app": app_meta,
        "hasProvisioningProfile": True,
        "profile": {
            "name": str(prov_plist.get("Name") or ""),
            "uuid": str(prov_plist.get("UUID") or ""),
            "teamId": team_id,
            "teamName": str(prov_plist.get("TeamName") or ""),
            "applicationIdentifier": app_identifier,
            "bundleId": app_meta.get("bundleId") or bundle_id_from_profile,
            "profileType": profile_type,
            "creationDate": _iso_date(prov_plist.get("CreationDate")),
            "expirationDate": _iso_date(prov_plist.get("ExpirationDate")),
            "getTaskAllow": bool(entitlements.get("get-task-allow")),
        },
        "deviceCount": len(devices),
        "provisionedDevices": devices,
    }
