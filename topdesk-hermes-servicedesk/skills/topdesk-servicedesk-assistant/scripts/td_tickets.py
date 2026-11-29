#!/usr/bin/env python3
"""TOPdesk-tickets lezen. Dit script wijzigt NIETS in TOPdesk.

Subcommando's:
  list        lijst met open tickets (standaard eerste lijn)
  get         een ticket met aanvraagtekst en laatste acties
  new         tickets die nog niet eerder aan Hermes zijn aangeboden (voor polling/cron)
  mark-seen   tickets markeren als afgehandeld, zodat `new` ze niet nogmaals toont
  lookups     categorieen, subcategorieen, prioriteiten, behandelgroepen e.d. van jullie tenant

Voorbeelden:
  td_tickets.py list --limit 10
  td_tickets.py get "I 2611 001" --redact
  td_tickets.py new
  td_tickets.py mark-seen "I 2611 001"
  td_tickets.py lookups categories subcategories
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import td_lib as lib  # noqa: E402

LIST_FIELDS = (
    "id,number,briefDescription,status,processingStatus,creationDate,caller,"
    "category,subcategory,callType,impact,urgency,priority,operatorGroup,operator,entryType"
)

LOOKUPS = {
    "categories": "/tas/api/incidents/categories",
    "subcategories": "/tas/api/incidents/subcategories",
    "call_types": "/tas/api/incidents/call_types",
    "impacts": "/tas/api/incidents/impacts",
    "urgencies": "/tas/api/incidents/urgencies",
    "priorities": "/tas/api/incidents/priorities",
    "statuses": "/tas/api/incidents/statuses",
    "operator_groups": "/tas/api/operatorgroups",
}


def compact(inc: dict) -> dict:
    caller = inc.get("caller") if isinstance(inc.get("caller"), dict) else {}
    return {
        "id": inc.get("id"),
        "number": inc.get("number"),
        "briefDescription": inc.get("briefDescription"),
        "status": inc.get("status"),
        "processingStatus": lib.name_of(inc.get("processingStatus")),
        "created": inc.get("creationDate"),
        # Bewust geen e-mail/telefoon van de aanmelder: dataminimalisatie.
        "caller": lib.name_of(caller) if caller else None,
        "callerBranch": lib.name_of(caller.get("branch")) if caller else None,
        "category": lib.name_of(inc.get("category")),
        "subcategory": lib.name_of(inc.get("subcategory")),
        "callType": lib.name_of(inc.get("callType")),
        "impact": lib.name_of(inc.get("impact")),
        "urgency": lib.name_of(inc.get("urgency")),
        "priority": lib.name_of(inc.get("priority")),
        "operatorGroup": lib.name_of(inc.get("operatorGroup")),
        "operator": lib.name_of(inc.get("operator")),
        "entryType": lib.name_of(inc.get("entryType")),
    }


def fetch_list(status: str, query: str | None, limit: int) -> list:
    params = {"status": status, "completed": "false", "page_size": str(limit), "query": query}
    try:
        _, data = lib.td_request("GET", "/tas/api/incidents", params={**params, "fields": LIST_FIELDS})
    except lib.ApiError as exc:
        if exc.status != 400:
            raise
        # Sommige tenants kennen de parameter `fields` niet: opnieuw zonder.
        _, data = lib.td_request("GET", "/tas/api/incidents", params=params)
    if isinstance(data, dict):
        data = data.get("incidents") or data.get("results") or []
    return data or []


def get_incident(identifier: str) -> dict:
    kind, value = lib.incident_ref(identifier)
    _, inc = lib.td_request("GET", f"/tas/api/incidents/{kind}/{lib.quote_path(value)}")
    if not isinstance(inc, dict):
        lib.fail(f"Ticket {identifier} niet gevonden.")
    return inc


def get_actions(incident_id: str, limit: int) -> list:
    _, data = lib.td_request("GET", f"/tas/api/incidents/id/{incident_id}/actions")
    actions = data or []
    actions = sorted(actions, key=lambda a: a.get("entryDate") or "")
    out = []
    for a in actions[-limit:]:
        text = a.get("plainText") or lib.html_to_text(a.get("memoText") or "")
        out.append(
            {
                "date": a.get("entryDate"),
                "by": lib.name_of(a.get("operator")) or lib.name_of(a.get("person")),
                "internal": bool(a.get("invisibleForCaller")),
                "text": text,
            }
        )
    return out


# ---------------------------------------------------------------- subcommando's


def cmd_list(args):
    items = fetch_list(args.status, args.query, args.limit)
    lib.emit({"count": len(items), "incidents": [compact(i) for i in items]}, args.redact or None)


def cmd_get(args):
    inc = get_incident(args.identifier)
    result = compact(inc)
    result["request"] = lib.html_to_text(inc.get("request") or "")
    result["actions"] = get_actions(inc["id"], args.actions)
    lib.emit(result, args.redact or None)


def _state_path(args) -> str:
    return os.path.expanduser(args.state or os.path.join(lib.STATE_DIR, "topdesk_seen.json"))


def cmd_new(args):
    path = _state_path(args)
    first_run = not os.path.exists(path)
    state = lib.load_json(path, {"seen": []})
    seen = list(state.get("seen", []))
    current = [compact(i) for i in fetch_list(args.status, args.query, args.limit)]
    numbers = [c["number"] for c in current if c.get("number")]
    if first_run and not args.include_existing:
        state["seen"] = (seen + [n for n in numbers if n not in seen])[-2000:]
        state["updated"] = lib.now_iso()
        lib.save_json(path, state)
        lib.emit({"first_run": True, "marked_seen": len(numbers), "count": 0, "new": []})
        return
    new = [c for c in current if c.get("number") and c["number"] not in seen]
    lib.emit({"first_run": first_run, "count": len(new), "new": new}, args.redact or None)


def cmd_mark_seen(args):
    path = _state_path(args)
    state = lib.load_json(path, {"seen": []})
    seen = list(state.get("seen", []))
    for number in args.numbers:
        if number not in seen:
            seen.append(number)
    state["seen"] = seen[-2000:]
    state["updated"] = lib.now_iso()
    lib.save_json(path, state)
    lib.emit({"marked": args.numbers, "total_seen": len(state["seen"])})


def get_lookups(names=None, refresh: bool = False) -> dict:
    """Haal lookups op (met cache in de state-map) als {naam: [{id, name, category?}, ...]}."""
    cache_path = os.path.join(lib.STATE_DIR, "topdesk_lookups.json")
    cache = lib.load_json(cache_path, {})
    wanted = names or list(LOOKUPS)
    unknown = [n for n in wanted if n not in LOOKUPS]
    if unknown:
        lib.fail(f"Onbekende lookup(s): {', '.join(unknown)}. Kies uit: {', '.join(LOOKUPS)}")
    result = {}
    for name in wanted:
        if name not in cache or refresh:
            _, data = lib.td_request("GET", LOOKUPS[name])
            rows = []
            for row in data or []:
                entry = {"id": row.get("id"), "name": row.get("name")}
                if isinstance(row.get("category"), dict):
                    entry["category"] = row["category"].get("name")
                rows.append(entry)
            cache[name] = rows
        result[name] = cache[name]
    lib.save_json(cache_path, cache)
    return result


def cmd_lookups(args):
    lib.emit(get_lookups(args.names, args.refresh), False)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--status", default="firstLine", help="firstLine (standaard), secondLine of partial")
        p.add_argument("--query", help="ruwe FIQL-filter, bv. 'operatorGroup.name==Servicedesk'")
        p.add_argument("--limit", type=int, default=25, help="max. aantal tickets (standaard 25)")
        p.add_argument("--redact", action="store_true", help="maskeer e-mail, telefoon, IBAN, BSN-achtige nummers")

    p = sub.add_parser("list", help="open tickets tonen")
    common(p)
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("get", help="een ticket met acties")
    p.add_argument("identifier", help="ticketnummer (bv. 'I 2611 001') of UUID")
    p.add_argument("--actions", type=int, default=10, help="aantal laatste acties (standaard 10)")
    p.add_argument("--redact", action="store_true")
    p.set_defaults(func=cmd_get)

    p = sub.add_parser("new", help="nieuwe tickets sinds de vorige run")
    common(p)
    p.add_argument("--state", help="pad naar statusbestand (standaard ~/.hermes/state/topdesk_seen.json)")
    p.add_argument("--include-existing", action="store_true", help="bij de eerste run ook bestaande tickets tonen")
    p.set_defaults(func=cmd_new)

    p = sub.add_parser("mark-seen", help="tickets als afgehandeld markeren")
    p.add_argument("numbers", nargs="+")
    p.add_argument("--state")
    p.set_defaults(func=cmd_mark_seen)

    p = sub.add_parser("lookups", help="categorieen, prioriteiten, behandelgroepen, ...")
    p.add_argument("names", nargs="*", help=f"een of meer van: {', '.join(LOOKUPS)} (standaard alle)")
    p.add_argument("--refresh", action="store_true", help="cache negeren")
    p.set_defaults(func=cmd_lookups)

    args = parser.parse_args()
    try:
        args.func(args)
    except lib.ApiError as exc:
        lib.fail(str(exc))


if __name__ == "__main__":
    main()
