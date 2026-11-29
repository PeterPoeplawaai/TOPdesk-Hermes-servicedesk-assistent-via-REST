#!/usr/bin/env python3
"""Plaats een INTERNE notitie (onzichtbaar voor de aanmelder) op een TOPdesk-ticket.

Dit is het enige script dat naar TOPdesk schrijft. Vangnetten:
  * Standaard is het een dry-run. Echt schrijven kan pas als TOPDESK_ALLOW_WRITE=true is gezet.
  * De notitie is altijd `invisibleForCaller: true`; er gaat dus nooit iets naar de aanmelder.
  * Er wordt een marker (standaard "[Hermes-triage]") vooraan gezet. Staat die al in een
    bestaande actie, dan wordt niet nogmaals gepost (tenzij --force).
  * Status, categorie, prioriteit en behandelaar worden NIET aangepast.

Voorbeeld:
  cat notitie.txt | td_add_note.py "I 2611 001" --stdin
  td_add_note.py "I 2611 001" --text "Triage: ..."
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import td_lib as lib  # noqa: E402

MARKER = os.environ.get("TOPDESK_NOTE_MARKER", "[Hermes-triage]")
MAX_CHARS = 8000


def post_note(identifier: str, text: str, force: bool = False, marker: str = MARKER) -> dict:
    """Plaats een interne notitie. Geeft een dict terug met posted / skipped / dry_run."""
    text = text.strip()
    if not text:
        lib.fail("Lege notitie.")
    if len(text) > MAX_CHARS:
        lib.fail(f"Notitie is te lang ({len(text)} tekens, max {MAX_CHARS}).")
    memo = f"{marker}\n{text}"

    kind, value = lib.incident_ref(identifier)
    _, inc = lib.td_request("GET", f"/tas/api/incidents/{kind}/{lib.quote_path(value)}")
    if not isinstance(inc, dict) or not inc.get("id"):
        lib.fail(f"Ticket {identifier} niet gevonden.")
    incident_id, number = inc["id"], inc.get("number")

    _, actions = lib.td_request("GET", f"/tas/api/incidents/id/{incident_id}/actions")
    already = any(marker in (a.get("memoText") or "") for a in (actions or []))
    if already and not force:
        return {"skipped": True, "reason": f"marker {marker} staat al in een actie", "number": number}

    if not lib.env_flag("TOPDESK_ALLOW_WRITE"):
        return {
            "dry_run": True,
            "note": "TOPDESK_ALLOW_WRITE staat niet op true; er is niets geplaatst.",
            "number": number,
            "would_post": memo,
        }

    lib.td_request(
        "POST",
        f"/tas/api/incidents/id/{incident_id}/actions",
        body={"memoText": lib.text_to_html(memo), "invisibleForCaller": True},
    )
    return {"posted": True, "number": number, "internal": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("identifier", help="ticketnummer of UUID")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--text", help="tekst van de notitie")
    src.add_argument("--stdin", action="store_true", help="tekst van stdin lezen")
    parser.add_argument("--force", action="store_true", help="ook posten als de marker al voorkomt")
    args = parser.parse_args()

    text = args.text if args.text is not None else sys.stdin.read()
    try:
        lib.emit(post_note(args.identifier, text, args.force), False)
    except lib.ApiError as exc:
        lib.fail(str(exc))


if __name__ == "__main__":
    main()
