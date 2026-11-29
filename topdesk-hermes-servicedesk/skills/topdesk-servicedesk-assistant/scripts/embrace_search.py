#!/usr/bin/env python3
"""Zoek in de kennisbank van het Embrace-intranet via een configureerbare REST-aanroep.

Embrace publiceert (voor zover bekend) geen openbare API-documentatie. Dit script is daarom een
adapter: jij vult in welk endpoint, welke authenticatie en welke JSON-velden jullie Embrace-omgeving
gebruikt, via omgevingsvariabelen. Vraag de API-gegevens aan bij jullie Embrace-beheerder of support.

Omgevingsvariabelen:
  EMBRACE_SEARCH_URL          volledige URL van het zoek-endpoint (verplicht)
  EMBRACE_QUERY_PARAM         naam van de zoekparameter (standaard: q)
  EMBRACE_EXTRA_PARAMS        extra vaste parameters, bv. 'type=knowledge&limit=10'
  EMBRACE_METHOD              GET (standaard) of POST (parameters gaan dan als JSON-body mee)
  EMBRACE_AUTH_HEADER_NAME    naam van de auth-header (standaard: Authorization)
  EMBRACE_AUTH_HEADER_VALUE   waarde van de auth-header, bv. 'Bearer abc123' (geheim)
  EMBRACE_RESULTS_PATH        punt-pad naar de lijst met resultaten in de JSON (leeg = hoofdniveau)
  EMBRACE_TITLE_FIELD         veld met de titel (standaard: title)
  EMBRACE_URL_FIELD           veld met de link (standaard: url)
  EMBRACE_SNIPPET_FIELD       veld met samenvatting/fragment (standaard: summary)
  EMBRACE_BASE_URL            wordt voor relatieve links geplakt

Gebruik:
  embrace_search.py "wachtwoord reset" --limit 5
  embrace_search.py "wachtwoord reset" --raw      # ruwe JSON bekijken om de velden te mappen
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import td_lib as lib  # noqa: E402


def dig(obj, path: str):
    for part in [p for p in path.split(".") if p]:
        if isinstance(obj, list):
            try:
                obj = obj[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(obj, dict):
            obj = obj.get(part)
        else:
            return None
    return obj


def find_list(data, path: str):
    target = dig(data, path) if path else data
    if isinstance(target, list):
        return target
    if isinstance(target, dict):
        for value in target.values():
            if isinstance(value, list):
                return value
    return []


def is_configured() -> bool:
    return bool(os.environ.get("EMBRACE_SEARCH_URL"))


def fetch(query: str):
    """Voer de zoekopdracht uit en geef de ruwe JSON terug."""
    url = lib.env("EMBRACE_SEARCH_URL")
    method = (lib.env("EMBRACE_METHOD", "GET", required=False) or "GET").upper()
    qparam = lib.env("EMBRACE_QUERY_PARAM", "q", required=False)
    extra = dict(urllib.parse.parse_qsl(lib.env("EMBRACE_EXTRA_PARAMS", "", required=False) or ""))
    params = {qparam: query, **extra}
    headers = {}
    auth_value = os.environ.get("EMBRACE_AUTH_HEADER_VALUE")
    if auth_value:
        headers[lib.env("EMBRACE_AUTH_HEADER_NAME", "Authorization", required=False)] = auth_value
    if method == "POST":
        _, data = lib.http_json("POST", url, body=params, headers=headers)
    else:
        _, data = lib.http_json("GET", url, params=params, headers=headers)
    return data


def search(query: str, limit: int = 5) -> dict:
    """Zoek in Embrace en geef genormaliseerde resultaten terug."""
    data = fetch(query)
    path = lib.env("EMBRACE_RESULTS_PATH", "", required=False) or ""
    tf = lib.env("EMBRACE_TITLE_FIELD", "title", required=False)
    uf = lib.env("EMBRACE_URL_FIELD", "url", required=False)
    sf = lib.env("EMBRACE_SNIPPET_FIELD", "summary", required=False)
    base = (lib.env("EMBRACE_BASE_URL", "", required=False) or "").rstrip("/")
    rows = []
    for item in find_list(data, path)[:limit]:
        link = dig(item, uf) or ""
        if link and link.startswith("/") and base:
            link = base + link
        rows.append(
            {
                "source": "embrace",
                "title": lib.html_to_text(str(dig(item, tf) or "(zonder titel)")),
                "url": link,
                "excerpt": lib.html_to_text(str(dig(item, sf) or ""))[:500],
            }
        )
    out = {"query": query, "results": rows}
    if not rows:
        out["note"] = "Geen resultaten of de veldmapping klopt niet: draai met --raw en pas EMBRACE_*_FIELD/RESULTS_PATH aan."
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("query")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--raw", action="store_true", help="toon de ruwe JSON (ingekort) in plaats van de mapping")
    args = parser.parse_args()
    lib.env("EMBRACE_SEARCH_URL")  # duidelijke fout als die ontbreekt
    try:
        if args.raw:
            text = json.dumps(fetch(args.query), ensure_ascii=False, indent=2)
            print(text[:6000] + ("\n...[ingekort]" if len(text) > 6000 else ""))
            return
        lib.emit(search(args.query, args.limit), False)
    except lib.ApiError as exc:
        lib.fail(str(exc))


if __name__ == "__main__":
    main()
