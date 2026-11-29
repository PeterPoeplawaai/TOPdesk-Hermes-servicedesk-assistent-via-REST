#!/usr/bin/env python3
"""Controleer de koppeling stap voor stap. Schrijft niets naar TOPdesk.

Gebruik: python3 selftest.py
Elke regel is OK / FOUT / OVERGESLAGEN; de exitcode is 1 als er een FOUT bij zit.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import td_lib as lib  # noqa: E402

results = []


def check(name, fn):
    try:
        detail = fn()
        results.append(("OK", name, detail or ""))
    except SystemExit:
        results.append(("FOUT", name, "zie foutmelding hierboven"))
    except lib.ApiError as exc:
        hint = ""
        if exc.status == 401:
            hint = " -> controleer TOPDESK_USER en het applicatiewachtwoord (en dat het niet verlopen is)"
        elif exc.status == 403:
            hint = " -> de operator mist rechten (rechtengroep: API-toegang / Use application passwords / leesrechten)"
        elif exc.status == 404:
            hint = " -> endpoint niet gevonden: controleer TOPDESK_URL en of de API bij jullie tenant beschikbaar is"
        results.append(("FOUT", name, str(exc)[:300] + hint))
    except Exception as exc:  # noqa: BLE001
        results.append(("FOUT", name, f"{type(exc).__name__}: {exc}"))


def env_check():
    missing = [n for n in ("TOPDESK_URL", "TOPDESK_USER", "TOPDESK_APP_PASSWORD") if not os.environ.get(n)]
    if missing:
        raise RuntimeError("ontbreekt: " + ", ".join(missing))
    return f"URL={lib.base_url()}  schrijven={'AAN' if lib.env_flag('TOPDESK_ALLOW_WRITE') else 'UIT (dry-run)'}"


def version_check():
    _, data = lib.td_request("GET", "/tas/api/version")
    return f"TOPdesk-versie: {data}"


def incidents_check():
    status, data = lib.td_request("GET", "/tas/api/incidents", params={"page_size": "1"})
    return f"HTTP {status}, {len(data or [])} ticket(s) in de steekproef"


def kb_check():
    status, data = lib.td_request(
        "GET",
        "/services/knowledge-base-v1/knowledgeItems",
        params={os.environ.get("TOPDESK_KB_PAGE_SIZE", "pageSize"): "1"},
    )
    return f"HTTP {status}"


def embrace_check():
    import embrace_search  # noqa: F401  (alleen om te controleren dat het script laadt)

    url = os.environ["EMBRACE_SEARCH_URL"]
    headers = {}
    if os.environ.get("EMBRACE_AUTH_HEADER_VALUE"):
        headers[os.environ.get("EMBRACE_AUTH_HEADER_NAME", "Authorization")] = os.environ["EMBRACE_AUTH_HEADER_VALUE"]
    status, _ = lib.http_json("GET", url, params={os.environ.get("EMBRACE_QUERY_PARAM", "q"): "test"}, headers=headers)
    return f"HTTP {status}"


def llm_check():
    base = os.environ["LLM_BASE_URL"].rstrip("/")
    headers = {"Authorization": f"Bearer {os.environ['LLM_API_KEY']}"} if os.environ.get("LLM_API_KEY") else {}
    status, data = lib.http_json("GET", base + "/models", headers=headers)
    count = len((data or {}).get("data", [])) if isinstance(data, dict) else "?"
    model = os.environ.get("LLM_MODEL", "(LLM_MODEL niet gezet)")
    return f"HTTP {status}, {count} modellen zichtbaar; gekozen model: {model}"


check("Omgevingsvariabelen", env_check)
if results[-1][0] == "OK":
    check("TOPdesk bereikbaar + inloggen (/tas/api/version)", version_check)
    check("Incidenten lezen (/tas/api/incidents)", incidents_check)
    check("Kennisbank-API (/services/knowledge-base-v1)", kb_check)
if os.environ.get("EMBRACE_SEARCH_URL"):
    check("Embrace zoek-endpoint", embrace_check)
else:
    results.append(("OVERGESLAGEN", "Embrace zoek-endpoint", "EMBRACE_SEARCH_URL niet gezet"))

if os.environ.get("LLM_BASE_URL"):
    check("LLM-endpoint voor td_enrich.py (/models)", llm_check)
else:
    results.append(("OVERGESLAGEN", "LLM-endpoint voor td_enrich.py", "LLM_BASE_URL niet gezet"))

width = max(len(r[1]) for r in results)
for status, name, detail in results:
    print(f"[{status:<12}] {name:<{width}}  {detail}")
sys.exit(1 if any(r[0] == "FOUT" for r in results) else 0)
