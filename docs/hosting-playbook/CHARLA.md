# Charla on the Hetzner box: setup instructions

Hand this file to whoever sets up Charla, whether that's you or a Claude
Code session in the Charla repo. It is self-contained. The background
and the reasons behind each choice are in [`README.md`](./README.md), and
the exact production files Brommerboek ran are in
[`templates/`](./templates).

Raw link to give a Claude session:
`https://raw.githubusercontent.com/stanlocht/brommerboek/main/docs/hosting-playbook/CHARLA.md`

## 0. The box as Brommerboek left it (14 Dec 2026)

| | |
|---|---|
| host | Hetzner, `167.233.172.225`, Ubuntu, 4 GB RAM (~3.2 GB free), 38 GB disk (26 GB free), **no swap** |
| login | user `deploy` (in the `docker` group). GitHub Actions log in with the `SSH_PRIVATE_KEY` secret of the brommerboek repo |
| ports 80/443 | **free**: Brommerboek's Caddy is stopped |
| `~/brommerboek/` | stopped stack (containers, `pgdata` volume, `media/`, Caddy certs), kept for revival, **don't start it** (its Caddy would grab 80/443) |
| `~/backups/final-20261214-205629/` | Brommerboek's final DB + media + `.env` backup (copy it off-box if not done yet) |
| docker network `previews` | still exists (from Brommerboek's PR previews). Reuse it or ignore it |
| rclone | installed, **no remote configured**: backups never went off-box |

Brommerboek's DNS no longer points here (it's on GitHub Pages), so
nothing else on the box needs to keep running.

## 1. Target layout

Caddy moves out of the app into a small stack of its own (`edge`) that
every app plugs into. Charla is the first app, and others can follow
without touching it.

```
/home/deploy/edge/
    docker-compose.yml     caddy only, ports 80/443
    Caddyfile              import sites/*.caddy + previews/*.caddy
    sites/charla.caddy     one file per app
    previews/              per-PR snippets (optional)
/home/deploy/charla/
    docker-compose.yml     frontend, backend, prestart, db (no caddy)
    .env                   production secrets, NOT in git
    .env.deploy            TAG=<git sha>, written by CI
    media/                 if Charla stores uploads
docker network "edge"      caddy + every app's web-facing containers
```

### `~/edge/docker-compose.yml`

```yaml
services:
  caddy:
    image: caddy:2-alpine
    restart: unless-stopped
    ports: ["80:80", "443:443", "443:443/udp"]
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - ./sites:/etc/caddy/sites:ro
      - ./previews:/etc/caddy/previews:ro
      - caddy_data:/data
      - caddy_config:/config
    networks: [edge]
volumes:
  caddy_data:
  caddy_config:
networks:
  edge:
    external: true
```

### `~/edge/Caddyfile`

```
import sites/*.caddy
import previews/*.caddy
```

### `~/edge/sites/charla.caddy`

```
<charla-domain> {
    encode gzip
    handle /api/* {
        reverse_proxy charla-backend:8000
    }
    handle {
        reverse_proxy charla-frontend:80
    }
}
```

Add `handle /media/*` and similar routes if the backend serves more than
`/api`. Every backend path needs its own `handle`, or it silently falls
through to the SPA.

### `~/charla/docker-compose.yml`

Start from [`templates/docker-compose.yml`](./templates/docker-compose.yml)
and change it like this:

- delete the `caddy` service and the `caddy_*` volumes;
- images → `ghcr.io/stanlocht/charla-backend` / `charla-frontend`;
- put `frontend` and `backend` on both networks, with app-prefixed aliases,
  so they never clash with another app's `backend`:

```yaml
  backend:
    # ...as in the template...
    networks:
      default: {}
      edge:
        aliases: [charla-backend]
  frontend:
    # ...
    networks:
      default: {}
      edge:
        aliases: [charla-frontend]
networks:
  edge:
    external: true
```

- `db` and `prestart` stay on `default` only;
- add `mem_limit`s (e.g. backend 768m, db 512m, frontend 64m), so one app
  can never starve the other;
- keep `prestart` (migrations) and the backend `healthcheck` as they are.

## 2. Steps, in order

**In the Charla repo**
1. Copy `templates/deploy.yml` and `templates/ops.yml` into
   `.github/workflows/`. Optionally copy `preview.yml` and
   `error-triage.yml` (step 6). Replace `brommerboek` with `charla`
   everywhere: image names, `~/brommerboek` paths, the domain, the health
   URL. Use concurrency group `deploy-charla` instead of
   `deploy-production`.
2. In `deploy.yml`, after `up -d`, make sure the Caddy site file exists and
   reload Caddy:
   `docker compose -f ~/edge/docker-compose.yml exec -T caddy caddy reload --config /etc/caddy/Caddyfile`.
   In `ops.yml`, point `caddy-reload` at the same command.
3. Add a `.env.example` and keep `.env` out of git: put it in
   `.gitignore` *before* the first commit. Brommerboek tracked it, and a
   `git reset --hard` on the box once swapped production secrets for dev
   ones.
4. Add a one-off **`box-setup.yml`** (workflow_dispatch) that copies
   `deploy/edge/*` and `deploy/charla/docker-compose.yml` from the repo to
   the box (`appleboy/scp-action`) and then runs over SSH:
   ```bash
   docker network inspect edge >/dev/null 2>&1 || docker network create edge
   mkdir -p ~/edge/sites ~/edge/previews ~/charla/media ~/backups
   cd ~/edge && docker compose up -d
   ```
   That way the whole box setup can run from GitHub, with no SSH from a
   laptop and no edits on the box. It is idempotent, so it can be re-run.

**GitHub (Charla repo → Settings → Secrets and variables → Actions)**

5. Add `BOX_IP` = `167.233.172.225` and `SSH_PRIVATE_KEY`. Prefer a new
   keypair just for Charla: add its public half to
   `/home/deploy/.ssh/authorized_keys` on the box. Add `OPS_TOKEN` too if
   you use the error telemetry.
   - If the Charla repo is **private**, its GHCR images are private as well,
     so the box needs `docker login ghcr.io` once as `deploy`, with a PAT
     that has only `read:packages`.

**DNS (Porkbun)**

6. Add `A <charla-domain> → 167.233.172.225`. Add `*.<charla-domain>` only
   if you want PR previews (`pr-<N>.<charla-domain>`). Caddy issues
   certificates by itself on the first request. If the domain had other
   records, keep email-related ones (MX/TXT/DKIM/DMARC) untouched.

**On the box** (via `box-setup.yml`, or once over SSH)

7. Run `box-setup.yml`. Then put the production `.env` in `~/charla/` (by
   hand, or with `ops → env-set-secret` key by key).
8. Add 2 GB of swap, so a memory spike makes things slow instead of
   triggering the OOM killer (as root, once):
   ```bash
   fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
   echo '/swapfile none swap sw 0 0' >> /etc/fstab
   ```
9. Push to `main`. `deploy.yml` builds, pushes to GHCR, pulls on the box,
   runs migrations and health-checks the backend. Check the result with
   `ops → status` and `ops → health`.

**Backups (don't skip; Brommerboek's never worked)**

10. Create a bucket (Cloudflare R2 or Backblaze B2). On the box run
    `rclone config` and name the remote exactly `remote`. Then
    `rclone mkdir remote:charla-backups`.
11. Copy `templates/backup.sh` → `~/charla/backup.sh`, set
    `APP=/home/deploy/charla`, and **replace the `. "$APP/.env"` line**:
    let pg_dump read credentials inside the container, e.g.
    `docker compose ... exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"'`.
    Add a cron entry for user `deploy`:
    `30 3 * * * /home/deploy/charla/backup.sh >> /home/deploy/backups/charla.log 2>&1`
12. The next day, run `ops → backup-list` and confirm the off-box listing
    shows the dump. Do a test restore once.

## 3. Rules that kept this pleasant

- **Never build on the box.** CI builds, the box pulls. A frontend build
  OOMs 4 GB.
- **Never `source` / `.` the `.env` in a workflow script.** An unquoted
  value made bash print part of a secret into a public Actions log
  (14 Dec 2026). Read the values you need inside the container instead.
- **Never pass secrets as workflow_dispatch inputs**: they are stored in
  plain text. Use repo secrets plus `env-set-secret`.
- Health checks go to the container
  (`exec -T backend curl -fsS localhost:8000/...`), not through Caddy.
- Deploys and mutating ops share one concurrency group per app.
- At most 2 previews at once while two apps share 4 GB
  (`MAX_PREVIEWS=2`), each with `mem_limit`s.
- A Claude Code session can run the box through `ops.yml`:
  `gh api -X POST repos/stanlocht/charla/actions/workflows/ops.yml/dispatches -f ref=main -f 'inputs[action]=status'`,
  then read the job log. No SSH needed.

## 4. If Brommerboek ever needs the box again

Don't start its old stack as-is, because its Caddy conflicts with `edge`.
Instead, add `~/edge/sites/brommerboek.caddy` (copy the site block from
`templates/Caddyfile`, using upstreams `brommerboek-backend:8000` /
`brommerboek-frontend:80`), attach its containers to `edge` with those
aliases, remove its `caddy` service, then run `docker compose up -d`.
