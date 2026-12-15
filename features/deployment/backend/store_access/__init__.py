"""Store Access & Tester/Device Diagnostics package.

Pure Python standard library only. Provides:
- App Store Connect TestFlight tester / internal user / sandbox lookup
- In-memory .ipa embedded.mobileprovision UDID inspection & Portal cross-check
- Google Play track release inspection (draft vs completed)
- Confirmation-gated TestFlight tester invitation / resend
"""

from __future__ import annotations

from .asc_client import AscApiError, AscClient
from .ipa_inspector import extract_plist_from_mobileprovision, inspect_ipa_provisioning
from .jwt_signer import JwtSigningError, build_asc_jwt, build_play_access_token, der_ecdsa_to_raw
from .lookup import (
    check_ios_device_access,
    get_store_distribution_status,
    invite_testflight_tester,
    lookup_testflight_account,
)
from .play_inspector import inspect_play_tracks

__all__ = [
    "AscApiError",
    "AscClient",
    "JwtSigningError",
    "build_asc_jwt",
    "build_play_access_token",
    "check_ios_device_access",
    "der_ecdsa_to_raw",
    "extract_plist_from_mobileprovision",
    "get_store_distribution_status",
    "inspect_ipa_provisioning",
    "inspect_play_tracks",
    "invite_testflight_tester",
    "lookup_testflight_account",
]
