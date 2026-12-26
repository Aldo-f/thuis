# Upload- en seeding-flow (thuis-v4)

Eigenaar: thuis-v4 (v4/main). Torrentsite: https://torrent.aldof.duckdns.org/

## Doel

Elke gedownloadde aflevering (of seizoensset) gaat automatisch naar qBittorrent
met category en tag, wordt geverifieerd op zichtbaarheid/seeding, en seizoenspacks
worden ook naar ext.to en Tribler gestuurd. Elke code- of configwijziging loopt via
een pull request.

## Stroom per bestand

1. Trigger
   - Download klaar (plugin postprocess) of handmatig.
   - Vereist: bestand bestaat, category/tag uit config of CLI.

2. Torrent bouwen
   - Piece 256 KiB, v1-only, comment met TMDB, source "thuis".
   - .torrent-bestanden overslaan, hash_root = map van het eerste bestand.
   - Controle: .torrent bestaat en bevat meer dan 0 bestanden.

3. qBittorrent
   - Via API toevoegen op torrent.aldof.duckdns.org met category (bv. Media/Tv)
     en tag Thuis.
   - Controle: /api/v2/torrents/info toont torrent met hash + state.

4. Seeding
   - Torrent op seeding of 100 procent (of uploading tot voltooid).
   - Log hash + torrent-ID. Controle: zichtbaar in de UI.

5. Seizoenspack
   - Alleen als het aantal episodes bekend en compleet is; anders overslaan
     (zoals Postbus X S1989).
   - Upload naar ext.to met login + submit. Controle: resultaat in log;
     mislukte login is alleen een warning.

6. Tribler
   - .torrent doorgeven met safe_seeding en 3 hops voor anoniem seeden.
   - Controle: API antwoord "added".

7. Afronding
   - Een logblok per bestand: hash, qBittorrent-ID, ext.to-status, Tribler-status.
   - Duplicaat voorkomen via hash-check vóór toevoegen.

## Pull-request-gat

- Elke wijziging in uploader, clients, tests of config: branch vanaf v4/main,
  commit, push, PR naar v4/main, CI (ruff/mypy/pytest), review, merge.
- Direct pushen naar v4/main valt buiten deze flow.
- Credentials alleen in config.local.yaml of .env; geen geheimen in een PR.
- Dit planbestand zelf gaat ook via een PR.

## Foutafhandeling

- qBittorrent niet bereikbaar: failures niet cachen, volgende run opnieuw proberen.
- ext.to login mislukt: seizoenspack niet geüpload, rest blijft door.
- TMDB ontbreekt of expected is 0: seizoenspack overslaan.
- Dubbel upload voorkomen: hash-check vóór toevoegen.

## Verificatie

- py_compile en pytest op gewijzigde modules.
- Rapporteer resultaat plus hash en torrent-ID in de log.
