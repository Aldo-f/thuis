# Upload- en seeding-flow (thuis-v4)

Eigenaar: thuis-v4 (v4/main). Torrentsite: https://torrent.aldof.duckdns.org/

## Doel

Met `--auto-upload` (en een ingeschakelde `torrent_uploader`-plugin met geldige
qBittorrent-config/credentials) gaat elke gedownloade aflevering (of seizoensset)
naar qBittorrent met category en tag. Seizoenspacks kunnen ook naar ext.to en
Tribler worden gestuurd. Elke code- of configwijziging loopt via een pull request.

## Stroom per bestand

1. Trigger
   - Download klaar (plugin postprocess) of handmatig.
   - Vereist: bestand bestaat, category/tag uit config of CLI.

2. Torrent bouwen
   - Piece 256 KiB (configurabel via `piece_size` in plugin config), source
     "thuis". TMDB-commentaar is optioneel (alleen met geldige TMDB-config/data).
   - Seizoenspack: v1-only multi-file torrent, standaard piece 2 MiB (2 * 1024 * 1024)
     voor betere efficiëntie bij grote packs; overdrukt door `piece_size` in de
     plugin-config. `.torrent`-bestanden worden overgeslagen; alle invoerbestanden
     moeten in dezelfde seizoensmap staan.
   - Aflevering: `.torrent` wordt gemaakt voor het bronbestand; bestaand
     niet-leeg `.torrent` op hetzelfde pad wordt hergebruikt (geen re-hash).
   - Seizoenspack: v1-only multi-file torrent. `.torrent`-bestanden worden
     overgeslagen; alle invoerbestanden moeten in dezelfde seizoensmap staan.
     `hash_root` = oudermap van die seizoensmap; interne paden zijn
     `<interne-mapnaam>/<bestand>` (hashing gebeurt tegen de echte bestanden).
   - Controle: `.torrent` bestaat en bevat meer dan 0 bestanden.

3. qBittorrent
   - Via API toevoegen op torrent.aldof.duckdns.org met category (bv. Media/Tv)
     en tag Thuis.
   - Controle: API-add moet slagen (HTTP 200/`Ok.`; HTTP 409 Conflict = al
     aanwezig). Optioneel: verifieer daarna handmatig via
     `/api/v2/torrents/info` op hash + state.

4. Seeding
   - Verwacht eindresultaat: torrent zichtbaar in qBittorrent en seeding of
     100%/uploading tot voltooid.
   - Controle (handmatig/UI of `/api/v2/torrents/info`): hash, state en zichtbaarheid.

5. Seizoenspack
   - Alleen maken/uploaden als de season-detectie het seizoen compleet acht.
     Bij ontbrekende/ongeldige TMDB-episodecount valt de detector terug op het
     hoogste lokaal gevonden afleveringsnummer; bij geen lokale episodes wordt
     overgeslagen.
   - CLI-override: `--force-season-pack` forceert een seizoenspack ook bij een
     onvolledig seizoen (gebruik met voorzichtigheid; logt een waarschuwing met
     de ontbrekende afleveringen).
   - Upload naar ext.to met login + submit. Controle: resultaat in log;
     mislukte login is alleen een warning.

6. Tribler
   - `.torrent` doorgeven met `safe_seeding` en `anon_hops` (default 3) voor
     anoniem seeden.
   - Controle: Tribler retourneert HTTP 200 of 201 (de client valideert de
     responsebody niet).

7. Afronding
   - Log minimaal het resultaat per stap (torrent-pad/naam, qBittorrent
     add-resultaat, ext.to/Tribler resultaat waar van toepassing). Hash/ID zijn
     niet automatisch als gestructureerd blok gelogd; verifieer die indien nodig
     via qBittorrent.
   - Duplicaatgedrag: bestaand `.torrent` op hetzelfde pad wordt hergebruikt;
     qBittorrent geeft 409 Conflict als de torrent al bestaat. Er is geen
     expliciete pre-add hash-lookup in deze flow.

## Pull-request-gat

- Elke wijziging in uploader, clients, tests of config: branch vanaf v4/main,
  commit, push, PR naar v4/main, CI (ruff/mypy/pytest), review, merge.
- Direct pushen naar v4/main valt buiten deze flow.
- Credentials alleen in `config.local.yaml` of via environment variables
  (bijv. shell/CI secrets). Alleen qBittorrent-credentials (`host`,
  `username`, `password`, `api_key`) worden via environment variables gelezen;
  ext.to- en Tribler-credentials alleen via `config.local.yaml`. Geen geheimen
  in een PR.
- Dit planbestand zelf gaat ook via een PR.

## Foutafhandeling

- qBittorrent add faalt / niet bereikbaar: de run logt de fout; geen expliciete
  failure-cache in deze flow, dus een volgende run probeert opnieuw.
- ext.to login mislukt: seizoenspack niet geüpload, rest blijft door.
- TMDB ontbreekt of expected is 0: detector valt terug op hoogste lokaal
  gevonden afleveringsnummer; bij geen lokale episodes wordt het seizoenspack
  overgeslagen.
- Duplicaatgedrag: bestaand `.torrent` op hetzelfde pad wordt hergebruikt;
  qBittorrent 409 Conflict wordt als “al aanwezig” behandeld. Er is geen
  expliciete pre-add hash-lookup.

## Verificatie

- py_compile en pytest op gewijzigde modules.
- Rapporteer resultaat plus hash en torrent-ID in de log.
