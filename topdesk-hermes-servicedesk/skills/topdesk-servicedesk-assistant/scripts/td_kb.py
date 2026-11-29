#!/usr/bin/env python3
"""TOPdesk-kennisbank doorzoeken (alleen lezen) via de Knowledge Base API.

De Knowledge Base API van TOPdesk kan niet zelf filteren op titel/beschrijving/trefwoorden.
Dit script haalt daarom de lijst op (met cache), en scoort lokaal op de zoekwoorden.
Omdat de exacte veldnamen per tenant/versie kunnen verschillen, werkt het scoren op alle
tekstvelden die de API teruggeeft. Draai bij de eerste keer `probe` om te zien wat er binnenkomt.

Subcommando's:
  search "wachtwoord reset vpn" [--limit 5] [--detail] [--refresh]
  get KI-nummer-of-UUID [--max-chars 6000]
  probe                         toon de ruwe structuur van de eerste items

Omgevingsvariabelen (optioneel):
  TOPDESK_KB_FIELDS            komma-gescheiden veldenlijst voor de `fields`-parameter
  TOPDESK_KB_QUERY             vaste FIQL-filter, bv. 'visibility.sspVisibility==VISIBLE'
  TOPDESK_KB_PAGE_START/SIZE   namen van de paginatie-parameters (standaard pageStart / pageSize)
  TOPDESK_KB_URL_TEMPLATE      link-sjabloon, standaard {base}/tas/public/ssp/content/detail/knowledgeitem?unid={id}
  TOPDESK_KB_CACHE_SECONDS     cachetijd van de lijst (standaard 300)
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import td_lib as lib  # noqa: E402

KB_PATH = "/services/knowledge-base-v1/knowledgeItems"
PAGE_START = os.environ.get("TOPDESK_KB_PAGE_START", "pageStart")
PAGE_SIZE_PARAM = os.environ.get("TOPDESK_KB_PAGE_SIZE", "pageSize")
PAGE_SIZE = 100
CACHE_TTL = int(os.environ.get("TOPDESK_KB_CACHE_SECONDS", "300"))
MAX_ITEMS = 5000
URL_TEMPLATE = os.environ.get(
    "TOPDESK_KB_URL_TEMPLATE", "{base}/tas/public/ssp/content/detail/knowledgeitem?unid={id}"
)
SKIP_KEYS = {"id", "number", "archived", "uuid", "unid", "languageid", "knowledgeitemid"}
STOPWORDS = {
    "de", "het", "een", "en", "of", "in", "op", "te", "van", "voor", "met", "ik", "mijn", "niet",
    "kan", "kunnen", "wil", "is", "zijn", "dat", "die", "dit", "bij", "aan", "naar", "om", "er",
}


def extract_list(data) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("knowledgeItems", "items", "results", "content", "data"):
            if isinstance(data.get(key), list):
                return data[key]
        for value in data.values():
            if isinstance(value, list):
                return value
    return []


def fetch_all(fields: str | None, query: str | None, refresh: bool) -> list:
    key = hashlib.sha1(f"{fields}|{query}".encode()).hexdigest()[:12]
    cache_path = os.path.join(lib.STATE_DIR, "topdesk_kb_index.json")
    cache = lib.load_json(cache_path, {})
    entry = cache.get(key)
    if entry and not refresh and time.time() - entry.get("ts", 0) < CACHE_TTL:
        return entry["items"]

    items, seen_ids, start = [], set(), 0
    while len(items) < MAX_ITEMS:
        params = {PAGE_START: str(start), PAGE_SIZE_PARAM: str(PAGE_SIZE), "fields": fields, "query": query}
        status, data = lib.td_request("GET", KB_PATH, params=params)
        page = extract_list(data)
        fresh = [p for p in page if isinstance(p, dict) and p.get("id") not in seen_ids]
        if not fresh:
            break
        for p in fresh:
            seen_ids.add(p.get("id"))
        items.extend(fresh)
        if status != 206:  # 206 Partial Content = er is nog een volgende pagina
            break
        start += len(page)

    cache[key] = {"ts": time.time(), "items": items}
    lib.save_json(cache_path, cache)
    return items


def terms_from(text: str) -> list:
    words = [w for w in re.findall(r"[\w'-]+", text.lower()) if len(w) > 2 and w not in STOPWORDS]
    return list(dict.fromkeys(words))


def stem(word: str) -> str:
    # Simpele afkapping zodat 'wachtwoorden' ook 'wachtwoord' vindt.
    return word[: max(4, len(word) - 2)] if len(word) >= 6 else word


def title_of(item: dict) -> str:
    strings = list(lib.iter_strings(item))
    for key, value in strings:
        if key.lower().endswith("title") and value.strip():
            return lib.html_to_text(value)
    for key, value in strings:
        if key.lower().endswith("name") and value.strip():
            return lib.html_to_text(value)
    return item.get("number") or item.get("id") or "(zonder titel)"


def haystack(item: dict) -> list:
    """(gewicht, tekst) per tekstveld: titel/trefwoorden wegen zwaarder."""
    parts = []
    for key, value in lib.iter_strings(item):
        last = key.split(".")[-1].lower()
        if last in SKIP_KEYS or not value.strip():
            continue
        weight = 3 if ("title" in last or "keyword" in last or last == "name") else 2 if "description" in last else 1
        parts.append((weight, lib.html_to_text(value).lower()))
    return parts


def score(item: dict, terms: list) -> tuple:
    parts = haystack(item)
    matched, total = 0, 0
    for term in terms:
        s = stem(term)
        hit = 0
        for weight, text in parts:
            if s in text:
                hit = max(hit, weight)
        if hit:
            matched += 1
            total += hit
    return matched, total


def link_for(item: dict) -> str:
    return URL_TEMPLATE.format(base=lib.base_url(), id=item.get("id"), number=item.get("number"))


def excerpt_of(item: dict, limit: int = 800) -> str:
    chunks = []
    for key, value in lib.iter_strings(item):
        if key.split(".")[-1].lower() in SKIP_KEYS:
            continue
        text = lib.html_to_text(value)
        if text:
            chunks.append(text)
    return " ".join(chunks)[:limit]


def get_item(identifier: str) -> dict:
    _, data = lib.td_request("GET", f"{KB_PATH}/{lib.quote_path(identifier)}")
    if not isinstance(data, dict):
        lib.fail(f"Kennisitem {identifier} niet gevonden.")
    return data


def textify(obj, max_chars: int):
    if isinstance(obj, str):
        text = lib.html_to_text(obj)
        return text if len(text) <= max_chars else text[:max_chars] + " [...ingekort]"
    if isinstance(obj, list):
        return [textify(x, max_chars) for x in obj]
    if isinstance(obj, dict):
        return {k: textify(v, max_chars) for k, v in obj.items()}
    return obj


# ---------------------------------------------------------------- subcommando's


def search(query: str, limit: int = 5, detail: bool = False, refresh: bool = False, include_archived: bool = False) -> dict:
    """Zoek in de TOPdesk-kennisbank. Geeft {query, terms, indexed_items, results} terug."""
    terms = terms_from(query)
    if not terms:
        lib.fail("Geen bruikbare zoekwoorden na het weglaten van stopwoorden.")
    fields = os.environ.get("TOPDESK_KB_FIELDS") or None
    kb_query = os.environ.get("TOPDESK_KB_QUERY") or None
    items = fetch_all(fields, kb_query, refresh)
    if items and not any(haystack(i) for i in items[:20]):
        lib.fail(
            "De API gaf geen tekstvelden terug (alleen id/nummer). Draai `td_kb.py probe` en stel "
            "TOPDESK_KB_FIELDS in met de velden voor titel, beschrijving en trefwoorden."
        )
    scored = []
    for item in items:
        if item.get("archived") is True and not include_archived:
            continue
        matched, total = score(item, terms)
        if matched:
            scored.append((matched, total, item))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    results = []
    for matched, total, item in scored[:limit]:
        row = {
            "source": "topdesk",
            "id": item.get("id"),
            "number": item.get("number"),
            "title": title_of(item),
            "terms_matched": f"{matched}/{len(terms)}",
            "url": link_for(item),
        }
        if detail:
            try:
                row["excerpt"] = excerpt_of(get_item(item.get("id") or item.get("number")))
            except lib.ApiError as exc:
                row["excerpt_error"] = str(exc)[:200]
        else:
            row["excerpt"] = excerpt_of(item, 300)
        results.append(row)
    return {"query": query, "terms": terms, "indexed_items": len(items), "results": results}


def cmd_search(args):
    lib.emit(search(args.query, args.limit, args.detail, args.refresh, args.include_archived), False)


def cmd_get(args):
    lib.emit(textify(get_item(args.identifier), args.max_chars), False)


def cmd_probe(args):
    fields = os.environ.get("TOPDESK_KB_FIELDS") or None
    query = os.environ.get("TOPDESK_KB_QUERY") or None
    params = {PAGE_START: "0", PAGE_SIZE_PARAM: "2", "fields": fields, "query": query}
    status, data = lib.td_request("GET", KB_PATH, params=params)

    def shrink(obj):
        if isinstance(obj, str):
            return obj if len(obj) <= 120 else obj[:120] + "..."
        if isinstance(obj, list):
            return [shrink(x) for x in obj[:3]]
        if isinstance(obj, dict):
            return {k: shrink(v) for k, v in obj.items()}
        return obj

    lib.emit({"http_status": status, "sample": shrink(extract_list(data) or data)}, False)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("search")
    p.add_argument("query", help="zoektekst in gewone taal")
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--detail", action="store_true", help="per treffer het volledige item ophalen voor een langer fragment")
    p.add_argument("--refresh", action="store_true", help="cache negeren")
    p.add_argument("--include-archived", action="store_true")
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("get")
    p.add_argument("identifier", help="UUID of KI-nummer")
    p.add_argument("--max-chars", type=int, default=6000)
    p.set_defaults(func=cmd_get)

    p = sub.add_parser("probe")
    p.set_defaults(func=cmd_probe)

    args = parser.parse_args()
    try:
        args.func(args)
    except lib.ApiError as exc:
        lib.fail(str(exc))


if __name__ == "__main__":
    main()
