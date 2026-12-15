"""Pure-stdlib App Store Connect REST API v1 client."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Optional, Union

from .jwt_signer import JwtSigningError, build_asc_jwt

ASC_BASE_URL = "https://api.appstoreconnect.apple.com"


class AscApiError(RuntimeError):
    """Structured App Store Connect API error with actionable hint."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 0,
        error_code: str = "",
        detail: str = "",
        hint: str = "",
        endpoint: str = "",
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.error_code = error_code
        self.detail = detail
        self.hint = hint
        self.endpoint = endpoint

    def to_dict(self) -> dict[str, Any]:
        return {
            "statusCode": self.status_code,
            "code": self.error_code,
            "message": str(self),
            "detail": self.detail,
            "hint": self.hint,
            "endpoint": self.endpoint,
        }


def _permission_hint(endpoint: str, status_code: int) -> str:
    if status_code == 401:
        return (
            "Check that APPLE_API_KEY, APPLE_API_ISSUER, and AuthKey_<KEYID>.p8 match an active, "
            "unrevoked App Store Connect API key and that your machine clock is accurate."
        )
    if status_code == 403:
        ep = endpoint.lower()
        if "/v1/users" in ep:
            return (
                "Reading App Store Connect team members (/v1/users) requires an Admin or Account Holder "
                "API key. Keys with Developer or App Manager roles receive 403 here."
            )
        if "/v1/betatesters" in ep or "/v1/betagroups" in ep:
            return (
                "Querying TestFlight testers/groups requires App Manager, Admin, or Marketing role on the "
                ".p8 key (Developer-only keys cannot read TestFlight tester lists)."
            )
        if "/v1/devices" in ep:
            return (
                "Reading registered UDIDs (/v1/devices) requires Admin, App Manager, or Developer role "
                "with Certificates/Devices access."
            )
        if "/v1/sandboxtesters" in ep:
            return "Reading Sandbox IAP testers requires Admin or App Manager role."
        return "This .p8 API key does not have permission for this App Store Connect endpoint."
    if status_code == 409:
        return "Resource already exists (e.g. tester is already registered in this Beta Group; use Resend Invite instead)."
    if status_code == 429:
        return "App Store Connect rate limit reached; wait a few seconds and retry."
    return ""


class AscClient:
    """Thin App Store Connect API v1 HTTP client backed by urllib and ES256 JWTs."""

    def __init__(
        self,
        key_id: str,
        issuer_id: str,
        p8_path: Union[str, Path],
        timeout: int = 15,
    ) -> None:
        self.key_id = (key_id or "").strip()
        self.issuer_id = (issuer_id or "").strip()
        self.p8_path = Path(p8_path)
        self.timeout = timeout
        self._cached_token: str = ""
        self._token_expires_at: float = 0.0

    def _get_token(self) -> str:
        now = time.time()
        if self._cached_token and now < (self._token_expires_at - 60):
            return self._cached_token
        try:
            token = build_asc_jwt(self.key_id, self.issuer_id, self.p8_path, ttl_seconds=900)
        except JwtSigningError as exc:
            raise AscApiError(str(exc), status_code=0, hint="Verify your .p8 key and Issuer ID in Setup -> Credentials.") from exc
        self._cached_token = token
        self._token_expires_at = now + 900
        return token

    def _request(
        self,
        method: str,
        path_or_url: str,
        *,
        params: Optional[dict[str, Any]] = None,
        body: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        if path_or_url.startswith("https://"):
            if not path_or_url.startswith(f"{ASC_BASE_URL}/"):
                raise AscApiError("Refusing non-App-Store-Connect pagination URL.", endpoint=path_or_url)
            url = path_or_url
            endpoint_label = urllib.parse.urlparse(url).path
        else:
            path = path_or_url if path_or_url.startswith("/") else f"/{path_or_url}"
            url = f"{ASC_BASE_URL}{path}"
            if params:
                clean_params = [(k, str(v)) for k, v in params.items() if v is not None and str(v) != ""]
                if clean_params:
                    sep = "&" if "?" in url else "?"
                    url = f"{url}{sep}{urllib.parse.urlencode(clean_params)}"
            endpoint_label = path

        headers = {
            "Authorization": f"Bearer {self._get_token()}",
            "Accept": "application/json",
        }
        payload_bytes: Optional[bytes] = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            payload_bytes = json.dumps(body).encode("utf-8")

        req = urllib.request.Request(url, data=payload_bytes, method=method.upper(), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            raw_err = exc.read().decode("utf-8", errors="replace")
            code = ""
            title = f"HTTP {exc.code}"
            detail = raw_err[:400]
            try:
                parsed_err = json.loads(raw_err)
                errors = parsed_err.get("errors") or []
                if errors and isinstance(errors[0], dict):
                    code = str(errors[0].get("code") or "")
                    title = str(errors[0].get("title") or title)
                    detail = str(errors[0].get("detail") or detail)
            except Exception:
                pass
            raise AscApiError(
                f"App Store Connect error ({exc.code}): {title}",
                status_code=exc.code,
                error_code=code,
                detail=detail,
                hint=_permission_hint(endpoint_label, exc.code),
                endpoint=endpoint_label,
            ) from exc
        except urllib.error.URLError as exc:
            raise AscApiError(
                f"Network error contacting App Store Connect: {exc.reason}",
                status_code=0,
                hint="Check internet connectivity and firewall access to api.appstoreconnect.apple.com.",
                endpoint=endpoint_label,
            ) from exc

    def get_paginated(
        self,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        max_pages: int = 10,
    ) -> dict[str, Any]:
        """Fetch a paginated ASC collection, aggregating `data` and `included`."""
        all_data: list[dict[str, Any]] = []
        all_included: list[dict[str, Any]] = []
        next_url: Optional[str] = path
        page = 0

        while next_url and page < max_pages:
            resp = self._request("GET", next_url, params=params if page == 0 else None)
            if isinstance(resp.get("data"), list):
                all_data.extend(resp["data"])
            elif isinstance(resp.get("data"), dict):
                all_data.append(resp["data"])
            if isinstance(resp.get("included"), list):
                all_included.extend(resp["included"])
            next_url = (resp.get("links") or {}).get("next")
            page += 1

        return {"data": all_data, "included": all_included, "truncated": bool(next_url)}

    def list_apps(self) -> list[dict[str, Any]]:
        return self.get_paginated("/v1/apps", params={"limit": 200})["data"]

    def list_beta_testers(
        self,
        *,
        app_asc_id: Optional[str] = None,
        email: Optional[str] = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "limit": 200,
            "include": "betaGroups,apps",
        }
        if app_asc_id:
            params["filter[apps]"] = app_asc_id
        if email:
            params["filter[email]"] = email
        return self.get_paginated("/v1/betaTesters", params=params)

    def list_beta_groups(self, *, app_asc_id: Optional[str] = None) -> dict[str, Any]:
        params: dict[str, Any] = {
            "limit": 200,
            "include": "app",
        }
        if app_asc_id:
            params["filter[app]"] = app_asc_id
        return self.get_paginated("/v1/betaGroups", params=params)

    def list_users(self) -> dict[str, Any]:
        return self.get_paginated("/v1/users", params={"limit": 200})

    def list_builds(self, app_asc_id: str, limit: int = 25) -> dict[str, Any]:
        params: dict[str, Any] = {
            "filter[app]": app_asc_id,
            "include": "betaGroups,buildBetaDetail,preReleaseVersion",
            "sort": "-uploadedDate",
            "limit": max(1, min(int(limit), 100)),
        }
        return self._request("GET", "/v1/builds", params=params)

    def list_devices(self, platform: str = "IOS") -> dict[str, Any]:
        params: dict[str, Any] = {"limit": 200}
        if platform:
            params["filter[platform]"] = platform.upper()
        return self.get_paginated("/v1/devices", params=params)

    def list_sandbox_testers(self) -> dict[str, Any]:
        return self.get_paginated("/v1/sandboxTesters", params={"limit": 200})

    def add_beta_tester(
        self,
        email: str,
        *,
        first_name: str = "",
        last_name: str = "",
        beta_group_ids: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        attributes: dict[str, Any] = {"email": email.strip()}
        if first_name.strip():
            attributes["firstName"] = first_name.strip()
        if last_name.strip():
            attributes["lastName"] = last_name.strip()
        relationships: dict[str, Any] = {}
        if beta_group_ids:
            relationships["betaGroups"] = {
                "data": [{"type": "betaGroups", "id": gid} for gid in beta_group_ids if gid]
            }
        payload: dict[str, Any] = {
            "data": {
                "type": "betaTesters",
                "attributes": attributes,
            }
        }
        if relationships:
            payload["data"]["relationships"] = relationships
        return self._request("POST", "/v1/betaTesters", body=payload)

    def send_beta_invitation(self, tester_id: str) -> dict[str, Any]:
        payload = {
            "data": {
                "type": "betaTesterInvitations",
                "relationships": {
                    "betaTester": {"data": {"type": "betaTesters", "id": tester_id}}
                },
            }
        }
        return self._request("POST", "/v1/betaTesterInvitations", body=payload)
