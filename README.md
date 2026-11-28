# Homelab Infrastructure

Personal Docker-based homelab managed with `docker compose`, using Traefik as a reverse proxy and CrowdSec for security.

---

## Stacks

| Stack | Services |
|---|---|
| `infrastructure/network` | Cloudflare DDNS, Cloudflared, CrowdSec, Traefik, WireGuard |
| `stacks/management` | Homarr, n8n, Portainer, Vaultwarden |
| `stacks/database` | PostgreSQL |
| `stacks/multimedia` | FlareSolverr, Gluetun, Lidarr, Plex, Prowlarr, qBittorrent, Radarr, Recyclarr, Seerr, Sonarr |
| `stacks/immich` | Immich |
| `stacks/gitlab` | GitLab EE, GitLab Runner |
| `stacks/searxng` | FlareSolverr, Gluetun, SearXNG, Valkey |
| `stacks/monitoring` | Grafana, Prometheus, node-exporter, cAdvisor, smartctl-exporter, nvidia-gpu-exporter |
| `stacks/llm` | Ollama, Open WebUI |

---

## Structure

```
.
├── stacks/           # Active application stacks
├── stacks-unused/    # Disabled stacks
├── infrastructure/   # Core network infrastructure
│   └── network/      # Traefik, CrowdSec, Cloudflare
├── dockerfiles/      # Custom Docker images
├── deployments/      # CI/CD deployment configs
└── scripts/          # Maintenance & monitoring scripts
```

---

## Scripts

Maintenance and monitoring scripts, each with its own README (setup, config, cron usage):

| Script | Purpose |
|---|---|
| [`scripts/docker-backup`](scripts/docker-backup/README.md) | Encrypted backup of the homelab (config + Docker volumes) to OneDrive |
| [`scripts/docker-pull-and-run`](scripts/docker-pull-and-run/README.md) | Nightly deploy: fast-forward the clone to `main`, then `docker compose up -d` every running stack |
| [`scripts/docker-unhealthy-monitor`](scripts/docker-unhealthy-monitor/README.md) | Detect unhealthy/stopped containers and auto-restart them |
| [`scripts/disk-health-check`](scripts/disk-health-check/README.md) | SMART health check on all physical disks |
| [`scripts/gluetun-watchdog`](scripts/gluetun-watchdog/README.md) | Regenerate a dead PIA WireGuard config and recreate gluetun + its dependents |
| [`scripts/pia-wireguard`](scripts/pia-wireguard/README.md) | Browse PIA regions/servers and generate WireGuard configs for gluetun |

All scripts report status via an n8n webhook, through the shared `notify` function of [`scripts/lib/notify.sh`](scripts/lib/notify.sh): every message is logged to PostgreSQL (`homelab_alerts`, in the `homelab` database), and only non-`ok` statuses (`alert`, `error`, `repaired`, …) are sent to Discord.

The n8n webhooks are authenticated, since anyone on the LAN can reach n8n: the scripts and CrowdSec share one Basic Auth credential, written in their webhook URL (`http://<user>:<password>@…`), and GitLab sends its *Secret token* in the `X-Gitlab-Token` header.

---

## Updates and CI

Every image is pinned to an exact version in its `docker-compose.yml` (`traefik:v3.6.25`, not `traefik:v3.6` or `latest`), so the repo always says what runs. [Renovate](https://docs.renovatebot.com/) looks for newer versions and either pushes them to `main` itself or opens a merge request with the release notes. Its rules are in `renovate.json`:

- **Merged automatically, without a merge request**: minor, patch and digest updates, except for the services of the next point, go in one `renovate/non-major` branch, which Renovate pushes to `main` once its pipeline passes, between 02:00 and 06:00 and never on Sunday (the weekly backup stops and restarts the stacks from 03:00). A release waits 3 days first when its registry gives a release date (Docker Hub; lscr.io and ghcr.io give none). If the pipeline fails, Renovate opens a merge request instead
- **Merge requests, merged by hand, opened and updated on Saturdays**: every major update (the media apps of `stacks/multimedia` in one), and the minor, patch and digest updates of the services where a bad release loses data, access or the network, in three groups: `core services` (Postgres, Valkey, Vaultwarden, Traefik, CrowdSec, cloudflared, WireGuard, Gluetun), `immich` (server and machine learning, same version required) and `gitlab` (with its runner)
- **Never proposed**: Nextcloud AIO (updates itself), `portfolio-app` (built by CI), Immich's database and Redis (chosen by Immich's releases), Postgres and Valkey major versions (need a data migration)
- **Gluetun** publishes no versioned tag matching the development build in use, so it is pinned as `latest@sha256:…` and each new build comes as a digest update

A merged update is deployed by `docker_pull_and_run.sh`: it fast-forwards the server's clone to `main` and runs `docker compose up -d` in every running stack, behind the backup check. The `deploy` job starts it over SSH as soon as a push to `main` (a merged merge request) passed the checks, and the nightly cron run catches anything a failed deploy left behind. The clone is also the working copy: with local commits not pushed, the script does not merge and reports it instead, so push your commits.

The pipeline (`.gitlab-ci.yml`) runs on every merge request, every push to `main` and every push to a `renovate/` branch that has no merge request (the automerge branch):

| Job | Checks |
|---|---|
| `compose-config` | `docker compose config` on every stack, against its `.env.exemple` |
| `shellcheck` | Every shell script, at `warning` severity |
| `gitleaks` | The whole git history for secrets |
| `renovate-config` | `renovate.json`, only when it changes |
| `deploy` | Nothing: starts the deploy on the server, only on a push to `main` and once the jobs above passed |

The `renovate` job runs only from a pipeline schedule. It runs every hour at night: a run creates or updates the automerge branch, its pipeline runs, and the next run inside the automerge window pushes it to `main`.

### One-time setup in GitLab

1. In *Settings > Access tokens*, create a project access token named `renovate-bot`, role **Maintainer** (a Developer cannot push to the protected `main`, which automerge needs), scopes `api` and `write_repository`. GitLab creates the matching bot user itself
2. Create a GitHub personal access token (fine-grained, public repositories read-only, no permission needed): Renovate uses it to read release notes without hitting GitHub's anonymous rate limit
3. In *Settings > CI/CD > Variables*, add `RENOVATE_TOKEN` (the bot token) and `GITHUB_COM_TOKEN`, both **Masked** and **Protected**
4. In *Build > Pipeline schedules*, add a schedule on `main`, `30 1-5 * * *`, timezone America/Toronto: at 01:30 Renovate prepares the branches, at 02:30, 03:30, 04:30 and 05:30 it pushes the automerge branch. On the half hour, so that it does not start with the 02:00 `docker_pull_and_run.sh`
5. Check that the runner picks untagged jobs (*Settings > CI/CD > Runners*, edit the runner, *Run untagged jobs*). This shared runner does not mount the Docker socket (`volumes = ["/cache"]` in its `config.toml`): a job with the socket is root on the server, and no job of this repo needs it (`docker compose config` works without a daemon). Only the portfolio's build, deploy and scan jobs get it, through a second runner tagged `docker-host`, protected and locked to that project
6. In *Settings > Repository > Protected branches*, `main` must allow Maintainers to push: the automerge branch is pushed, not merged. Optional: *Settings > Merge requests*, enable *Pipelines must succeed* for the merge requests

### One-time setup of the deploy on merge

The `deploy` job only runs once `DEPLOY_SSH_KEY` and `DEPLOY_TARGET` exist. Its key can run nothing but the deploy script, as root, detached from the SSH session. Below, `<clone>` is the absolute path of this repo on the server and `<user>` the account that owns it.

1. On the server, as `<user>`: `ssh-keygen -t ed25519 -N '' -C gitlab-deploy -f ~/.ssh/homelab_deploy`
2. Append to `~/.ssh/authorized_keys`, followed by the content of `~/.ssh/homelab_deploy.pub`:
   ```
   restrict,command="sudo -n /usr/bin/systemd-run --unit=homelab-deploy --collect /usr/bin/bash <clone>/scripts/docker-pull-and-run/docker_pull_and_run.sh"
   ```
3. `sudo visudo -f /etc/sudoers.d/homelab-deploy`, with the same command, character for character:
   ```
   <user> ALL=(root) NOPASSWD: /usr/bin/systemd-run --unit=homelab-deploy --collect /usr/bin/bash <clone>/scripts/docker-pull-and-run/docker_pull_and_run.sh
   ```
4. Test from the server: `ssh -i ~/.ssh/homelab_deploy <user>@<server LAN address>` starts a deploy, `journalctl -u homelab-deploy -f` follows it
5. In *Settings > CI/CD > Variables*, all **Protected**:
   - `DEPLOY_SSH_KEY`, type **File**: the content of `~/.ssh/homelab_deploy` (the private key)
   - `DEPLOY_KNOWN_HOSTS`, type **File**: the output of `ssh-keyscan -t ed25519 <server LAN address>`
   - `DEPLOY_TARGET`, type Variable: `<user>@<server LAN address>`

A second deploy started while one runs is refused by `systemd-run` (the unit exists), so deploys never overlap: the `deploy` job then retries every 30 seconds, up to 20 minutes, so a merge made during a deploy is deployed right after it. Anyone who can push or merge to `main` can run code as root on the server through this job (the script itself is in the repo), as the nightly cron already allowed: keep `main` protected.

---

## Usage

```bash
# Start a stack
docker compose -f stacks/<stack-name>/docker-compose.yml up -d

# Stop a stack
docker compose -f stacks/<stack-name>/docker-compose.yml down
```

Each stack has a `.env.example` or `.env` file that lists the required environment variables.
