# Triage-gids

Pas dit bestand aan jullie eigen werkwijze aan. De agent leest het bij elke triage.
Gebruik voor categorie, subcategorie, prioriteit en behandelgroep altijd de namen uit
`td_tickets.py lookups`; de voorbeelden hieronder zijn generiek.

## 1. Type bepalen

| Type | Herkenning |
|---|---|
| Storing | Iets werkte en werkt nu niet meer ("kan niet meer inloggen", "foutmelding") |
| Vraag | Iemand wil weten hoe iets werkt |
| Verzoek | Iets nieuws of extra (account, toegang, apparaat, software) |
| Wijziging | Aanpassing in de infrastructuur of een applicatie; meestal naar het wijzigingsproces |
| Security | Phishing, malware, gehackt account, verloren/gestolen apparaat, mogelijk datalek |
| Onduidelijk | Te weinig informatie om te bepalen: vraag door |

## 2. Prioriteit (impact x urgentie)

Impact: hoeveel mensen of welk proces raakt het?
- Hoog: hele organisatie of een kritiek proces (bv. burgerzaken, betalingen, telefonie, e-mail)
- Middel: een afdeling of team
- Laag: een persoon

Urgentie: hoe snel moet het opgelost zijn?
- Hoog: werk ligt volledig stil, geen omweg
- Middel: werk is gehinderd, er is een omweg
- Laag: geen directe hinder

| Impact \ Urgentie | Hoog | Middel | Laag |
|---|---|---|---|
| Hoog | P1 | P2 | P3 |
| Middel | P2 | P3 | P4 |
| Laag | P3 | P4 | P4 |

Vertaal P1 t/m P4 naar de prioriteitsnamen van jullie tenant (`lookups priorities`).
Wijkt de aanmelder af (hij of zij noemt iets "urgent")? Noteer de afwijking en onderbouw je voorstel.

## 3. Doorzetten of zelf oplossen

- **Eerste lijn lost op** als er een kennisitem met bruikbare stappen is en geen security-flag.
- **Meer info vragen** als type of impact onduidelijk is. Noem precies welke 1 tot 3 vragen.
- **Doorzetten** naar de behandelgroep die bij de subcategorie hoort. Noem de reden.
- **Dubbel**: noem het nummer van het oorspronkelijke ticket als je het ziet in de lijst.
- **Security-flag**: altijd direct escaleren volgens de interne procedure, geen zelfhulpstappen.

## 4. Eigen regels van jullie organisatie (invullen)

- Behandelgroepen en wie waarvoor gaat: `<invullen>`
- VIP's of kritieke afdelingen met voorrang: `<invullen>`
- Vaste uitzonderingen (bv. altijd naar functioneel beheer): `<invullen>`
- SLA-afspraken die in de triage genoemd moeten worden: `<invullen>`
