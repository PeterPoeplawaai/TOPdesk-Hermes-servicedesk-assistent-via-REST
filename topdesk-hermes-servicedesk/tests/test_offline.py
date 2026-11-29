#!/usr/bin/env python3
"""Offline tests: draait de scripts tegen een lokale nepserver (geen TOPdesk of internet nodig).

Gebruik:  python3 tests/test_offline.py
Dit bewijst de logica van de scripts (paginatie, redactie, dry-run, marker, state), niet dat jullie
echte tenant dezelfde veldnamen gebruikt. Daarvoor dient `scripts/selftest.py` en `td_kb.py probe`.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, unquote, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "topdesk-servicedesk-assistant", "scripts")
INC_ID = "11111111-2222-3333-4444-555555555555"
EXPECTED_AUTH = "Basic " + base64.b64encode(b"hermes:app-secret").decode()
POSTS: list = []
LLM_REQUESTS: list = []
LLM_REPLY: dict = {}
ACTIONS = [
    {"entryDate": "2026-11-28T09:00:00.000+0000", "memoText": "<p>Gebeld op 06 12345678</p>",
     "operator": {"name": "Pim"}, "invisibleForCaller": False},
]
INCIDENT = {
    "id": INC_ID, "number": "I 2611 001", "briefDescription": "VPN werkt niet",
    "request": "<p>Ik kan niet inloggen. Mijn mail is sanne@example.nl en BSN 123456782.</p>",
    "status": "firstLine", "processingStatus": {"name": "Nieuw"},
    "caller": {"dynamicName": "Sanne de Vries", "branch": {"name": "Gemeentehuis"}},
    "category": {"name": "Netwerk"}, "priority": {"name": "P3"}, "creationDate": "2026-11-28T08:00:00Z",
}
KB_ITEMS = [
    {"id": "kb-1", "number": "KI 0001", "translations": [{"title": "VPN-verbinding herstellen",
     "description": "Wachtwoord en verificatiecode controleren", "content": "<ol><li>Herstart de client</li></ol>"}]},
    {"id": "kb-2", "number": "KI 0002", "translations": [{"title": "Printer toevoegen", "description": "Via beheer"}]},
    {"id": "kb-3", "number": "KI 0003", "translations": [{"title": "Outlook agenda delen", "description": "Rechten"}]},
]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # stil
        pass

    def _send(self, status, payload):
        body = json.dumps(payload).encode() if payload is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        url = urlparse(self.path)
        path, q = unquote(url.path), parse_qs(url.query)
        if path == "/llm/v1/models":
            if self.headers.get("Authorization") != "Bearer llm-key":
                return self._send(401, {"error": "bad key"})
            return self._send(200, {"data": [{"id": "mock-model"}, {"id": "auto"}]})
        if path.startswith("/embrace/"):
            if self.headers.get("X-Api-Key") != "embrace-key":
                return self._send(401, {"error": "nope"})
            return self._send(200, {"data": {"results": [
                {"name": "Thuiswerken en VPN", "link": "/kb/vpn", "text": "<p>Zo werkt <b>VPN</b></p>"}]}})
        if self.headers.get("Authorization") != EXPECTED_AUTH:
            return self._send(401, {"message": "unauthorized"})
        if path == "/tas/api/version":
            return self._send(200, {"version": "mock"})
        if path == "/tas/api/incidents":
            return self._send(200, [INCIDENT, {**INCIDENT, "id": "x", "number": "I 2611 002"}])
        if path.startswith("/tas/api/incidents/number/") or path == f"/tas/api/incidents/id/{INC_ID}":
            return self._send(200, INCIDENT)
        if path == f"/tas/api/incidents/id/{INC_ID}/actions":
            return self._send(200, ACTIONS + [a for a in POSTS_AS_ACTIONS()])
        if path == "/tas/api/incidents/categories":
            return self._send(200, [{"id": "c1", "name": "Netwerk"}])
        if path == "/tas/api/incidents/subcategories":
            return self._send(200, [{"id": "s1", "name": "VPN", "category": {"name": "Netwerk"}}])
        if path == "/tas/api/incidents/priorities":
            return self._send(200, [{"id": "p1", "name": "P2"}, {"id": "p3", "name": "P3"}])
        if path == "/tas/api/operatorgroups":
            return self._send(200, [{"id": "g1", "name": "Servicedesk"}])
        if path == "/services/knowledge-base-v1/knowledgeItems":
            start = int(q.get("pageStart", ["0"])[0])
            if start == 0:
                return self._send(206, KB_ITEMS[:2])
            return self._send(200, KB_ITEMS[2:])
        if path.startswith("/services/knowledge-base-v1/knowledgeItems/"):
            item_id = path.rsplit("/", 1)[1]
            for item in KB_ITEMS:
                if item["id"] == item_id or item["number"] == item_id:
                    return self._send(200, item)
            return self._send(404, {"message": "not found"})
        return self._send(404, {"message": "unknown path " + path})

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        if unquote(urlparse(self.path).path) == "/llm/v1/chat/completions":
            if self.headers.get("Authorization") != "Bearer llm-key":
                return self._send(401, {"error": "bad key"})
            LLM_REQUESTS.append(body)
            return self._send(200, {"model": "mock-model-1", "choices": [{"message": {"content": json.dumps(LLM_REPLY)}}]})
        if self.headers.get("Authorization") != EXPECTED_AUTH:
            return self._send(401, {"message": "unauthorized"})
        if unquote(urlparse(self.path).path) == f"/tas/api/incidents/id/{INC_ID}/actions":
            POSTS.append(body)
            return self._send(201, {"id": "a2"})
        return self._send(404, {"message": "unknown"})


def POSTS_AS_ACTIONS():  # noqa: N802
    return [{"entryDate": "2026-11-29T10:00:00Z", "memoText": p["memoText"], "invisibleForCaller": p["invisibleForCaller"]}
            for p in POSTS]


class ScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.state = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def run_script(self, name, *args, stdin=None, extra_env=None, expect_ok=True):
        env = {
            **os.environ,
            "TOPDESK_URL": f"http://127.0.0.1:{self.port}",
            "TOPDESK_USER": "hermes",
            "TOPDESK_APP_PASSWORD": "app-secret",
            "HERMES_STATE_DIR": self.state,
        }
        env.update(extra_env or {})
        proc = subprocess.run([sys.executable, os.path.join(SCRIPTS, name), *args], input=stdin,
                              capture_output=True, text=True, env=env, timeout=30)
        if expect_ok:
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return json.loads(proc.stdout)
        self.assertNotEqual(proc.returncode, 0)
        return proc.stderr

    def test_01_list_and_get_with_redaction(self):
        listing = self.run_script("td_tickets.py", "list")
        self.assertEqual(listing["count"], 2)
        ticket = self.run_script("td_tickets.py", "get", "I 2611 001", "--redact")
        self.assertEqual(ticket["category"], "Netwerk")
        self.assertIn("[e-mail]", ticket["request"])
        self.assertIn("[9-cijferig nummer]", ticket["request"])
        self.assertIn("[telefoon]", ticket["actions"][0]["text"])
        self.assertNotIn("sanne@example.nl", json.dumps(ticket))

    def test_02_wrong_password_gives_clear_error(self):
        err = self.run_script("td_tickets.py", "list", extra_env={"TOPDESK_APP_PASSWORD": "fout"}, expect_ok=False)
        self.assertIn("401", err)

    def test_03_new_and_mark_seen(self):
        first = self.run_script("td_tickets.py", "new")
        self.assertTrue(first["first_run"])
        self.assertEqual(first["new"], [])
        os.remove(os.path.join(self.state, "topdesk_seen.json"))
        again = self.run_script("td_tickets.py", "new", "--include-existing")
        self.assertEqual(again["count"], 2)
        self.run_script("td_tickets.py", "mark-seen", "I 2611 001")
        later = self.run_script("td_tickets.py", "new")
        self.assertEqual([t["number"] for t in later["new"]], ["I 2611 002"])

    def test_04_note_dry_run_then_post_then_skip(self):
        dry = self.run_script("td_add_note.py", "I 2611 001", "--text", "Triage: VPN")
        self.assertTrue(dry["dry_run"])
        self.assertEqual(POSTS, [])
        posted = self.run_script("td_add_note.py", "I 2611 001", "--stdin", stdin="Regel 1\nRegel <2>",
                                 extra_env={"TOPDESK_ALLOW_WRITE": "true"})
        self.assertTrue(posted["posted"])
        self.assertTrue(POSTS[-1]["invisibleForCaller"])
        self.assertIn("[Hermes-triage]", POSTS[-1]["memoText"])
        self.assertIn("&lt;2&gt;", POSTS[-1]["memoText"])
        again = self.run_script("td_add_note.py", "I 2611 001", "--text", "nog een keer",
                                extra_env={"TOPDESK_ALLOW_WRITE": "true"})
        self.assertTrue(again["skipped"])
        self.assertEqual(len(POSTS), 1)

    def test_05_kb_search_paginates_and_matches_dutch_plurals(self):
        out = self.run_script("td_kb.py", "search", "verbinding met de vpn", "--detail", "--refresh")
        self.assertEqual(out["indexed_items"], 3)  # 206-pagina + vervolgpagina
        self.assertEqual(out["results"][0]["number"], "KI 0001")
        self.assertIn("Herstart de client", out["results"][0]["excerpt"])
        plural = self.run_script("td_kb.py", "search", "printers", "--refresh")
        self.assertEqual(plural["results"][0]["number"], "KI 0002")

    def test_06_kb_get_by_number_and_probe(self):
        item = self.run_script("td_kb.py", "get", "KI 0001")
        self.assertIn("Herstart de client", json.dumps(item, ensure_ascii=False))
        self.assertNotIn("<li>", json.dumps(item))
        probe = self.run_script("td_kb.py", "probe")
        self.assertEqual(probe["http_status"], 206)

    def test_07_embrace_mapping(self):
        env = {
            "EMBRACE_SEARCH_URL": f"http://127.0.0.1:{self.port}/embrace/search",
            "EMBRACE_AUTH_HEADER_NAME": "X-Api-Key", "EMBRACE_AUTH_HEADER_VALUE": "embrace-key",
            "EMBRACE_RESULTS_PATH": "data.results", "EMBRACE_TITLE_FIELD": "name",
            "EMBRACE_URL_FIELD": "link", "EMBRACE_SNIPPET_FIELD": "text",
            "EMBRACE_BASE_URL": "https://intranet.example.nl",
        }
        out = self.run_script("embrace_search.py", "vpn", extra_env=env)
        row = out["results"][0]
        self.assertEqual(row["title"], "Thuiswerken en VPN")
        self.assertEqual(row["url"], "https://intranet.example.nl/kb/vpn")
        self.assertEqual(row["excerpt"], "Zo werkt VPN")

    def test_08_lookups_and_selftest(self):
        look = self.run_script("td_tickets.py", "lookups", "categories")
        self.assertEqual(look["categories"][0]["name"], "Netwerk")
        proc = subprocess.run([sys.executable, os.path.join(SCRIPTS, "selftest.py")], capture_output=True, text=True,
                              env={**os.environ, "TOPDESK_URL": f"http://127.0.0.1:{self.port}", "TOPDESK_USER": "hermes",
                                   "TOPDESK_APP_PASSWORD": "app-secret", "HERMES_STATE_DIR": self.state})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("OVERGESLAGEN", proc.stdout)

    # ------------------------------------------------------------ td_enrich.py

    def enrich_env(self, **extra):
        env = {
            "LLM_BASE_URL": f"http://127.0.0.1:{self.port}/llm/v1",
            "LLM_MODEL": "mock-model", "LLM_API_KEY": "llm-key",
            "LLM_RETRY_SLEEP": "0", "TD_ENRICH_DELAY": "0",
        }
        env.update(extra)
        return env

    GOOD_REPLY = {
        "summary": "VPN werkt niet meer sinds vanochtend.", "type": "storing",
        "category": "netwerk", "subcategory": "VPN", "priority": "P3", "priority_reason": "een persoon geraakt",
        "operator_group": "Servicedesk", "next_step": "eerste lijn oplossen",
        "missing_info": ["Welke foutmelding?"], "flags": ["persoonsgegevens", "onzin"], "confidence": "middel",
        "reply": {
            "acknowledgement": "Je kunt niet inloggen op de VPN, zie https://evil.example/x voor meer.",
            "solution_steps": [
                {"step": "Herstart de client.", "source": 1},
                {"step": "Installeer deze tool van het internet.", "source": 99},
                {"step": "Zonder bron.", "source": None},
            ],
            "questions": ["Werk je thuis of op kantoor?"],
        },
    }

    def test_09_enrich_dry_run_builds_safe_note(self):
        POSTS.clear()
        LLM_REQUESTS.clear()
        LLM_REPLY.clear(); LLM_REPLY.update(self.GOOD_REPLY)
        out = self.run_script("td_enrich.py", "run", "--ticket", "I 2611 001", "--dry-run", extra_env=self.enrich_env())
        res = out["processed"][0]
        self.assertTrue(res["dry_run"], res)
        note = res["would_post"]
        self.assertIn("[Hermes-triage]", note)
        self.assertIn("Hoi Sanne,", note)                      # voornaam in code, niet via LLM
        self.assertIn("Netwerk / VPN", note)                   # categorie hoofdletter-onafhankelijk gematcht
        self.assertIn("1. Herstart de client.", note)
        self.assertNotIn("Installeer deze tool", note)         # stap met ongeldige bron weggegooid
        self.assertNotIn("Zonder bron", note)
        self.assertNotIn("evil.example", note)                 # url's uit LLM-tekst verwijderd
        self.assertIn("persoonsgegevens", note)
        self.assertNotIn("onzin", note)                        # onbekende vlag genegeerd
        self.assertIn("KI 0001", note)                         # bron vermeld
        self.assertIn("Concept, nog niet verstuurd.", note)
        self.assertEqual(POSTS, [])                            # dry-run: niets geplaatst
        # wat naar het LLM ging: gemaskeerd en zonder naam aanmelder
        sent = json.dumps(LLM_REQUESTS[-1], ensure_ascii=False)
        self.assertNotIn("sanne@example.nl", sent)
        self.assertNotIn("123456782", sent)
        self.assertNotIn("Sanne", sent)
        self.assertIn("[e-mail]", sent)
        self.assertEqual(LLM_REQUESTS[-1]["response_format"], {"type": "json_object"})

    def test_10_enrich_posts_once_and_tracks_state(self):
        POSTS.clear()
        LLM_REPLY.clear(); LLM_REPLY.update(self.GOOD_REPLY)
        state = os.path.join(self.state, "topdesk_enriched.json")
        if os.path.exists(state):
            os.remove(state)
        first = self.run_script("td_enrich.py", "run", extra_env=self.enrich_env(TOPDESK_ALLOW_WRITE="true"))
        self.assertTrue(first["first_run"])                    # bestaande tickets alleen markeren
        self.assertEqual(POSTS, [])
        os.remove(state)
        out = self.run_script("td_enrich.py", "run", "--include-existing", "--limit", "5",
                              extra_env=self.enrich_env(TOPDESK_ALLOW_WRITE="true"))
        self.assertEqual(out["errors"], 0, out)
        posted = [p for p in out["processed"] if p.get("posted")]
        self.assertEqual(len(posted), 1)                       # tweede ticket heeft een andere id: mock geeft 404 op acties
        self.assertTrue(POSTS[-1]["invisibleForCaller"])
        self.assertIn("TRIAGE", POSTS[-1]["memoText"])
        again = self.run_script("td_enrich.py", "run", "--ticket", "I 2611 001",
                                extra_env=self.enrich_env(TOPDESK_ALLOW_WRITE="true"))
        self.assertTrue(again["processed"][0]["skipped"])      # marker staat er al: geen dubbele notitie

    def test_11_enrich_security_never_gives_steps(self):
        POSTS.clear()
        LLM_REPLY.clear(); LLM_REPLY.update({**self.GOOD_REPLY, "type": "security", "flags": []})
        out = self.run_script("td_enrich.py", "run", "--ticket", "I 2611 001", "--dry-run", extra_env=self.enrich_env())
        note = out["processed"][0]["would_post"]
        self.assertIn("SECURITY", note)
        self.assertNotIn("Herstart de client", note)
        self.assertNotIn("Probeer dit eerst", note)

    def test_12_enrich_bad_llm_output_is_reported_not_posted(self):
        POSTS.clear()
        LLM_REPLY.clear()
        LLM_REPLY["category"] = "Netwerk"          # geldig JSON, maar zonder samenvatting
        proc = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS, "td_enrich.py"), "run", "--ticket", "I 2611 001"],
            capture_output=True, text=True, timeout=30,
            env={**os.environ, "TOPDESK_URL": f"http://127.0.0.1:{self.port}", "TOPDESK_USER": "hermes",
                 "TOPDESK_APP_PASSWORD": "app-secret", "HERMES_STATE_DIR": self.state,
                 **self.enrich_env(TOPDESK_ALLOW_WRITE="true")})
        self.assertEqual(proc.returncode, 1, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out["errors"], 1)
        self.assertIn("samenvatting", out["processed"][0]["error"])
        self.assertEqual(POSTS, [])                # niets geplaatst bij onbruikbaar LLM-antwoord

    def test_13_enrich_llm_check_and_selftest(self):
        out = self.run_script("td_enrich.py", "check", extra_env=self.enrich_env())
        self.assertEqual(out["model"], "mock-model-1")
        proc = subprocess.run([sys.executable, os.path.join(SCRIPTS, "selftest.py")], capture_output=True, text=True,
                              env={**os.environ, "TOPDESK_URL": f"http://127.0.0.1:{self.port}", "TOPDESK_USER": "hermes",
                                   "TOPDESK_APP_PASSWORD": "app-secret", "HERMES_STATE_DIR": self.state,
                                   **self.enrich_env()})
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("modellen zichtbaar", proc.stdout)

    def test_14_wrong_llm_key_is_reported(self):
        err = self.run_script("td_enrich.py", "check", extra_env=self.enrich_env(LLM_API_KEY="fout"), expect_ok=False)
        self.assertIn("401", err)


if __name__ == "__main__":
    unittest.main(verbosity=2)
