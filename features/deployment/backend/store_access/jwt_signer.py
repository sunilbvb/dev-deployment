"""Zero-dependency JWT and OAuth2 token signing using the system OpenSSL CLI.

Supports:
- Apple App Store Connect ES256 (ECDSA P-256 + SHA-256) JWTs from .p8 keys.
- Google Play Developer API RS256 OAuth2 service-account assertions.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Union


class JwtSigningError(RuntimeError):
    """Raised when a credential cannot be signed into a valid token."""


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _read_der_length(buf: bytes, offset: int) -> tuple[int, int]:
    if offset >= len(buf):
        raise JwtSigningError("Truncated DER signature")
    first = buf[offset]
    offset += 1
    if first < 0x80:
        return first, offset
    num_bytes = first & 0x7F
    if num_bytes == 0 or offset + num_bytes > len(buf):
        raise JwtSigningError("Invalid DER length encoding")
    length = int.from_bytes(buf[offset:offset + num_bytes], "big")
    return length, offset + num_bytes


def der_ecdsa_to_raw(der_sig: bytes, coord_size: int = 32) -> bytes:
    """Convert an ASN.1 DER ECDSA signature (r, s) into fixed-width raw r || s bytes."""
    if not der_sig or der_sig[0] != 0x30:
        raise JwtSigningError("Expected ASN.1 SEQUENCE in ECDSA signature")
    seq_len, idx = _read_der_length(der_sig, 1)
    if idx + seq_len != len(der_sig):
        raise JwtSigningError("Malformed DER signature length")

    coords: list[bytes] = []
    for _ in range(2):
        if idx >= len(der_sig) or der_sig[idx] != 0x02:
            raise JwtSigningError("Expected ASN.1 INTEGER in ECDSA signature")
        int_len, idx = _read_der_length(der_sig, idx + 1)
        if int_len <= 0 or idx + int_len > len(der_sig):
            raise JwtSigningError("Invalid INTEGER length in ECDSA signature")
        raw_int = der_sig[idx:idx + int_len]
        idx += int_len
        stripped = raw_int.lstrip(b"\x00")
        if len(stripped) > coord_size:
            raise JwtSigningError(f"ECDSA coordinate exceeds {coord_size} bytes")
        coords.append(stripped.rjust(coord_size, b"\x00"))

    if idx != len(der_sig):
        raise JwtSigningError("Trailing bytes in DER ECDSA signature")
    return coords[0] + coords[1]


def _openssl_sign_sha256(signing_input: bytes, key_path: Path) -> bytes:
    """Sign bytes with SHA-256 using an on-disk PEM private key via OpenSSL."""
    try:
        proc = subprocess.run(
            ["openssl", "dgst", "-sha256", "-sign", str(key_path)],
            input=signing_input,
            capture_output=True,
            timeout=10,
        )
    except FileNotFoundError as exc:
        raise JwtSigningError("OpenSSL CLI is required to sign API tokens but was not found on PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise JwtSigningError("Timed out while signing API token with OpenSSL.") from exc
    except OSError as exc:
        raise JwtSigningError(f"Failed to invoke OpenSSL: {exc}") from exc

    if proc.returncode != 0 or not proc.stdout:
        stderr = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
        raise JwtSigningError(f"OpenSSL signing failed: {stderr or 'empty signature'}")
    return proc.stdout


def build_asc_jwt(
    key_id: str,
    issuer_id: str,
    p8_path: Union[str, Path],
    ttl_seconds: int = 900,
    now: Union[int, None] = None,
) -> str:
    """Build an App Store Connect ES256 JWT signed by AuthKey_<KEYID>.p8."""
    clean_kid = (key_id or "").strip()
    clean_iss = (issuer_id or "").strip()
    if not clean_kid:
        raise JwtSigningError("Missing Apple API Key ID (APPLE_API_KEY).")
    if not clean_iss:
        raise JwtSigningError("Missing Apple Issuer ID (APPLE_API_ISSUER).")

    key_file = Path(p8_path)
    if not key_file.is_file():
        raise JwtSigningError(f"Apple .p8 private key file not found: {key_file}")

    # Apple enforces max 20 minutes (1200s) token lifetime.
    lifetime = max(60, min(int(ttl_seconds), 1140))
    issued_at = int(now if now is not None else time.time())

    header = {"alg": "ES256", "kid": clean_kid, "typ": "JWT"}
    payload = {
        "iss": clean_iss,
        "iat": issued_at,
        "exp": issued_at + lifetime,
        "aud": "appstoreconnect-v1",
    }
    signing_input = (
        _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        + "."
        + _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    )
    der_sig = _openssl_sign_sha256(signing_input.encode("ascii"), key_file)
    raw_sig = der_ecdsa_to_raw(der_sig, coord_size=32)
    return f"{signing_input}.{_b64url(raw_sig)}"


def build_play_access_token(
    service_account_path: Union[str, Path],
    scope: str = "https://www.googleapis.com/auth/androidpublisher",
    timeout: int = 15,
) -> str:
    """Exchange a Google Play service-account JSON key for an OAuth2 access token."""
    sa_file = Path(service_account_path)
    if not sa_file.is_file():
        raise JwtSigningError(f"Google Play service account file not found: {sa_file}")
    try:
        info: dict[str, Any] = json.loads(sa_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise JwtSigningError(f"Could not read service account JSON: {exc}") from exc

    client_email = str(info.get("client_email") or "").strip()
    private_key = str(info.get("private_key") or "").strip()
    token_uri = str(info.get("token_uri") or "https://oauth2.googleapis.com/token").strip()
    if not client_email or not private_key:
        raise JwtSigningError("Service account JSON is missing client_email or private_key.")
    if not token_uri.startswith("https://"):
        raise JwtSigningError("Service account token_uri must use HTTPS.")

    now = int(time.time())
    header = {"alg": "RS256", "typ": "JWT"}
    payload = {
        "iss": client_email,
        "scope": scope,
        "aud": token_uri,
        "iat": now,
        "exp": now + 3600,
    }
    signing_input = (
        _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        + "."
        + _b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    )

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".pem", delete=False, encoding="utf-8") as tmp:
            tmp_path = Path(tmp.name)
            tmp.write(private_key)
        os.chmod(tmp_path, 0o600)
        rs256_sig = _openssl_sign_sha256(signing_input.encode("ascii"), tmp_path)
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink()
            except OSError:
                pass

    assertion = f"{signing_input}.{_b64url(rs256_sig)}"
    body = urllib.parse.urlencode({
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
        "assertion": assertion,
    }).encode("utf-8")

    req = urllib.request.Request(
        token_uri,
        data=body,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            token_data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise JwtSigningError(f"Google OAuth2 token exchange failed ({exc.code}): {err_body[:300]}") from exc
    except urllib.error.URLError as exc:
        raise JwtSigningError(f"Network error contacting Google OAuth2: {exc.reason}") from exc

    access_token = str(token_data.get("access_token") or "").strip()
    if not access_token:
        raise JwtSigningError("Google OAuth2 response did not include an access_token.")
    return access_token
