# TOPdesk × Hermes: servicedesk-assistent via REST

Een [Hermes Agent](https://hermes-agent.nousresearch.com)-skill die TOPdesk Cloud koppelt aan je eigen Hermes-server, **zonder MCP-server**. De skill gebruikt kleine Python-scripts die rechtstreeks de TOPdesk REST API aanroepen. Een LLM naar keuze (Gemini, Groq, een gateway zoals FreeLLMAPI of een zelf gehost model) doet het denkwerk.

Wat je ermee krijgt:

| Functie | Wat er gebeurt |
|---|---|
| **Ticket-triage** | Hermes leest een melding en stelt type, categorie, prioriteit en behandelgroep voor (uit de lijsten van *jouw* tenant), en signaleert security- en privacyrisico's |
| **Conceptantwoord** | Een eerste intake-reactie met mogelijke oplossing, **alleen op basis van gevonden kennisitems**, met bronvermelding |
| **Kennisbank zoeken** | Doorzoekt de TOPdesk-kennisbank én de Embrace-intranetkennisbank in één opdracht |
| **LLM-koppeling** | Hermes werkt met Gemini, Groq of een eigen endpoint; een API-gateway als FreeLLMAPI kan ertussen |
| **Automatische verrijking** | Een geplande taak (`td_enrich.py`) plaatst bij nieuwe tickets een *interne* notitie met triage en conceptantwoord van het gekozen LLM |
| **Veilig by default** | Alleen-lezen tot je schrijven aanzet, alleen interne notities, persoonsgegevens-patronen gemaskeerd, antwoorden gevalideerd |

![Topdesk Hermes Banner](TOPdesk_Hermes_Architecture.png)

```mermaid
flowchart LR
    TD["TOPdesk Cloud<br/>/tas/api en /services/knowledge-base-v1"]
    EM["Embrace intranet<br/>kennisbank"]
    SC["Python-scripts<br/>(alleen standaardbibliotheek)"]
    HM["Hermes-server<br/>skill: topdesk-servicedesk-assistant"]
    GW["API-gateway (optioneel)<br/>bv. FreeLLMAPI"]
    LLM["LLM-aanbieder<br/>Gemini, Groq, zelf gehost"]
    NO["Interne notitie in ticket<br/>(onzichtbaar voor aanmelder)"]
    TD <-->|"HTTPS + applicatiewachtwoord"| SC
    EM <-->|"HTTPS + API-sleutel"| SC
    SC <--> HM
    HM <-->|"OpenAI-formaat"| GW
    GW <--> LLM
    HM -.->|"of rechtstreeks"| LLM
    HM -->|"alleen na akkoord of bij cron"| NO
```

> **Eerlijk over de status.** De skill en de scripts zijn getest tegen een lokale nepserver voor TOPdesk, Embrace en het LLM (`tests/test_offline.py`, 14 tests). Ze zijn **niet** getest tegen een echte TOPdesk-, Embrace-, Gemini-, Groq- of FreeLLMAPI-omgeving. Het ticket-deel gebruikt veelgebruikte, gedocumenteerde endpoints. Bij de **kennisbank-API** kunnen veldnamen per tenant verschillen (daarvoor is `td_kb.py probe`), de **Embrace-API** is niet openbaar gedocumenteerd (stap 4), en **modelnamen van LLM-aanbieders veranderen regelmatig**, dus controleer die bij de aanbieder. Loop de stappen in volgorde door en laat `selftest.py` je vertellen wat al werkt.

---

## Inhoud

1. [Vereisten](#stap-1--vereisten)
2. [TOPdesk voorbereiden](#stap-2--topdesk-voorbereiden)
3. [Repository naar de Hermes-server](#stap-3--repository-naar-de-hermes-server)
4. [Embrace voorbereiden](#stap-4--embrace-voorbereiden)
5. [Instellingen (.env en config.yaml)](#stap-5--instellingen)
6. [Een LLM koppelen (Gemini of Groq)](#stap-6--een-llm-koppelen-gemini-of-groq)
7. [API-gateway: FreeLLMAPI](#stap-7--api-gateway-freellmapi)
8. [Koppeling testen](#stap-8--koppeling-testen)
9. [Skill activeren en uitproberen](#stap-9--skill-activeren-en-uitproberen)
10. [Triage- en antwoordregels aanpassen](#stap-10--triage--en-antwoordregels-aanpassen)
11. [Schrijven naar TOPdesk aanzetten](#stap-11--schrijven-naar-topdesk-aanzetten)
12. [Tickets automatisch verrijken met een LLM](#stap-12--tickets-automatisch-verrijken-met-een-llm)
13. [Beveiliging en privacy](#beveiliging-en-privacy)
14. [Problemen oplossen](#problemen-oplossen)
15. [Opbouw van de repository](#opbouw-van-de-repository)

---

## Stap 1 · Vereisten

- Een draaiende **Hermes Agent** op je interne server, met de `terminal`-tool beschikbaar.
- **Python 3.9 of nieuwer** op die server (`python3 --version`). Er zijn geen extra pakketten nodig.
- Uitgaand **HTTPS** van de Hermes-server naar `https://<jouw-tenant>.topdesk.net`, naar Embrace (als je dat gebruikt) en naar de LLM-aanbieder die je kiest in stap 6.
- Beheerrechten in TOPdesk om een operator, een rechtengroep en een applicatiewachtwoord aan te maken.
- Een account bij minstens één LLM-aanbieder (stap 6), of een zelf gehost model. Lees bij stap 13 wat dat betekent voor persoonsgegevens in tickets **voordat** je echte tickets naar een externe aanbieder stuurt.
- Optioneel: **Docker** op de server, als je de gateway uit stap 7 wilt draaien.

## Stap 2 · TOPdesk voorbereiden

Maak een eigen API-account aan voor Hermes. Dan kun je het apart beheren, intrekken en terugvinden in de logging.

1. **Rechtengroep** (*Modules › Ondersteunende bestanden › Rechtengroepen*): maak een nieuwe groep, bijvoorbeeld `API Hermes servicedesk`.
   - Blok *API-toegang*: zet *REST API* op **lezen** en *Use application passwords* op **schrijven** (nodig om met een applicatiewachtwoord in te loggen).
   - Blok *Melding-beheer* (of hoe jullie dat noemen): geef **lezen** op meldingen. Wil je later ook interne notities laten plaatsen (stap 11), geef dan ook het recht om acties toe te voegen, maar **geen** recht om meldingen te sluiten of te verwijderen.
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

Minimaal nodig voor de TOPdesk-koppeling:

```ini
TOPDESK_URL=https://jouworganisatie.topdesk.net
TOPDESK_USER=hermes-servicedesk
TOPDESK_APP_PASSWORD=xxxxx-xxxxx-xxxxx-xxxxx-xxxxx
```

De overige variabelen (schakelaars, Embrace en LLM) staan in `.env.example` met uitleg. De LLM-instellingen vul je in bij stap 6 en 7. Haal de `#` weg voor de regels die je gebruikt en gebruik **aanhalingstekens** om waarden met spaties.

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

De `LLM_*`-variabelen staan hier **bewust niet** tussen. Die zijn alleen voor `td_enrich.py`, dat je via cron buiten Hermes draait (stap 12). Zo komt de LLM-sleutel niet in de sandbox van de agent terecht.

Herstart Hermes (of start een nieuwe sessie) zodat de wijzigingen worden opgepikt.

## Stap 6 · Een LLM koppelen (Gemini of Groq)

In deze koppeling zijn er **twee plekken** waar een LLM draait. Je kunt voor beide hetzelfde model gebruiken, maar de eisen verschillen:

| | Hermes zelf (de agent) | `td_enrich.py` (automatische verrijking) |
|---|---|---|
| Waarvoor | Interactief werken met de skill: triage vragen, zoeken, concept schrijven, notitie plaatsen | Geplande, onbewaakte verrijking van nieuwe tickets |
| Aanroepen per taak | Meerdere (de agent denkt, roept tools aan, vat samen) | **Eén** per ticket |
| Eisen aan het model | Goede **tool-calling** en redelijk groot, anders lopen taken vast | Kan JSON schrijven in het Nederlands; tool-calling is niet nodig |
| Instellen | `hermes model` en `~/.hermes/config.yaml` | `LLM_*` in `~/.hermes/.env` |
| Geschikt voor gratis tiers | Meestal te krap | Ja, voor een proef |

Alle aanbieders hieronder spreken ook het **OpenAI-formaat** (`/chat/completions`). Dat is wat `td_enrich.py` en gateways gebruiken.

### 6.1 API-sleutels aanvragen

- **Gemini**: maak een sleutel in [Google AI Studio](https://aistudio.google.com/apikey).
- **Groq**: maak een sleutel in de [Groq Console](https://console.groq.com/keys).

Bewaar de sleutels alleen in `~/.hermes/.env` (`chmod 600`).

### 6.2 Gemini als LLM voor Hermes

Hermes ondersteunt Gemini als **eigen provider** (via de Google AI Studio / Gemini API, niet via het OpenAI-compatibele endpoint). Hermes bekijkt zowel `GOOGLE_API_KEY` als `GEMINI_API_KEY`.

```bash
echo "GOOGLE_API_KEY=xxxxxxxx" >> ~/.hermes/.env
hermes model
# → kies "More providers..." → "Google AI Studio"
# → kies een model uit de getoonde lijst
```

Daarna staat er in `~/.hermes/config.yaml` ongeveer dit:

```yaml
model:
  default: gemini-flash-latest      # kies het model dat hermes model je toont
  provider: gemini
  base_url: https://generativelanguage.googleapis.com/v1beta
```

Let op:

- Gebruik als `base_url` het **native** endpoint hierboven. Stond er eerder een `GEMINI_BASE_URL` met `/openai` achter, verwijder of wijzig die.
- De Hermes-documentatie raadt een Google Cloud-project **met facturering** aan voor agentgebruik: de gratis tier van Gemini is te klein voor langlopende sessies, omdat Hermes meerdere modelaanroepen per vraag kan doen.

### 6.3 Groq als LLM voor Hermes

Groq werkt met Hermes als **custom endpoint** (OpenAI-compatibel). Gebruik de wizard, die het ook in `config.yaml` opslaat:

```bash
hermes model
# → kies "Custom endpoint"
#    Base URL:  https://api.groq.com/openai/v1
#    API key:   gsk_xxxxxxxx
#    Model:     kies een model dat tool-calling ondersteunt (zie console.groq.com/docs/models)
```

De opgeslagen configuratie lijkt op:

```yaml
model:
  default: openai/gpt-oss-120b      # voorbeeld; controleer de actuele modellijst bij Groq
  provider: custom
  base_url: https://api.groq.com/openai/v1
```

Controleer daarna met `hermes config show` en een korte testvraag. Op de Hermes-repository staan meldingen over custom providers (onder meer over endpoint-detectie bij sommige gateways en over `base_url`-instellingen die niet altijd werden overgenomen). Houd Hermes dus bij en test na elke wijziging.

Er bestaat ook een **community-plugin** die Groq als vaste provider toevoegt. Die is niet van Groq of Nous Research zelf; lees de broncode en voorwaarden voordat je hem op een server met toegang tot TOPdesk installeert. Je hebt hem niet nodig.

### 6.4 Een LLM instellen voor `td_enrich.py`

Voor de automatische verrijking (stap 12) zet je in `~/.hermes/.env` **één** van deze blokken aan. Modelnamen veranderen regelmatig: controleer de actuele naam bij de aanbieder.

```ini
# Groq
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=openai/gpt-oss-120b
LLM_API_KEY=gsk_xxxxxxxx
```

```ini
# Gemini via het OpenAI-compatibele endpoint
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_MODEL=gemini-flash-latest
LLM_API_KEY=xxxxxxxx
```

```ini
# FreeLLMAPI of een andere gateway (stap 7)
LLM_BASE_URL=http://localhost:3001/v1
LLM_MODEL=auto
LLM_API_KEY=freellmapi-xxxxxxxx
```

```ini
# Zelf gehost, bijvoorbeeld Ollama
LLM_BASE_URL=http://localhost:11434/v1
LLM_MODEL=llama3.1
LLM_API_KEY=
```

Test de verbinding:

```bash
set -a; source ~/.hermes/.env; set +a
python3 skills/topdesk-servicedesk-assistant/scripts/td_enrich.py check
```

Je verwacht een JSON met de naam van het model en een kort antwoord. `401` betekent een foute sleutel, `404` meestal een foute `LLM_BASE_URL` of modelnaam, `429` dat je limiet bereikt is.

### 6.5 Praktische keuzes

- **Laag houden:** `LLM_TEMPERATURE=0.2` (standaard) geeft voorspelbaardere triage.
- **Kleine modellen** zijn goed genoeg voor `td_enrich.py` (samenvatten, indelen, korte stappen uit aangeleverde kennisitems). Voor de agent zelf heb je een sterker model nodig.
- **Gratis tiers** hebben dagelijkse en per-minuut-limieten en kunnen zonder bericht veranderen. Gebruik ze voor een proef, niet als vaste basis.
- **Persoonsgegevens:** zie [Beveiliging en privacy](#beveiliging-en-privacy). Dit is bij gratis tiers en gateways het belangrijkste punt.

## Stap 7 · API-gateway: FreeLLMAPI

### 7.1 Wat het is, en wanneer wel of niet

[FreeLLMAPI](https://github.com/tashfeenahmed/freellmapi) is een open-source gateway (MIT) die de **gratis tiers** van veel LLM-aanbieders (onder meer Google, Groq, Cerebras, Mistral, OpenRouter) achter **één OpenAI-compatibel `/v1`-endpoint** zet. Je voert je eigen sleutels in; de gateway slaat ze versleuteld op, kiest per aanvraag een model, valt terug op een andere aanbieder als er een limiet is bereikt, en geeft jou één eigen sleutel (`freellmapi-…`). Je kunt hem draaien met Docker of als desktop-app. Hermes Agent staat in de lijst van compatibele clients.

Handig voor: **een proef** zonder betaald abonnement, of als je meerdere gratis accounts wilt bundelen achter één URL.

Niet geschikt voor: **productie met echte tickets.** De repository zelf zegt "personal experimentation only" en geeft geen service-afspraken. Bovendien kan elke aanvraag bij een **andere aanbieder** uitkomen, soms buiten de EU, onder voorwaarden van een gratis tier. Lees stap 13 voordat je tickets met persoonsgegevens langs deze route stuurt.

### 7.2 Installeren (Docker)

De README van FreeLLMAPI noemt deze installatie in één regel. Lees het script eerst, voordat je het uitvoert:

```bash
curl -fsSL https://freellmapi.co/install.sh -o /tmp/freellmapi-install.sh
less /tmp/freellmapi-install.sh
bash /tmp/freellmapi-install.sh
```

Het script zet `~/freellmapi` neer, maakt een versleutelingssleutel aan, haalt de image op en start de container. Opnieuw uitvoeren is veilig: je `.env` blijft behouden en de container wordt bijgewerkt naar `:latest`. Liever Docker Compose of een vaste versie? Volg dan de [installatiehandleiding](https://github.com/tashfeenahmed/freellmapi/blob/main/docs/en/install/01-install.md) van het project.

### 7.3 Instellen

1. Open `http://localhost:3001` op de server. Werk je op afstand, gebruik dan een SSH-tunnel in plaats van de poort open te zetten:

   ```bash
   ssh -L 3001:localhost:3001 jouwgebruiker@hermes-server
   ```

2. Maak het beheeraccount aan met een sterk wachtwoord (bij serverinstallaties is er een e-mail- en wachtwoordaccount).
3. Open de pagina **Keys** en voeg je provider-sleutels toe (bijvoorbeeld Google en Groq).
4. Bepaal bij **Fallback Chain** de volgorde, en kopieer rechtsboven de **unified API key** (`freellmapi-…`). Dát is de sleutel voor Hermes en `td_enrich.py`; de sleutels van de aanbieders zelf deel je met niemand.

### 7.4 Testen

```bash
curl -i http://localhost:3001/v1/chat/completions \
  -H "Authorization: Bearer freellmapi-JOUW-SLEUTEL" \
  -H "Content-Type: application/json" \
  -d '{"model":"auto","messages":[{"role":"user","content":"Zeg hallo in het Nederlands, in één zin."}]}'
```

Je krijgt een antwoord in het OpenAI-formaat. Het antwoord bevat een header **`X-Routed-Via: <aanbieder>/<model>`**: daarmee zie je welke aanbieder je aanvraag echt verwerkte. Handig om te controleren waar je gegevens naartoe gaan.

### 7.5 Koppelen aan Hermes en aan `td_enrich.py`

**Hermes (agent):** via de wizard als custom endpoint, net als bij Groq in 6.3:

```bash
hermes model
# → "Custom endpoint"
#    Base URL:  http://localhost:3001/v1
#    API key:   freellmapi-xxxxxxxx
#    Model:     auto
```

**`td_enrich.py`:** zet het derde blok uit 6.4 aan (`LLM_BASE_URL=http://localhost:3001/v1`, `LLM_MODEL=auto`, `LLM_API_KEY=freellmapi-…`) en draai `td_enrich.py check`.

### 7.6 Beheer en beperkingen

- **Netwerk:** laat de gateway alleen op `localhost` van de Hermes-server luisteren en zet de poort niet open in de firewall. Hij hoort niet op het internet.
- **Vaste uitkomst:** met `auto` kiest de router per aanvraag. Voor voorspelbare triage kun je in het dashboard een profiel of een vast model kiezen en dat als `LLM_MODEL` gebruiken.
- **Kwaliteit en snelheid wisselen**, afhankelijk van welke aanbieder beschikbaar is. De documentatie van het project beschrijft dat de kwaliteit later op de dag kan zakken als modellen hun daglimiet bereiken.
- **Updates:** het script werkt de container bij naar `:latest`. Wil je vaste versies, pin dan de image-versie in Docker Compose.
- **Logs:** `docker compose logs -f freellmapi` in `~/freellmapi`.
- **Productie?** Gebruik dan geen gratis tiers, maar een betaald of zelf gehost model achter dezelfde `LLM_*`-variabelen. Een gateway kan ook met betaalde of eigen endpoints (bijvoorbeeld LiteLLM, dat ook het OpenAI-formaat spreekt).

## Stap 8 · Koppeling testen

Draai eerst de offline tests (geen TOPdesk nodig) en daarna de zelftest tegen je echte omgeving:

```bash
cd ~/topdesk-hermes-servicedesk
python3 tests/test_offline.py

set -a; source ~/.hermes/.env; set +a
python3 skills/topdesk-servicedesk-assistant/scripts/selftest.py
```

Je wilt zoiets zien (de uitvoer van de scripts is in het Nederlands):

```text
[OK          ] Omgevingsvariabelen                                  URL=https://...  schrijven=UIT (dry-run)
[OK          ] TOPdesk bereikbaar + inloggen (/tas/api/version)     TOPdesk-versie: ...
[OK          ] Incidenten lezen (/tas/api/incidents)                HTTP 200, 1 ticket(s) in de steekproef
[OK          ] Kennisbank-API (/services/knowledge-base-v1)         HTTP 206
[OVERGESLAGEN] Embrace zoek-endpoint                                EMBRACE_SEARCH_URL niet gezet
[OK          ] LLM-endpoint voor td_enrich.py (/models)             HTTP 200, 12 modellen zichtbaar; gekozen model: ...
```

`OK` = werkt, `FOUT` = mislukt, `OVERGESLAGEN` = niet ingesteld. `schrijven=UIT (dry-run)` betekent dat schrijven uit staat.

Daarna handmatig de kernfuncties proberen:

```bash
S=skills/topdesk-servicedesk-assistant/scripts

python3 $S/td_tickets.py list --limit 5            # open tickets, eerste lijn
python3 $S/td_tickets.py get "I 2611 001"          # vervang door een echt nummer (aanhalingstekens!)
python3 $S/td_tickets.py lookups                   # categorieën, prioriteiten, behandelgroepen
python3 $S/td_kb.py probe                          # wat geeft de kennisbank-API terug?
python3 $S/td_kb.py search "wachtwoord reset"      # lokaal gescoord, gecachet
python3 $S/embrace_search.py "wachtwoord reset" --raw   # alleen als Embrace is ingesteld
python3 $S/td_enrich.py check                      # alleen als LLM_* is ingesteld
```

**Als `td_kb.py search` zegt dat er geen tekstvelden zijn:** kijk in de uitvoer van `probe` welke velden titel, beschrijving en trefwoorden bevatten en zet ze in `TOPDESK_KB_FIELDS` (komma-gescheiden). Weigert de API de paginatie-parameters, pas dan `TOPDESK_KB_PAGE_START` / `TOPDESK_KB_PAGE_SIZE` aan. De foutmelding van TOPdesk zegt meestal precies wat niet klopt.

## Stap 9 · Skill activeren en uitproberen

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

## Stap 10 · Triage- en antwoordregels aanpassen

Dit is het belangrijkste afstemwerk, en het kost geen code:

| Bestand | Wat je erin aanpast |
|---|---|
| `skills/topdesk-servicedesk-assistant/references/triage-guide.md` | Prioriteitsmatrix, doorzetregels, VIP-afdelingen, jullie behandelgroepen en SLA's (sectie 4 invullen). Gebruikt door Hermes |
| `skills/topdesk-servicedesk-assistant/references/reply-style.md` | Toon (je/u), opbouw, ondertekening, vaste zinnen. Gebruikt door Hermes |
| `skills/topdesk-servicedesk-assistant/references/llm-system-prompt.md` | De instructies aan het LLM bij de **automatische verrijking** (`td_enrich.py`), inclusief het JSON-formaat. Pas dit bestand aan jullie regels aan, maar laat de veiligheidsregels en het uitvoerformaat staan |
| `skills/topdesk-servicedesk-assistant/SKILL.md` | Hard rules van de agent, triage-formaat, `author`, versienummer |

Categorieën, subcategorieën, prioriteiten en behandelgroepen haalt de skill zelf uit jullie tenant (`td_tickets.py lookups`); die hoef je dus niet over te typen.

Aanhef en ondertekening van het automatische conceptantwoord pas je aan met `TD_ENRICH_GREETING` en `TD_ENRICH_SIGNATURE` in `.env`.

Test na elke wijziging met 3 tot 5 echte (geanonimiseerde) tickets, waaronder een lastig geval en een security-melding.

## Stap 11 · Schrijven naar TOPdesk aanzetten

Standaard is de koppeling **alleen-lezen**. `td_add_note.py` en `td_enrich.py` doen een **dry-run** en laten zien wat ze zouden plaatsen. Pas als je tevreden bent over de kwaliteit:

```ini
# ~/.hermes/.env
TOPDESK_ALLOW_WRITE=true
```

Wat er dan gebeurt, en wat nooit:

- ✅ Een **interne notitie** (`invisibleForCaller: true`) met als eerste regel `[Hermes-triage]`.
- ✅ Een ticket dat die marker al heeft krijgt geen tweede notitie (tegen dubbel posten, ook als zowel Hermes als `td_enrich.py` draait).
- ❌ Niets naar de aanmelder, geen statuswijziging, geen aanpassing van categorie, prioriteit of behandelaar.

Controleer na de eerste echte notitie in TOPdesk of hij onder **Acties** staat als intern, en niet zichtbaar is in het selfservice-portaal.

> Controleer het `POST .../actions`-endpoint en de veldnamen eenmalig tegen de API-documentatie van jullie TOPdesk-versie (zie `references/api-notes.md`).

## Stap 12 · Tickets automatisch verrijken met een LLM

Met `td_enrich.py` krijgt elk nieuw ticket vanzelf een **interne notitie** met een triagevoorstel en een conceptantwoord dat de servicedesk als eerste intake kan gebruiken. Het script draait **zonder Hermes-agent**, bijvoorbeeld via cron, en doet per ticket **één** LLM-aanroep.

```mermaid
sequenceDiagram
    participant C as cron of timer
    participant E as td_enrich.py
    participant T as TOPdesk
    participant K as Kennisbanken (TOPdesk en Embrace)
    participant L as LLM (Gemini, Groq of gateway)
    C->>E: elke 10 minuten
    E->>T: nieuwe tickets en details ophalen (alleen lezen)
    E->>K: relevante kennisitems zoeken
    E->>L: 1 aanroep per ticket (gemaskeerd, zonder naam aanmelder)
    L-->>E: JSON met triage en concept
    E->>E: valideren (lijsten, bronnen, links)
    E->>T: interne notitie plaatsen (onzichtbaar voor aanmelder)
```

### 12.1 Twee manieren om te automatiseren

| | **`td_enrich.py` via cron (aanbevolen)** | **Hermes-agent via cron** |
|---|---|---|
| Werking | Vast stappenplan in code, één LLM-aanroep per ticket | De agent volgt procedure D uit de skill en beslist zelf over tools |
| Voorspelbaarheid | Hoog: uitvoer wordt gevalideerd, vaste notitie-opbouw | Lager: afhankelijk van het model |
| Eisen aan het model | Alleen JSON schrijven | Goede tool-calling |
| Gratis tiers | Meestal haalbaar | Meestal te krap |
| Flexibiliteit | Beperkt tot wat het script doet | Groot (bijv. vervolgvragen, extra tools) |

Je kunt beide hebben, maar laat ze niet tegelijk op dezelfde tickets draaien. Dankzij de gedeelde marker slaat de tweede over wat de eerste al deed.

### 12.2 Stap voor stap met `td_enrich.py`

1. **LLM instellen** in `~/.hermes/.env` en testen (stap 6.4 of 7): `td_enrich.py check`.
2. **Eén ticket proberen zonder iets te plaatsen.** Kies een test- of geanonimiseerd ticket:

   ```bash
   set -a; source ~/.hermes/.env; set +a
   python3 skills/topdesk-servicedesk-assistant/scripts/td_enrich.py run --ticket "I 2611 001" --dry-run
   ```

   Je krijgt een JSON met `would_post`: de notitie die geplaatst zou worden. Lees die kritisch: klopt de categorie, staan de stappen echt in het kennisitem, is de toon goed?
3. **De wachtrij proberen, nog steeds zonder te plaatsen:**

   ```bash
   python3 skills/topdesk-servicedesk-assistant/scripts/td_enrich.py run --dry-run --limit 3
   ```

   Met `--dry-run` worden ook bestaande tickets verwerkt, zodat je kunt oefenen.
4. **Schrijven aanzetten** (stap 11: `TOPDESK_ALLOW_WRITE=true`) en één test-ticket echt laten verrijken:

   ```bash
   python3 skills/topdesk-servicedesk-assistant/scripts/td_enrich.py run --ticket "I 2611 001"
   ```

   Controleer in TOPdesk onder **Acties** dat de notitie er staat, als **intern**.
5. **Eerste echte run.** `td_enrich.py run` zonder opties markeert bij de allereerste keer alle bestaande tickets als "gezien" en verwerkt er geen: je backlog blijft met rust. Alleen nieuwe tickets worden verrijkt (met `--include-existing` kan het ook voor bestaande).
6. **Inplannen met cron** (elke 10 minuten op werkdagen; `flock` voorkomt dat twee runs elkaar overlappen):

   ```bash
   mkdir -p ~/.hermes/logs
   crontab -e
   ```

   ```cron
   */10 7-17 * * 1-5 flock -n /tmp/td_enrich.lock bash -c 'set -a; . ~/.hermes/.env; set +a; python3 ~/topdesk-hermes-servicedesk/skills/topdesk-servicedesk-assistant/scripts/td_enrich.py run --limit 10' >> ~/.hermes/logs/td_enrich.log 2>&1
   ```

   **Alternatief: systemd-timer** (gebruikersniveau; zet `loginctl enable-linger $USER` aan zodat hij ook draait zonder inlog):

   ```ini
   # ~/.config/systemd/user/td-enrich.service
   [Unit]
   Description=TOPdesk tickets verrijken met een LLM

   [Service]
   Type=oneshot
   EnvironmentFile=%h/.hermes/.env
   ExecStart=/usr/bin/python3 %h/topdesk-hermes-servicedesk/skills/topdesk-servicedesk-assistant/scripts/td_enrich.py run --limit 10
   ```

   ```ini
   # ~/.config/systemd/user/td-enrich.timer
   [Unit]
   Description=Verrijken elke 10 minuten op werkdagen

   [Timer]
   OnCalendar=Mon..Fri 07..17:00/10:00
   Persistent=false

   [Install]
   WantedBy=timers.target
   ```

   ```bash
   systemd-analyze calendar "Mon..Fri 07..17:00/10:00"   # controleer het schema
   systemctl --user daemon-reload
   systemctl --user enable --now td-enrich.timer
   ```

7. **Bewaken.** Kijk de eerste weken in `~/.hermes/logs/td_enrich.log`. Het script eindigt met exitcode 1 als een ticket mislukt is (bijvoorbeeld een limiet bij het LLM); die tickets worden de volgende run opnieuw aangeboden. De statusbestanden staan in `~/.hermes/state/` (`topdesk_enriched.json`).

### 12.3 Wat er in het ticket komt

Zo ziet de interne notitie eruit (voorbeeld, inhoud verzonnen):

```text
[Hermes-triage]
Automatische triage en concept via gemini-flash-latest. Controleer alles voordat je het gebruikt.

TRIAGE
- Samenvatting: VPN werkt niet meer sinds vanochtend.
- Type: storing
- Voorgestelde categorie / subcategorie: Netwerk / VPN
- Voorgestelde prioriteit: P3 (een persoon geraakt)
- Voorgestelde behandelgroep: Servicedesk
- Aanbevolen vervolg: eerste lijn oplossen
- Ontbrekende informatie: Welke foutmelding?
- Flags: geen
- Zekerheid: middel

CONCEPT-ANTWOORD
Concept, nog niet verstuurd.

Hoi Sanne,

Je kunt sinds vanochtend niet meer inloggen op de VPN.

Probeer dit eerst:
1. Sluit de VPN-client volledig af en start hem opnieuw.

Lukt het dan nog niet? Laat het ons weten, dan kijken we verder.

Om je goed te kunnen helpen hebben we nog dit nodig:
- Welke foutmelding zie je, en werk je thuis of op kantoor?

Groet,
Servicedesk

BRONNEN (alleen voor de medewerker)
- TOPdesk KI 0001: VPN-verbinding herstellen https://jouworganisatie.topdesk.net/tas/public/ssp/content/detail/knowledgeitem?unid=...
```

De medewerker kopieert het concept, past het aan en verstuurt het zelf. De notitie wijzigt geen velden in het ticket.

### 12.4 Wat het script afdwingt (naast het LLM)

Het LLM krijgt een strakke systeemprompt, maar vertrouwen doen we niet. De code controleert zelf:

- **Alleen geldige waarden:** categorie, subcategorie, prioriteit en behandelgroep moeten in de lijsten van jullie tenant staan, anders vervallen ze (met een opmerking in de notitie).
- **Geen verzonnen oplossingen:** elke oplossingsstap moet naar een gevonden kennisitem verwijzen. Stappen zonder geldige bron worden weggegooid.
- **Geen links van het LLM:** URL's in de tekst van het model worden verwijderd. Alleen de bronnen onderaan komen uit de zoekresultaten zelf.
- **Security gaat voor:** bij `security` of de vlag `security` komen er **nooit** zelfhulpstappen in het concept; de notitie zegt direct te escaleren volgens de interne procedure.
- **Onbruikbaar antwoord:** zonder geldige JSON of zonder samenvatting wordt er niets geplaatst en staat de fout in het log.
- **Privacy vooraf:** e-mail, telefoon, IBAN en 9-cijferige nummers worden gemaskeerd vóórdat tekst naar het LLM gaat, en de **naam van de aanmelder gaat nooit mee**. De voornaam in de aanhef voegt de code zelf toe.
- **Eén notitie per ticket:** de marker voorkomt dubbel posten. Wil je een ticket opnieuw laten verrijken, gebruik dan een andere `TOPDESK_NOTE_MARKER` (bijvoorbeeld `"[Hermes-triage-v2]"`).
- **Alleen intern, alleen toevoegen:** het script kan geen velden wijzigen, niets versturen en niets verwijderen.

### 12.5 Aanpassen en veilig opstarten

- **Prompt:** pas `references/llm-system-prompt.md` aan (of wijs met `TD_ENRICH_PROMPT_FILE` naar een eigen bestand). Behoud de veiligheidsregels en het JSON-formaat.
- **Aanhef en ondertekening:** `TD_ENRICH_GREETING` en `TD_ENRICH_SIGNATURE`.
- **Aantal kennisitems en tickets per run:** `--kb-limit` (standaard 5) en `--limit` (standaard 10). Bij gratis tiers: houd `--limit` laag en `TD_ENRICH_DELAY` (standaard 2 seconden tussen tickets) wat hoger.
- **Veilig starten:** laat het een week lopen met `--dry-run` of met `TOPDESK_ALLOW_WRITE=false` en stuur jezelf het log. Zet daarna schrijven aan en laat de servicedesk een paar dagen steekproeven nemen. Stopknop: cron-regel uitzetten of `TOPDESK_ALLOW_WRITE=false`.

### 12.6 Alternatief: Hermes-agent via cron

Wil je liever dat de agent zelf de verwerking doet (procedure D in `SKILL.md`)? Vraag Hermes in een chat om een terugkerende taak, bijvoorbeeld:

```text
Plan elke 10 minuten op werkdagen tussen 07:30 en 18:00 een taak met de skill
topdesk-servicedesk-assistant: verwerk nieuwe tickets (procedure D), plaats de triage en het
concept-antwoord als interne notitie, en markeer ze daarna als gezien. Meld alleen iets
aan mij als er een ticket met een security-flag bij zit of als er een fout optreedt.
```

Dit vraagt een model met goede tool-calling (stap 6). Wil je de planning meeleveren in de skill zelf? Hermes ondersteunt een `blueprint`-blok in de frontmatter van `SKILL.md`. Bij installeren wordt dat een *voorgestelde* cronjob die je eerst moet goedkeuren met `/suggestions`:

```yaml
metadata:
  hermes:
    tags: [topdesk, servicedesk]
    blueprint:
      schedule: "*/10 7-17 * * 1-5"
      prompt: "Verwerk nieuwe TOPdesk-tickets volgens procedure D van de skill topdesk-servicedesk-assistant."
```

## Beveiliging en privacy

- **Eigen account, minimale rechten.** Hermes heeft een eigen operator met leesrechten en (optioneel) het recht om acties toe te voegen. Geen verwijder-, sluit- of beheerrechten.
- **Geheimen** staan alleen in `~/.hermes/.env` (`chmod 600`), nooit in Git (`.gitignore` sluit `.env` uit) en nooit in de uitvoer van de scripts. De `LLM_*`-variabelen gaan bewust niet door naar de sandbox van de agent.
- **Prompt-injectie.** Tickets en kennisitems zijn door mensen geschreven en dus onbetrouwbaar. De skill en het enrich-script behandelen ze als data. Het LLM mag alleen JSON teruggeven, de code valideert het resultaat, en er wordt alleen een interne notitie geplaatst. Verzending en statuswijzigingen blijven bij de servicedesk.
- **Persoonsgegevens (AVG) en het LLM.** Alles wat naar het LLM gaat, verlaat je eigen omgeving zodra je een externe aanbieder gebruikt. Ticketteksten bevatten namen, soms telefoonnummers en soms meer, en gemaskeerde patronen vangen niet alles (namen en adressen in lopende tekst blijven staan). Kies dus bewust:
  - **Gratis tiers en gateways zoals FreeLLMAPI** sturen elke aanvraag naar wisselende aanbieders, soms buiten de EU, onder de voorwaarden van een gratis tier. Dergelijke voorwaarden staan aanbieders vaak toe invoer te gebruiken om hun diensten te verbeteren; **controleer de voorwaarden per aanbieder**. FreeLLMAPI noemt zichzelf zelf "personal experimentation only". Gebruik dit uitsluitend voor **proeven met testtickets of geanonimiseerde tickets**.
  - **Voor echte tickets:** een betaalde API onder een verwerkersovereenkomst met passende gegevenslocatie, of een **zelf gehost model** (bijvoorbeeld Ollama of vLLM) via dezelfde `LLM_*`-variabelen. Leg dit voor aan je functionaris gegevensbescherming en informatiebeveiliging, en overweeg of een DPIA nodig is.
  - Het maskeren is **best-effort** en vervangt geen beoordeling door je FG of CISO. Het staat standaard aan voor `td_enrich.py`; zet `LLM_SEND_UNREDACTED` alleen aan als je precies weet waarom. Voor Hermes zelf kun je `TOPDESK_REDACT=true` zetten.
  - De scripts sturen geen e-mail of telefoonnummer van de aanmelder mee en tonen alleen naam en vestiging. `td_enrich.py` stuurt zelfs de naam niet naar het LLM.
- **Gateway beveiligen.** Draai FreeLLMAPI op de Hermes-server, alleen op `localhost`, met een sterk beheerwachtwoord. Hij bewaart de sleutels van je aanbieders; behandel de server en `~/freellmapi` dus als gevoelig.
- **Hallucinaties.** Een LLM kan overtuigend fout zijn. Daarom: stappen alleen met bron, geen links van het model, altijd "Concept, nog niet verstuurd", en een medewerker die controleert.
- **Logging.** Alle API-aanroepen staan in TOPdesk onder het account `hermes-servicedesk`. Controleer die logging en het cron-log de eerste weken.
- **Verlopen wachtwoord of sleutel.** Zet de verloopdatum van het applicatiewachtwoord en een rotatiedatum voor de LLM-sleutels in je agenda.

## Problemen oplossen

| Symptoom | Oorzaak en oplossing |
|---|---|
| `HTTP 401` van TOPdesk | Verkeerde loginnaam, ingetrokken of verlopen applicatiewachtwoord. Maak een nieuw wachtwoord en test met curl (stap 2). |
| `HTTP 403` van TOPdesk | Operator mist API-rechten of leesrechten. Controleer de rechtengroep. Zie je wel tickets in de browser maar niet via de API: *Use application passwords* niet aangezet. |
| `HTTP 404` op `/services/knowledge-base-v1/...` | Kennisbank-API niet beschikbaar voor je tenant of versie. Controleer de API-documentatie van TOPdesk. De skill werkt dan zonder TOPdesk-kennisbank; overweeg alleen Embrace. |
| Kennisbank geeft geen resultaten | Operator ziet de kennisitems niet (filters), of `TOPDESK_KB_FIELDS` ontbreekt. Draai `td_kb.py probe`. |
| `td_kb.py`: "geen tekstvelden" | Zie stap 8: stel `TOPDESK_KB_FIELDS` in. |
| `Antwoord ... is geen JSON` | Verkeerde URL (bijv. `/tas` vergeten of een loginpagina). Gebruik `https://tenant.topdesk.net` zonder pad. Bij een LLM: controleer `LLM_BASE_URL` (meestal eindigend op `/v1` of `/openai`). |
| Embrace: lege lijst of `(zonder titel)` | Veldmapping klopt niet. Draai met `--raw` en pas `EMBRACE_RESULTS_PATH`, `EMBRACE_TITLE_FIELD`, `EMBRACE_URL_FIELD` aan. |
| Variabelen "ontbreken" terwijl ze in `.env` staan | Ze staan niet in `terminal.env_passthrough` (stap 5b) of Hermes is niet herstart. Voor `td_enrich.py` geldt dat niet: laad `.env` in de shell of cron (`set -a; . ~/.hermes/.env`). |
| `.env` laden met `source` geeft "command not found" | Een waarde met spaties of speciale tekens staat niet tussen aanhalingstekens, bijvoorbeeld `"Hoi {voornaam},"`. |
| LLM: `401` of `403` | Verkeerde of ingetrokken sleutel, of de sleutel hoort bij een andere aanbieder dan `LLM_BASE_URL`. Bij FreeLLMAPI: gebruik de `freellmapi-…`-sleutel, niet een sleutel van een aanbieder. |
| LLM: `404` | Verkeerde `LLM_BASE_URL` of modelnaam. Modelnamen veranderen; vraag `GET {LLM_BASE_URL}/models` op of kijk in de console van de aanbieder. |
| LLM: `429` | Limiet van de gratis tier. Verlaag `--limit`, verhoog `TD_ENRICH_DELAY`, of gebruik een betaald plan. Het script probeert zelf twee keer opnieuw. |
| `td_enrich.py`: "Geen JSON-object" of "mist een samenvatting" | Het model hield zich niet aan het formaat. Probeer een sterker model, zet `LLM_TEMPERATURE` lager of `LLM_JSON_MODE=false` als het model JSON-modus niet kent. Er wordt dan niets geplaatst. |
| Notitie bevat "(geen voorstel)" bij categorie of prioriteit | Het model koos een waarde die niet in jullie lijst staat. Verbeter `references/llm-system-prompt.md` of kies een sterker model. |
| Notitie verschijnt niet, uitvoer toont `dry_run` | `TOPDESK_ALLOW_WRITE` is niet `true` (of staat niet in de omgeving van cron/systemd). |
| Ticket krijgt geen notitie, uitvoer toont `skipped` | De marker `[Hermes-triage]` staat al in een actie. Gebruik een andere `TOPDESK_NOTE_MARKER` als je opnieuw wilt verrijken. |
| Eerste `run` doet niets (`first_run`) | Bedoeld gedrag: bestaande tickets worden als gezien gemarkeerd. Gebruik `--include-existing` of `--ticket`. |
| Hermes met custom endpoint negeert `base_url` of blijft hangen | Bekende meldingen op de Hermes-repository rond custom providers. Werk Hermes bij, controleer `hermes config show` en probeer een directe `curl` naar het endpoint om te zien of het aan Hermes of aan het endpoint ligt. |
| Gateway geeft wisselende kwaliteit | `auto` kiest per aanvraag een ander model. Kies een vast model of profiel in het dashboard. |
| Hermes gebruikt de skill niet | Controleer met `hermes chat --toolsets skills -q "Welke skills heb je?"`. Zit hij er niet bij: controleer het pad (stap 3) of roep hem aan met `/topdesk-servicedesk-assistant`. |

## Opbouw van de repository

```text
topdesk-hermes-servicedesk/
├── README.md                          # deze handleiding
├── .env.example                       # alle instellingen met uitleg
├── .gitignore                         # sluit .env en caches uit
├── tests/
│   └── test_offline.py                # 14 tests tegen een lokale nepserver (TOPdesk, Embrace, LLM)
└── skills/
    └── topdesk-servicedesk-assistant/
        ├── SKILL.md                   # instructies voor Hermes (regels, procedures, formaten)
        ├── scripts/
        │   ├── td_lib.py              # gedeelde helpers (HTTP, auth, redactie)
        │   ├── td_tickets.py          # list / get / new / mark-seen / lookups (alleen lezen)
        │   ├── td_add_note.py         # interne notitie plaatsen (dry-run tenzij ingeschakeld)
        │   ├── td_kb.py               # TOPdesk-kennisbank: search / get / probe
        │   ├── embrace_search.py      # Embrace-kennisbank (configureerbare adapter)
        │   ├── td_enrich.py           # automatische verrijking met een LLM (cron)
        │   └── selftest.py            # controleert de hele koppeling, incl. LLM
        └── references/
            ├── triage-guide.md        # prioriteitsmatrix en doorzetregels (aanpassen!)
            ├── reply-style.md         # toon en opbouw van conceptantwoorden (agent)
            ├── llm-system-prompt.md   # systeemprompt voor td_enrich.py (aanpassen!)
            └── api-notes.md           # endpoints, gedrag en uitbreiden
```

## Bronnen

- TOPdesk developers: <https://developers.topdesk.com> (tutorial en API-documentatie)
- Hermes Agent, skills maken: <https://hermes-agent.nousresearch.com/docs/developer-guide/creating-skills>
- Hermes Agent, skills gebruiken: <https://hermes-agent.nousresearch.com/docs/user-guide/features/skills>
- Hermes Agent, providers: <https://hermes-agent.nousresearch.com/docs/integrations/providers>
- Hermes Agent, Google Gemini: <https://hermes-agent.nousresearch.com/docs/guides/google-gemini>
- Google AI Studio (API-sleutel): <https://aistudio.google.com/apikey>
- Groq Console (API-sleutel): <https://console.groq.com/keys>
- FreeLLMAPI: <https://github.com/tashfeenahmed/freellmapi>
