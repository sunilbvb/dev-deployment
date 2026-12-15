#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import html
import http.server
import ipaddress
import json
import logging
import os
import secrets
import ssl
import sys
import threading
import time
from email.parser import BytesFeedParser
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

import router
from artifacts import download_tokens

WEB_DIST_DIR = Path(__file__).resolve().parents[1] / "web" / "dist"
FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"
SHARED_FRONTEND_DIR = Path(__file__).resolve().parents[3] / "frontend"
SHARED_ASSET_PREFIXES = ("css/", "js/", "assets/", "developer-dashboard-ui/")


def _active_frontend_dir() -> Path:
    return WEB_DIST_DIR if (WEB_DIST_DIR / "index.html").is_file() else FRONTEND_DIR

_SERVER_AUTH_TOKEN = ""
_ACTIVE_SERVER: Optional[http.server.ThreadingHTTPServer] = None


def _get_auth_token_file() -> Path:
    token_dir = Path.home() / ".config" / "dev-deployment"
    try:
        token_dir.mkdir(parents=True, exist_ok=True)
        token_dir.chmod(0o700)
    except Exception:
        logging.exception("Failed to create or set permissions on auth token directory")
    return token_dir / "auth_token.txt"


def _get_auth_token() -> str:
    global _SERVER_AUTH_TOKEN
    if _SERVER_AUTH_TOKEN:
        return _SERVER_AUTH_TOKEN

    token = os.environ.get("DEPLOYMENT_AUTH_TOKEN", "").strip()
    token_file = _get_auth_token_file()

    if not token and token_file.exists():
        try:
            token = token_file.read_text(encoding="utf-8").strip()
        except Exception:
            logging.exception("Failed to read auth token file")

    # Fallback check for legacy token location if user previously ran it
    if not token:
        legacy_file = router.get_workspace_root() / ".dev-dashboard" / "auth_token.txt"
        if legacy_file.exists():
            try:
                token = legacy_file.read_text(encoding="utf-8").strip()
                if token:
                    # Migrate to ~/.config and delete legacy file
                    token_file.write_text(token, encoding="utf-8")
                    token_file.chmod(0o600)
                    legacy_file.unlink(missing_ok=True)
            except Exception:
                logging.exception("Failed to migrate legacy auth token file")

    if not token:
        token = secrets.token_hex(16)
        try:
            token_file.write_text(token, encoding="utf-8")
            token_file.chmod(0o600)
        except Exception:
            logging.exception("Failed to write new auth token file")

    os.environ["DEPLOYMENT_AUTH_TOKEN"] = token
    _SERVER_AUTH_TOKEN = token
    return _SERVER_AUTH_TOKEN


def _content_type(path: Path) -> str:
    if path.suffix == ".css":
        return "text/css; charset=utf-8"
    if path.suffix == ".js":
        return "application/javascript; charset=utf-8"
    if path.suffix == ".png":
        return "image/png"
    if path.suffix in (".jpg", ".jpeg"):
        return "image/jpeg"
    if path.suffix == ".webp":
        return "image/webp"
    if path.suffix == ".svg":
        return "image/svg+xml"
    return "application/octet-stream"


def _is_lan_host(host: str) -> bool:
    """Check if host is a local private network address or loopback."""
    if not host or host in ("0.0.0.0", "::", "0"):
        return False
    if host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_unspecified or ip.is_multicast or ip.is_reserved:
            return False
        return ip.is_private or ip.is_loopback
    except ValueError:
        return False


class DeploymentHandler(http.server.SimpleHTTPRequestHandler):
    def _is_allowed_host(self) -> bool:
        host_header = self.headers.get("Host", "").strip()
        if not host_header:
            return False
        host_name = host_header.split(":")[0].lower()
        allowed_hosts = {"localhost", "127.0.0.1"}
        bind_host = getattr(self.server, "server_name", None) or getattr(self.server, "server_address", [None])[0]
        if bind_host and isinstance(bind_host, str):
            allowed_hosts.add(bind_host.lower())
        return host_name in allowed_hosts or _is_lan_host(host_name)

    def _is_allowed_origin(self, origin: str) -> bool:
        if not origin:
            return True
        origin_clean = origin.strip().lower()
        if origin_clean == "null" or origin_clean.startswith("file://"):
            return True
        parsed = urlparse(origin)
        hostname = (parsed.hostname or "").lower()
        if not hostname:
            return False
        allowed_hosts = {"localhost", "127.0.0.1"}
        bind_host = getattr(self.server, "server_name", None) or getattr(self.server, "server_address", [None])[0]
        if bind_host and isinstance(bind_host, str):
            allowed_hosts.add(bind_host.lower())
        return hostname in allowed_hosts or _is_lan_host(hostname)

    def end_headers(self) -> None:
        origin = self.headers.get("Origin", "")
        if origin and self._is_allowed_origin(origin):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header(
                "Access-Control-Allow-Headers",
                "Content-Type, X-API-Token, X-Webhook-Secret, X-Hub-Signature-256, X-Workspace, Cache-Control, Authorization"
            )
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self' data:; script-src 'self' 'unsafe-inline' https://unpkg.com; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdn.jsdelivr.net; font-src 'self' data: https://fonts.gstatic.com; img-src 'self' data: https:; connect-src 'self' http://localhost:* http://127.0.0.1:* ws: wss:;"
        )
        super().end_headers()

    def do_OPTIONS(self) -> None:
        if not self._is_allowed_host():
            self.send_error(403, "Invalid Host header: DNS rebinding rejected")
            return
        origin = self.headers.get("Origin", "")
        if origin and not self._is_allowed_origin(origin):
            self.send_response(403)
            self.end_headers()
            return
        self.send_response(204)
        self.end_headers()

    def _verify_auth(self) -> bool:
        expected_token = _get_auth_token()
        if not expected_token:
            return False
        token = self.headers.get("X-API-Token", "").strip()
        if not token:
            return False
        return hmac.compare_digest(token, expected_token)

    def _verify_auth_with_query(
        self,
        parsed_query: Optional[dict[str, list[str]]] = None,
        scope: str = "",
        target: str = "",
    ) -> bool:
        """Master token (header or ?token=), or — when scope is given — a download token
        issued for exactly this target and scope (see artifacts/download_tokens.py)."""
        expected_token = _get_auth_token()
        if not expected_token:
            return False
        token = self.headers.get("X-API-Token", "").strip()
        if not token and parsed_query:
            token = parsed_query.get("token", parsed_query.get("auth", [""]))[0].strip()
        if not token:
            return False
        if hmac.compare_digest(token, expected_token):
            return True
        return bool(scope) and download_tokens.check(token, target, scope)

    def _is_loopback_client(self) -> bool:
        try:
            return ipaddress.ip_address(self.client_address[0]).is_loopback
        except (ValueError, IndexError, TypeError):
            return False

    def serve_apk_download(self, target: str, query: dict[str, list[str]], is_head: bool = False) -> None:
        if not self._verify_auth_with_query(query, scope="apk", target=target):
            self.write_json({"success": False, "error": "Unauthorized: valid token required"}, status=401)
            return

        cand_path = router.resolve_safe_apk_path(target)
        if not cand_path or not cand_path.exists() or not cand_path.is_file():
            self.write_json({"success": False, "error": f"APK not found for target '{target}'"}, status=404)
            return

        try:
            size = cand_path.stat().st_size
            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.android.package-archive")
            self.send_header("Content-Disposition", f'attachment; filename="{cand_path.name}"')
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-cache, must-revalidate")
            self.end_headers()
            if not is_head:
                with cand_path.open("rb") as f:
                    while chunk := f.read(65536):
                        self.wfile.write(chunk)
        except Exception:
            logging.exception("Failed to stream APK download: %s", cand_path)

    def serve_ipa_download(self, target: str, query: dict[str, list[str]], is_head: bool = False) -> None:
        if not self._verify_auth_with_query(query, scope="ipa", target=target):
            self.write_json({"success": False, "error": "Unauthorized: valid token required"}, status=401)
            return

        cand_path = router.resolve_safe_ipa_path(target)
        if not cand_path or not cand_path.exists() or not cand_path.is_file():
            self.write_json({"success": False, "error": f"IPA not found for target '{target}'"}, status=404)
            return

        try:
            size = cand_path.stat().st_size
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition", f'attachment; filename="{cand_path.name}"')
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-cache, must-revalidate")
            self.end_headers()
            if not is_head:
                with cand_path.open("rb") as f:
                    while chunk := f.read(65536):
                        self.wfile.write(chunk)
        except Exception:
            logging.exception("Failed to stream IPA download: %s", cand_path)

    def serve_ota_install(self, query: dict[str, list[str]]) -> None:
        """HTTPS landing page the QR points at; its button opens the itms-services link."""
        target = query.get("target", ["latest"])[0]
        token = query.get("token", [""])[0]
        if not download_tokens.check(token, target, "ipa"):
            token = download_tokens.issue(target, {"ipa", "manifest"})
        is_job = target.startswith("job_") or len(target) > 20
        info = router.get_ipa_download_info(
            job_id=target if is_job else None,
            app_id=None if is_job else target,
            port=getattr(self.server, "server_port", 18112) or 18112,
            token=token,
            host_override=query.get("host", [""])[0],
        )
        if not info.get("hasIpa"):
            self.write_json({"success": False, "error": "No IPA artifact found."}, status=404)
            return
        name = html.escape(str(info.get("appName") or info.get("app") or "App"))
        link = html.escape(info["itmsUrl"], quote=True)
        body = (
            "<!doctype html><html><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>Install {name}</title></head>"
            "<body style=\"font-family:-apple-system,sans-serif;text-align:center;padding:48px 24px\">"
            f"<h2>{name}</h2><p>Version build: {html.escape(str(info.get('flavor') or ''))}</p>"
            f"<p><a href=\"{link}\" style=\"display:inline-block;padding:14px 32px;border-radius:12px;"
            "background:#007aff;color:#fff;font-size:18px;text-decoration:none\">Install</a></p>"
            "</body></html>"
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def serve_ota_manifest(self, query: dict[str, list[str]], is_head: bool = False) -> None:
        target = query.get("target", ["latest"])[0]
        if not self._verify_auth_with_query(query, scope="manifest", target=target):
            self.write_json({"success": False, "error": "Unauthorized: valid token required"}, status=401)
            return

        # The manifest points the device at the IPA: give it a scoped token, never the master one.
        token = query.get("token", [""])[0]
        if not download_tokens.check(token, target, "ipa"):
            token = download_tokens.issue(target, {"ipa", "manifest"})
        port = getattr(self.server, "server_port", 18112) or 18112
        host_override = query.get("host", [""])[0]

        info = router.get_ipa_download_info(
            job_id=target if target.startswith("job_") or len(target) > 20 else None,
            app_id=None if (target.startswith("job_") or len(target) > 20) else target,
            port=port,
            token=token,
            host_override=host_override,
            scheme="https",
        )
        if not info.get("hasIpa"):
            self.write_json({"success": False, "error": "No IPA artifact found for manifest."}, status=404)
            return

        body = router.generate_ota_manifest_plist(
            ipa_download_url=info["ipaDownloadUrl"],
            bundle_id=info.get("bundleId", "com.example.app"),
            version="1.0.0",
            title=info.get("app", "App"),
        ).encode("utf-8")

        self.send_response(200)
        self.send_header("Content-Type", "text/xml; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache, must-revalidate")
        self.end_headers()
        if not is_head:
            self.wfile.write(body)

    def serve_symbols_download(self, query: dict[str, list[str]], is_head: bool = False) -> None:
        app_id = query.get("app", [""])[0]
        flavor = query.get("flavor", ["prod"])[0]
        sym_type = query.get("type", ["all"])[0]
        target = app_id or "symbols"
        if not self._verify_auth_with_query(query, scope="symbols", target=target):
            self.write_json({"success": False, "error": "Unauthorized: valid token required"}, status=401)
            return

        try:
            zip_bytes = router.package_symbols_zip(app_id=app_id, symbol_type=sym_type, flavor=flavor)
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="symbols-{app_id or "app"}-{flavor}.zip"')
            self.send_header("Content-Length", str(len(zip_bytes)))
            self.send_header("Cache-Control", "no-cache, must-revalidate")
            self.end_headers()
            if not is_head:
                self.wfile.write(zip_bytes)
        except Exception:
            logging.exception("Failed to stream symbols download for app %s", app_id)

    def do_HEAD(self) -> None:
        if not self._is_allowed_host():
            self.send_error(403, "Invalid Host header: DNS rebinding rejected")
            return
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/deployment/download/"):
            target = parsed.path.split("/api/deployment/download/", 1)[1].strip()
            query = parse_qs(parsed.query)
            self.serve_apk_download(target, query, is_head=True)
            return
        if parsed.path.startswith("/api/deployment/download-ipa/"):
            target = parsed.path.split("/api/deployment/download-ipa/", 1)[1].strip()
            query = parse_qs(parsed.query)
            self.serve_ipa_download(target, query, is_head=True)
            return
        if parsed.path == "/api/deployment/ota/manifest.plist":
            query = parse_qs(parsed.query)
            self.serve_ota_manifest(query, is_head=True)
            return
        if parsed.path == "/api/deployment/symbols/download":
            query = parse_qs(parsed.query)
            self.serve_symbols_download(query, is_head=True)
            return
        super().do_HEAD()

    def _extract_request_workspace(self, parsed_query: Optional[dict[str, list[str]]] = None) -> Any:
        try:
            ws_val = self.headers.get("X-Workspace", "").strip()
            if not ws_val and parsed_query:
                ws_val = parsed_query.get("ws", parsed_query.get("workspace", [""]))[0].strip()
            if ws_val:
                cand = Path(ws_val).resolve()
                if cand.is_dir():
                    allowed_roots = router.config._get_allowed_workspace_roots()
                    if any(cand == a or a in cand.parents for a in allowed_roots):
                        return router.config.set_request_workspace(cand)
        except Exception:
            logging.exception("Failed to extract request workspace")
        return None

    def do_GET(self) -> None:
        if not self._is_allowed_host():
            self.send_error(403, "Invalid Host header: DNS rebinding rejected")
            return

        origin = self.headers.get("Origin", "")
        if origin and not self._is_allowed_origin(origin):
            self.send_error(403, "Cross-origin request rejected")
            return

        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)

        ws_token = self._extract_request_workspace(query)
        try:
            # Enforce API authentication on all GET endpoints
            if parsed.path.startswith("/api/"):
                if parsed.path.startswith(("/api/deployment/download/", "/api/deployment/download-ipa/")):
                    is_ipa = parsed.path.startswith("/api/deployment/download-ipa/")
                    dl_target = parsed.path.rsplit("/", 1)[1].strip()
                    if not self._verify_auth_with_query(query, scope="ipa" if is_ipa else "apk", target=dl_target):
                        self.write_json({"success": False, "error": "Unauthorized: valid token required"}, status=401)
                        return
                elif parsed.path == "/api/deployment/symbols/download":
                    sym_app = query.get("app", [""])[0] or "symbols"
                    if not self._verify_auth_with_query(query, scope="symbols", target=sym_app):
                        self.write_json({"success": False, "error": "Unauthorized: valid token required"}, status=401)
                        return
                elif parsed.path in ("/api/deployment/ota/manifest.plist", "/api/deployment/ota/install"):
                    if not self._verify_auth_with_query(query, scope="manifest", target=query.get("target", ["latest"])[0]):
                        self.write_json({"success": False, "error": "Unauthorized: valid token required"}, status=401)
                        return
                elif parsed.path == "/api/deployment/qr" and (query.get("token") or query.get("auth")):
                    if not self._verify_auth_with_query(query):
                        self.write_json({"success": False, "error": "Unauthorized: valid token required"}, status=401)
                        return
                elif parsed.path in ("/api/deployment/server-status", "/api/deployment/server/status", "/api/deployment/server/service-status"):
                    # Heartbeat and telemetry status ping allows frontend to detect when server comes online
                    pass
                else:
                    if not self._verify_auth():
                        self.write_json({"success": False, "error": "Unauthorized: valid X-API-Token header required"}, status=401)
                        return

            if parsed.path == "/api/deployment/running-jobs":
                self.write_json({"success": True, "runningJobs": router.get_running_jobs()})
                return
            if parsed.path == "/api/deployment/queue":
                self.write_json(router.get_queue_status())
                return
            if parsed.path == "/api/deployment/workspaces":
                self.write_json(router.get_workspaces_list())
                return
            if parsed.path == "/api/deployment/inspect-path":
                self.write_json(router.inspect_workspace_path(query.get("path", [""])[0]))
                return
            if parsed.path == "/api/deployment/health":
                self.write_json(router.check_system_health())
                return
            if parsed.path == "/api/deployment/doctor":
                app_id = query.get("app", [""])[0] or None
                flavor = query.get("flavor", ["prod"])[0]
                self.write_json(router.diagnose_app(app_id=app_id, flavor=flavor))
                return
            if parsed.path == "/api/deployment/sentinel":
                app_id = query.get("app", [""])[0] or None
                flavor = query.get("flavor", ["prod"])[0]
                if app_id:
                    self.write_json(router.check_app_sentinel(app_id=app_id, flavor=flavor))
                else:
                    self.write_json(router.check_workspace_sentinel(flavor=flavor))
                return
            if parsed.path == "/api/deployment/build-size":
                job_id = query.get("jobId", [""])[0] or None
                app_id = query.get("app", [""])[0] or None
                flavor = query.get("flavor", ["prod"])[0]
                self.write_json(router.get_build_size_info(job_id=job_id, app_id=app_id, flavor=flavor))
                return
            if parsed.path in ("/api/deployment/build-profile", "/api/deployment/job/profile"):
                job_id = query.get("jobId", query.get("id", [""]))[0] or None
                self.write_json(router.get_job_build_profile(job_id=job_id))
                return
            if parsed.path in ("/api/deployment/adb/devices", "/api/deployment/adb/list"):
                self.write_json(router.get_adb_devices())
                return
            if parsed.path in ("/api/deployment/cache-warmer/status", "/api/deployment/cache-warmer"):
                self.write_json(router.get_cache_warmer_status())
                return
            if parsed.path in ("/api/deployment/server-status", "/api/deployment/server/status"):
                port = self.server.server_address[1] if self.server else 18112
                status_info = router.get_server_status_info(port=port)
                client_ip = self.client_address[0] if hasattr(self, "client_address") else ""
                if client_ip in ("127.0.0.1", "::1", "localhost"):
                    status_info["authToken"] = _get_auth_token()
                self.write_json(status_info)
                return
            if parsed.path == "/api/deployment/server/service-status":
                self.write_json(router.get_service_status())
                return
            if parsed.path in ("/api/deployment/server/keep-awake", "/api/deployment/keep-awake"):
                self.write_json(router.get_keep_awake_status())
                return
            if parsed.path == "/api/deployment/docs":
                doc_name = query.get("doc", ["overview"])[0]
                self.write_json(router.get_doc_content(doc_id=doc_name))
                return
            if parsed.path == "/api/deployment/docs/list":
                self.write_json({"success": True, "docs": router.list_available_docs()})
                return
            if parsed.path == "/api/deployment/apps":
                self.write_json(router.get_apps())
                return
            if parsed.path == "/api/deployment/commands":
                self.write_json(router.get_commands(query.get("app", [""])[0]))
                return
            if parsed.path == "/api/deployment/pipelines":
                self.write_json(router.get_pipelines(query.get("app", [""])[0]))
                return
            if parsed.path == "/api/deployment/pipelines/run":
                self.write_json(router.get_pipeline_run(query.get("id", [""])[0]))
                return
            if parsed.path == "/api/deployment/deploy-config":
                self.write_json({"success": True, "config": router.load_deploy_config()})
                return
            if parsed.path == "/api/deployment/github/status":
                self.write_json(router.get_github_status(query.get("app", [""])[0]))
                return
            if parsed.path == "/api/deployment/github/template":
                self.write_json(router.get_github_workflow_template())
                return
            if parsed.path == "/api/deployment/credentials":
                self.write_json(router.get_credentials_status(
                    query.get("app", [""])[0], query.get("flavor", [""])[0]))
                return
            if parsed.path == "/api/deployment/templates":
                self.write_json({"success": True, "templates": router.load_templates()})
                return
            if parsed.path == "/api/deployment/scan-config":
                self.write_json(router.scan_app_config(query.get("app", [""])[0]))
                return
            if parsed.path == "/api/app-icon":
                self.serve_app_icon(query.get("url", [""])[0])
                return
            if parsed.path == "/api/deployment/job":
                self.write_json(router.get_job(query.get("id", [None])[0]))
                return
            if parsed.path == "/api/deployment/history":
                try:
                    limit = int(query.get("limit", ["50"])[0])
                except (TypeError, ValueError):
                    limit = 50
                self.write_json(router.get_deployment_history(
                    limit=limit,
                    app=query.get("app", [""])[0],
                    flavor=query.get("flavor", [""])[0],
                    status=query.get("status", [""])[0],
                ))
                return
            if parsed.path == "/api/deployment/ios-cert-check":
                self.write_json(router.check_ios_expiry(
                    query.get("app", [""])[0],
                    query.get("flavor", ["prod"])[0],
                ))
                return
            if parsed.path == "/api/deployment/symbols/download":
                self.serve_symbols_download(query)
                return
            if parsed.path == "/api/deployment/symbols":
                app_id = query.get("app", [""])[0]
                flavor = query.get("flavor", ["prod"])[0]
                sym_res = router.scan_symbols(app_id=app_id, flavor=flavor)
                sym_res["downloadToken"] = download_tokens.issue(app_id or "symbols", {"symbols"})
                sym_res["downloadUrl"] = f"/api/deployment/symbols/download?app={app_id}&flavor={flavor}&token={sym_res['downloadToken']}"
                self.write_json(sym_res)
                return
            if parsed.path == "/api/deployment/deep-links":
                app_id = query.get("app", [""])[0]
                domain = query.get("domain", [""])[0]
                self.write_json(router.validate_app_deep_links(app_id=app_id, domain_override=domain))
                return
            if parsed.path == "/api/deployment/metadata":
                app_id = query.get("app", [""])[0]
                self.write_json(router.get_store_metadata(app_id=app_id))
                return
            if parsed.path == "/api/deployment/release-notes":
                self.write_json(router.get_release_notes(
                    app_id=query.get("app", [""])[0],
                    platform=query.get("platform", ["android"])[0],
                    version=query.get("version", [""])[0],
                ))
                return
            if parsed.path == "/api/deployment/release-notes/store-locales":
                self.write_json(router.fetch_store_locales(
                    app_id=query.get("app", [""])[0],
                    platform=query.get("platform", ["android"])[0],
                    identifier=query.get("identifier", [""])[0],
                ))
                return
            if parsed.path == "/api/deployment/release-notes/identifier":
                self.write_json({"success": True, "identifier": router.default_identifier(
                    query.get("app", [""])[0], query.get("platform", ["ios"])[0], query.get("flavor", [""])[0])})
                return
            if parsed.path == "/api/deployment/metadata/preview":
                app_id = query.get("app", [""])[0]
                platform = query.get("platform", ["android"])[0]
                locale = query.get("locale", ["en-US"])[0]
                self.write_json(router.preview_store_card(app_id=app_id, platform=platform, locale=locale))
                return
            if parsed.path == "/api/deployment/version":
                app_id = query.get("app", [""])[0]
                self.write_json(router.get_version_info(app_id=app_id))
                return
            if parsed.path == "/api/deployment/version/changelog":
                app_id = query.get("app", [""])[0]
                since = query.get("since", [""])[0]
                max_c = int(query.get("max", [50])[0]) if query.get("max", ["50"])[0].isdigit() else 50
                self.write_json(router.generate_changelog(app_id=app_id, since_ref=since, max_commits=max_c))
                return
            if parsed.path in ("/api/deployment/security/permissions", "/api/deployment/security"):
                app_id = query.get("app", [""])[0]
                self.write_json(router.inspect_app_security(app_id=app_id))
                return
            if parsed.path == "/api/deployment/store/testflight-lookup":
                q = query.get("q", query.get("query", [""]))[0]
                app_id = query.get("app", [""])[0]
                flavor = query.get("flavor", [""])[0]
                include_sandbox = query.get("sandbox", [""])[0].lower() in ("1", "true", "yes")
                self.write_json(router.lookup_testflight_account(
                    query=q,
                    app_id=app_id,
                    flavor=flavor,
                    include_sandbox=include_sandbox,
                ))
                return
            if parsed.path == "/api/deployment/store/devices":
                q = query.get("q", query.get("query", [""]))[0]
                app_id = query.get("app", [""])[0]
                flavor = query.get("flavor", ["prod"])[0]
                ipa_path = query.get("ipaPath", [""])[0]
                self.write_json(router.check_ios_device_access(
                    query=q,
                    app_id=app_id,
                    flavor=flavor,
                    ipa_path=ipa_path,
                ))
                return
            if parsed.path == "/api/deployment/store/status":
                app_id = query.get("app", [""])[0]
                flavor = query.get("flavor", ["prod"])[0]
                self.write_json(router.get_store_distribution_status(app_id=app_id, flavor=flavor))
                return
            if parsed.path.startswith("/api/deployment/download/"):
                target = parsed.path.split("/api/deployment/download/", 1)[1].strip()
                self.serve_apk_download(target, query)
                return
            if parsed.path == "/api/deployment/apk-info":
                job_id = query.get("jobId", query.get("id", [""]))[0] or None
                app_id = query.get("app", [""])[0] or None
                flavor = query.get("flavor", [""])[0]
                port = getattr(self.server, "server_port", 18112) or 18112
                host_override = query.get("host", [""])[0]
                self.write_json(router.get_apk_download_info(
                    job_id=job_id,
                    app_id=app_id,
                    flavor=flavor,
                    port=port,
                    token=download_tokens.issue(job_id or app_id or "latest", {"apk"}),
                    host_override=host_override,
                ))
                return
            if parsed.path.startswith("/api/deployment/download-ipa/"):
                target = parsed.path.split("/api/deployment/download-ipa/", 1)[1].strip()
                self.serve_ipa_download(target, query)
                return
            if parsed.path == "/api/deployment/ota/manifest.plist":
                self.serve_ota_manifest(query)
                return
            if parsed.path == "/api/deployment/ota/install":
                self.serve_ota_install(query)
                return
            if parsed.path == "/api/deployment/ipa-info":
                job_id = query.get("jobId", query.get("id", [""]))[0] or None
                app_id = query.get("app", [""])[0] or None
                flavor = query.get("flavor", [""])[0]
                port = getattr(self.server, "server_port", 18112) or 18112
                host_override = query.get("host", [""])[0]
                self.write_json(router.get_ipa_download_info(
                    job_id=job_id,
                    app_id=app_id,
                    flavor=flavor,
                    port=port,
                    token=download_tokens.issue(job_id or app_id or "latest", {"ipa", "manifest"}),
                    host_override=host_override,
                ))
                return
            if parsed.path == "/api/deployment/qr":
                text = query.get("text", [""])[0]
                if not text:
                    self.write_json({"success": False, "error": "Missing 'text' parameter"}, status=400)
                    return
                try:
                    box_size = int(query.get("box_size", ["6"])[0])
                except (ValueError, TypeError):
                    box_size = 6
                svg_content = router.qr_svg(text, box_size=box_size)
                body = svg_content.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path.startswith("/api/"):
                self.write_json({"success": False, "error": f"Unknown endpoint: {parsed.path}"}, status=404)
                return
        finally:
            if ws_token is not None:
                try:
                    router.config.reset_request_workspace(ws_token)
                except Exception:
                    logging.exception("Failed to reset request workspace")
        if parsed.path == "/dashboard.html":
            self.send_response(302)
            self.send_header("Location", "/")
            self.end_headers()
            return

        # Serve index.html with injected auth token for the legitimate dashboard
        if parsed.path in ("", "/", "/index.html", "/legacy", "/legacy/", "/legacy/index.html"):
            target_dir = FRONTEND_DIR if parsed.path.startswith("/legacy") else _active_frontend_dir()
            index_path = target_dir / "index.html"
            if index_path.exists():
                html = index_path.read_text(encoding="utf-8")
                # The server listens on the LAN (for install links); only a page opened
                # on this machine gets the master token that can run deploys.
                token = _get_auth_token() if self._is_loopback_client() else ""
                injected = f'<script>window.__DEPLOYMENT_TOKEN__ = "{token}";</script>'
                if "<head>" in html:
                    html = html.replace("<head>", f"<head>\n    {injected}", 1)
                else:
                    html = f"{injected}\n{html}"
                body = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

        if not self._is_safe_static_path(self.path):
            self.send_error(403, "Forbidden")
            return
        return super().do_GET()

    def _resolve_static_base_and_rel(self, path: str) -> tuple[Path, str]:
        parsed = urlparse(path)
        relative = parsed.path.lstrip("/") or "index.html"
        if relative.startswith("legacy/"):
            rel_legacy = relative[len("legacy/"):] or "index.html"
            if rel_legacy.startswith("frontend/"):
                return SHARED_FRONTEND_DIR.parent, rel_legacy
            if rel_legacy.startswith(SHARED_ASSET_PREFIXES):
                return SHARED_FRONTEND_DIR, rel_legacy
            return FRONTEND_DIR, rel_legacy
        if (WEB_DIST_DIR / "index.html").is_file():
            dist_candidate = (WEB_DIST_DIR / relative).resolve()
            if (dist_candidate == WEB_DIST_DIR.resolve() or WEB_DIST_DIR.resolve() in dist_candidate.parents) and dist_candidate.exists():
                return WEB_DIST_DIR, relative
        if relative.startswith("frontend/"):
            return SHARED_FRONTEND_DIR.parent, relative
        if relative.startswith(SHARED_ASSET_PREFIXES):
            return SHARED_FRONTEND_DIR, relative
        return FRONTEND_DIR, relative

    def _is_safe_static_path(self, path: str) -> bool:
        base_dir, relative = self._resolve_static_base_and_rel(path)
        base_resolved = base_dir.resolve()
        candidate = (base_resolved / relative).resolve()
        return candidate == base_resolved or base_resolved in candidate.parents

    def do_POST(self) -> None:
        if not self._is_allowed_host():
            self.send_error(403, "Invalid Host header: DNS rebinding rejected")
            return

        origin = self.headers.get("Origin", "")
        if origin and not self._is_allowed_origin(origin):
            self.send_error(403, "Cross-origin request rejected")
            return

        parsed = urlparse(self.path)
        content_type_header = self.headers.get("Content-Type", "")

        try:
            length = int(self.headers.get("Content-Length", 0))
            if length > 1024 * 1024:
                self.send_error(413, "Payload Too Large: Request body exceeds 1 MB limit")
                return
            raw_body = self.rfile.read(length) if length else b""
        except Exception:
            logging.exception("Failed to read POST request body")
            raw_body = b""

        ws_token = self._extract_request_workspace()
        try:
            # --- Universal Webhook Ingestion endpoint (authenticated via HMAC, shared secret, or API token) ---
            if parsed.path in ("/api/deployment/webhook", "/api/deployment/webhook/incoming") or parsed.path.startswith("/api/deployment/webhook/incoming/"):
                webhook_secret = os.environ.get("WEBHOOK_SECRET", "").strip()
                if not webhook_secret and not self._verify_auth():
                    self.write_json({
                        "success": False,
                        "error": "Webhook integration disabled: WEBHOOK_SECRET environment variable is not configured on the server."
                    }, status=503)
                    return

                valid = False
                if self._verify_auth():
                    valid = True
                elif webhook_secret:
                    provided_secret = (self.headers.get("X-Webhook-Secret") or self.headers.get("X-Gitlab-Token") or "").strip()
                    auth_header = self.headers.get("Authorization", "").strip()
                    bearer_token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
                    signature_header = self.headers.get("X-Hub-Signature-256", "").strip()
                    slack_sig = self.headers.get("X-Slack-Signature", "").strip()
                    q_params = parse_qs(parsed.query)
                    q_secret = (q_params.get("secret") or q_params.get("token") or [""])[0].strip()

                    if provided_secret and hmac.compare_digest(provided_secret, webhook_secret):
                        valid = True
                    elif bearer_token and hmac.compare_digest(bearer_token, webhook_secret):
                        valid = True
                    elif q_secret and hmac.compare_digest(q_secret, webhook_secret):
                        valid = True
                    elif signature_header and signature_header.startswith("sha256="):
                        expected_sig = hmac.new(webhook_secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
                        valid = hmac.compare_digest(signature_header[7:], expected_sig)
                    elif slack_sig:
                        slack_time = self.headers.get("X-Slack-Request-Timestamp", "")
                        sig_basestring = f"v0:{slack_time}:{raw_body.decode('utf-8', errors='replace')}".encode("utf-8")
                        expected_slack_sig = "v0=" + hmac.new(webhook_secret.encode("utf-8"), sig_basestring, hashlib.sha256).hexdigest()
                        valid = hmac.compare_digest(slack_sig, expected_slack_sig)

                if not valid:
                    self.write_json({"success": False, "error": "Invalid webhook secret or HMAC signature"}, status=401)
                    return

                query_params = parse_qs(parsed.query)
                data = {}
                is_slack_slash = False

                if content_type_header.startswith("application/x-www-form-urlencoded"):
                    form = parse_qs(raw_body.decode("utf-8", errors="replace"))
                    if "payload" in form:
                        try:
                            data = json.loads(form["payload"][0])
                        except Exception:
                            data = {}
                    elif "command" in form or "text" in form:
                        is_slack_slash = True
                        raw_text = (form.get("text") or [""])[0].strip()
                        tokens = raw_text.split()
                        if tokens:
                            verb = tokens[0].lower()
                            if verb in ("whois", "testflight", "tester"):
                                data["action"] = "testflight_lookup"
                                data["query"] = " ".join(tokens[1:]).strip()
                            elif verb in ("devices", "udid", "device"):
                                data["action"] = "ios_device_check"
                                data["query"] = " ".join(tokens[1:]).strip()
                            elif verb in ("store-status", "store", "tracks") and len(tokens) >= 2:
                                data["action"] = "store_status"
                                data["app"] = tokens[1]
                                if len(tokens) >= 3:
                                    data["flavor"] = tokens[2]
                            elif verb in ("pipe", "pipeline", "run-pipeline") and len(tokens) >= 2:
                                data["pipeline"] = tokens[1]
                                if len(tokens) >= 3:
                                    data["app"] = tokens[2]
                                if len(tokens) >= 4:
                                    data["flavor"] = tokens[3]
                            else:
                                data["app"] = tokens[0]
                                if len(tokens) >= 2:
                                    data["flavor"] = tokens[1]
                                if len(tokens) >= 3:
                                    data["templateId"] = tokens[2]
                        data["user_name"] = (form.get("user_name") or [""])[0]
                        data["channel_name"] = (form.get("channel_name") or [""])[0]
                        data["response_url"] = (form.get("response_url") or [""])[0]
                else:
                    try:
                        data = json.loads(raw_body.decode("utf-8")) if raw_body else {}
                    except Exception:
                        logging.exception("Failed to parse webhook JSON payload")
                        data = {}

                if self.headers.get("X-GitHub-Event", "").strip().lower() == "ping":
                    self.write_json({"success": True, "message": "Pong! GitHub webhook registered successfully."})
                    return

                chat_action = str(data.get("action") or "").strip()
                if chat_action == "testflight_lookup":
                    res = router.lookup_testflight_account(
                        query=str(data.get("query") or ""),
                        app_id=str(data.get("app") or ""),
                        flavor=str(data.get("flavor") or ""),
                        include_sandbox=bool(data.get("sandbox")),
                    )
                    if is_slack_slash:
                        res["response_type"] = "ephemeral"
                        res["text"] = res.get("summaryText") or res.get("error") or "TestFlight lookup complete."
                    self.write_json(res, status=200 if res.get("success") else 400)
                    return
                if chat_action == "ios_device_check":
                    res = router.check_ios_device_access(
                        query=str(data.get("query") or ""),
                        app_id=str(data.get("app") or ""),
                        flavor=str(data.get("flavor") or "prod"),
                    )
                    if is_slack_slash:
                        lines = [f"iOS Devices matching '{res.get('query') or '*'}' ({res.get('deviceCount', 0)}):"]
                        for d in (res.get("devices") or [])[:12]:
                            lines.append(f"- {d.get('udid')} ({d.get('name') or 'unnamed'}) [{d.get('statusLabel')}]")
                        if res.get("advisories"):
                            lines.append("Note: " + res["advisories"][0])
                        res["response_type"] = "ephemeral"
                        res["text"] = "\n".join(lines)
                    self.write_json(res, status=200 if res.get("success") else 400)
                    return
                if chat_action == "store_status":
                    res = router.get_store_distribution_status(
                        app_id=str(data.get("app") or ""),
                        flavor=str(data.get("flavor") or "prod"),
                    )
                    if is_slack_slash:
                        ios_b = (res.get("ios") or {}).get("builds") or []
                        and_t = (res.get("android") or {}).get("tracks") or []
                        lines = [f"Store status for {data.get('app')} ({data.get('flavor') or 'prod'}):"]
                        if ios_b:
                            b0 = ios_b[0]
                            lines.append(f"- iOS TestFlight latest: {b0.get('version')} ({b0.get('buildNumber')}) [{b0.get('processingState')}]")
                        for tr in and_t:
                            rel = (tr.get("releases") or [{}])[0]
                            lines.append(f"- Play {tr.get('track')}: {rel.get('status') or 'none'} {rel.get('versionCodes') or []}")
                        res["response_type"] = "ephemeral"
                        res["text"] = "\n".join(lines)
                    self.write_json(res, status=200 if res.get("success") else 400)
                    return

                app_id = str(data.get("app") or data.get("app_id") or data.get("appName") or (query_params.get("app") or [""])[0]).strip()
                flavor = str(data.get("flavor") or (query_params.get("flavor") or ["prod"])[0]).strip()
                template_id = str(data.get("templateId") or data.get("template_id") or data.get("command") or (query_params.get("templateId") or (query_params.get("command") or [""]))[0]).strip()
                pipeline_id = str(data.get("pipeline") or data.get("pipeline_id") or data.get("pipelineId") or (query_params.get("pipeline") or [""])[0]).strip()

                if not pipeline_id and not app_id:
                    inputs = data.get("inputs") or data.get("client_payload")
                    if isinstance(inputs, dict):
                        app_id = str(inputs.get("app") or inputs.get("app_id") or inputs.get("appName") or "").strip()
                        flavor = str(inputs.get("flavor") or flavor).strip()
                        template_id = str(inputs.get("templateId") or inputs.get("template_id") or template_id).strip()
                        pipeline_id = str(inputs.get("pipeline") or inputs.get("pipeline_id") or pipeline_id).strip()

                if not app_id and isinstance(data.get("repository"), dict):
                    repo_name = data["repository"].get("name", "")
                    all_apps = router.get_apps().get("apps", [])
                    if any(a.get("id") == repo_name for a in all_apps):
                        app_id = repo_name

                if pipeline_id:
                    if not app_id:
                        all_apps = router.get_apps().get("apps", [])
                        for a in all_apps:
                            p_res = router.get_pipelines(a.get("id", ""))
                            if any(p.get("id") == pipeline_id or p.get("name") == pipeline_id for p in p_res.get("pipelines", [])):
                                app_id = a.get("id", "")
                                break
                    if not app_id:
                        all_apps = router.get_apps().get("apps", [])
                        if all_apps:
                            app_id = all_apps[0].get("id", "")

                    run_res = router.run_pipeline(app_id, pipeline_id, flavor=flavor, confirmed=True)
                    if is_slack_slash:
                        msg = f"🚀 Pipeline '{pipeline_id}' started for {app_id}" if run_res.get("success") else f"❌ Failed: {run_res.get('error')}"
                        run_res["response_type"] = "in_channel"
                        run_res["text"] = msg
                    self.write_json(run_res, status=200 if run_res.get("success") else 400)
                    return

                if not template_id:
                    template_id = "build_aab"

                cmds = router.get_commands(app_id).get("commands", [])
                target_cmd = None
                for c in cmds:
                    if template_id and c.get("templateId") == template_id and (c.get("flavor") in (flavor, "any", "default")):
                        target_cmd = c
                        break
                    if not target_cmd and c.get("key") == template_id:
                        target_cmd = c
                        break
                if not target_cmd and cmds:
                    for c in cmds:
                        if c.get("templateId") == template_id or c.get("key") == template_id:
                            target_cmd = c
                            break

                if not target_cmd:
                    self.write_json({"success": False, "error": f"No matching command found for app '{app_id}', template '{template_id}', flavor '{flavor}'"}, status=400)
                    return

                exec_res = router.execute_command(
                    app_id,
                    target_cmd.get("key", ""),
                    target_cmd.get("runner", "custom"),
                    flavor,
                    target_cmd.get("templateId", template_id),
                    flavor,
                    bool(data.get("confirmed") or False),
                    response_url=str(data.get("response_url") or "") or None,
                )
                if is_slack_slash:
                    msg = f"🚀 Command '{target_cmd.get('key')}' started for {app_id}" if exec_res.get("success") else f"❌ Failed: {exec_res.get('error')}"
                    exec_res["response_type"] = "in_channel"
                    exec_res["text"] = msg
                self.write_json(exec_res, status=200 if exec_res.get("success") else 400)
                return

            # --- Multipart upload routes ---
            if parsed.path == "/api/deployment/p8/upload" and content_type_header.startswith("multipart/form-data"):
                if not self._verify_auth():
                    self.write_json({"success": False, "error": "Unauthorized: valid X-API-Token header required"}, status=401)
                    return

                mime_header = f"Content-Type: {content_type_header}\r\n\r\n".encode()
                parser = BytesFeedParser()
                parser.feed(mime_header)
                parser.feed(raw_body)
                msg = parser.close()

                fields: dict[str, str] = {}
                file_content: bytes | None = None
                file_name: str = "AuthKey.p8"

                for part in msg.get_payload():
                    disposition = part.get("Content-Disposition", "")
                    name = ""
                    for seg in disposition.split(";"):
                        seg = seg.strip()
                        if seg.startswith("name="):
                            name = seg[5:].strip().strip('"')
                        elif seg.startswith("filename="):
                            file_name = seg[9:].strip().strip('"')
                    payload = part.get_payload(decode=True) or b""
                    if name == "file":
                        file_content = payload
                    else:
                        fields[name] = payload.decode("utf-8", errors="replace")

                app_id = fields.get("app_id", "")
                issuer_id = fields.get("issuer_id", "")
                if not file_content or not app_id:
                    self.write_json({"success": False, "error": "Missing 'app_id' or 'file' field."}, status=400)
                    return
                self.write_json(router.upload_p8_key(app_id, file_name, file_content, issuer_id))
                return

            # Enforce strict application/json content type for API POST requests
            if not content_type_header.startswith("application/json"):
                self.write_json({"success": False, "error": "Content-Type must be application/json"}, status=415)
                return

            # All other API POST requests require X-API-Token
            if not self._verify_auth():
                self.write_json({"success": False, "error": "Unauthorized: valid X-API-Token header required"}, status=401)
                return

            try:
                data = json.loads(raw_body.decode("utf-8")) if raw_body else {}
            except Exception:
                logging.exception("Failed to parse POST JSON payload")
                data = {}

            if parsed.path == "/api/deployment/pick":
                self.write_json(router.pick_path(
                    str(data.get("kind") or "folder"),
                    str(data.get("prompt") or ""),
                    str(data.get("start") or ""),
                    data.get("extensions") if isinstance(data.get("extensions"), list) else None,
                ))
                return
            if parsed.path == "/api/deployment/credentials/scan":
                self.write_json(router.scan_credentials(str(data.get("folder") or "")))
                return
            if parsed.path == "/api/deployment/credentials/import":
                self.write_json(router.import_credential_path(
                    str(data.get("path") or ""),
                    app_id=str(data.get("app") or ""),
                    flavor=str(data.get("flavor") or ""),
                    issuer_id=str(data.get("issuerId") or ""),
                ))
                return
            if parsed.path == "/api/deployment/credentials/upload":
                try:
                    content = base64.b64decode(str(data.get("contentBase64") or ""), validate=True)
                except Exception:
                    self.write_json({"success": False, "error": "contentBase64 is not valid base64"}, status=400)
                    return
                self.write_json(router.import_credential_bytes(
                    Path(str(data.get("filename") or "")).name,
                    content,
                    app_id=str(data.get("app") or ""),
                    flavor=str(data.get("flavor") or ""),
                    issuer_id=str(data.get("issuerId") or ""),
                ))
                return
            if parsed.path == "/api/deployment/credentials/remove":
                self.write_json(router.remove_credential(str(data.get("kind") or ""), str(data.get("app") or "")))
                return
            if parsed.path == "/api/deployment/pipelines/run":
                self.write_json(router.run_pipeline(
                    app=str(data.get("app") or ""),
                    pipeline_id=str(data.get("pipelineId") or ""),
                    flavor=str(data.get("flavor") or ""),
                    confirmed=bool(data.get("confirmed") or False),
                ))
                return
            if parsed.path == "/api/deployment/pipelines/stop":
                self.write_json(router.stop_pipeline_run(str(data.get("runId") or "")))
                return
            if parsed.path == "/api/deployment/pipelines/save":
                app_val = str(data.get("app") or "")
                pipe_data = data.get("pipeline") if isinstance(data.get("pipeline"), dict) else data
                self.write_json(router.save_pipeline(app_val, pipe_data))
                return
            if parsed.path == "/api/deployment/pipelines/delete":
                app_val = str(data.get("app") or "")
                pipe_id = str(data.get("pipelineId") or data.get("id") or "")
                self.write_json(router.delete_pipeline(app_val, pipe_id))
                return
            if parsed.path == "/api/deployment/github/config":
                token = data.get("token")
                repo = data.get("repo")
                self.write_json(router.save_github_config(token=token, repo=repo))
                return
            if parsed.path == "/api/deployment/github/install-template":
                self.write_json(router.install_github_workflow())
                return
            if parsed.path == "/api/deployment/github/dispatch":
                self.write_json(router.dispatch_github_workflow(
                    app=str(data.get("app") or ""),
                    flavor=str(data.get("flavor") or "prod"),
                    build_type=str(data.get("buildType") or data.get("build_type") or "apk"),
                    ref=str(data.get("ref") or ""),
                ))
                return
            if parsed.path == "/api/deployment/notifications/test":
                self.write_json(router.test_webhook(
                    url=str(data.get("url") or ""),
                    provider=str(data.get("provider") or "auto"),
                    app_id=str(data.get("app") or ""),
                    custom_template=str(data.get("custom_template") or data.get("customTemplate") or ""),
                    custom_headers=data.get("custom_headers") or data.get("customHeaders"),
                    phone=str(data.get("phone") or ""),
                ))
                return
            if parsed.path == "/api/deployment/adb/push":
                target = str(data.get("target") or data.get("app") or data.get("jobId") or "latest")
                devices = data.get("devices") if isinstance(data.get("devices"), list) else None
                self.write_json(router.push_apk_to_devices(target, device_serials=devices))
                return
            if parsed.path == "/api/deployment/adb/connect":
                address = str(data.get("address") or data.get("ip") or "").strip()
                self.write_json(router.connect_wireless_adb(address))
                return
            if parsed.path == "/api/deployment/adb/disconnect":
                address = str(data.get("address") or data.get("ip") or "").strip()
                self.write_json(router.disconnect_wireless_adb(address))
                return
            if parsed.path in ("/api/deployment/cache-warmer/warm", "/api/deployment/cache-warmer/trigger"):
                force = bool(data.get("force") or False)
                self.write_json(router.trigger_cache_warm(force=force))
                return

            if parsed.path == "/api/deployment/deep-links/verify":
                domain = str(data.get("domain") or "").strip()
                pkg = str(data.get("packageName") or data.get("package") or "").strip()
                fp = str(data.get("fingerprint") or "").strip()
                team_id = str(data.get("teamId") or "").strip()
                bundle_id = str(data.get("bundleId") or "").strip()
                a_rep = router.verify_android_assetlinks(domain, package_name=pkg, expected_fingerprint=fp)
                i_rep = router.verify_apple_aasa(domain, team_id=team_id, bundle_id=bundle_id)
                self.write_json({"success": True, "domain": domain, "android": a_rep, "ios": i_rep})
                return

            if parsed.path == "/api/deployment/metadata/save":
                app_id = str(data.get("app") or "").strip()
                platform = str(data.get("platform") or "android").strip()
                locale = str(data.get("locale") or "en-US").strip()
                notes = str(data.get("releaseNotes") or data.get("changelog") or "")
                res = router.save_store_metadata(
                    app_id=app_id,
                    platform=platform,
                    locale=locale,
                    release_notes=notes,
                    title=str(data.get("title") or ""),
                    short_description=str(data.get("shortDescription") or ""),
                    description=str(data.get("description") or ""),
                    subtitle=str(data.get("subtitle") or ""),
                    keywords=str(data.get("keywords") or ""),
                    version=str(data.get("version") or ""),
                )
                self.write_json(res)
                return

            if parsed.path == "/api/deployment/release-notes/save":
                self.write_json(router.save_release_notes(
                    app_id=str(data.get("app") or "").strip(),
                    platform=str(data.get("platform") or "android").strip(),
                    version=str(data.get("version") or ""),
                    notes=data.get("notes"),
                ))
                return

            if parsed.path == "/api/deployment/release-notes/publish":
                self.write_json(router.update_build_notes(
                    app_id=str(data.get("app") or "").strip(),
                    platform=str(data.get("platform") or "ios").strip(),
                    version=str(data.get("version") or ""),
                    notes=data.get("notes"),
                    identifier=str(data.get("identifier") or "").strip(),
                ))
                return

            if parsed.path == "/api/deployment/release-notes/locales":
                self.write_json(router.set_app_locales(
                    str(data.get("app") or "").strip(), data.get("locales")))
                return

            if parsed.path == "/api/deployment/release-notes/auto":
                self.write_json(router.save_notes_autofill(
                    str(data.get("app") or "").strip(),
                    changelog=data.get("changelog"),
                    source_locale=data.get("sourceLocale"),
                    translate=bool(data.get("translate")),
                ))
                return

            if parsed.path == "/api/deployment/release-notes/translate":
                self.write_json(router.translate_release_notes(
                    app_id=str(data.get("app") or "").strip(),
                    platform=str(data.get("platform") or "android").strip(),
                    text=data.get("text"),
                    source_locale=data.get("sourceLocale"),
                    targets=data.get("targets"),
                ))
                return

            if parsed.path == "/api/deployment/release-notes/translator-key":
                self.write_json(router.set_translation_key(str(data.get("key") or "")))
                return

            if parsed.path == "/api/deployment/metadata/update-build":
                self.write_json(router.update_testflight_notes(
                    app_id=str(data.get("app") or "").strip(),
                    bundle_id=str(data.get("bundleId") or "").strip(),
                    build_number=str(data.get("buildNumber") or "").strip(),
                    release_notes=str(data.get("releaseNotes") or ""),
                    locale=str(data.get("locale") or "en-US").strip(),
                    save_to_files=data.get("saveToFiles") is not False,
                ))
                return

            if parsed.path == "/api/deployment/store/testflight-invite":
                self.write_json(router.invite_testflight_tester(
                    app_id=str(data.get("app") or "").strip(),
                    email=str(data.get("email") or "").strip(),
                    first_name=str(data.get("firstName") or "").strip(),
                    last_name=str(data.get("lastName") or "").strip(),
                    group_id=str(data.get("groupId") or "").strip(),
                    group_name=str(data.get("groupName") or "").strip(),
                    resend=bool(data.get("resend")),
                    confirmed=bool(data.get("confirmed")),
                    flavor=str(data.get("flavor") or "prod").strip(),
                ))
                return

            if parsed.path == "/api/deployment/version/bump":
                app_id = str(data.get("app") or "").strip()
                bump_type = str(data.get("bumpType") or "patch").strip()
                custom_ver = str(data.get("customVersion") or "").strip()
                custom_bld = int(data.get("customBuild")) if (data.get("customBuild") is not None and str(data.get("customBuild")).isdigit()) else None
                self.write_json(router.bump_version(
                    app_id=app_id,
                    bump_type=bump_type,
                    custom_version=custom_ver,
                    custom_build=custom_bld,
                ))
                return

            if parsed.path in ("/api/deployment/server/stop", "/api/deployment/server/end"):
                self.write_json({"success": True, "message": "Server shutting down gracefully..."})
                def _do_shutdown():
                    time.sleep(0.3)
                    try:
                        router.shutdown_keep_awake()
                    except Exception:
                        pass
                    if _ACTIVE_SERVER:
                        try:
                            _ACTIVE_SERVER.shutdown()
                        except Exception:
                            pass
                    sys.exit(0)
                threading.Thread(target=_do_shutdown, daemon=True).start()
                return

            if parsed.path == "/api/deployment/server/restart":
                self.write_json({"success": True, "message": "Server restarting in-place..."})
                def _do_restart():
                    time.sleep(0.4)
                    try:
                        router.shutdown_keep_awake()
                    except Exception:
                        pass
                    if _ACTIVE_SERVER:
                        try:
                            _ACTIVE_SERVER.server_close()
                        except Exception:
                            pass
                    script_path = str(Path(sys.argv[0]).resolve())
                    args = [sys.executable, script_path] + sys.argv[1:]
                    os.execv(sys.executable, args)
                threading.Thread(target=_do_restart, daemon=True).start()
                return

            if parsed.path == "/api/deployment/server/install-desktop":
                self.write_json(router.install_desktop_launcher())
                return

            if parsed.path == "/api/deployment/server/install-service":
                self.write_json(router.install_systemd_service())
                return

            if parsed.path in ("/api/deployment/server/keep-awake", "/api/deployment/keep-awake"):
                raw_enabled = data.get("enabled")
                if raw_enabled is None:
                    current = router.get_keep_awake_status()
                    enabled = not bool(current.get("enabled"))
                else:
                    enabled = bool(raw_enabled)
                auto_off = data["autoOff"] if isinstance(data.get("autoOff"), bool) else None
                self.write_json(router.set_keep_awake(enabled=enabled, auto_off=auto_off))
                return

            if parsed.path == "/api/deployment/execute":
                app_id = str(data.get("app") or "")
                req_cmd = str(data.get("command") or "")
                req_runner = str(data.get("runner") or "make")
                req_template_id = str(data.get("templateId") or "")
                req_flavor = str(data.get("flavor") or "")

                allowed_cmds = router.get_commands(app_id).get("commands", [])
                target_cmd = None
                for c in allowed_cmds:
                    if req_template_id and c.get("templateId") == req_template_id and (c.get("flavor") == req_flavor or c.get("flavor") == "any"):
                        target_cmd = c
                        break
                    if not req_template_id and c.get("key") == req_cmd:
                        target_cmd = c
                        break

                if not target_cmd and allowed_cmds:
                    for c in allowed_cmds:
                        if c.get("templateId") == req_template_id:
                            target_cmd = c
                            break

                if not target_cmd:
                    self.write_json({
                        "success": False,
                        "error": f"Unauthorized command for app '{app_id}'. Command not found in configured templates."
                    }, status=403)
                    return

                res = router.execute_command(
                    app_id,
                    target_cmd["key"],
                    runner=router.resolve_runner(target_cmd, req_runner),
                    env=req_flavor or target_cmd.get("flavor", "dev"),
                    template_id=target_cmd.get("templateId", req_template_id),
                    flavor=target_cmd.get("flavor", req_flavor),
                    confirmed=bool(data.get("confirmed") or False),
                    clean_build=data["cleanBuild"] if isinstance(data.get("cleanBuild"), bool) else None,
                    release_notes=data.get("releaseNotes") if isinstance(data.get("releaseNotes"), dict) else None,
                )
                self.write_json(res)
                return

            if parsed.path in ("/api/deployment/stop", "/api/deployment/job/stop"):
                self.write_json(router.stop_job(str(data.get("jobId") or data.get("job_id") or "")))
                return

            # Deployment Queue endpoints
            if parsed.path == "/api/deployment/queue/add":
                app_id = str(data.get("app") or "").strip()
                item_type = str(data.get("type") or "command").strip()
                cmd = str(data.get("command") or "").strip()
                runner = str(data.get("runner") or "make").strip()
                flavor = str(data.get("flavor") or "prod").strip()
                tmpl_id = str(data.get("templateId") or "").strip()
                title = str(data.get("title") or "").strip()
                clean_build = data["cleanBuild"] if isinstance(data.get("cleanBuild"), bool) else None
                release_notes = data.get("releaseNotes") if isinstance(data.get("releaseNotes"), dict) else None
                stop_on_error = data.get("stopOnError", True) is not False
                res = router.add_to_queue(
                    app=app_id,
                    command=cmd,
                    item_type=item_type,
                    runner=runner,
                    flavor=flavor,
                    template_id=tmpl_id,
                    title=title,
                    clean_build=clean_build,
                    release_notes=release_notes,
                    stop_on_error=stop_on_error,
                    confirmed=data.get("confirmed") is True,
                )
                self.write_json(res, status=200 if res.get("success") else 400)
                return

            if parsed.path == "/api/deployment/queue/remove":
                item_id = str(data.get("itemId") or data.get("id") or "").strip()
                res = router.remove_from_queue(item_id)
                self.write_json(res, status=200 if res.get("success") else 400)
                return

            if parsed.path == "/api/deployment/queue/reorder":
                item_ids = data.get("itemIds") or data.get("items") or []
                res = router.reorder_queue(item_ids)
                self.write_json(res, status=200 if res.get("success") else 400)
                return

            if parsed.path == "/api/deployment/queue/clear":
                clear_all = bool(data.get("clearAll") or False)
                self.write_json(router.clear_queue(clear_all=clear_all))
                return

            if parsed.path == "/api/deployment/queue/pause":
                self.write_json(router.pause_queue())
                return

            if parsed.path == "/api/deployment/queue/resume":
                self.write_json(router.resume_queue())
                return

            if parsed.path == "/api/deployment/queue/stop-current":
                self.write_json(router.stop_current_queue_item())
                return

            if parsed.path == "/api/deployment/queue/retry":
                item_id = str(data.get("itemId") or data.get("id") or "").strip()
                res = router.retry_queue_item(item_id)
                self.write_json(res, status=200 if res.get("success") else 400)
                return
            if parsed.path == "/api/deployment/deploy-config/save":
                self.write_json(router.save_deploy_config(data))
                return
            if parsed.path in ("/api/deployment/regenerate", "/api/deployment/regenerate-commands"):
                self.write_json(router.regenerate_commands())
                return
            if parsed.path == "/api/deployment/scan-all":
                force_mode = bool(data.get("force") or False)
                self.write_json(router.scan_all_apps_config(force=force_mode))
                return
            if parsed.path == "/api/deployment/rescan-workspace":
                self.write_json(router.rescan_workspace())
                return
            if parsed.path == "/api/deployment/workspace/remove":
                path = str(data.get("path") or "")
                resolved = str(Path(path).resolve()) if path else ""
                busy = [j for j in router.get_running_jobs()
                        if j.get("workspace") and str(Path(j["workspace"]).resolve()) == resolved]
                if busy:
                    self.write_json({"success": False, "error": f"A build is running in this project ({busy[0].get('app')}). Stop it first."}, status=409)
                    return
                self.write_json(router.remove_workspace(path))
                return
            if parsed.path == "/api/deployment/workspace/allow":
                self.write_json(router.allow_workspace(str(data.get("path") or "")))
                return
            if parsed.path in ("/api/deployment/apps/save", "/api/deployment/apps"):
                self.write_json(router.add_app(data))
                return
            if parsed.path == "/api/deployment/workspace/select":
                self.write_json(router.set_active_workspace(str(data.get("path") or "")))
                return
            if parsed.path == "/api/deployment/p8/upload":
                import base64 as _b64
                filename = str(data.get("filename") or "AuthKey.p8")
                app_id = str(data.get("app_id") or "")
                issuer_id = str(data.get("issuer_id") or "")
                b64 = str(data.get("content_base64") or "")
                if not app_id or not b64:
                    self.write_json({"success": False, "error": "Missing 'app_id' or 'content_base64'."}, status=400)
                    return
                try:
                    content_bytes = _b64.b64decode(b64)
                except Exception as exc:
                    self.write_json({"success": False, "error": f"Invalid base64: {exc}"}, status=400)
                    return
                self.write_json(router.upload_p8_key(app_id, filename, content_bytes, issuer_id))
                return

            self.write_json({"success": False, "error": "Unknown endpoint"}, status=404)
        finally:
            if ws_token is not None:
                try:
                    router.config.reset_request_workspace(ws_token)
                except Exception:
                    logging.exception("Failed to reset request workspace")

    def translate_path(self, path: str) -> str:
        base_dir, relative = self._resolve_static_base_and_rel(path)
        return str((base_dir / relative).resolve())

    def serve_app_icon(self, raw_url: str) -> None:
        if not raw_url or raw_url.startswith(("http://", "https://")):
            self.send_error(404, "Icon not available locally")
            return

        candidates = []
        raw_path = Path(raw_url)
        ws_root = router.get_workspace_root()
        if raw_path.is_absolute():
            candidates.append(raw_path)
        else:
            candidates.append(ws_root / raw_url)
            candidates.append(SHARED_FRONTEND_DIR / raw_url)
            candidates.append(Path(__file__).resolve().parents[3] / raw_url)

        for candidate in candidates:
            resolved = candidate.resolve()
            allowed_roots = [ws_root.resolve(), SHARED_FRONTEND_DIR.resolve()]
            if not any(resolved == root or root in resolved.parents for root in allowed_roots):
                continue
            if resolved.exists() and resolved.is_file():
                body = resolved.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", _content_type(resolved))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

        self.send_error(404, "Icon not found")

    def write_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> int:
    parser = argparse.ArgumentParser(description="Deployment Console web app")
    parser.add_argument("--port", type=int, default=18112)
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default: 0.0.0.0)")
    parser.add_argument("--tls-cert", default=os.environ.get("DEPLOYMENT_TLS_CERT", ""), help="PEM certificate (enables HTTPS; needed for iOS OTA installs)")
    parser.add_argument("--tls-key", default=os.environ.get("DEPLOYMENT_TLS_KEY", ""), help="PEM private key for --tls-cert")
    parser.add_argument("--public-url", default=os.environ.get("DEPLOYMENT_PUBLIC_URL", ""), help="Public https URL (tunnel) iPhones use for OTA installs")
    args = parser.parse_args()
    if bool(args.tls_cert) != bool(args.tls_key):
        parser.error("--tls-cert and --tls-key must be given together")
    if args.public_url:
        os.environ["DEPLOYMENT_PUBLIC_URL"] = args.public_url

    token = _get_auth_token()
    if token:
        print(f"🔑 Auth Token Active: {token[:4]}...{token[-4:]}")

    try:
        router.credentials.migrate_inline_p8()
    except Exception:
        logging.exception("Failed to migrate inline .p8 keys out of deploy_config.json")

    global _ACTIVE_SERVER
    server = http.server.ThreadingHTTPServer((args.host, args.port), DeploymentHandler)
    _ACTIVE_SERVER = server
    scheme = "http"
    if args.tls_cert:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(args.tls_cert, args.tls_key)
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
        os.environ["DEPLOYMENT_TLS_ACTIVE"] = "1"
        scheme = "https"
    lan_ip = router.get_lan_ip()
    print(f"Deployment app: {scheme}://localhost:{args.port}")
    if lan_ip and lan_ip != "127.0.0.1":
        print(f"Wi-Fi / LAN:    {scheme}://{lan_ip}:{args.port}")
    if scheme == "http" and not args.public_url:
        print("Note: iOS OTA installs need HTTPS. Use --tls-cert/--tls-key or --public-url (tunnel).")
    try:
        router.start_cache_warmer_daemon()
    except Exception:
        logging.exception("Failed to start cache warmer daemon")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        try:
            router.stop_cache_warmer_daemon()
        except Exception:
            pass
        try:
            router.shutdown_keep_awake()
        except Exception:
            pass
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
