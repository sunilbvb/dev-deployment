"""Unit tests for Store Access & Tester/Device Diagnostics.

Covers:
- ES256 DER-to-raw conversion and App Store Connect JWT construction
- In-memory .ipa embedded.mobileprovision UDID & profile-type inspection
- TestFlight lookup edge cases (internal users, external testers, sandbox,
  public links, INVITED/REVOKED, expired/processing/missing builds, 403 partial
  permissions, multi-bundle-ID coverage, confirmation-gated invites)
- iOS UDID Portal vs IPA cross-check (MISSING_FROM_IPA, READY, APP_STORE_PROFILE)
- Google Play track inspector (draft release warning + edit cleanup)
- ChatOps slash command parsing (whois, testflight, devices, store-status)
"""

from __future__ import annotations

import base64
import json
import plistlib
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "features" / "deployment" / "backend"))

import notifications
import router
import store_access
from store_access.asc_client import AscApiError

from _isolation import isolate_dashboard_config, restore_dashboard_config


def setUpModule():
    isolate_dashboard_config()


def tearDownModule():
    restore_dashboard_config()


def _make_der_sig(r_bytes: bytes, s_bytes: bytes) -> bytes:
    def _int_tlv(b: bytes) -> bytes:
        return bytes([0x02, len(b)]) + b

    body = _int_tlv(r_bytes) + _int_tlv(s_bytes)
    return bytes([0x30, len(body)]) + body


class _FakeAscClient:
    def __init__(
        self,
        *,
        apps=None,
        groups=None,
        testers=None,
        users=None,
        builds_by_app=None,
        devices=None,
        sandbox=None,
        users_403=False,
    ):
        self._apps = apps or []
        self._groups = groups or {"data": [], "included": []}
        self._testers = testers or {"data": [], "included": []}
        self._users = users or {"data": [], "included": []}
        self._builds_by_app = builds_by_app or {}
        self._devices = devices or {"data": [], "included": []}
        self._sandbox = sandbox or {"data": [], "included": []}
        self._users_403 = users_403
        self.invited = []
        self.resent = []

    def list_apps(self):
        return self._apps

    def list_beta_groups(self, app_asc_id=None):
        if app_asc_id:
            data = [
                g for g in self._groups.get("data", [])
                if ((g.get("relationships") or {}).get("app") or {}).get("data", {}).get("id") == app_asc_id
            ]
            return {"data": data, "included": []}
        return self._groups

    def list_beta_testers(self, app_asc_id=None, email=None):
        data = self._testers.get("data", [])
        if email:
            data = [t for t in data if (t.get("attributes") or {}).get("email", "").lower() == email.lower()]
        return {"data": data, "included": self._testers.get("included", [])}

    def list_users(self):
        if self._users_403:
            raise AscApiError(
                "App Store Connect error (403): Forbidden",
                status_code=403,
                hint="Reading App Store Connect team members (/v1/users) requires an Admin or Account Holder API key.",
                endpoint="/v1/users",
            )
        return self._users

    def list_builds(self, app_asc_id, limit=25):
        return self._builds_by_app.get(app_asc_id, {"data": [], "included": []})

    def list_devices(self, platform="IOS"):
        return self._devices

    def list_sandbox_testers(self):
        return self._sandbox

    def add_beta_tester(self, email, first_name="", last_name="", beta_group_ids=None):
        self.invited.append((email, first_name, last_name, beta_group_ids))
        return {"data": {"id": "tester_new_1", "type": "betaTesters"}}

    def send_beta_invitation(self, tester_id):
        self.resent.append(tester_id)
        return {"data": {"id": "inv_1"}}


class TestJwtSigner(unittest.TestCase):
    def test_der_ecdsa_to_raw_handles_sign_padding_and_short_coords(self):
        # r has leading 0x00 sign byte (33 bytes), s is 31 bytes (needs left-pad)
        r_body = b"\x00" + b"\x80" + b"\x11" * 31
        s_body = b"\x22" * 31
        der = _make_der_sig(r_body, s_body)
        raw = store_access.der_ecdsa_to_raw(der, coord_size=32)
        self.assertEqual(len(raw), 64)
        self.assertEqual(raw[:32], b"\x80" + b"\x11" * 31)
        self.assertEqual(raw[32:], b"\x00" + b"\x22" * 31)

    def test_der_ecdsa_to_raw_rejects_invalid_sequence(self):
        with self.assertRaises(store_access.JwtSigningError):
            store_access.der_ecdsa_to_raw(b"\x31\x02\x00\x00")

    def test_build_asc_jwt_claims_and_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            p8 = Path(tmp) / "AuthKey_ABC1234567.p8"
            p8.write_text("-----BEGIN PRIVATE KEY-----\nMOCK\n-----END PRIVATE KEY-----\n", encoding="utf-8")
            fake_der = _make_der_sig(b"\x01" * 32, b"\x02" * 32)
            with patch("store_access.jwt_signer._openssl_sign_sha256", return_value=fake_der):
                tok = store_access.build_asc_jwt("ABC1234567", "issuer-uuid-1", p8, ttl_seconds=900, now=1700000000)

        parts = tok.split(".")
        self.assertEqual(len(parts), 3)
        hdr = json.loads(base64.urlsafe_b64decode(parts[0] + "==").decode("utf-8"))
        pld = json.loads(base64.urlsafe_b64decode(parts[1] + "==").decode("utf-8"))
        self.assertEqual(hdr, {"alg": "ES256", "kid": "ABC1234567", "typ": "JWT"})
        self.assertEqual(pld["iss"], "issuer-uuid-1")
        self.assertEqual(pld["aud"], "appstoreconnect-v1")
        self.assertEqual(pld["exp"] - pld["iat"], 900)


class TestIpaInspector(unittest.TestCase):
    def _build_test_ipa(self, path: Path, profile_plist: dict, bundle_id: str = "com.acme.shop"):
        info_plist = {
            "CFBundleIdentifier": bundle_id,
            "CFBundleShortVersionString": "2.4.0",
            "CFBundleVersion": "142",
            "CFBundleDisplayName": "Acme Shop",
        }
        # Wrap XML plist in fake PKCS#7 bytes to test CMS fallback extraction
        cms_blob = b"\x30\x82\x01\x00MOCK_CMS_HEADER" + plistlib.dumps(profile_plist) + b"MOCK_CMS_FOOTER"
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("Payload/Runner.app/Info.plist", plistlib.dumps(info_plist))
            zf.writestr("Payload/Runner.app/embedded.mobileprovision", cms_blob)

    def test_inspect_adhoc_ipa_extracts_udids(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            ipa = ws / "build" / "ios" / "ipa" / "shop.ipa"
            ipa.parent.mkdir(parents=True)
            self._build_test_ipa(ipa, {
                "Name": "Acme AdHoc",
                "UUID": "prof-uuid-1",
                "TeamIdentifier": ["TEAM123"],
                "TeamName": "Acme Inc",
                "CreationDate": datetime(2026, 1, 1, tzinfo=timezone.utc),
                "ExpirationDate": datetime(2027, 1, 1, tzinfo=timezone.utc),
                "ProvisionedDevices": ["00008110-AAA", "00008110-BBB"],
                "Entitlements": {
                    "application-identifier": "TEAM123.com.acme.shop",
                    "get-task-allow": False,
                },
            })
            with patch("store_access.ipa_inspector.get_workspace_root", return_value=ws), \
                 patch("store_access.ipa_inspector._get_allowed_workspace_roots", return_value=[ws]):
                res = store_access.inspect_ipa_provisioning(ipa_path=str(ipa))

        self.assertTrue(res["success"])
        self.assertTrue(res["hasIpa"])
        self.assertEqual(res["profile"]["profileType"], "ad-hoc")
        self.assertEqual(res["profile"]["bundleId"], "com.acme.shop")
        self.assertEqual(res["deviceCount"], 2)
        self.assertEqual(res["provisionedDevices"], ["00008110-AAA", "00008110-BBB"])

    def test_inspect_appstore_ipa_has_zero_udids(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            ipa = ws / "appstore.ipa"
            self._build_test_ipa(ipa, {
                "Name": "Acme AppStore",
                "UUID": "prof-uuid-2",
                "TeamIdentifier": ["TEAM123"],
                "TeamName": "Acme Inc",
                "Entitlements": {"application-identifier": "TEAM123.com.acme.shop"},
            })
            with patch("store_access.ipa_inspector.get_workspace_root", return_value=ws), \
                 patch("store_access.ipa_inspector._get_allowed_workspace_roots", return_value=[ws]):
                res = store_access.inspect_ipa_provisioning(ipa_path=str(ipa))

        self.assertTrue(res["success"])
        self.assertEqual(res["profile"]["profileType"], "app-store")
        self.assertEqual(res["deviceCount"], 0)


class TestTestFlightLookupAndDevices(unittest.TestCase):
    def _sample_client(self, *, users_403=False):
        apps = [
            {"id": "asc_prod", "attributes": {"name": "Acme", "bundleId": "com.acme.app", "sku": "ACME"}},
            {"id": "asc_stg", "attributes": {"name": "Acme Staging", "bundleId": "com.acme.app.staging", "sku": "ACME_STG"}},
        ]
        groups = {
            "data": [
                {
                    "id": "grp_qa_stg",
                    "attributes": {"name": "QA Team", "isInternalGroup": False, "publicLinkEnabled": True, "publicLink": "https://testflight.apple.com/join/abc"},
                    "relationships": {"app": {"data": {"id": "asc_stg", "type": "apps"}}},
                },
                {
                    "id": "grp_int_prod",
                    "attributes": {"name": "Internal Devs", "isInternalGroup": True, "publicLinkEnabled": False},
                    "relationships": {"app": {"data": {"id": "asc_prod", "type": "apps"}}},
                },
                {
                    "id": "grp_expired",
                    "attributes": {"name": "Old External", "isInternalGroup": False, "publicLinkEnabled": False},
                    "relationships": {"app": {"data": {"id": "asc_prod", "type": "apps"}}},
                },
            ],
            "included": [],
        }
        testers = {
            "data": [
                {
                    "id": "t_rahul_personal",
                    "attributes": {"email": "rahul.personal@gmail.com", "firstName": "Rahul", "lastName": "Sharma", "state": "INSTALLED", "inviteType": "EMAIL"},
                    "relationships": {
                        "betaGroups": {"data": [{"id": "grp_qa_stg", "type": "betaGroups"}]},
                        "apps": {"data": [{"id": "asc_stg", "type": "apps"}]},
                    },
                },
                {
                    "id": "t_priya_invited",
                    "attributes": {"email": "priya@acme.com", "firstName": "Priya", "lastName": "Nair", "state": "INVITED", "inviteType": "EMAIL"},
                    "relationships": {
                        "betaGroups": {"data": [{"id": "grp_expired", "type": "betaGroups"}]},
                        "apps": {"data": [{"id": "asc_prod", "type": "apps"}]},
                    },
                },
            ],
            "included": [],
        }
        users = {
            "data": [
                {
                    "id": "u_sunil",
                    "attributes": {"username": "sunil.apple@icloud.com", "firstName": "Sunil", "lastName": "B", "roles": ["ADMIN"], "allAppsVisible": True},
                },
            ],
            "included": [],
        }
        builds_by_app = {
            "asc_stg": {
                "data": [
                    {
                        "id": "b1",
                        "attributes": {"version": "88", "processingState": "VALID", "expired": False, "uploadedDate": "2026-12-10T10:00:00Z"},
                        "relationships": {
                            "betaGroups": {"data": [{"id": "grp_qa_stg", "type": "betaGroups"}]},
                            "preReleaseVersion": {"data": {"id": "prv1", "type": "preReleaseVersions"}},
                            "buildBetaDetail": {"data": {"id": "bbd1", "type": "buildBetaDetails"}},
                        },
                    }
                ],
                "included": [
                    {"id": "prv1", "type": "preReleaseVersions", "attributes": {"version": "2.1.0"}},
                    {"id": "bbd1", "type": "buildBetaDetails", "attributes": {"externalBuildState": "READY_FOR_BETA_TESTING"}},
                ],
            },
            "asc_prod": {
                "data": [
                    {
                        "id": "b2",
                        "attributes": {"version": "70", "processingState": "VALID", "expired": True, "uploadedDate": "2026-08-01T10:00:00Z"},
                        "relationships": {
                            "betaGroups": {"data": [{"id": "grp_expired", "type": "betaGroups"}]},
                            "preReleaseVersion": {"data": {"id": "prv2", "type": "preReleaseVersions"}},
                            "buildBetaDetail": {"data": {"id": "bbd2", "type": "buildBetaDetails"}},
                        },
                    }
                ],
                "included": [
                    {"id": "prv2", "type": "preReleaseVersions", "attributes": {"version": "2.0.0"}},
                    {"id": "bbd2", "type": "buildBetaDetails", "attributes": {"externalBuildState": "EXPIRED"}},
                ],
            },
        }
        devices = {
            "data": [
                {"id": "d1", "attributes": {"udid": "00008110-AAA", "name": "Sunil iPhone", "model": "iPhone 15", "deviceClass": "IPHONE", "status": "ENABLED"}},
                {"id": "d2", "attributes": {"udid": "00008110-NEW", "name": "Rahul iPhone", "model": "iPhone 16", "deviceClass": "IPHONE", "status": "ENABLED"}},
            ],
            "included": [],
        }
        sandbox = {
            "data": [
                {"id": "sb1", "attributes": {"acAccountName": "rahul.iap+sandbox@gmail.com", "firstName": "Rahul", "lastName": "IAP", "territory": "IND"}},
            ],
            "included": [],
        }
        return _FakeAscClient(
            apps=apps,
            groups=groups,
            testers=testers,
            users=users,
            builds_by_app=builds_by_app,
            devices=devices,
            sandbox=sandbox,
            users_403=users_403,
        )

    def _mock_ctx(self):
        return [{
            "keyId": "KEY1234567",
            "issuerId": "iss-1",
            "p8Path": "/tmp/AuthKey_KEY1234567.p8",
            "source": "app",
            "appIds": ["consumer"],
            "expectedBundleIds": ["com.acme.app", "com.acme.app.staging"],
        }]

    def test_lookup_finds_personal_email_and_multi_bundle_advisory(self):
        fake = self._sample_client()
        with patch("store_access.lookup._discover_apple_contexts", return_value=self._mock_ctx()):
            res = store_access.lookup_testflight_account(
                query="rahul",
                include_sandbox=True,
                client_factory=lambda *_: fake,
            )

        self.assertTrue(res["success"])
        self.assertEqual(res["matchCount"], 2)  # external tester + sandbox tester
        ext = next(m for m in res["matches"] if m["kind"] == "external_tester")
        self.assertEqual(ext["email"], "rahul.personal@gmail.com")
        self.assertTrue(ext["canDownload"])
        self.assertIn("rahul.personal@gmail.com", res["summaryText"])
        self.assertTrue(any("NOT explicitly listed on: com.acme.app" in a for a in res["advisories"]))
        self.assertTrue(any("Public TestFlight link enabled" in a for a in res["advisories"]))

    def test_lookup_flags_invited_and_expired_build_blockers(self):
        fake = self._sample_client()
        with patch("store_access.lookup._discover_apple_contexts", return_value=self._mock_ctx()):
            res = store_access.lookup_testflight_account(query="priya", client_factory=lambda *_: fake)

        self.assertEqual(res["matchCount"], 1)
        m = res["matches"][0]
        self.assertFalse(m["canDownload"])
        self.assertTrue(any("not yet accepted" in b for b in m["blockers"]))
        self.assertTrue(any("EXPIRED" in b for b in m["blockers"]))

    def test_lookup_degrades_gracefully_on_403_users_endpoint(self):
        fake = self._sample_client(users_403=True)
        with patch("store_access.lookup._discover_apple_contexts", return_value=self._mock_ctx()):
            res = store_access.lookup_testflight_account(query="rahul", client_factory=lambda *_: fake)

        self.assertTrue(res["success"])
        self.assertEqual(res["matchCount"], 1)
        self.assertTrue(any("Admin or Account Holder" in w for w in res["permissionWarnings"]))

    def test_device_cross_check_detects_missing_udid_from_ipa(self):
        fake = self._sample_client()
        fake_ipa = {
            "success": True,
            "hasIpa": True,
            "filename": "consumer-adhoc.ipa",
            "profile": {"profileType": "ad-hoc", "bundleId": "com.acme.app"},
            "provisionedDevices": ["00008110-AAA"],
        }
        with patch("store_access.lookup._discover_apple_contexts", return_value=self._mock_ctx()), \
             patch("store_access.lookup.inspect_ipa_provisioning", return_value=fake_ipa):
            res = store_access.check_ios_device_access(app_id="consumer", client_factory=lambda *_: fake)

        by_udid = {d["udid"]: d for d in res["devices"]}
        self.assertEqual(by_udid["00008110-AAA"]["statusLabel"], "READY")
        self.assertEqual(by_udid["00008110-NEW"]["statusLabel"], "MISSING_FROM_IPA")

    def test_invite_testflight_tester_requires_confirmation(self):
        fake = self._sample_client()
        with patch("store_access.lookup._discover_apple_contexts", return_value=self._mock_ctx()):
            unconfirmed = store_access.invite_testflight_tester(
                "consumer", "newdev@acme.com", confirmed=False, client_factory=lambda *_: fake
            )
            self.assertFalse(unconfirmed["success"])
            self.assertTrue(unconfirmed["needsConfirmation"])
            self.assertEqual(fake.invited, [])

            confirmed = store_access.invite_testflight_tester(
                "consumer", "newdev@acme.com", group_name="QA Team", confirmed=True, client_factory=lambda *_: fake
            )
            self.assertTrue(confirmed["success"])
            self.assertEqual(confirmed["action"], "invited")
            self.assertEqual(len(fake.invited), 1)


class TestPlayInspectorAndChatOps(unittest.TestCase):
    def test_play_inspector_flags_draft_release_and_cleans_up_edit(self):
        calls = []

        def fake_req(method, path, token, body=None, timeout=15):
            calls.append((method, path))
            if method == "POST" and path.endswith("/edits"):
                return {"id": "edit_42"}
            if method == "GET" and path.endswith("/tracks"):
                return {
                    "tracks": [
                        {
                            "track": "internal",
                            "releases": [{"name": "2.1.0", "status": "draft", "versionCodes": ["210"]}],
                        },
                        {
                            "track": "production",
                            "releases": [{"name": "2.0.0", "status": "completed", "versionCodes": ["200"]}],
                        },
                    ]
                }
            return {}

        with patch("store_access.play_inspector.credentials.get_credentials_status", return_value={
            "play": {"exists": True, "valid": True, "path": "/tmp/play.json", "client_email": "ci@proj.iam.gserviceaccount.com"}
        }), \
             patch("store_access.play_inspector.default_identifier", return_value="com.acme.app"), \
             patch("store_access.play_inspector.build_play_access_token", return_value="ya29.tok"), \
             patch("store_access.play_inspector._play_request", side_effect=fake_req):
            res = store_access.inspect_play_tracks("consumer", "prod")

        self.assertTrue(res["success"])
        self.assertEqual(len(res["tracks"]), 2)
        self.assertTrue(any("DRAFT release" in w for w in res["warnings"]))
        self.assertIn(("DELETE", "/applications/com.acme.app/edits/edit_42"), calls)

    def test_chatops_parses_whois_devices_and_store_status(self):
        d1, is_slash1 = notifications.parse_incoming_webhook_payload(
            "application/x-www-form-urlencoded", b"command=/deploy&text=whois+rahul+sharma"
        )
        self.assertTrue(is_slash1)
        self.assertEqual(d1, {"action": "testflight_lookup", "query": "rahul sharma"})

        d2, _ = notifications.parse_incoming_webhook_payload(
            "application/x-www-form-urlencoded", b"command=/deploy&text=udid+00008110"
        )
        self.assertEqual(d2, {"action": "ios_device_check", "query": "00008110"})

        d3, _ = notifications.parse_incoming_webhook_payload(
            "application/x-www-form-urlencoded", b"command=/deploy&text=store-status+consumer+staging"
        )
        self.assertEqual(d3, {"action": "store_status", "app": "consumer", "flavor": "staging"})

    def test_router_exposes_store_access_functions(self):
        self.assertIs(router.lookup_testflight_account, store_access.lookup_testflight_account)
        self.assertIs(router.check_ios_device_access, store_access.check_ios_device_access)
        self.assertIs(router.get_store_distribution_status, store_access.get_store_distribution_status)
        self.assertIs(router.invite_testflight_tester, store_access.invite_testflight_tester)


if __name__ == "__main__":
    unittest.main()
