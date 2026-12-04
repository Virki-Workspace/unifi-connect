# UniFi Connect-tools (onofficieel)

*[English](README.md) · Nederlands · [Español](README.es.md)*

Open-source tools voor **narrowcasting op [UniFi Connect](https://ui.com/connect)**-schermen zoals de Display Cast Pro:
API-notities, een Python-client, een MCP-server voor AI-assistenten en een Home Assistant-integratie.

> **Onofficieel.** Niet gelieerd aan, goedgekeurd of ondersteund door Ubiquiti Inc. UniFi, UniFi Connect en Display Cast
> zijn merken van Ubiquiti Inc. Er zit geen code of beeldmateriaal van Ubiquiti in. De Connect-API is niet gedocumenteerd
> en kan bij elke update veranderen. Gebruik op eigen risico, zonder garantie. Lees **DISCLAIMER.md**.

## Wat het doet

- **Home Assistant:** per scherm online/offline, scherm aan of uit, een playlist of layout kiezen, wat er nu draait (naam
  en beeld), volume, herstarten, aanwijzen, website herladen; acties voor elke andere schermactie en om een
  Connect-automatisering te starten. Een voorbeelddashboard met een tegel per scherm.
- **MCP-server:** alles lezen; schermen, groepen, mappen, media, playlists, layouts, lettertypen en automatiseringen
  wijzigen, altijd eerst met een voorbeeld en pas na een expliciet ja.
- **API-notities:** wat bekend is, wat getest is en de valkuilen ([docs/API.md](docs/API.md)).

## Installeren in Home Assistant

1. Open **HACS** (of **Marketplace**) › menu **⋮** › **Custom repositories**.
2. Plak `https://github.com/Virki-Workspace/unifi-connect`, kies **Integration**, en klik **Add**.
3. Zoek **UniFi Connect Signage**, download de nieuwste versie en herstart Home Assistant.
4. *Instellingen › Apparaten & diensten › Integratie toevoegen* › **UniFi Connect Signage**: vul het adres van de console
   in en een lokaal UniFi OS-account met alleen rechten op Connect.

Nieuwe versies verschijnen vanzelf als update in HACS. Meer uitleg (in het Engels): [docs/home-assistant.md](docs/home-assistant.md).

## MCP-server

Zie [mcp-server/README.md](mcp-server/README.md) (Engels).

## Met dank aan

iamslan, danielsza en renssies (Home Assistant-integraties) en sirkirby (UniFi MCP). Zie [CREDITS.md](CREDITS.md).

[MIT](LICENSE), © 2026 Virki.
