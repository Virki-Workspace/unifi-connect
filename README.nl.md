# UniFi Connect-tools (onofficieel)

*[English](README.md) · Nederlands · [Español](README.es.md)*

[![Open in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Virki-Workspace&repository=unifi-connect&category=integration)

Open-source tools voor **narrowcasting op [UniFi Connect](https://ui.com/connect)**-schermen zoals de Display Cast Pro:
API-notities, een Python-client, een MCP-server voor AI-assistenten en een Home Assistant-integratie.

> **Onofficieel.** Niet gelieerd aan, goedgekeurd of ondersteund door Ubiquiti Inc. UniFi, UniFi Connect en Display Cast
> zijn merken van Ubiquiti Inc. Er zit geen code van Ubiquiti in; het icoon en logo van de integratie tonen het UniFi
> Connect-merk alleen om het product aan te duiden. De Connect-API is niet gedocumenteerd
> en kan bij elke update veranderen. Gebruik op eigen risico, zonder garantie. Lees **DISCLAIMER.md**.

## Wat het doet

- **Home Assistant:** per scherm online/offline, scherm aan of uit, een playlist of layout kiezen, wat er nu draait (naam
  en beeld), volume, herstarten, aanwijzen, website herladen; acties voor elke andere schermactie en om een
  Connect-automatisering te starten. Een planning per scherm (kalender), groepen, en dia's die je kunt openen.
  **Bewerken vanuit Home Assistant:** dia-tijden, volgorde, geluid, dia's toevoegen en weghalen, afspeellijsten
  maken en kopiëren, media uploaden en beheren, mappen, en automatiseringen aanpassen (tijd, dagen, wat ze tonen).
  Met een bewerkkaart voor het dashboard. Een voorbeelddashboard met een tegel per scherm.
- **MCP-server:** alles lezen; schermen, groepen, mappen, media, playlists, layouts, lettertypen en automatiseringen
  wijzigen, altijd eerst met een voorbeeld en pas na een expliciet ja.
- **Ons onderzoek:** hoe we de API hebben gevonden, alle endpoints, alle schermacties met hun argumenten, wat we
  leerden, en advies voor wie zelf een MCP-koppeling bouwt ([DEVELOPERS.md](DEVELOPERS.md), Engels). Kort overzicht:
  [docs/API.md](docs/API.md).

## Installeren in Home Assistant

[![Open in the Marketplace](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=Virki-Workspace&repository=unifi-connect&category=integration) [![Open in HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Virki-Workspace&repository=unifi-connect&category=integration)

De eerste knop opent deze repository in de Marketplace van je eigen Home Assistant (2026.11 en nieuwer); de tweede doet hetzelfde in HACS bij oudere versies. Beide gaan via my.home-assistant.io. Of met de hand:

1. Open **HACS** (of **Marketplace**) › menu **⋮** › **Custom repositories**.
2. Plak `https://github.com/Virki-Workspace/unifi-connect`, kies **Integration**, en klik **Add**.
3. Zoek **UniFi Connect Signage**, download de nieuwste versie en herstart Home Assistant.
4. *Instellingen › Apparaten & diensten › Integratie toevoegen* › **UniFi Connect Signage**: vul het adres van de console
   in en een lokaal UniFi OS-account met alleen rechten op Connect. **Laat *Certificaat van de console controleren*
   uit**: consoles hebben een eigen certificaat, en met deze optie aan lukt de verbinding niet.

**Updaten:** elke nieuwe release op GitHub verschijnt vanzelf in Home Assistant onder *Instellingen › Updates*. Klik
*Installeren* en herstart Home Assistant. Meer uitleg (in het Engels): [docs/home-assistant.md](docs/home-assistant.md).

## MCP-server

Zie [mcp-server/README.md](mcp-server/README.md) (Engels).

## Met dank aan

iamslan, danielsza en renssies (Home Assistant-integraties) en sirkirby (UniFi MCP). Zie [CREDITS.md](CREDITS.md).

[MIT](LICENSE), © 2026 Virki.
