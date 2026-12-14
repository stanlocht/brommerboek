# Brommerboek as a static archive (GitHub Pages)

Since December 2026 brommerboek.nl is a **read-only archive** of the trip,
served as plain files from GitHub Pages. No backend, no database, no box.
The Hetzner stack that used to run it is documented as a reusable recipe in
[`hosting-playbook/`](./hosting-playbook/README.md).

## What a visitor gets

Everything that reads: the map with all 30 stops, real GPS roads and ferry
legs, the scrubber and replay, the stop sheets with photos and videos, the
comments and honk tallies, the logbook, the stamp wall, and the `/s/<id>`
share links with their WhatsApp/Slack previews.

Gone, because they need a server: logging in, posting or editing stops,
commenting and honking (the existing ones stay visible), "volg de reis" push,
live GPS, the storingsdienst, the admin and status screens, and error
telemetry. `/login`, `/admin` and the rest redirect to the map.

"Dagen op pad" is frozen at **61** (27 Jul to 25 Sep 2026: departure to the
tracker's last fix on the way home). The live API counted up to *today*.

## How it is built

| piece | where | notes |
|---|---|---|
| data snapshot | `archive/data/*.json` (committed) | the public API's responses, one file per endpoint/stop |
| media | release asset `archive-media` / `media.tar` (~280 MB) | too big for git; `archive/media/` is gitignored |
| static switch | `frontend/src/brommerboek/staticMode.ts` | `VITE_STATIC=1` at build time |
| site assembly | `scripts/build_static_site.py` | data + media + `404.html` SPA fallback + `/s/<id>` OG pages + `CNAME` |
| publish | `.github/workflows/pages.yml` | on push to `main` (frontend/archive changes) or manual |
| media asset | `.github/workflows/archive-media.yml` | (re)downloads media into the release; manual |

In static mode `api.ts` reads `/data/*.json` instead of `/api/v1/*`,
`isLoggedIn()` is always false (so every edit affordance stays hidden),
`mediaSrc()` points at `/media/*` under the Pages base, and telemetry is off.
Without `VITE_STATIC` the frontend behaves exactly as before, so the FastAPI
app in `backend/` still works if a future trip wants it back.

### Local preview

```bash
python3 scripts/export_static.py          # refresh archive/data (+ media) from a live API, only while one exists
cd frontend && VITE_STATIC=1 bun run build && cd ..
python3 scripts/build_static_site.py frontend/dist --cname ''
python3 -m http.server -d frontend/dist 8080
```

### Editing the archive

Fix a typo in a story or a caption by editing `archive/data/stops.json` (and,
for the share preview, nothing else: share pages are generated from it). A
push to `main` redeploys. New photos go in `archive/media/<stop-id>/`, then
rebuild `media.tar` (run `archive-media.yml`, or upload a new tar to the
release by hand) and reference the file from the stop's `media` list.

## One-time setup (done once, Dec 2026)

1. **GitHub → Settings → Pages → Source: GitHub Actions.** Then under
   *Custom domain* enter `brommerboek.nl`, and tick *Enforce HTTPS* once the
   certificate is issued (this can take up to an hour after DNS resolves).
2. **Porkbun DNS** for `brommerboek.nl`: replace the A record(s) pointing at
   the Hetzner box with GitHub Pages:

   ```
   A     @    185.199.108.153
   A     @    185.199.109.153
   A     @    185.199.110.153
   A     @    185.199.111.153
   AAAA  @    2606:50c0:8000::153
   AAAA  @    2606:50c0:8001::153
   AAAA  @    2606:50c0:8002::153
   AAAA  @    2606:50c0:8003::153
   CNAME www  stanlocht.github.io
   ```

   Delete the `*` wildcard (PR previews) record, or point it at the box if
   another project there wants wildcard subdomains. Also delete any
   Porkbun "URL forwarding" on the apex, which conflicts with A records.
3. Verify `https://brommerboek.nl/` and a share link, then run
   **ops → decommission** (with *confirm* ticked) to stop the old stack. That
   takes a final backup, removes the PR previews, and stops production
   without deleting its volumes or media; `dc up -d` on the box brings it
   back if ever needed.
