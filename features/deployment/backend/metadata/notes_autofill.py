"""Release notes that fill themselves in — opt-in per app.

- Source language: the app's changelog section for the version being built,
  reduced to the bullets a store user cares about (features, fixes) and cut
  to the store limit.
- Other languages: translated from the source language with DeepL.

The most specific text wins: a language's own per-build file, then a
translation of a per-build or changelog source text, then the language's own
shared default, then a translation of the source default. Nothing here ever
fails a build: problems become report lines. Pure Python standard library.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional

import config
import credentials

from . import store_metadata

logger = logging.getLogger("metadata.notes_autofill")

DEFAULT_CHANGELOG = "CHANGELOG.md"
TRANSLATE_TIMEOUT_SECONDS = 15
MAX_TRANSLATE_CHARS = 5000
CACHE_MAX_ENTRIES = 300
LOCALE_RE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?$")
BULLET = "• "

# Changelog sections a store user cares about; tooling, dependencies,
# refactors and contributors stay in the developer changelog.
_USER_SECTION_RE = re.compile(r"feat|added|\bnew\b|fix|bug|improv|perf|secur|\bchanged\b", re.I)
_DEV_SECTION_RE = re.compile(r"breaking|depend|tool|workspace|refactor|chore|internal|contributor|\bdocs?\b|\bbuild\b|\bci\b|\btests?\b", re.I)
_VERSION_HEADING_RE = re.compile(r"^##(?!#)\s+\[?v?(\d[^\]\s]*)\]?")
_SUBHEADING_RE = re.compile(r"^#{3,}\s+(.*)$")
_TOP_BULLET_RE = re.compile(r"^[*+-]\s+(.*)$")
_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_COMMIT_META_RE = re.compile(r"\s*\(\s*`?[0-9a-f]{7,40}`?[^()]*\)\s*$")
_PR_REF_RE = re.compile(r"\s*\(#\d+\)")
_SCOPE_RE = re.compile(r"^\*\*[^*]+\*\*:\s*")
_COMMIT_TYPE_RE = re.compile(r"^(?:feat|fix|perf|refactor|docs|chore|style|test|build|ci|revert)(?:\([^)]*\))?!?:\s*", re.I)
_TICKET_RE = re.compile(r"`[A-Z][A-Z0-9]+-\d+`:?\s*|^[A-Z][A-Z0-9]+-\d+:\s*")
_LINE_PREFIX_RE = re.compile(r"^(\s*(?:[•*+\-–]|\d+[.)])\s+)?(.*)$")


class TranslateError(Exception):
    """A translation that did not happen; the message is safe to show."""


# --- settings (deploy config, per app) -----------------------------------------

def get_settings(app_id: str) -> dict[str, Any]:
    apps = config.load_deploy_config().get("apps") or {}
    raw = (apps.get(app_id) or {}).get("release_notes_auto") if app_id else None
    raw = raw if isinstance(raw, dict) else {}
    source = str(raw.get("source_locale") or "").strip()
    return {
        "changelog": str(raw.get("changelog") or "").strip(),
        "sourceLocale": source if LOCALE_RE.match(source) else "",
        "translate": bool(raw.get("translate")),
    }


def save_settings(app_id: str, changelog: Any = "", source_locale: Any = "", translate: Any = False) -> dict[str, Any]:
    if not app_id or not config.SAFE_ID_PATTERN.match(app_id):
        return {"success": False, "error": "A valid app id is required."}
    changelog = str(changelog or "").strip().replace("\\", "/")
    if changelog and (changelog.startswith("/") or ".." in Path(changelog).parts
                      or not changelog.lower().endswith((".md", ".markdown", ".txt"))):
        return {"success": False, "error": "Give the changelog as a .md/.txt path inside the app or project folder, e.g. CHANGELOG.md."}
    source_locale = str(source_locale or "").strip().replace("_", "-")
    if source_locale and not LOCALE_RE.match(source_locale):
        return {"success": False, "error": f"Invalid source language '{source_locale}'."}
    cfg = config.load_deploy_config()
    entry = cfg.setdefault("apps", {}).setdefault(app_id, {})
    entry["release_notes_auto"] = {"changelog": changelog, "source_locale": source_locale, "translate": bool(translate)}
    res = config.save_deploy_config(cfg)
    if isinstance(res, dict) and res.get("success") is False:
        return res
    return {"success": True, "settings": get_settings(app_id)}


# --- changelog → store bullets -----------------------------------------------------

def changelog_file(app_dir: Path, rel: str) -> Optional[Path]:
    """The changelog next to the app, else at the project root."""
    if not rel or rel.startswith("/") or ".." in Path(rel).parts:
        return None
    for base in (app_dir, config.get_workspace_root()):
        path = base / rel
        if path.is_file():
            return path
    return None


def _version_name(version: str) -> str:
    return (version or "").strip().lstrip("vV").split("+")[0]


def _is_user_section(title: str) -> bool:
    return bool(_USER_SECTION_RE.search(title)) and not _DEV_SECTION_RE.search(title)


def clean_bullet(text: str) -> str:
    """`**auth**: add login ([`abc1234`](url), 2026-11-01, Jane)` -> `Add login`."""
    s = _LINK_RE.sub(r"\1", text)
    s = _COMMIT_META_RE.sub("", s)
    s = _SCOPE_RE.sub("", s)
    s = _COMMIT_TYPE_RE.sub("", s)
    s = _TICKET_RE.sub("", s)
    s = _PR_REF_RE.sub("", s)
    s = re.sub(r"\s+", " ", s.replace("**", "").replace("`", "")).strip(" -–—:;,")
    return s[:1].upper() + s[1:]


def changelog_section(text: str, version: str = "") -> tuple[str, list[str]]:
    """(heading version, user-facing bullets) of the section for `version`
    (matched by version name); "" = the newest released section."""
    want = _version_name(version)
    heading, collecting, include, bullets = "", False, True, []
    for line in text.splitlines():
        if line.startswith("##") and not line.startswith("###"):
            if collecting:
                break
            m = _VERSION_HEADING_RE.match(line)
            if m and (not want or _version_name(m.group(1)) == want):
                heading, collecting, include = m.group(1), True, True
            continue
        if not collecting:
            continue
        sub = _SUBHEADING_RE.match(line)
        if sub:
            include = _is_user_section(sub.group(1))
            continue
        bullet = _TOP_BULLET_RE.match(line)
        if bullet and include:
            cleaned = clean_bullet(bullet.group(1))
            if cleaned and cleaned not in bullets:
                bullets.append(cleaned)
    return heading, bullets


def _fit_lines(lines: list[str], limit: int) -> str:
    """Whole lines only, as many as fit the store limit."""
    out: list[str] = []
    size = 0
    for line in lines:
        add = len(line) + (1 if out else 0)
        if size + add > limit:
            break
        out.append(line)
        size += add
    if not out and lines:
        out.append(lines[0][: max(limit - 1, 0)].rstrip() + "…")
    return "\n".join(out)


def wanted_version(app_dir: Path, version: str = "") -> Optional[str]:
    """Version name whose changelog section applies: the given one, else the
    project's current version; "" = newest section; None = do not use the changelog."""
    current = store_metadata._current_version_tokens(app_dir)
    v = (version or "").strip()
    if not v:
        return next((t for t in current if "." in t), "")
    if "." in v:
        return v
    if len(current) > 1 and v == current[0]:
        return current[1]
    return None


def changelog_notes(app_dir: Path, rel: str, version: str, limit: int) -> tuple[str, str]:
    """(text, label) — e.g. ("• Add login", "CHANGELOG.md [1.2.3]"); ("", "") when none."""
    path = changelog_file(app_dir, rel)
    if not path:
        return "", ""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        logger.debug("Could not read %s: %s", path, e)
        return "", ""
    heading, bullets = changelog_section(text, version)
    if not bullets:
        return "", ""
    return _fit_lines([f"{BULLET}{b}" for b in bullets], limit), f"{rel} [{heading}]"


# --- translation (DeepL) -----------------------------------------------------------

def _lang(locale: str) -> tuple[str, str]:
    lang, _, region = locale.replace("_", "-").partition("-")
    return lang.lower(), region.upper()


def deepl_source(locale: str) -> str:
    lang, _ = _lang(locale)
    return "NB" if lang in ("no", "nb", "nn") else lang.upper()


def deepl_target(locale: str) -> str:
    """Store locale -> DeepL target code (de-DE -> DE, en-GB -> EN-GB, pt-PT -> PT-PT, zh-TW -> ZH-HANT)."""
    lang, region = _lang(locale)
    if lang == "en":
        return "EN-GB" if region in ("GB", "AU", "IE", "NZ", "IN", "ZA") else "EN-US"
    if lang == "pt":
        return "PT-PT" if region == "PT" else "PT-BR"
    if lang == "zh":
        return "ZH-HANT" if region in ("TW", "HK", "MO", "HANT") else "ZH-HANS"
    if lang in ("no", "nb", "nn"):
        return "NB"
    return lang.upper()


def _deepl_call(texts: list[str], source: str, target: str, key: str) -> list[str]:
    host = "api-free.deepl.com" if key.endswith(":fx") else "api.deepl.com"
    body = json.dumps({"text": texts, "source_lang": source, "target_lang": target,
                       "preserve_formatting": True}).encode("utf-8")
    req = urllib.request.Request(
        f"https://{host}/v2/translate", data=body, method="POST",
        headers={"Authorization": f"DeepL-Auth-Key {key}", "Content-Type": "application/json",
                 "User-Agent": "dev-deployment-console"})
    try:
        with urllib.request.urlopen(req, timeout=TRANSLATE_TIMEOUT_SECONDS) as res:
            data = json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = str(json.loads(e.read().decode("utf-8")).get("message") or "")
        except Exception:
            pass
        finally:
            e.close()
        msg = {403: "DeepL rejected the API key", 456: "DeepL quota for this month is used up",
               429: "DeepL is rate-limiting; try again shortly"}.get(e.code, f"DeepL error {e.code}")
        raise TranslateError(f"{msg}: {detail}" if detail and e.code == 400 else msg) from None
    except (urllib.error.URLError, OSError) as e:
        raise TranslateError(f"Could not reach DeepL ({getattr(e, 'reason', e)})") from None
    except ValueError:
        raise TranslateError("DeepL returned an unreadable answer") from None
    out = [str(t.get("text") or "") for t in (data.get("translations") or []) if isinstance(t, dict)]
    if len(out) != len(texts):
        raise TranslateError("DeepL returned a different number of lines")
    return out


_cache_lock = threading.Lock()


def _cache_file() -> Path:
    return credentials.CONFIG_DIR / "translation_cache.json"


def _cache_key(texts: list[str], source: str, target: str) -> str:
    return hashlib.sha256(json.dumps([source, target, texts], ensure_ascii=False).encode("utf-8")).hexdigest()


def _cache_read() -> dict[str, Any]:
    try:
        data = json.loads(_cache_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _cache_put(key: str, texts: list[str]) -> None:
    with _cache_lock:
        data = _cache_read()
        data.pop(key, None)
        data[key] = texts
        while len(data) > CACHE_MAX_ENTRIES:
            data.pop(next(iter(data)))
        try:
            credentials._private_dir(credentials.CONFIG_DIR)
            tmp = _cache_file().with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            tmp.replace(_cache_file())
        except OSError as e:
            logger.debug("Could not write the translation cache: %s", e)


def translate(text: str, source_locale: str, targets: list[str], limit: int, *,
              allow_network: bool = True) -> dict[str, Any]:
    """{"translations": {locale: text}, "errors": {locale: why}, "pending": [locale]}.

    Bullet markers stay as they are; only the line text goes to DeepL. Without
    the network only cached translations are returned, the rest are "pending".
    """
    out: dict[str, Any] = {"translations": {}, "errors": {}, "pending": []}
    lines = text.strip().splitlines()
    parts = [_LINE_PREFIX_RE.match(line).groups() for line in lines]
    bodies = [body for _, body in parts if body.strip()]
    if not bodies:
        return out
    key, _ = credentials.translation_key()
    source = deepl_source(source_locale)
    for loc in targets:
        if _lang(loc)[0] == _lang(source_locale)[0]:
            out["translations"][loc] = _fit_lines(lines, limit)
            continue
        target = deepl_target(loc)
        cache_key = _cache_key(bodies, source, target)
        cached = _cache_read().get(cache_key)
        translated = cached if isinstance(cached, list) and len(cached) == len(bodies) else None
        if translated is None and not allow_network:
            out["pending"].append(loc)
            continue
        if translated is None:
            if not key:
                out["errors"][loc] = "No DeepL API key (Release notes ▸ Auto-fill, or $DEEPL_API_KEY)"
                continue
            try:
                translated = _deepl_call(bodies, source, target, key)
            except TranslateError as e:
                out["errors"][loc] = str(e)
                continue
            _cache_put(cache_key, translated)
        it = iter(translated)
        rebuilt = [f"{prefix or ''}{next(it)}" if body.strip() else body for prefix, body in parts]
        out["translations"][loc] = _fit_lines(rebuilt, limit)
    return out


# --- applying the settings -------------------------------------------------------------

def fill(app_id: str, app_dir: Path, locales: list[str], found: dict[str, tuple[str, str]],
         version: str, limit: int, *, allow_network: bool, use_changelog: bool = True,
         report: Optional[list[str]] = None) -> dict[str, Any]:
    """Apply the app's auto-fill settings to `found` ({locale: (text, source)},
    source "version" | "default" | "").

    Returns {"notes": {locale: {"text", "source", "detail"}}, "pending": [...],
    "errors": {...}, "sourceLocale": ...}; unchanged languages keep their source.
    """
    notes = {loc: {"text": t, "source": s, "detail": ""} for loc, (t, s) in found.items()}
    out: dict[str, Any] = {"notes": notes, "pending": [], "errors": {}, "sourceLocale": ""}
    settings = get_settings(app_id)
    if not locales or not (settings["changelog"] or settings["translate"]):
        return out
    src = settings["sourceLocale"] if settings["sourceLocale"] in locales else locales[0]
    out["sourceLocale"] = src
    empty = {"text": "", "source": "", "detail": ""}
    if use_changelog and settings["changelog"] and notes.get(src, empty)["source"] != "version":
        want = wanted_version(app_dir, version)
        if want is not None:
            text, label = changelog_notes(app_dir, settings["changelog"], want, limit)
            if text:
                notes[src] = {"text": text, "source": "changelog", "detail": label}
                if report is not None:
                    report.append(f"📝 {src}: release notes from {label}")
            elif report is not None:
                report.append(f"ℹ️  {src}: no user-facing changes for {want or 'the newest version'} in {settings['changelog']}")
    source_note = notes.get(src, empty)
    if not settings["translate"] or not source_note["text"]:
        return out
    specific = source_note["source"] in ("version", "changelog")
    targets = [loc for loc in locales if loc != src
               and notes.get(loc, empty)["source"] != "version"
               and (specific or not notes.get(loc, empty)["text"])]
    if not targets:
        return out
    res = translate(source_note["text"], src, targets, limit, allow_network=allow_network)
    for loc, text in res["translations"].items():
        how = f"copied from {src}" if _lang(loc)[0] == _lang(src)[0] else f"DeepL from {src}"
        notes[loc] = {"text": text, "source": "translated", "detail": how}
        if report is not None:
            report.append(f"🌐 {loc}: {how}")
    for loc, why in res["errors"].items():
        if report is not None:
            kept = "keeping its own default notes" if notes.get(loc, empty)["text"] else "no notes for it"
            report.append(f"⚠️  {loc}: not translated ({why}); {kept}")
    out["pending"], out["errors"] = res["pending"], res["errors"]
    return out


def status(app_id: str, app_dir: Path) -> dict[str, Any]:
    """Settings + whether the changelog exists + translator status (no secrets)."""
    settings = get_settings(app_id)
    return {**settings,
            "changelogFound": bool(settings["changelog"] and changelog_file(app_dir, settings["changelog"])),
            "defaultChangelog": DEFAULT_CHANGELOG,
            "translator": credentials.translation_status()}
