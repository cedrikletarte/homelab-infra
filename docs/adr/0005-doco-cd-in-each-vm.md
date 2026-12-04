# Each VM deploys its own stacks with Doco-CD, from a branch that only CI moves

- **Date:** 2026-12-04
- **Status:** Accepted

## Context

Today a CI job starts a home-made script on the server, which fast-forwards the server's
clone and runs `docker compose up` in every running stack. Several Renovate merges in a
row pile up behind that one script, and each run walks every stack even when one changed.

ADR 0001 replaces the single Docker host with eight, ADR 0003 replaces GitLab with Forgejo
and requires that no VM needs the forge to start or be rebuilt, and ADR 0004 makes the
system disk of every VM disposable.

## Decision

- **Tool:** one independent Doco-CD instance in each Role VM, except the Runner VM. It
  deploys every stack of its VM, Forgejo and the reverse proxy included, and only
  redeploys the stacks whose files changed.
- **Only checked commits are deployed:** when the pipeline of `main` passes, CI moves the
  `production` branch to that commit. The VMs follow `production` and nothing else.
- **The VMs pull:** each instance checks the branch about every five minutes. Nothing
  connects to the VMs to deploy.
- **Source:** Forgejo. When the forge is down, an Ansible command switches the VMs to the
  public GitHub mirror.
- **No deployment at night,** while backups and VM reboots run. What was merged in the
  meantime is deployed when that window closes, around 06:00. The check for a recent
  backup before a deployment is dropped.
- **Doco-CD itself** is installed and updated by Ansible, during the monthly maintenance.
  Ansible also installs and updates the CI runners.
- **Custom Apps:** their CI publishes a versioned image to the forge's registry, and
  Renovate updates the version in this repo, outside the nightly schedule.
- **Failures:** a notification, then a revert in git. There is no automatic rollback.
  Successful deployments are notified too.
- **Removing a stack from the repo** stops and deletes nothing; that is done by hand.

## Consequences

- Persistent data can no longer sit in a folder relative to the compose file: every
  revision is deployed from its own copy of the repo. Configuration files still can.
- The `.env` files kept in the server's clone need a new home.
- Each VM needs read access to the repo, and to the registry if it runs Custom Apps.
- The `production` branch must be mirrored to GitHub, and only CI may move it.
- If a backup fails, the next morning's updates are still deployed: the latest restorable
  state may then be a day older.
- Doco-CD is still 0.x and depends mostly on one maintainer. Its version is pinned and
  its release notes are read before each update. Stacks stay ordinary Compose files, so
  replacing it does not mean rewriting them.
- There is no web interface for deployments.
- A fix for a broken forge is pushed to GitHub, then brought back to Forgejo.

## Alternatives rejected

- **Komodo:** a complete web interface for every VM, but it needs a central server, a
  database and an agent per VM. If the server is down nothing deploys, and whoever
  controls it controls every VM.
- **Portainer CE:** redeploys every stack of the repo at each commit.
- **Arcane:** a deployment that arrives during another one can fail instead of waiting.
- **Keeping the script:** one more home-made tool to maintain, now for several hosts.
- **Forgejo notifying the VMs (webhooks):** faster, but a port to open on each VM, and a
  notification received at night or while a VM is off is lost.
- **Always reading from GitHub:** simpler, but a stolen GitHub account could then deploy
  anything on every VM.
- **Forbidding direct pushes to `main`** instead of a second branch: a merge request for
  every small change.
- **Doco-CD updating itself:** a bad release could block deployments on every VM at once.
