"""Unified TestFlight tester, Apple ID, iOS UDID, and store distribution diagnostics.

Answers real-world release support questions ("Which iOS account of mine is on
TestFlight?", "Why can't I see the build?", "Why does OTA QR install fail?")
across single-app, multi-flavor, and multi-team workspaces.
"""

from __future__ import annotations

import re
from typing import Any

import config
import credentials
from metadata.release_notes import default_identifier

from .asc_client import AscApiError, AscClient
from .ipa_inspector import inspect_ipa_provisioning
from .play_inspector import inspect_play_tracks

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _discover_apple_contexts(app_id: str = "", flavor: str = "") -> list[dict[str, Any]]:
    """Collect unique Apple .p8 credential contexts across one app or the whole workspace."""
    target_apps: list[str] = []
    if app_id:
        target_apps = [app_id]
    else:
        for app in config.get_apps():
            aid = str(app.get("id") or "").strip()
            if aid:
                target_apps.append(aid)

    deploy_cfg = config.load_deploy_config()
    cfg_apps = deploy_cfg.get("apps") if isinstance(deploy_cfg.get("apps"), dict) else {}

    contexts_by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    for aid in target_apps:
        status = credentials.get_credentials_status(aid, flavor)
        apple = status.get("apple") if isinstance(status, dict) else None
        if not apple or not apple.get("exists"):
            continue
        key_id = str(apple.get("key_id") or "").strip()
        issuer_id = str(apple.get("issuer_id") or "").strip()
        p8_path = str(apple.get("path") or "").strip()
        if not key_id or not issuer_id or not p8_path:
            continue

        dedupe_key = (key_id, issuer_id, p8_path)
        ctx = contexts_by_key.setdefault(dedupe_key, {
            "keyId": key_id,
            "issuerId": issuer_id,
            "p8Path": p8_path,
            "source": str(apple.get("source") or ""),
            "appIds": [],
            "expectedBundleIds": set(),
        })
        if aid not in ctx["appIds"]:
            ctx["appIds"].append(aid)

        app_cfg = cfg_apps.get(aid) if isinstance(cfg_apps.get(aid), dict) else {}
        for k, val in app_cfg.items():
            if k.startswith("bundle_id") and isinstance(val, str) and val.strip():
                ctx["expectedBundleIds"].add(val.strip())
        inferred = default_identifier(aid, "ios", flavor)
        if inferred:
            ctx["expectedBundleIds"].add(inferred)

    result = list(contexts_by_key.values())
    for ctx in result:
        ctx["expectedBundleIds"] = sorted(ctx["expectedBundleIds"])
    return result


def _matches_query(tokens: list[str], *fields: Any) -> bool:
    if not tokens:
        return True
    haystack = " ".join(str(f or "") for f in fields).lower()
    return all(tok in haystack for tok in tokens)


def _index_included(included: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    idx: dict[tuple[str, str], dict[str, Any]] = {}
    for item in included or []:
        t = str(item.get("type") or "")
        i = str(item.get("id") or "")
        if t and i:
            idx[(t, i)] = item
    return idx


def _summarize_group_builds(builds_resp: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Aggregate build processing/expiry state per betaGroup id."""
    inc = _index_included(builds_resp.get("included") or [])
    by_group: dict[str, dict[str, Any]] = {}

    for build in builds_resp.get("data") or []:
        attrs = build.get("attributes") or {}
        rels = build.get("relationships") or {}
        build_num = str(attrs.get("version") or "")
        processing_state = str(attrs.get("processingState") or "")
        expired = bool(attrs.get("expired"))
        uploaded_date = str(attrs.get("uploadedDate") or "")

        pre_rel = (rels.get("preReleaseVersion") or {}).get("data") or {}
        pre_obj = inc.get(("preReleaseVersions", str(pre_rel.get("id") or "")), {})
        short_ver = str((pre_obj.get("attributes") or {}).get("version") or "")

        detail_rel = (rels.get("buildBetaDetail") or {}).get("data") or {}
        detail_obj = inc.get(("buildBetaDetails", str(detail_rel.get("id") or "")), {})
        detail_attrs = detail_obj.get("attributes") or {}
        ext_state = str(detail_attrs.get("externalBuildState") or "")
        int_state = str(detail_attrs.get("internalBuildState") or "")

        group_refs = (rels.get("betaGroups") or {}).get("data") or []
        for gref in group_refs:
            gid = str(gref.get("id") or "")
            if not gid:
                continue
            bucket = by_group.setdefault(gid, {
                "validBuilds": 0,
                "processingBuilds": 0,
                "expiredBuilds": 0,
                "latestBuild": None,
            })
            if expired:
                bucket["expiredBuilds"] += 1
            elif processing_state == "PROCESSING":
                bucket["processingBuilds"] += 1
            elif processing_state == "VALID":
                bucket["validBuilds"] += 1

            if bucket["latestBuild"] is None:
                bucket["latestBuild"] = {
                    "version": short_ver,
                    "buildNumber": build_num,
                    "processingState": processing_state,
                    "expired": expired,
                    "externalBuildState": ext_state,
                    "internalBuildState": int_state,
                    "uploadedDate": uploaded_date,
                }
    return by_group


def _build_summary_text(
    query: str,
    matches: list[dict[str, Any]],
    advisories: list[str],
    permission_warnings: list[str],
) -> str:
    if not matches:
        lines = [f"No TestFlight / App Store Connect account matched '{query}'." if query else "No TestFlight / App Store Connect accounts found."]
        if permission_warnings:
            lines.append("Note: " + permission_warnings[0])
        if advisories:
            lines.append("Check: " + advisories[0])
        return "\n".join(lines)

    lines = [
        f"TestFlight / iOS accounts matching '{query}' ({len(matches)} found):"
        if query
        else f"TestFlight / iOS accounts ({len(matches)} total):"
    ]
    for m in matches[:15]:
        email = m.get("email") or "(no email)"
        name = m.get("name") or ""
        kind = m.get("kindLabel") or m.get("kind") or "Tester"
        state = m.get("state") or (", ".join(m.get("roles") or []) if m.get("roles") else "ACTIVE")
        apps_txt = ", ".join(a.get("bundleId") or a.get("name") or "" for a in (m.get("apps") or []))
        groups_txt = ", ".join(g.get("name") or "" for g in (m.get("groups") or []))
        detail = f"- {email}" + (f" ({name})" if name else "") + f" [{kind} | {state}]"
        if apps_txt:
            detail += f" — Apps: {apps_txt}"
        if groups_txt:
            detail += f" | Groups: {groups_txt}"
        if m.get("blockers"):
            detail += f" | Blocker: {'; '.join(m['blockers'])}"
        lines.append(detail)
    if len(matches) > 15:
        lines.append(f"...and {len(matches) - 15} more match(es).")
    return "\n".join(lines)


def lookup_testflight_account(
    query: str = "",
    app_id: str = "",
    flavor: str = "",
    include_sandbox: bool = False,
    client_factory: Any = None,
) -> dict[str, Any]:
    """Search TestFlight external testers, internal ASC users, and optional sandbox testers."""
    clean_query = (query or "").strip()
    tokens = [t for t in re.split(r"\s+", clean_query.lower()) if t]

    contexts = _discover_apple_contexts(app_id=app_id, flavor=flavor)
    if not contexts:
        return {
            "success": False,
            "configured": False,
            "query": clean_query,
            "matches": [],
            "error": "No App Store Connect .p8 API key & Issuer ID configured for this app or workspace.",
            "hint": "Upload AuthKey_<KEYID>.p8 and set APPLE_API_ISSUER in Setup -> iOS Credentials.",
        }

    matches: list[dict[str, Any]] = []
    permission_warnings: list[str] = []
    advisories: list[str] = []
    scanned_apps: list[dict[str, Any]] = []
    public_link_groups: list[str] = []
    errors: list[dict[str, Any]] = []

    for ctx in contexts:
        client = client_factory(ctx["keyId"], ctx["issuerId"], ctx["p8Path"]) if client_factory else AscClient(
            ctx["keyId"], ctx["issuerId"], ctx["p8Path"]
        )
        try:
            asc_apps = client.list_apps()
        except AscApiError as exc:
            errors.append({"keyId": ctx["keyId"], **exc.to_dict()})
            continue

        app_by_id: dict[str, dict[str, Any]] = {}
        for a in asc_apps:
            aid = str(a.get("id") or "")
            attrs = a.get("attributes") or {}
            info = {
                "id": aid,
                "name": str(attrs.get("name") or ""),
                "bundleId": str(attrs.get("bundleId") or ""),
                "sku": str(attrs.get("sku") or ""),
            }
            app_by_id[aid] = info

        expected_bundles = set(ctx["expectedBundleIds"])
        relevant_apps = (
            [a for a in app_by_id.values() if a["bundleId"] in expected_bundles]
            if app_id and expected_bundles
            else list(app_by_id.values())
        )
        if not relevant_apps:
            relevant_apps = list(app_by_id.values())
        scanned_apps.extend(relevant_apps)

        # Fetch beta groups
        group_by_id: dict[str, dict[str, Any]] = {}
        try:
            groups_resp = client.list_beta_groups()
            for g in groups_resp.get("data") or []:
                gid = str(g.get("id") or "")
                attrs = g.get("attributes") or {}
                app_rel = ((g.get("relationships") or {}).get("app") or {}).get("data") or {}
                g_app_id = str(app_rel.get("id") or "")
                g_app = app_by_id.get(g_app_id, {})
                is_pub = bool(attrs.get("publicLinkEnabled"))
                if is_pub and attrs.get("name"):
                    public_link_groups.append(
                        f"{attrs.get('name')} ({g_app.get('bundleId') or g_app.get('name') or 'app'})"
                    )
                group_by_id[gid] = {
                    "id": gid,
                    "name": str(attrs.get("name") or ""),
                    "isInternalGroup": bool(attrs.get("isInternalGroup")),
                    "publicLinkEnabled": is_pub,
                    "publicLink": str(attrs.get("publicLink") or ""),
                    "appId": g_app_id,
                    "bundleId": g_app.get("bundleId", ""),
                    "appName": g_app.get("name", ""),
                }
        except AscApiError as exc:
            if exc.status_code == 403:
                permission_warnings.append(f"Key {ctx['keyId']}: {exc.hint}")
            else:
                errors.append({"keyId": ctx["keyId"], **exc.to_dict()})

        # Fetch recent builds for relevant apps (to know if groups actually have a live build)
        group_builds: dict[str, dict[str, Any]] = {}
        for r_app in relevant_apps[:10]:
            try:
                b_resp = client.list_builds(r_app["id"], limit=20)
                for gid, summary in _summarize_group_builds(b_resp).items():
                    group_builds[gid] = summary
            except AscApiError:
                # Non-fatal: we still return tester registration info even if build list fails
                pass

        # 1. External Beta Testers
        try:
            testers_resp = client.list_beta_testers()
            inc_idx = _index_included(testers_resp.get("included") or [])
            for t in testers_resp.get("data") or []:
                tid = str(t.get("id") or "")
                attrs = t.get("attributes") or {}
                email = str(attrs.get("email") or "").strip()
                first_name = str(attrs.get("firstName") or "").strip()
                last_name = str(attrs.get("lastName") or "").strip()
                full_name = f"{first_name} {last_name}".strip()
                state = str(attrs.get("state") or "UNKNOWN")
                invite_type = str(attrs.get("inviteType") or "")

                rels = t.get("relationships") or {}
                t_group_refs = (rels.get("betaGroups") or {}).get("data") or []
                t_app_refs = (rels.get("apps") or {}).get("data") or []

                tester_groups = []
                for gref in t_group_refs:
                    gid = str(gref.get("id") or "")
                    ginfo = dict(group_by_id.get(gid) or {})
                    if not ginfo:
                        inc_g = inc_idx.get(("betaGroups", gid), {})
                        ginfo = {
                            "id": gid,
                            "name": str((inc_g.get("attributes") or {}).get("name") or gid),
                            "isInternalGroup": bool((inc_g.get("attributes") or {}).get("isInternalGroup")),
                        }
                    binfo = group_builds.get(gid, {})
                    ginfo["validBuilds"] = binfo.get("validBuilds", 0)
                    ginfo["processingBuilds"] = binfo.get("processingBuilds", 0)
                    ginfo["expiredBuilds"] = binfo.get("expiredBuilds", 0)
                    ginfo["latestBuild"] = binfo.get("latestBuild")
                    tester_groups.append(ginfo)

                tester_apps = []
                seen_app_ids: set[str] = set()
                for aref in t_app_refs:
                    aid = str(aref.get("id") or "")
                    if aid and aid not in seen_app_ids:
                        seen_app_ids.add(aid)
                        ainfo = app_by_id.get(aid) or {
                            "id": aid,
                            "name": str(((inc_idx.get(("apps", aid), {})).get("attributes") or {}).get("name") or ""),
                            "bundleId": str(((inc_idx.get(("apps", aid), {})).get("attributes") or {}).get("bundleId") or ""),
                        }
                        tester_apps.append(ainfo)
                for g in tester_groups:
                    gaid = str(g.get("appId") or "")
                    if gaid and gaid not in seen_app_ids and gaid in app_by_id:
                        seen_app_ids.add(gaid)
                        tester_apps.append(app_by_id[gaid])

                group_names = " ".join(g.get("name", "") for g in tester_groups)
                if not _matches_query(tokens, email, first_name, last_name, full_name, group_names):
                    continue

                blockers: list[str] = []
                if state == "INVITED":
                    blockers.append("Invitation sent but not yet accepted in TestFlight.")
                elif state == "NOT_INVITED":
                    blockers.append("Tester added without an active invite.")
                elif state == "REVOKED":
                    blockers.append("Tester access was revoked.")
                if not tester_groups:
                    blockers.append("Not assigned to any Beta Group.")
                elif all(g.get("validBuilds", 0) == 0 for g in tester_groups):
                    if any(g.get("processingBuilds", 0) > 0 for g in tester_groups):
                        blockers.append("Latest build in group is still PROCESSING.")
                    elif any(g.get("expiredBuilds", 0) > 0 for g in tester_groups):
                        blockers.append("Builds in assigned group have EXPIRED (>90 days).")
                    elif group_builds:
                        blockers.append("Assigned beta group has no active TestFlight build.")

                can_download = state in ("ACCEPTED", "INSTALLED") and (
                    any(g.get("validBuilds", 0) > 0 for g in tester_groups) or not group_builds
                )
                matches.append({
                    "id": tid,
                    "kind": "external_tester",
                    "kindLabel": "TestFlight Beta Tester",
                    "keyId": ctx["keyId"],
                    "email": email,
                    "firstName": first_name,
                    "lastName": last_name,
                    "name": full_name,
                    "state": state,
                    "inviteType": invite_type,
                    "apps": tester_apps,
                    "groups": tester_groups,
                    "canDownload": can_download,
                    "blockers": blockers,
                })
        except AscApiError as exc:
            if exc.status_code == 403:
                permission_warnings.append(f"Key {ctx['keyId']}: {exc.hint}")
            else:
                errors.append({"keyId": ctx["keyId"], **exc.to_dict()})

        # 2. Internal App Store Connect Team Users
        try:
            users_resp = client.list_users()
            internal_groups = [g for g in group_by_id.values() if g.get("isInternalGroup")]
            for u in users_resp.get("data") or []:
                uid = str(u.get("id") or "")
                attrs = u.get("attributes") or {}
                username = str(attrs.get("username") or "").strip()
                first_name = str(attrs.get("firstName") or "").strip()
                last_name = str(attrs.get("lastName") or "").strip()
                full_name = f"{first_name} {last_name}".strip()
                roles = [str(r) for r in (attrs.get("roles") or [])]
                all_apps_visible = bool(attrs.get("allAppsVisible"))

                if not _matches_query(tokens, username, first_name, last_name, full_name, " ".join(roles)):
                    continue

                matches.append({
                    "id": uid,
                    "kind": "internal_user",
                    "kindLabel": "App Store Connect Internal User",
                    "keyId": ctx["keyId"],
                    "email": username,
                    "firstName": first_name,
                    "lastName": last_name,
                    "name": full_name,
                    "state": "TEAM_MEMBER",
                    "roles": roles,
                    "allAppsVisible": all_apps_visible,
                    "provisioningAllowed": bool(attrs.get("provisioningAllowed")),
                    "apps": relevant_apps if all_apps_visible else [],
                    "groups": [
                        {
                            **g,
                            "validBuilds": group_builds.get(g["id"], {}).get("validBuilds", 0),
                            "processingBuilds": group_builds.get(g["id"], {}).get("processingBuilds", 0),
                            "expiredBuilds": group_builds.get(g["id"], {}).get("expiredBuilds", 0),
                            "latestBuild": group_builds.get(g["id"], {}).get("latestBuild"),
                        }
                        for g in internal_groups
                    ],
                    "canDownload": True,
                    "blockers": [] if internal_groups else ["No internal TestFlight group found for auto-distribution."],
                })
        except AscApiError as exc:
            if exc.status_code == 403:
                permission_warnings.append(f"Key {ctx['keyId']}: {exc.hint}")
            else:
                errors.append({"keyId": ctx["keyId"], **exc.to_dict()})

        # 3. Optional Sandbox IAP Testers
        if include_sandbox:
            try:
                sb_resp = client.list_sandbox_testers()
                for sb in sb_resp.get("data") or []:
                    attrs = sb.get("attributes") or {}
                    ac_name = str(attrs.get("acAccountName") or "").strip()
                    first_name = str(attrs.get("firstName") or "").strip()
                    last_name = str(attrs.get("lastName") or "").strip()
                    full_name = f"{first_name} {last_name}".strip()
                    territory = str(attrs.get("territory") or "")
                    if not _matches_query(tokens, ac_name, first_name, last_name, full_name, territory):
                        continue
                    matches.append({
                        "id": str(sb.get("id") or ""),
                        "kind": "sandbox_tester",
                        "kindLabel": "Sandbox IAP Account",
                        "keyId": ctx["keyId"],
                        "email": ac_name,
                        "firstName": first_name,
                        "lastName": last_name,
                        "name": full_name,
                        "state": f"SANDBOX ({territory})" if territory else "SANDBOX",
                        "apps": [],
                        "groups": [],
                        "canDownload": False,
                        "blockers": ["Sandbox Apple ID is for In-App Purchase testing only, not TestFlight downloads."],
                    })
            except AscApiError as exc:
                if exc.status_code == 403:
                    permission_warnings.append(f"Key {ctx['keyId']}: {exc.hint}")

    # Edge-case advisories
    advisories.append(
        "Apple returns the invited email (betaTesters.email) or ASC team Apple ID (users.username). "
        "If a colleague redeemed the TestFlight invite while signed into a different Apple ID on their iPhone, "
        "Apple does not expose the device's personal Apple ID."
    )
    if public_link_groups:
        advisories.append(
            "Public TestFlight link enabled on group(s): "
            + ", ".join(sorted(set(public_link_groups)))
            + ". Testers who joined via a public link may appear without a corporate email."
        )
    if any(m.get("apps") for m in matches) and len(scanned_apps) > 1:
        matched_bundles = {
            a.get("bundleId") for m in matches for a in (m.get("apps") or []) if a.get("bundleId")
        }
        all_bundles = {a.get("bundleId") for a in scanned_apps if a.get("bundleId")}
        missing_bundles = sorted(all_bundles - matched_bundles)
        if matched_bundles and missing_bundles:
            advisories.append(
                f"Matched account is registered on {', '.join(sorted(matched_bundles))} "
                f"but NOT explicitly listed on: {', '.join(missing_bundles)}."
            )

    summary_text = _build_summary_text(clean_query, matches, advisories, permission_warnings)
    return {
        "success": True if (matches or not errors) else False,
        "configured": True,
        "query": clean_query,
        "appId": app_id,
        "flavor": flavor,
        "scannedApps": scanned_apps,
        "matchCount": len(matches),
        "matches": matches,
        "advisories": advisories,
        "permissionWarnings": permission_warnings,
        "errors": errors,
        "summaryText": summary_text,
    }


def check_ios_device_access(
    query: str = "",
    app_id: str = "",
    flavor: str = "prod",
    ipa_path: str = "",
    client_factory: Any = None,
) -> dict[str, Any]:
    """Compare registered Apple Portal UDIDs against the built .ipa's embedded.mobileprovision."""
    clean_query = (query or "").strip()
    tokens = [t for t in re.split(r"\s+", clean_query.lower()) if t]

    ipa_info = inspect_ipa_provisioning(app_id=app_id, flavor=flavor, ipa_path=ipa_path or None)
    ipa_udids = {u.lower(): u for u in (ipa_info.get("provisionedDevices") or [])}
    profile = ipa_info.get("profile") or {}
    profile_type = str(profile.get("profileType") or "")

    contexts = _discover_apple_contexts(app_id=app_id, flavor=flavor)
    portal_devices: dict[str, dict[str, Any]] = {}
    permission_warnings: list[str] = []
    errors: list[dict[str, Any]] = []

    for ctx in contexts:
        client = client_factory(ctx["keyId"], ctx["issuerId"], ctx["p8Path"]) if client_factory else AscClient(
            ctx["keyId"], ctx["issuerId"], ctx["p8Path"]
        )
        try:
            dev_resp = client.list_devices(platform="IOS")
            for d in dev_resp.get("data") or []:
                attrs = d.get("attributes") or {}
                udid = str(attrs.get("udid") or "").strip()
                if not udid:
                    continue
                portal_devices[udid.lower()] = {
                    "id": str(d.get("id") or ""),
                    "udid": udid,
                    "name": str(attrs.get("name") or ""),
                    "model": str(attrs.get("model") or ""),
                    "deviceClass": str(attrs.get("deviceClass") or ""),
                    "platform": str(attrs.get("platform") or "IOS"),
                    "portalStatus": str(attrs.get("status") or ""),
                    "addedDate": str(attrs.get("addedDate") or ""),
                }
        except AscApiError as exc:
            if exc.status_code == 403:
                permission_warnings.append(f"Key {ctx['keyId']}: {exc.hint}")
            else:
                errors.append({"keyId": ctx["keyId"], **exc.to_dict()})

    all_keys = sorted(set(portal_devices.keys()) | set(ipa_udids.keys()))
    devices_out: list[dict[str, Any]] = []

    for uk in all_keys:
        pdev = portal_devices.get(uk)
        udid = (pdev or {}).get("udid") or ipa_udids.get(uk, "")
        name = (pdev or {}).get("name") or ""
        model = (pdev or {}).get("model") or ""
        if not _matches_query(tokens, udid, name, model):
            continue

        in_portal = pdev is not None
        in_ipa = uk in ipa_udids
        portal_status = (pdev or {}).get("portalStatus") or ""

        if not ipa_info.get("hasIpa"):
            status_label = "PORTAL_ONLY"
            diagnosis = "Registered in Apple Portal (no local .ipa found to verify embedded profile)."
        elif profile_type == "app-store":
            status_label = "APP_STORE_PROFILE"
            diagnosis = "IPA uses an App Store / TestFlight profile (does not embed device UDIDs; install via TestFlight)."
        elif in_portal and in_ipa and portal_status == "ENABLED":
            status_label = "READY"
            diagnosis = "Device UDID is enabled in Apple Portal AND embedded in this IPA."
        elif in_portal and not in_ipa:
            status_label = "MISSING_FROM_IPA"
            diagnosis = (
                "Device IS registered in Apple Portal, but MISSING from this IPA's embedded.mobileprovision. "
                "Regenerate the ad-hoc/development provisioning profile and rebuild the IPA."
            )
        elif in_portal and portal_status != "ENABLED":
            status_label = "DISABLED_IN_PORTAL"
            diagnosis = f"Device status in Apple Portal is '{portal_status}' (must be ENABLED)."
        else:
            status_label = "IPA_ONLY"
            diagnosis = "UDID is in the IPA profile, not returned by the current Apple Portal key."

        devices_out.append({
            "udid": udid,
            "name": name,
            "model": model,
            "deviceClass": (pdev or {}).get("deviceClass") or "",
            "portalStatus": portal_status,
            "addedDate": (pdev or {}).get("addedDate") or "",
            "inPortal": in_portal,
            "inIpaProfile": in_ipa,
            "statusLabel": status_label,
            "diagnosis": diagnosis,
        })

    advisories: list[str] = []
    if ipa_info.get("hasIpa") and profile_type == "app-store":
        advisories.append(
            "This IPA is signed with an App Store distribution profile. It cannot be installed via ad-hoc OTA QR; distribute via TestFlight."
        )
    if clean_query and not devices_out:
        advisories.append(
            f"UDID/device '{clean_query}' was not found in Apple Developer Portal or the IPA provisioning profile. "
            "Ask the user for their iPhone UDID (Finder/Xcode/Settings) and register it before rebuilding an ad-hoc IPA."
        )

    return {
        "success": True,
        "query": clean_query,
        "appId": app_id,
        "flavor": flavor,
        "ipa": ipa_info,
        "portalConfigured": bool(contexts),
        "portalDeviceCount": len(portal_devices),
        "ipaDeviceCount": len(ipa_udids),
        "deviceCount": len(devices_out),
        "devices": devices_out,
        "advisories": advisories,
        "permissionWarnings": permission_warnings,
        "errors": errors,
    }


def get_store_distribution_status(
    app_id: str,
    flavor: str = "prod",
    client_factory: Any = None,
) -> dict[str, Any]:
    """Return live TestFlight build/group status and Google Play track release status for an app."""
    if not app_id or not config.SAFE_ID_PATTERN.match(app_id):
        return {"success": False, "error": "A valid app id is required."}

    ios_status: dict[str, Any] = {"configured": False, "apps": [], "builds": [], "groups": [], "warnings": []}
    contexts = _discover_apple_contexts(app_id=app_id, flavor=flavor)
    if contexts:
        ios_status["configured"] = True
        ctx = contexts[0]
        client = client_factory(ctx["keyId"], ctx["issuerId"], ctx["p8Path"]) if client_factory else AscClient(
            ctx["keyId"], ctx["issuerId"], ctx["p8Path"]
        )
        try:
            asc_apps = client.list_apps()
            expected = set(ctx["expectedBundleIds"])
            matched_apps = [
                a for a in asc_apps
                if ((a.get("attributes") or {}).get("bundleId") in expected)
            ] or asc_apps[:5]

            for a in matched_apps:
                aid = str(a.get("id") or "")
                attrs = a.get("attributes") or {}
                ios_status["apps"].append({
                    "id": aid,
                    "name": str(attrs.get("name") or ""),
                    "bundleId": str(attrs.get("bundleId") or ""),
                })
                try:
                    groups_resp = client.list_beta_groups(app_asc_id=aid)
                    for g in groups_resp.get("data") or []:
                        ga = g.get("attributes") or {}
                        ios_status["groups"].append({
                            "id": str(g.get("id") or ""),
                            "appId": aid,
                            "bundleId": str(attrs.get("bundleId") or ""),
                            "name": str(ga.get("name") or ""),
                            "isInternalGroup": bool(ga.get("isInternalGroup")),
                            "publicLinkEnabled": bool(ga.get("publicLinkEnabled")),
                            "publicLink": str(ga.get("publicLink") or ""),
                        })
                except AscApiError as exc:
                    ios_status["warnings"].append(exc.hint or str(exc))

                try:
                    b_resp = client.list_builds(aid, limit=10)
                    inc = _index_included(b_resp.get("included") or [])
                    for b in b_resp.get("data") or []:
                        ba = b.get("attributes") or {}
                        rels = b.get("relationships") or {}
                        pre_rel = (rels.get("preReleaseVersion") or {}).get("data") or {}
                        pre_obj = inc.get(("preReleaseVersions", str(pre_rel.get("id") or "")), {})
                        short_ver = str((pre_obj.get("attributes") or {}).get("version") or "")
                        det_rel = (rels.get("buildBetaDetail") or {}).get("data") or {}
                        det_obj = inc.get(("buildBetaDetails", str(det_rel.get("id") or "")), {})
                        det_a = det_obj.get("attributes") or {}
                        grp_ids = [str(g.get("id") or "") for g in ((rels.get("betaGroups") or {}).get("data") or [])]
                        ios_status["builds"].append({
                            "id": str(b.get("id") or ""),
                            "bundleId": str(attrs.get("bundleId") or ""),
                            "version": short_ver,
                            "buildNumber": str(ba.get("version") or ""),
                            "processingState": str(ba.get("processingState") or ""),
                            "expired": bool(ba.get("expired")),
                            "uploadedDate": str(ba.get("uploadedDate") or ""),
                            "externalBuildState": str(det_a.get("externalBuildState") or ""),
                            "internalBuildState": str(det_a.get("internalBuildState") or ""),
                            "betaGroupIds": grp_ids,
                        })
                except AscApiError as exc:
                    ios_status["warnings"].append(exc.hint or str(exc))
        except AscApiError as exc:
            ios_status["error"] = str(exc)
            if exc.hint:
                ios_status["warnings"].append(exc.hint)

    android_status = inspect_play_tracks(app_id=app_id, flavor=flavor)
    return {
        "success": True,
        "appId": app_id,
        "flavor": flavor,
        "ios": ios_status,
        "android": android_status,
    }


def invite_testflight_tester(
    app_id: str,
    email: str,
    *,
    first_name: str = "",
    last_name: str = "",
    group_id: str = "",
    group_name: str = "",
    resend: bool = False,
    confirmed: bool = False,
    flavor: str = "prod",
    client_factory: Any = None,
) -> dict[str, Any]:
    """Add a colleague to a TestFlight beta group or resend their invitation (confirmation-gated)."""
    if not app_id or not config.SAFE_ID_PATTERN.match(app_id):
        return {"success": False, "error": "A valid app id is required."}
    clean_email = (email or "").strip()
    if not _EMAIL_RE.match(clean_email):
        return {"success": False, "error": "A valid email address is required."}

    contexts = _discover_apple_contexts(app_id=app_id, flavor=flavor)
    if not contexts:
        return {
            "success": False,
            "error": "App Store Connect .p8 API key / Issuer ID not configured for this app.",
        }

    ctx = contexts[0]
    if not confirmed:
        return {
            "success": False,
            "needsConfirmation": True,
            "preview": {
                "appId": app_id,
                "email": clean_email,
                "firstName": first_name,
                "lastName": last_name,
                "groupId": group_id,
                "groupName": group_name,
                "resend": resend,
            },
            "error": f"Confirm TestFlight {'resend invite for' if resend else 'invite for'} {clean_email}.",
        }

    client = client_factory(ctx["keyId"], ctx["issuerId"], ctx["p8Path"]) if client_factory else AscClient(
        ctx["keyId"], ctx["issuerId"], ctx["p8Path"]
    )
    try:
        existing = client.list_beta_testers(email=clean_email).get("data") or []
        if resend:
            if not existing:
                return {"success": False, "error": f"No TestFlight beta tester found with email {clean_email}."}
            tester_id = str(existing[0].get("id") or "")
            client.send_beta_invitation(tester_id)
            return {
                "success": True,
                "action": "resent",
                "email": clean_email,
                "testerId": tester_id,
                "message": f"Resent TestFlight invitation to {clean_email}.",
            }

        target_group_ids: list[str] = [group_id] if group_id else []
        resolved_group_name = group_name
        if not target_group_ids:
            asc_apps = client.list_apps()
            expected = set(ctx["expectedBundleIds"])
            target_app = next(
                (a for a in asc_apps if (a.get("attributes") or {}).get("bundleId") in expected),
                asc_apps[0] if asc_apps else None,
            )
            if target_app:
                groups = client.list_beta_groups(app_asc_id=str(target_app.get("id") or "")).get("data") or []
                if group_name:
                    match = next(
                        (g for g in groups if str((g.get("attributes") or {}).get("name") or "").lower() == group_name.strip().lower()),
                        None,
                    )
                    if match:
                        target_group_ids = [str(match.get("id") or "")]
                if not target_group_ids:
                    ext = next((g for g in groups if not (g.get("attributes") or {}).get("isInternalGroup")), None)
                    chosen = ext or (groups[0] if groups else None)
                    if chosen:
                        target_group_ids = [str(chosen.get("id") or "")]
                        resolved_group_name = str((chosen.get("attributes") or {}).get("name") or "")

        if not target_group_ids:
            return {"success": False, "error": "No TestFlight Beta Group found to attach this tester to."}

        created = client.add_beta_tester(
            clean_email,
            first_name=first_name,
            last_name=last_name,
            beta_group_ids=target_group_ids,
        )
        tester_id = str(((created.get("data") or {}).get("id")) or "")
        return {
            "success": True,
            "action": "invited",
            "email": clean_email,
            "testerId": tester_id,
            "groupIds": target_group_ids,
            "groupName": resolved_group_name,
            "message": f"Invited {clean_email} to TestFlight" + (f" ({resolved_group_name})" if resolved_group_name else "") + ".",
        }
    except AscApiError as exc:
        return {"success": False, "error": str(exc), "hint": exc.hint, "details": exc.to_dict()}
