# TOPdesk × Hermes: servicedesk-assistent via REST

Een [Hermes Agent](https://hermes-agent.nousresearch.com)-skill die TOPdesk Cloud koppelt aan je eigen Hermes-server, **zonder MCP-server**. De skill gebruikt kleine Python-scripts die rechtstreeks de TOPdesk REST API aanroepen.

Wat je ermee krijgt:

| Functie | Wat Hermes doet |
|---|---|
| **Ticket-triage** | Leest een melding, stelt type, categorie, prioriteit en behandelgroep voor (uit de lijsten van *jouw* tenant) en signaleert security- en privacyrisico's |
| **Conceptantwoord** | Schrijft een eerste intake-reactie met mogelijke oplossing, **alleen op basis van gevonden kennisitems**, met bronvermelding |
| **Kennisbank zoeken** | Doorzoekt de TOPdesk-kennisbank én de Embrace-intranetkennisbank in één opdracht |
| **Optioneel: automatisch** | Verwerkt nieuwe tickets periodiek (cron) en plaatst het resultaat als *interne* notitie |

![Topdesk Hermes Banner](TOPdesk_Hermes_Integration_Architecture.png)

```mermaid
flowchart LR
    TD["TOPdesk Cloud<br/>/tas/api en /services/knowledge-base-v1"]
    EM["Embrace intranet<br/>kennisbank"]
    SC["Python-scripts<br/>(alleen standaardbibliotheek)"]
    HM["Hermes-server<br/>skill: topdesk-servicedesk-assistant"]
    NO["Interne notitie in ticket<br/>(onzichtbaar voor aanmelder)"]
    TD <-->|"HTTPS + applicatiewachtwoord"| SC
    EM <-->|"HTTPS + API-sleutel"| SC
    SC <--> HM
    HM -->|"alleen na akkoord of bij cron"| NO
```

> **Eerlijk over de status.** De skill en de scripts zijn getest tegen een lokale nepserver (`tests/test_offline.py`), niet tegen een echte TOPdesk- of Embrace-omgeving. Het ticket-deel gebruikt veelgebruikte, gedocumenteerde endpoints. Bij de **kennisbank-API** kunnen veldnamen per tenant verschillen (daarvoor is `td_kb.py probe`), en de **Embrace-API** is niet openbaar gedocumenteerd, dus die adapter vul je zelf in (stap 4). Loop de stappen hieronder dus in volgorde door en laat `selftest.py` je vertellen wat al werkt.

---

## Inhoud

1. [Vereisten](#stap-1--vereisten)
2. [TOPdesk voorbereiden](#stap-2--topdesk-voorbereiden)
3. [Repository naar de Hermes-server](#stap-3--repository-naar-de-hermes-server)
4. [Embrace voorbereiden](#stap-4--embrace-voorbereiden)
5. [Instellingen (.env en config.yaml)](#stap-5--instellingen)
6. [Koppeling testen](#stap-6--koppeling-testen)
7. [Skill activeren en uitproberen](#stap-7--skill-activeren-en-uitproberen)
8. [Triage- en antwoordregels aanpassen](#stap-8--triage--en-antwoordregels-aanpassen)
9. [Schrijven naar TOPdesk aanzetten](#stap-9--schrijven-naar-topdesk-aanzetten)
10. [Optioneel: nieuwe tickets automatisch verwerken](#stap-10--optioneel-nieuwe-tickets-automatisch-verwerken)
11. [Beveiliging en privacy](#beveiliging-en-privacy)
12. [Problemen oplossen](#problemen-oplossen)
13. [Opbouw van de repository](#opbouw-van-de-repository)

---

## Stap 1 · Vereisten

- Een draaiende **Hermes Agent** op je interne server, met de `terminal`-tool beschikbaar.
- **Python 3.9 of nieuwer** op die server (`python3 --version`). Er zijn geen extra pakketten nodig.
- Uitgaand **HTTPS** van de Hermes-server naar `https://<jouw-tenant>.topdesk.net` (en naar Embrace, als je dat gebruikt).
- Beheerrechten in TOPdesk om een operator, een rechtengroep en een applicatiewachtwoord aan te maken.
- Een LLM-provider voor Hermes. Zie [Beveiliging en privacy](#beveiliging-en-privacy) voor wat dat betekent voor persoonsgegevens in tickets.

## Stap 2 · TOPdesk voorbereiden

Maak een eigen API-account aan voor Hermes. Dan kun je het apart beheren, intrekken en terugvinden in de logging.

1. **Rechtengroep** (*Modules › Ondersteunende bestanden › Rechtengroepen*): maak een nieuwe groep, bijvoorbeeld `API Hermes servicedesk`.
   - Blok *API-toegang*: zet *REST API* op **lezen** en *Use application passwords* op **schrijven** (nodig om met een applicatiewachtwoord in te loggen).
   - Blok *Melding-beheer* (of hoe jullie dat noemen): geef **lezen** op meldingen. Wil je later ook interne notities laten plaatsen (stap 9), geef dan ook het recht om acties toe te voegen, maar **geen** recht om meldingen te sluiten of te verwijderen.
   - Geef lezen op de **kennisbank** (kennisitems).
2. **Operator** (*Modules › Ondersteunende bestanden › Operators*): maak een operator aan, bijvoorbeeld loginnaam `hermes-servicedesk`, en koppel de rechtengroep. Zorg dat de operator **dezelfde meldingen en kennisitems mag zien** als de servicedesk (let op categorie- en behandelaarfilters; zie je geen resultaten, dan ligt het meestal hieraan).
3. **Applicatiewachtwoord**: log in als die operator, ga naar *gebruikersmenu › Mijn instellingen › Applicatiewachtwoorden › Toevoegen*, geef een naam (`hermes`) en een verloopdatum. Kopieer het wachtwoord direct: je ziet het maar één keer.
4. **Snelle test met curl** (vanaf je eigen pc of de server):

   ```bash
   curl -s -u 'hermes-servicedesk:XXXXX-XXXXX-XXXXX-XXXXX-XXXXX' \
     -H 'Accept: application/json' \
     'https://JOUW-TENANT.topdesk.net/tas/api/incidents?page_size=1'
   ```

   Je verwacht JSON (of `204` bij een lege lijst). `401` betekent verkeerde naam of wachtwoord, `403` ontbrekende rechten.

> Zet het wachtwoord nooit in Git, in een ticket of in een chat. Plan een rotatiedatum, want het wachtwoord verloopt.

## Stap 3 · Repository naar de Hermes-server

Er zijn twee manieren. Kies A als je de skill in Git wilt beheren (aanbevolen), B voor een snelle start.

**A. Repo klonen en als externe skill-map aanwijzen**

```bash
cd ~
git clone https://github.com/<jouw-account>/topdesk-hermes-servicedesk.git
```

Voeg in `~/.hermes/config.yaml` toe (pad aanpassen):

```yaml
skills:
  external_dirs:
    - ~/topdesk-hermes-servicedesk/skills
```

**B. Map kopiëren naar de skills-map van Hermes**

```bash
mkdir -p ~/.hermes/skills/helpdesk
cp -r topdesk-hermes-servicedesk/skills/topdesk-servicedesk-assistant ~/.hermes/skills/helpdesk/
```

> Hermes kan skills zelf aanpassen als de map beschrijfbaar is. Wil je dat niet, zet de map dan op alleen-lezen voor het Hermes-account (`chmod -R a-w <map>`) of laat wijzigingen alleen via Git lopen.

## Stap 4 · Embrace voorbereiden

Voor Embrace heb ik **geen openbare API-documentatie** gevonden. Embrace-integraties worden meestal per klantomgeving ingericht. Daarom is `scripts/embrace_search.py` een **adapter**: jij vertelt in `.env` welk endpoint, welke authenticatie en welke JSON-velden jullie omgeving gebruikt.

1. Vraag aan je Embrace-beheerder of de [Embrace-support](https://support.embracecloud.nl) of er een **REST/zoek-endpoint** beschikbaar is voor jullie omgeving, en hoe je een **service-token of API-sleutel** krijgt (liefst een eigen account met alleen leesrechten op de kennisbank, geen persoonlijk account).
2. Noteer: de **zoek-URL**, de **naam van de zoekparameter**, de **authenticatie-header**, en hoe een resultaat eruitziet.
3. Controleer met curl, bijvoorbeeld:

   ```bash
   curl -s -H 'Authorization: Bearer <TOKEN>' 'https://intranet.jouworganisatie.nl/<zoek-endpoint>?q=vpn' | head -c 1500
   ```

4. Vul in stap 5 de `EMBRACE_*`-variabelen in en bepaal de veldmapping met `embrace_search.py "vpn" --raw`.

Heb je (nog) geen API-toegang tot Embrace? Laat `EMBRACE_SEARCH_URL` leeg. De skill werkt dan gewoon met alleen de TOPdesk-kennisbank en meldt dat Embrace is overgeslagen.

## Stap 5 · Instellingen

**5a. Geheimen en instellingen in `~/.hermes/.env`**

Kopieer `.env.example` en vul in:

```bash
cat .env.example >> ~/.hermes/.env
chmod 600 ~/.hermes/.env
nano ~/.hermes/.env
```

Minimaal nodig:

```ini
TOPDESK_URL=https://jouworganisatie.topdesk.net
TOPDESK_USER=hermes-servicedesk
TOPDESK_APP_PASSWORD=xxxxx-xxxxx-xxxxx-xxxxx-xxxxx
```

De overige variabelen (schakelaars en Embrace) staan in `.env.example` met uitleg.

**5b. Variabelen doorgeven aan de terminal-sandbox**

De drie `TOPDESK_*`-variabelen worden door de skill zelf gedeclareerd en dus automatisch doorgegeven. De **extra** variabelen moet je expliciet doorgeven in `~/.hermes/config.yaml`:

```yaml
terminal:
  env_passthrough:
    - TOPDESK_ALLOW_WRITE
    - TOPDESK_REDACT
    - TOPDESK_KB_FIELDS
    - TOPDESK_KB_QUERY
    - TOPDESK_KB_PAGE_START
    - TOPDESK_KB_PAGE_SIZE
    - TOPDESK_KB_URL_TEMPLATE
    - EMBRACE_SEARCH_URL
    - EMBRACE_QUERY_PARAM
    - EMBRACE_EXTRA_PARAMS
    - EMBRACE_METHOD
    - EMBRACE_AUTH_HEADER_NAME
    - EMBRACE_AUTH_HEADER_VALUE
    - EMBRACE_RESULTS_PATH
    - EMBRACE_TITLE_FIELD
    - EMBRACE_URL_FIELD
    - EMBRACE_SNIPPET_FIELD
    - EMBRACE_BASE_URL
```

Herstart Hermes (of start een nieuwe sessie) zodat de wijzigingen worden opgepikt.

## Stap 6 · Koppeling testen

Draai eerst de offline tests (geen TOPdesk nodig) en daarna de zelftest tegen je echte omgeving:

```bash
cd ~/topdesk-hermes-servicedesk
python3 tests/test_offline.py

set -a; source ~/.hermes/.env; set +a
python3 skills/topdesk-servicedesk-assistant/scripts/selftest.py
```

Je wilt zoiets zien:

```text
[OK          ] Omgevingsvariabelen                                  URL=https://...  schrijven=UIT (dry-run)
[OK          ] TOPdesk bereikbaar + inloggen (/tas/api/version)     TOPdesk-versie: ...
[OK          ] Incidenten lezen (/tas/api/incidents)                HTTP 200, 1 ticket(s) in de steekproef
[OK          ] Kennisbank-API (/services/knowledge-base-v1)         HTTP 206
[OVERGESLAGEN] Embrace zoek-endpoint                                EMBRACE_SEARCH_URL niet gezet
```

Daarna handmatig de kernfuncties proberen:

```bash
S=skills/topdesk-servicedesk-assistant/scripts

python3 $S/td_tickets.py list --limit 5            # open tickets, eerste lijn
python3 $S/td_tickets.py get "I 2611 001"          # vervang door een echt nummer (aanhalingstekens!)
python3 $S/td_tickets.py lookups                   # categorieen, prioriteiten, behandelgroepen
python3 $S/td_kb.py probe                          # wat geeft de kennisbank-API terug?
python3 $S/td_kb.py search "wachtwoord reset"      # lokaal gescoord, gecachet
python3 $S/embrace_search.py "wachtwoord reset" --raw   # alleen als Embrace is ingesteld
```

**Als `td_kb.py search` zegt dat er geen tekstvelden zijn:** kijk in de uitvoer van `probe` welke velden titel, beschrijving en trefwoorden bevatten en zet ze in `TOPDESK_KB_FIELDS` (komma-gescheiden). Weigert de API de paginatie-parameters, pas dan `TOPDESK_KB_PAGE_START` / `TOPDESK_KB_PAGE_SIZE` aan. De foutmelding van TOPdesk zegt meestal precies wat niet klopt.

## Stap 7 · Skill activeren en uitproberen

Controleer of Hermes de skill ziet:

```bash
hermes chat --toolsets skills -q "Welke skills heb je? Noem topdesk-servicedesk-assistant als hij erbij zit."
```

Probeer daarna een paar opdrachten (in de CLI of via je berichtenkanaal). De skill laadt vanzelf op basis van de beschrijving, of je roept hem aan met `/topdesk-servicedesk-assistant`:

```text
Wat staat er nu open in eerste lijn? Geef een korte triage per ticket.

Doe triage op I 2611 001 en maak een concept-antwoord voor de servicedesk.

Zoek in de TOPdesk- en Embrace-kennisbank naar "outlook agenda delen werkt niet".

Verwerk nieuwe tickets, maar plaats nog niets in TOPdesk.
```

Zo hoort de uitvoer eruit te zien: een triageblok (samenvatting, type, categorie, prioriteit, behandelgroep, vervolg, ontbrekende info, kennis met bron, flags, zekerheid), daarna een concept dat begint met `Concept, nog niet verstuurd.` en onderaan de bronnen. Staat er een stap in het concept zonder bron? Dan is dat een fout in de uitvoer; meld het of scherp `references/reply-style.md` aan.

## Stap 8 · Triage- en antwoordregels aanpassen

Dit is het belangrijkste afstemwerk, en het kost geen code:

| Bestand | Wat je erin aanpast |
|---|---|
| `skills/topdesk-servicedesk-assistant/references/triage-guide.md` | Prioriteitsmatrix, doorzetregels, VIP-afdelingen, jullie behandelgroepen en SLA's (sectie 4 invullen) |
| `skills/topdesk-servicedesk-assistant/references/reply-style.md` | Toon (je/u), opbouw, ondertekening, vaste zinnen |
| `skills/topdesk-servicedesk-assistant/SKILL.md` | Harde regels, triage-formaat, `author`, versienummer |

Categorieën, subcategorieën, prioriteiten en behandelgroepen haalt de skill zelf uit jullie tenant (`td_tickets.py lookups`); die hoef je dus niet over te typen.

Test na elke wijziging met 3 tot 5 echte (geanonimiseerde) tickets, waaronder een lastig geval en een security-melding.

## Stap 9 · Schrijven naar TOPdesk aanzetten

Standaard is de skill **alleen-lezen**. `td_add_note.py` doet een **dry-run** en laat zien wat het zou plaatsen. Pas als je tevreden bent over de kwaliteit:

```ini
# ~/.hermes/.env
TOPDESK_ALLOW_WRITE=true
```

Wat er dan gebeurt, en wat nooit:

- ✅ Een **interne notitie** (`invisibleForCaller: true`) met als eerste regel `[Hermes-triage]`.
- ✅ Een ticket met die marker krijgt geen tweede notitie (tegen dubbel posten).
- ❌ Niets naar de aanmelder, geen statuswijziging, geen aanpassing van categorie, prioriteit of behandelaar.

Controleer na de eerste echte notitie in TOPdesk of hij onder **Acties** staat als intern, en niet zichtbaar is in het selfservice-portaal.

> Controleer het `POST .../actions`-endpoint en de veldnamen eenmalig tegen de API-documentatie van jullie TOPdesk-versie (zie `references/api-notes.md`).

## Stap 10 · Optioneel: nieuwe tickets automatisch verwerken

De skill houdt zelf bij welke tickets al zijn aangeboden (`~/.hermes/state/topdesk_seen.json`). De eerste run markeert bestaande tickets als gezien en doet niets, zodat je niet je hele backlog laat verwerken.

Vraag Hermes in een chat een terugkerende taak in te plannen, bijvoorbeeld:

```text
Plan elke 10 minuten op werkdagen tussen 07:30 en 18:00 een taak met de skill
topdesk-servicedesk-assistant: verwerk nieuwe tickets (procedure D), plaats de triage en het
concept-antwoord als interne notitie, en markeer ze daarna als gezien. Meld alleen iets
aan mij als er een ticket met een security-flag bij zit of als er een fout optreedt.
```

Wil je de planning meeleveren in de skill zelf? Hermes ondersteunt een `blueprint`-blok in de frontmatter van `SKILL.md`. Bij installeren wordt dat een *voorgestelde* cronjob die je eerst moet goedkeuren met `/suggestions`:

```yaml
metadata:
  hermes:
    tags: [topdesk, servicedesk]
    blueprint:
      schedule: "*/10 7-17 * * 1-5"
      prompt: "Verwerk nieuwe TOPdesk-tickets volgens procedure D van de skill topdesk-servicedesk-assistant."
```

Tips voor een veilige start:

1. Laat de cron eerst een week draaien met `TOPDESK_ALLOW_WRITE=false` en laat het resultaat naar jou sturen in plaats van in TOPdesk te plaatsen.
2. Zet daarna schrijven aan en laat de servicedesk een paar dagen steekproeven nemen.
3. Houd een duidelijke stopknop: cronjob uitzetten, of `TOPDESK_ALLOW_WRITE=false` en Hermes herstarten.

## Beveiliging en privacy

- **Eigen account, minimale rechten.** Hermes heeft een eigen operator met leesrechten en (optioneel) het recht om acties toe te voegen. Geen verwijder-, sluit- of beheerrechten.
- **Geheimen** staan alleen in `~/.hermes/.env` (`chmod 600`), nooit in Git (`.gitignore` sluit `.env` uit) en nooit in de uitvoer van de scripts.
- **Prompt-injectie.** Tickets en kennisitems zijn door mensen geschreven en dus onbetrouwbaar. De skill behandelt ze als data, kan alleen een interne notitie plaatsen en laat de uiteindelijke verzending en statuswijzigingen bij de servicedesk.
- **Persoonsgegevens (AVG).** Tickets bevatten naam, soms telefoonnummers, en soms meer. Wat de skill ophaalt gaat naar het LLM dat Hermes gebruikt. Kies daarom bewust:
  - een model dat je zelf host of bij een verwerker met verwerkersovereenkomst en passende locatie, en
  - zet `TOPDESK_REDACT=true` om e-mailadressen, telefoonnummers, IBAN's en 9-cijferige nummers (zoals BSN) te maskeren voordat ze het model bereiken. Dat is een **best-effort filter** op patronen en vervangt geen beoordeling door je functionarissen voor gegevensbescherming of informatiebeveiliging.
  - De scripts sturen geen e-mail of telefoonnummer van de aanmelder mee en tonen alleen naam en vestiging.
- **Logging.** Alle API-aanroepen staan in TOPdesk onder het account `hermes-servicedesk`. Controleer die logging in de eerste weken.
- **Verlopen wachtwoord.** Zet de verloopdatum van het applicatiewachtwoord in je agenda.

## Problemen oplossen

| Symptoom | Oorzaak en oplossing |
|---|---|
| `HTTP 401` | Verkeerde loginnaam, ingetrokken of verlopen applicatiewachtwoord. Maak een nieuw wachtwoord en test met curl (stap 2). |
| `HTTP 403` | Operator mist API-rechten of leesrechten. Controleer de rechtengroep. Zie je wel tickets in de browser maar niet via de API: *Use application passwords* niet aangezet. |
| `HTTP 404` op `/services/knowledge-base-v1/...` | Kennisbank-API niet beschikbaar voor je tenant of versie. Controleer in de API-documentatie van TOPdesk. Skill werkt dan zonder TOPdesk-kennisbank; overweeg alleen Embrace. |
| Kennisbank geeft geen resultaten | Operator ziet de kennisitems niet (filters), of `TOPDESK_KB_FIELDS` ontbreekt. Draai `td_kb.py probe`. |
| `td_kb.py`: "geen tekstvelden" | Zie stap 6: stel `TOPDESK_KB_FIELDS` in. |
| `Antwoord ... is geen JSON` | Verkeerde URL (bijv. `/tas` vergeten of loginpagina). Gebruik `https://tenant.topdesk.net` zonder pad. |
| Embrace: lege lijst of `(zonder titel)` | Veldmapping klopt niet. Draai met `--raw` en pas `EMBRACE_RESULTS_PATH`, `EMBRACE_TITLE_FIELD`, `EMBRACE_URL_FIELD` aan. |
| Variabelen "ontbreken" terwijl ze in `.env` staan | Ze staan niet in `terminal.env_passthrough` (stap 5b) of Hermes is niet herstart. |
| Dry-run terwijl je wilt schrijven | `TOPDESK_ALLOW_WRITE` niet `true` of niet doorgegeven (stap 5b). |
| Ticket krijgt geen notitie, melding "skipped" | De marker `[Hermes-triage]` staat al in een actie. Gebruik `--force` alleen als je bewust opnieuw wilt posten. |
| Hermes gebruikt de skill niet | Controleer met `hermes chat --toolsets skills -q "Welke skills heb je?"`. Zit hij er niet bij: controleer het pad (stap 3) of roep hem aan met `/topdesk-servicedesk-assistant`. |

## Opbouw van de repository

```text
topdesk-hermes-servicedesk/
├── README.md                          # deze handleiding
├── .env.example                       # alle instellingen met uitleg
├── .gitignore                         # sluit .env en caches uit
├── tests/
│   └── test_offline.py                # tests tegen een lokale nepserver
└── skills/
    └── topdesk-servicedesk-assistant/
        ├── SKILL.md                   # instructies voor Hermes (regels, procedures, formaten)
        ├── scripts/
        │   ├── td_lib.py              # gedeelde helpers (HTTP, auth, redactie)
        │   ├── td_tickets.py          # list / get / new / mark-seen / lookups (alleen lezen)
        │   ├── td_add_note.py         # interne notitie plaatsen (dry-run tenzij ingeschakeld)
        │   ├── td_kb.py               # TOPdesk-kennisbank: search / get / probe
        │   ├── embrace_search.py      # Embrace-kennisbank (configureerbare adapter)
        │   └── selftest.py            # controleert de hele koppeling
        └── references/
            ├── triage-guide.md        # prioriteitsmatrix en doorzetregels (aanpassen!)
            ├── reply-style.md         # toon en opbouw van conceptantwoorden
            └── api-notes.md           # endpoints, gedrag en uitbreiden
```

## Bronnen

- TOPdesk developers: <https://developers.topdesk.com> (tutorial en API-documentatie)
- Hermes Agent, skills maken: <https://hermes-agent.nousresearch.com/docs/developer-guide/creating-skills>
- Hermes Agent, skills gebruiken: <https://hermes-agent.nousresearch.com/docs/user-guide/features/skills>

## Licentie

Kies zelf een licentie voor je repository (bijvoorbeeld MIT) en voeg een `LICENSE`-bestand toe. Pas `author` in `SKILL.md` aan.
