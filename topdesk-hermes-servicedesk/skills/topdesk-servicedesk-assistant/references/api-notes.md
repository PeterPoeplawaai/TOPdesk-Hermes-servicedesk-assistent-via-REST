# API-notities

Leesvoer voor als iets niet werkt of je het script wilt uitbreiden. De officiële documentatie staat op
<https://developers.topdesk.com>. Controleer eigen aanpassingen altijd tegen de API-documentatie van jullie TOPdesk-versie.

## Authenticatie

HTTP Basic: `loginnaam-van-operator` + `applicatiewachtwoord` (geen gewoon wachtwoord).
Het account heeft nodig: leesrechten op incidenten (en kennisitems), en API-toegang
(lezen: *API-toegang > REST API*, schrijven: *Use application passwords*). Wil je de notitiefunctie
gebruiken, geef dan alleen dat account het recht om acties toe te voegen.

## Endpoints die de scripts gebruiken

| Doel | Methode en pad | Bron van zekerheid |
|---|---|---|
| Versie / verbindingstest | `GET /tas/api/version` | TOPdesk-documentatie; script valt bij fout netjes om |
| Tickets lijst | `GET /tas/api/incidents?status=firstLine&completed=false&page_size=N` | tutorial op developers.topdesk.com |
| Ticket op nummer | `GET /tas/api/incidents/number/{nummer}` (spaties als %20) | gangbaar in openbare client-libraries |
| Ticket op id | `GET /tas/api/incidents/id/{uuid}` | idem |
| Acties van een ticket | `GET /tas/api/incidents/id/{uuid}/actions` | idem |
| Interne notitie plaatsen | `POST /tas/api/incidents/id/{uuid}/actions` met `{"memoText": "...", "invisibleForCaller": true}` | **controleer in jullie API-documentatie** |
| Lookups | `GET /tas/api/incidents/{categories,subcategories,call_types,impacts,urgencies,priorities,statuses}` en `/tas/api/operatorgroups` | idem |
| Kennisitems | `GET /services/knowledge-base-v1/knowledgeItems` en `.../{id}` | openbare projecten gebruiken dit pad; **veldnamen en paginatie-parameters controleren met `td_kb.py probe`** |

## Gedrag om rekening mee te houden

- `206 Partial Content` betekent: er zijn meer resultaten dan in dit antwoord; `204` betekent: leeg.
- Lijsten pagineren met `page_size`/`start` (tas-API) of `pageSize`/`pageStart` (services-API). De namen zijn bij de kennisbank overschrijfbaar met `TOPDESK_KB_PAGE_START` en `TOPDESK_KB_PAGE_SIZE`.
- De Knowledge Base API kan niet filteren op titel/beschrijving/trefwoorden; `td_kb.py` filtert daarom lokaal en cachet de lijst (standaard 5 minuten).
- Filteren op andere velden kan met FIQL in `query`, bv. `operatorGroup.name==Servicedesk`. `;` is EN, `,` is OF.
- Foutmeldingen van TOPdesk bevatten vaak precies welke parameter of welk veld niet klopt. De scripts tonen die tekst.

## Uitbreiden

- Categorie/prioriteit echt aanpassen: `PATCH /tas/api/incidents/id/{uuid}`. Bewust niet ingebouwd; voeg dit alleen toe met een eigen schakelaar en menselijke goedkeuring.
- Tickets aanmaken: `POST /tas/api/incidents` met `callerLookup`, `briefDescription`, `request`.

## LLM-endpoint (alleen voor `td_enrich.py`)

`td_enrich.py` gebruikt het OpenAI-formaat: `POST {LLM_BASE_URL}/chat/completions` met `Authorization: Bearer <LLM_API_KEY>`
en `GET {LLM_BASE_URL}/models` voor de verbindingstest. Dat formaat bieden Groq, Gemini (via het OpenAI-compatibele endpoint),
FreeLLMAPI, Ollama, vLLM en LiteLLM. Het script probeert `response_format: {"type": "json_object"}` en valt bij HTTP 400
automatisch terug op een gewone aanroep. Bij 429 en 5xx probeert het twee keer opnieuw met oplopende wachttijd.
