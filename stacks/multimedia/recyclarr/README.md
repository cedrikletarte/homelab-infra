# Recyclarr

Syncs the custom formats and their scores to Radarr and Sonarr, once a day (00:00). The whole ranking of releases lives in this folder instead of the Radarr/Sonarr databases:

- `recyclarr.yml`: which custom formats are synced and their score in each quality profile
- `custom-formats/`: homemade custom formats (MULTI, HDR10, x265), one JSON file per format
- `settings.yml`: declares `custom-formats/` as a source next to TRaSH Guides

The other custom formats (DV without HDR fallback, BR-DISK, LQ, ...) come from [TRaSH Guides](https://trash-guides.info) and follow their updates.

## How the ranking works

- The quality profiles (`HD-1080p`, `Ultra-HD`) are referenced by name only: their qualities, cutoff and upgrade settings are still set in the Radarr/Sonarr UI, and Recyclarr leaves them alone. Only their minimum custom format score (5000) is set here.
- French audio is required. The profiles' minimum score is 5000, and only `MULTI FR+EN` (French and English audio detected, +5000) reaches it. A release without French is never grabbed, whatever its quality.
- Among the releases that pass, the quality always wins. The custom format score only decides between releases of the same quality: `MULTI KEYWORDS` +1000, x265 +100, HDR10 +50.
- `MULTI KEYWORDS` matches the title only and cannot pass the minimum on its own: on public trackers, "Multi" often means English + Hindi.
- At grab time, the languages come from the release title. A title that only says "Multi" is read with each indexer's "Multi Languages" setting (Radarr/Sonarr UI, Settings > Indexers). If that setting includes French on a tracker where "Multi" means something else, a release without French can still pass. The languages of the imported file are checked again, but the download is already done.
- A score of -10000 rejects the release (below the minimum of 5000 even with every bonus). This covers the known bad releases and Dolby Vision without an HDR10 layer, which only plays by transcoding and the server CPU cannot transcode 4K.

## Rules

- Recyclarr owns every custom format and score listed in `recyclarr.yml`: an edit made in the UI is overwritten at the next sync. Edit the files here.
- `reset_unmatched_scores` sets to 0 the score of any custom format not listed here, in the two profiles above.
- A homemade custom format needs a unique `trash_id` (32 hex characters, any value) in its JSON file, referenced from `recyclarr.yml`.

## First setup

1. Create the volume (before the stack is deployed, or `docker compose up` fails):

   ```bash
   docker volume create recyclarr
   ```

2. Add `RADARR_API_KEY` and `SONARR_API_KEY` to the stack `.env` (Settings > General > API Key in each app), and `RECYCLARR_API_KEY`, generated with `openssl rand -hex 32`.

3. Start the server, check what would change, then apply:

   ```bash
   docker compose up -d recyclarr
   docker exec recyclarr recyclarr sync --preview
   docker exec recyclarr recyclarr sync
   ```

## Changing a custom format

1. Edit `recyclarr.yml` or the JSON file in `custom-formats/`
2. `docker compose restart recyclarr` to load the changed files
3. `docker exec recyclarr recyclarr sync --preview` to check
4. `docker exec recyclarr recyclarr sync` to apply now (otherwise at the next daily sync)

To find the `trash_id` of a TRaSH custom format: the JSON files in [docs/json/radarr/cf](https://github.com/TRaSH-Guides/Guides/tree/master/docs/json/radarr/cf) (or `sonarr/cf`) of the TRaSH Guides repository.
