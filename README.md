# Homelab Infrastructure

Personal homelab on one Proxmox VE server: one Ubuntu VM per role, Docker Compose stacks deployed from this repo, Ansible for everything below them. Traefik and CrowdSec stand in front of the services.

[![The whole server: its VMs and applications](docs/diagrams/rendered/overview.svg)](docs/diagrams/README.md)

More views (access, services, operations): [`docs/diagrams/`](docs/diagrams/README.md).

---

## Structure

```
.
├── vms/        # The stacks, one folder per VM: vms/<vm>/<stack>/compose.yaml
├── ansible/    # The Proxmox host, its VMs and their tooling
├── proxmox/    # Unattended Proxmox VE install (answer file, ISO)
├── lab/        # Nested Proxmox VE, where changes are tried first
├── docs/       # Architecture, diagrams, migration plan, decision records (docs/adr/), research
├── .forgejo/   # CI and Renovate workflows
└── .githooks/  # Secret scan before each commit
```

[`vms/`](vms/README.md), [`ansible/`](ansible/README.md), [`proxmox/`](proxmox/README.md), [`lab/`](lab/README.md), [`.forgejo/`](.forgejo/README.md) and [`.githooks/`](.githooks/README.md) each have a README with their setup and use. The terms are defined in [`GLOSSARY.md`](GLOSSARY.md).

Private values (addresses, domain, user names) and secrets are never in this repo, which is mirrored publicly: they live in a private repo, and Ansible delivers them to the VMs ([ADR 0006](docs/adr/0006-secrets-in-a-private-repo.md)).

---

## Where to change what

| To change | Go to |
|---|---|
| Anything that runs on the server: a service, the email, the connections of the assistant | Here, `vms/<vm>/<stack>/`, code included |
| A VM, a firewall flow, the backups | Here, `ansible/` |
| A password, a key, an address, the email's rules and labels | The private repo `homelab-secrets` |
| The assistant itself: its prompt, its settings, its scheduled jobs | The repo `hermes`, whose image runs here |
| The voice, "Hey Jarvis", the actions on the owner's computer | The repo `jarvis-voice` |
| The settings of the owner's computers, shortcuts included | The repos `dotfiles` and `workstation-infra` |

To give the assistant a new application: [`vms/services/connections/`](vms/services/connections/README.md).

---

## Stacks

| VM | Stacks |
|---|---|
| Platform | `traefik` (with CrowdSec), `cloudflared`, `cloudflare-ddns` |
| Monitoring | `prometheus`, `grafana`, `apprise`, `dozzle` |
| Forge | `forgejo` |
| Runner | None: the Forgejo Actions runners, installed by Ansible |
| Media | `downloads` (Gluetun, qBittorrent, Sonarr, Radarr, Lidarr, Prowlarr, Recyclarr, FlareSolverr), `seerr` |
| Personal Data | `immich`, `nextcloud`, `vaultwarden` |
| GPU | `plex`, `immich-ml`, `llm` (Ollama, a proxy for Hermes), `nvidia-gpu-exporter` |
| Services | `homarr`, `searxng` (with its own Gluetun), `portfolio`, `mail-gatekeeper`, `connections`, `flaresolverr` |
| Assistant | `hermes` |
| Every VM | `node-exporter`, `cadvisor`, `dozzle-agent` (`vms/common/`) |

---

## Updates and CI

Every image is pinned to an exact version in its `compose.yaml` (`traefik:v3.6.25`, not `traefik:v3.6` or `latest`), so the repo always says what runs. The repo lives on the homelab's own Forgejo, which mirrors it to GitHub.

### From a commit to the servers

1. A push to `main` starts the CI (`.forgejo/workflows/ci.yml`): `docker compose config` on every stack, shellcheck, gitleaks on the whole history, the tests of our own code, ansible-lint with a syntax check of the playbooks, and the validation of `renovate.json`. It checks the pull requests and Renovate's branches too.
2. Once every check passed, the CI moves the `production` branch to that commit. Nothing else moves it.
3. The Doco-CD instance of each VM polls `production` about every 5 minutes and redeploys the stacks of its folder whose files changed, except between 01:00 and 06:00: what was merged during the night is deployed from 06:00.

A bad deployment is fixed by a revert in git. Deleting a stack from the repo deletes nothing on its VM. The CI checks the Ansible files but never runs Ansible: a change in `ansible/` is applied by hand, from the owner's computer.

### Renovate

[Renovate](https://docs.renovatebot.com/) looks for newer versions every night (`.forgejo/workflows/renovate.yml`, at 01:30, 02:30 and 03:30) and either pushes them to `main` itself or opens a pull request with the release notes. Its rules are in `renovate.json`:

- **Merged automatically, without a pull request**: minor, patch and digest updates, except for the services of the next point, go in one `renovate/non-major` branch, which Renovate pushes to `main` once its pipeline passes, between 02:00 and 04:00. A release waits 3 days first when its registry gives a release date (Docker Hub; lscr.io and ghcr.io give none). If the pipeline fails, Renovate opens a pull request instead
- **Pull requests, merged by hand, opened and updated on Saturdays**: every major update (the media apps of `vms/media` in one), and the minor, patch and digest updates of the services where a bad release loses data, access or the network, in two groups: `core services` (Postgres, Valkey, Nextcloud, Forgejo, Vaultwarden, Traefik, CrowdSec, cloudflared, Gluetun) and `immich` (server and machine learning, same version required). Nextcloud's major versions come one at a time, since it cannot skip one
- **Never proposed**: Immich's database (chosen by Immich's releases), Postgres and Valkey major versions (need a data migration), Forgejo major versions (the move to the next LTS is made by hand)

Doco-CD's own image is pinned in its Ansible role: Renovate updates the version there, and the next Ansible run installs it.

The accounts, tokens, secrets and branch protection behind all this are set up once: [`.forgejo/README.md`](.forgejo/README.md).
