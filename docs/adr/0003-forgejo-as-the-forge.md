# Forgejo replaces GitLab as the forge, with its CI in the Runner VM

- **Date:** 2026-12-04
- **Status:** Accepted

## Context

GitLab EE (Free tier) hosts every personal project, this repo's merge requests and
their CI. It has one human user, 19 projects, two active pipelines (this repo and the
portfolio), almost no issues and an empty container registry. For that it holds about
4.8 GiB of memory and 1.5 cores at all times, and it needs monthly upgrades with
mandatory intermediate versions.

ADR 0001 already places the forge in its own Role VM (Forge) and the CI runners in a
disposable one (Runner). Custom Apps are therefore no longer built and run on the same
Docker daemon.

## Decision

- **Forge:** Forgejo, on its LTS line, in the Forge VM. CI is Forgejo Actions.
- **Database:** Forgejo's embedded SQLite, not the Shared Database. The forge takes
  part in deploying Postgres, so it must not depend on it.
- **Access:** Private Access only, one user, registration closed. Anything meant to be
  shown or shared goes through GitHub.
- **Runners:** two in the Runner VM. One has no Docker access and runs the ordinary
  jobs; the other has it and only builds images. Renovate stays a scheduled CI job.
- **Images:** Custom App images go through the forge's container registry.
- **Recovery source:** the public GitHub mirror of this repo. No other VM may need the
  Forge VM to start or to be rebuilt.
- **Migration:** every project is imported, with its issues and merge requests.
- **Way back:** Forgejo is tried directly in production. The owner keeps a full GitLab
  backup; if a critical feature turns out to be missing, a new ADR supersedes this one.

## Consequences

- The pipelines are rewritten for Forgejo Actions, which resembles GitHub Actions
  without being fully compatible. CI variables, schedules, push mirrors and webhooks
  are not imported and are recreated by hand.
- Renovate's branch automerge must be checked on Forgejo before it is relied on: it
  must wait for the pipeline to pass.
- Going back to GitLab restores the state of the backup: code written since can be
  pushed again, issues and merge requests created since cannot. A GitLab backup only
  restores on the same version and edition, and needs the secrets file kept beside it.
- The VMs that run Custom Apps must reach the registry, with credentials.
- Moving from SQLite to Postgres later is a conversion, not a setting.
- The GitHub mirror holds no secrets, so a rebuild without the forge also needs the
  secrets from somewhere else.

## Alternatives rejected

- **Staying on GitLab:** no forge migration and the most complete CI, but the heaviest
  service and the most upgrade work, for features that are not used.
- **GitHub with self-hosted runners:** nothing to host, but private code leaves the
  homelab, and GitHub advises against self-hosted runners on public repositories.
- **Gitea:** technically close, but no documented LTS line.
- **Woodpecker for the CI:** independent of the forge, but one more service, with
  schedules and secrets kept outside git.
- **Forgejo on the Shared Database:** one database to back up, but a broken Postgres
  update would take down the forge needed to fix it.
