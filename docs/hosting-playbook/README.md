# Hosting playbook: one Hetzner box, many apps

This is the setup that ran brommerboek.nl from June to December 2026,
written down so the next app (first up: **Charla**) can reuse it instead of
rediscovering it. The files in [`templates/`](./templates) are the exact
versions that ran in production. Copy them into the new repo and rename.

Brommerboek itself moved to GitHub Pages ([`../STATIC.md`](../STATIC.md)).
The box, its `deploy` user, the GitHub secrets pattern and the DNS account
all stay available.

## The shape of it

```
GitHub (push to main) ──► Actions: build images ──► GHCR (ghcr.io/<owner>/<app>-{backend,frontend}:<sha>)
                                    │
                                    └─ ssh deploy@box ─► docker compose pull && up -d
                                                         prestart (migrations) must exit 0
                                                         health check inside the backend container
Box (Hetzner, 4 GB RAM, Ubuntu, user `deploy`):
  Caddy :80/:443  ── auto TLS ──►  <app>.frontend:80 (nginx serving the SPA)
                                   <app>.backend:8000 (FastAPI) for /api/*, /media/*, /s/*
                                   postgres 16 (named volume), media as a bind mount
```

What made it pleasant, and is worth keeping:

1. **Never build on the box.** CI builds images, the box only pulls them.
   A Vite build OOMs 4 GB. Images are tagged with the git SHA plus `latest`;
   the deployed SHA lives in `~/<app>/.env.deploy` (`TAG=<sha>`), which
   makes rollback a one-liner.
2. **`prestart` one-shot container** (backend image, `alembic upgrade head`
   + seed). The backend depends on it with `service_completed_successfully`,
   and the deploy job fails red if its exit code isn't 0.
3. **Health check from inside the container**
   (`dc exec -T backend curl -fsS localhost:8000/api/v1/utils/health-check/`),
   12 tries × 5 s. That avoids TLS and Caddy noise. Prune old images only
   after it passes.
4. **PR previews at `pr-<N>.<domain>`** (`templates/preview.yml`): wildcard
   DNS, a per-PR compose project with its own throwaway Postgres, a Caddy
   snippet per PR in `caddy-previews/`, `mem_limit`s on every service, and at
   most `MAX_PREVIEWS=3` (the least recently deployed one gets evicted). They
   are torn down on PR close. The preview URL is posted as a PR comment.
5. **`ops.yml`: remote hands without SSH.** A `workflow_dispatch` with an
   allowlisted `action` (status, logs, resources, db-stats, restart, migrate,
   backup-now, rollback, env-set, env-set-secret, preview-teardown, …).
   Claude Code sessions can dispatch it with
   `gh api -X POST repos/<o>/<r>/actions/workflows/ops.yml/dispatches -f ref=main -f 'inputs[action]=status'`
   and read the job log back, so they can debug the box with no shell
   access. Secrets go in through repo secrets (`env-set-secret`), never
   dispatch inputs (those are stored in plain text).
6. **Error telemetry → GitHub issues** (`templates/error-triage.yml` +
   backend `core/errortrack.py` + frontend `lib/telemetry.ts` in this repo's
   history): crashes are grouped by fingerprint in Postgres, and a scheduled
   workflow files one issue per group, labelled `telemetry`. Each issue can
   then be handed to Claude Code as a normal issue → PR.
7. **Nightly backups** (`templates/backup.sh`, cron at 03:30): `pg_dump` and
   a media tarball, pushed off-box with rclone (remote named `remote`, bucket
   `<app>-backups`), with 7 days kept locally.
8. **Concurrency groups**: deploys and mutating ops share
   `deploy-production`, so they queue instead of racing.

## Lessons (things that bit us)

- **Don't track `.env` in git.** Brommerboek's was, and a `git reset --hard`
  on the box swapped production credentials for dev ones (2026-07-08
  outage). For a new app, commit only `.env.example`. If it's too late, run
  `git update-index --skip-worktree .env` on the box and keep an off-box
  copy.
- Caddy redirects plain HTTP to HTTPS, and `https://127.0.0.1` fails cert
  checks, so health checks go to the container, not through Caddy.
- `/s/<id>` share pages (Open Graph tags) must be routed to the backend.
  If they fall through to the SPA, link previews silently break.
- The 4 GB box ran out of headroom with production plus 3 previews (about
  3 GB used, no swap). Add 2 GB of swap on day one (commands in
  [`../RUNBOOK.md`](../RUNBOOK.md) §7), and keep `MAX_PREVIEWS` low.
- **Check that backups run.** Brommerboek's nightly `backup.sh` cron was
  documented but never ran: the rclone remote was never configured, and the
  only backup on the box was from the first day. Check with
  `ops → backup-list` once the app is live, and put a restore drill on the
  checklist.
- iOS Web Push only works from a home-screen web app (iOS 16.4+).

## Sharing the box between apps (do this for Charla)

Brommerboek's compose file owned Caddy itself. With more than one app,
lift Caddy out into its own tiny stack so apps can come and go independently:

```
/home/deploy/edge/            docker-compose.yml (just caddy) + Caddyfile:
                                  import sites/*.caddy
                                  import previews/*.caddy
/home/deploy/edge/sites/charla.caddy
                              charla.example {
                                  encode gzip
                                  handle /api/* { reverse_proxy charla-backend:8000 }
                                  handle       { reverse_proxy charla-frontend:80 }
                              }
/home/deploy/charla/          docker-compose.yml from templates/, minus the caddy service
```

- `docker network create edge` once. Caddy and every app's
  frontend/backend join it, with **app-prefixed aliases**
  (`charla-backend`, …), so two apps never clash on `backend`. Each app's
  database stays on its own private compose network.
- Each app's deploy job writes or keeps its own `sites/<app>.caddy`
  and runs `docker compose -f ~/edge/docker-compose.yml exec -T caddy caddy reload --config /etc/caddy/Caddyfile`.
- Concurrency groups per app: `deploy-<app>`.
- Previews: keep the `previews` network/snippet mechanism, but prefix
  projects (`charla-pr-<N>`) and decide which app owns the wildcard.
  Alternatively, use `pr-<N>.charla.<domain>` (one wildcard per app).

## Checklist for a new app (Charla)

1. **Repo**: start from the Full Stack FastAPI Template (as Brommerboek
   did), or copy the relevant parts. Copy `templates/deploy.yml`,
   `ops.yml`, `preview.yml`, `error-triage.yml`, `backup.sh` and
   `docker-compose.yml`, then search-replace `brommerboek` → `charla`
   (image names, paths `~/brommerboek`, domain, bucket name).
2. **GitHub secrets** (repo → Settings → Secrets and variables → Actions):
   - `BOX_IP`: the same box.
   - `SSH_PRIVATE_KEY`: the `deploy` user's key. Reuse it, or better, add a
     new keypair per repo to `~deploy/.ssh/authorized_keys`.
   - `OPS_TOKEN`: `openssl rand -hex 32`, the same value goes in the app's `.env`.
   - GHCR needs no secret: the workflow's `GITHUB_TOKEN` pushes. Make the
     packages private or public in GitHub → Packages. If private, run
     `docker login ghcr.io` as `deploy` on the box with a read-only PAT.
3. **DNS at Porkbun**: `A <sub/apex> → <box IP>`, plus `*.<domain>` if you
   want PR previews. Caddy fetches certificates on the first request.
4. **Box** (as `deploy`): `mkdir ~/charla && cd ~/charla`, put the
   production `.env` there (not in git!), `mkdir media`, set up the
   `edge` Caddy from the section above if it isn't there yet, add the cron
   line for `backup.sh`, and run `rclone mkdir remote:charla-backups`.
5. Push to `main`, watch the deploy go green, then point an uptime
   monitor at `https://<domain>/api/v1/utils/health-check/`.

## When an app is done: going static

Brommerboek's exit path works for any read-mostly app whose writes have
stopped. Snapshot the public API to JSON, add a build flag that reads
those files, serve the result from GitHub Pages, and run `ops →
decommission`. See [`../STATIC.md`](../STATIC.md) and
`scripts/export_static.py` / `scripts/build_static_site.py`.
