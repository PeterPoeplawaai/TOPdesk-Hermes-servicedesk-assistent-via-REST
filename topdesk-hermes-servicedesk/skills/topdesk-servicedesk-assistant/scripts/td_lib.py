#!/usr/bin/env python3
"""Gedeelde helpers voor de TOPdesk-scripts.

Alleen de Python-standaardbibliotheek (3.9+), zodat er niets geinstalleerd hoeft te worden.
Geheimen komen uitsluitend uit omgevingsvariabelen en worden nooit geprint.
"""
from __future__ import annotations

import base64
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

TIMEOUT = int(os.environ.get("TOPDESK_TIMEOUT", "30"))
STATE_DIR = os.path.expanduser(os.environ.get("HERMES_STATE_DIR", "~/.hermes/state"))
UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


class ApiError(RuntimeError):
    """HTTP-fout van TOPdesk (of Embrace), met de tekst die de server teruggaf."""

    def __init__(self, status: int, body: str, url: str):
        super().__init__(f"HTTP {status} van {url}: {body[:500]}")
        self.status = status
        self.body = body
        self.url = url


def fail(message: str, code: int = 1):
    print(json.dumps({"error": message}, ensure_ascii=False), file=sys.stderr)
    sys.exit(code)


def env(name: str, default: str | None = None, required: bool = True) -> str | None:
    value = os.environ.get(name, default)
    if required and not value:
        fail(f"Omgevingsvariabele {name} ontbreekt. Zie README stap 5.")
    return value


def env_flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "ja", "waar")


# --------------------------------------------------------------------------- HTTP


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Volg geen redirects: voorkomt dat Authorization-headers naar een andere host gaan."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _strip_query(url: str) -> str:
    return url.split("?", 1)[0]


def http_json(method: str, url: str, params=None, body=None, headers=None, timeout: int | None = None):
    """Doe een HTTP-aanroep en geef (statuscode, geparste JSON of None) terug."""
    if params:
        clean = {k: v for k, v in params.items() if v not in (None, "")}
        if clean:
            sep = "&" if "?" in url else "?"
            url += sep + urllib.parse.urlencode(clean, quote_via=urllib.parse.quote)
    hdrs = {"Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    payload = None
    if body is not None:
        payload = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=payload, headers=hdrs, method=method)
    try:
        with _OPENER.open(req, timeout=timeout or TIMEOUT) as resp:
            status = resp.status
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        raise ApiError(exc.code, raw, _strip_query(url)) from None
    except urllib.error.URLError as exc:
        fail(f"Netwerkfout: {exc.reason} ({_strip_query(url)})")
    if not raw.strip():
        return status, None
    try:
        return status, json.loads(raw)
    except json.JSONDecodeError:
        fail(
            f"Antwoord van {_strip_query(url)} is geen JSON (HTTP {status}). "
            "Controleer de URL en of de inloggegevens/API-toegang kloppen."
        )


# ------------------------------------------------------------------------ TOPdesk


def base_url() -> str:
    url = (env("TOPDESK_URL") or "").strip().rstrip("/")
    for suffix in ("/tas/api", "/tas"):
        if url.lower().endswith(suffix):
            url = url[: -len(suffix)]
    host = urllib.parse.urlparse(url).hostname or ""
    if not url.startswith("https://") and host not in ("localhost", "127.0.0.1"):
        fail("TOPDESK_URL moet met https:// beginnen, bv. https://jouworganisatie.topdesk.net")
    return url


def topdesk_auth() -> dict:
    user = env("TOPDESK_USER")
    password = env("TOPDESK_APP_PASSWORD")
    token = base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")
    return {"Authorization": f"Basic {token}"}


def td_request(method: str, path: str, params=None, body=None):
    return http_json(method, base_url() + path, params=params, body=body, headers=topdesk_auth())


def quote_path(value: str) -> str:
    return urllib.parse.quote(value, safe="")


def incident_ref(identifier: str):
    """('id', uuid) of ('number', 'I 2611 001') voor gebruik in een URL-pad."""
    identifier = identifier.strip()
    if UUID_RE.match(identifier):
        return "id", identifier
    return "number", identifier


# ------------------------------------------------------------------------- tekst


def html_to_text(value):
    if not isinstance(value, str):
        return value
    if "<" not in value and "&" not in value:
        return value.strip()
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h[1-6]>|</tr>", "\n", value)
    text = re.sub(r"(?i)<li[^>]*>", "- ", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\xa0]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    return text.strip()


def text_to_html(value: str) -> str:
    return html.escape(value).replace("\r\n", "\n").replace("\n", "<br>")


_IBAN = re.compile(r"\b[A-Z]{2}\d{2}[A-Z]{4}\d{10}\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\d)(?:\+31|0031|0)[\s-]?(?:\(0\))?[1-9](?:[\s-]?\d){8}(?!\d)")
_NINE = re.compile(r"(?<!\d)\d{9}(?!\d)")


def redact(text: str) -> str:
    """Best-effort maskering van e-mail, telefoon, IBAN en 9-cijferige nummers (bv. BSN)."""
    text = _IBAN.sub("[IBAN]", text)
    text = _EMAIL.sub("[e-mail]", text)
    text = _PHONE.sub("[telefoon]", text)
    text = _NINE.sub("[9-cijferig nummer]", text)
    return text


def apply_redaction(obj):
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, list):
        return [apply_redaction(x) for x in obj]
    if isinstance(obj, dict):
        return {k: apply_redaction(v) for k, v in obj.items()}
    return obj


def emit(obj, redact_output: bool | None = None):
    """Print JSON naar stdout, optioneel met maskering van persoonsgegevens."""
    if redact_output is None:
        redact_output = env_flag("TOPDESK_REDACT")
    if redact_output:
        obj = apply_redaction(obj)
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def iter_strings(obj, key: str = ""):
    """Loop recursief door JSON en geef (pad, tekst) terug voor elke string."""
    if isinstance(obj, str):
        yield key, obj
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            yield from iter_strings(item, f"{key}.{i}" if key else str(i))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from iter_strings(v, f"{key}.{k}" if key else str(k))


def name_of(value):
    if isinstance(value, dict):
        return value.get("name") or value.get("dynamicName") or value.get("id")
    return value


# ------------------------------------------------------------------------- state


def load_json(path: str, default):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
