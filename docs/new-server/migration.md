# New server: migration plan

- **Status:** In execution

How the homelab moves from the Ubuntu install it runs today to the target described in
[architecture.md](architecture.md). Each section is one phase, run in order, except that
phases 0 and 1 overlap: the triage only has to be finished before the freeze that ends phase 1.
The Backup Host is set up outside the sequence. Inside a phase, the steps are numbered, **Done when** is the
check that ends the phase, and **Rollback** says how to go back, where going back is still
possible. Progress is tracked in the tickets of the execution effort, not here.

This file says what is done, not how: no commands, no Ansible code. VM, stack and dataset
names are those of [architecture.md](architecture.md), and the reasons for a decision live
in its ADR. While this file is `Draft` or `In execution`, it is corrected whenever reality
contradicts it. It becomes `Archived` at the end of phase 5, later than architecture.md
(end of the stabilization), because no code takes over the pool and OneDrive steps.

Private values are placeholders, such as `<home>` for the owner's home folder on the old
install. Their real values are in the Secrets Repo
([ADR 0006](../adr/0006-secrets-in-a-private-repo.md)).

Dates, a maximum length for the outage and the notices to the users are the owner's call
and are not planned here.

## Starting point

- The production runs on the new hardware, from the old Ubuntu 24.04 install: system and
  Docker volumes on the Samsung 870 SATA SSD (LVM, ext4), files on IronWolf #1 (ext4,
  4.5 TB used, 4.0 TB of it media). Legacy BIOS boot.
- The two NVMe drives are not mounted yet. The three other IronWolf disks are not bought.
- The old Dell has no disk and is out of service.

## Old to new

Where each piece of today's production goes, and where its data comes from. Sizes are the
inventory of 2026-11-26. The sources are:

- **In place:** stays on IronWolf #1, moved by a rename into the folder of its future
  dataset (phase 2), then copied into the pool (phase 4).
- **Outage snapshot:** restored from the one-off restic snapshot taken at the start of the
  outage (phase 2), from its repository on the SSD 870. This is the first restore test.
  There is no B2 account before the outage: it is opened in phase 3.
- **SSD 870:** copied from the old install's SSD, mounted read-only on the host.
- **Empty:** starts without data; its configuration is in the repo or the Secrets Repo.

| Today (compose project: service) | New (VM: stack) | Data source | Size |
|---|---|---|---|
| `network`: traefik | Platform: `traefik` | Empty; one wildcard certificate for the private names, issued with a new Cloudflare token | - |
| `network`: crowdsec | Platform: `traefik`, in Traefik's stack | Empty; new bouncer key | - |
| `network`: cloudflared | Platform: `cloudflared` | Empty; same tunnel, ingress rules recreated in the dashboard, to `http://localhost:8000` | - |
| `network`: cloudflare-ddns | Platform: `cloudflare-ddns` | Empty; its own new Cloudflare token | - |
| `network`: wireguard | Hypervisor Host: VPN Server | Empty; new keys and pre-shared keys | - |
| `database`: postgres | Removed; each stack has its Dedicated Database | Not migrated (databases of n8n and of the alerts table) | 99 MB |
| `gitlab`: gitlab | Forge: `forgejo` | SSD 870: the temporary Forgejo, itself imported from GitLab (phase 1) | GitLab: 7.4 GB data |
| `gitlab`: gitlab-runner | Runner VM, two runners installed by Ansible | Empty | - |
| `immich`: server, redis | Personal Data: `immich` | Photo originals in place; thumbnails and converted videos copied from IronWolf #1 to the VM disk | 15 GB + 0.9 GB |
| `immich`: postgres (14) | Personal Data: `immich` (Immich's newer Postgres) | Outage snapshot of the native dump | 153 MB database |
| `immich`: machine_learning | GPU: `immich-ml` | Empty; new search model downloaded | - |
| `management`: vaultwarden | Personal Data: `vaultwarden` | Outage snapshot | 5 MB |
| `management`: homarr | Services: `homarr` | SSD 870; encryption key from the Secrets Repo | small, not measured |
| `management`: n8n | Removed | Workflows exported in phase 1, then not migrated | 7 MB + 30 MB database |
| `management`: portainer | Monitoring: `dozzle` (replaced) | Empty | - |
| `monitoring`: prometheus | Monitoring: `prometheus` | Empty; the old metrics are not kept | 1.1 GB today |
| `monitoring`: grafana | Monitoring: `grafana` | Empty; dashboards and alerts provisioned from the repo | - |
| `monitoring`: node-exporter, cadvisor | `vms/common/` in every VM | Empty | - |
| `monitoring`: smartctl-exporter | Hypervisor Host exporters | Empty | - |
| `monitoring`: nvidia_gpu_exporter | GPU: `nvidia-gpu-exporter` | Empty | - |
| `multimedia`: plex | GPU: `plex` | SSD 870 (metadata and watch history) | 1.6 GB |
| `multimedia`: gluetun, qbittorrent, sonarr, radarr, lidarr, prowlarr, recyclarr, flaresolverr | Media: `downloads` | SSD 870 (configuration and databases) | about 0.9 GB with Seerr |
| `multimedia`: seerr | Media: `seerr` | SSD 870 | included above |
| `searxng`: flaresolverr (serves Claude Code) | Services: `flaresolverr` | Empty | - |
| Media library (`media` on IronWolf #1) | `media` and `media/incomplete` | In place | 4.0 TB |
| `searxng`: core, gluetun, valkey (unused), flaresolverr | Services: `searxng` (SearXNG and Gluetun); the FlareSolverr is the `flaresolverr` stack | Empty | - |
| `llm`: ollama, open-webui | GPU: `llm` | Empty; models downloaded again | - |
| `nextcloud`: AIO mastercontainer and `nextcloud-aio` | Personal Data: `nextcloud` (official image) | User files in place; database from the outage snapshot of the AIO dump; `secret`, `passwordsalt` and `instanceid` of the AIO `config.php` from the Secrets Repo (`secret` encrypts the TOTP secrets and app passwords); the AIO application folder is not migrated | 313 MB files, 123 MB database |
| `nextcloud-aio`: talk | Removed | Not migrated | - |
| `opt`: portfolio-app | Services: `portfolio` | Empty; image built again by the new CI into the Forgejo registry | - |
| Host: Samba | Samba LXC, `samba` dataset | Empty; the owner copies back what they want, outside this plan | - |
| Host: Webmin | Removed | - | - |
| Host: crons of `scripts/` | Doco-CD, restic, NUT, smartd, Grafana alerts | - | - |
| `tileserver-gl` (stopped) | Not migrated | Copied to the personal computer | 340 GB |

Every application comes back on the version it ran on the old install, so that its data and
dumps load as they are. Renovate updates resume in phase 3.

## 0. Triage

Copies off what belongs to no running service. The old install keeps running.

1. **Move the working clone** to the owner's personal computer, which is where the work on
   this repo happens from then on:
   - Copy the whole folder of the server's clone, not a new `git clone`: it carries the Issue
     Tracker (`.beads/`) and the local `research/*` branches. The old stash is dropped.
   - Make the issues repo: a git repo inside `.beads/` that tracks the tracker's export and
     its configuration, with the `research/*` branches pushed into it. It stays on the
     personal computer until the forge exists (phase 2).
   - Copy Claude Code's memory of this project into the memory folder of the new path, and
     its global settings and the `compare-prix` skill. The local settings of the clone and the
     session transcripts are not kept.
   - Once the copy is checked (same number of tickets), delete `.beads/` and that memory from
     the server, so that only one tracker is ever written. The server's clone is then used
     only by today's deployment, until the outage.
2. Copy to the owner's personal computer (about 0.55 TB free needed): the tileserver data
   (340 GB), the CS2 project (136 GB), the building data (12 GB), the Minecraft folder of
   `<home>` (worlds, servers, mod packs), the plain files of `<home>`, and the development
   folders that are not git projects.
3. Check every git project in the development folder of `<home>`: no unpushed commit, stash
   or untracked file worth keeping remains. Only projects already on GitLab move to the
   forge.
4. Nothing else is deleted, from either disk of the old install. On the SSD 870, what step 2
   copied, the orphan Docker volumes (about 140 GB), `/opt` and the caches of `<home>` stay
   until the SSD is wiped for the Backup Host. On IronWolf #1, what step 2 copied, the stale
   Immich copy of May 2026 (16 GB) and the empty folders belong to no dataset, so they stay
   aside at the renames of phase 2 and are erased when IronWolf #1 is wiped in phase 4.

- **Done when:** the working clone is on the personal computer, the copies are checked there
  (same file count and size), and every git project of `<home>` is checked.
- **Rollback:** not needed: the only deletion, the server's `.beads/` and memory, follows a
  checked copy.

## 1. Preparation

Everything that can be done while the old install keeps serving, so that the outage lasts
days, not weeks. On the old install, only reads and exports: every configuration change
(Immich videos on the CPU, search model, NUT) is made in the new stacks
only. The one exception is the rehearsal's network fix below.

1. **Playbooks**, developed against a nested Proxmox on the personal computer, with the
   Proxmox answer file. They build the whole of architecture.md except the `hdd` pool and what
   only exists with it (phase 4): the host (ARC at 10% of the installed memory, no swap,
   firewall, VPN Server, NUT, exporters, restic and resticprofile, vzdump, Samba LXC), the VMs
   (fixed memory sizes, zram, guest agent, Doco-CD, variables files). The
   nested Proxmox is a Hyper-V VM rebuilt from the answer file by a script; it gets its own
   inventory, with smaller VMs, no GPU passthrough, dummy secrets, and nothing that reaches a
   real outside service (tunnel, DDNS, B2, healthchecks.io, Discord): restic writes to a
   local repository there, the `cloudflared` and `cloudflare-ddns` stacks are not deployed, and
   the GPU VM's stacks run on the CPU, without `nvidia-gpu-exporter`.
   Its Doco-CD instances read `main` from the working clone, served read-only from the personal
   computer, so a local commit is enough to deploy there.
   The code lives in `ansible/` (playbooks, roles, the `prod` and `lab` inventories without
   private values; the old install's roles are renamed `ansible-ubuntu/`), `proxmox/` (answer
   file and ISO preparation) and `lab/` (the Hyper-V script). The private part of each
   inventory sits in the Secrets Repo, which Ansible reads as a second inventory source.
2. **Repo:** the stacks of `vms/` next to the old folders
   ([ADR 0008](../adr/0008-repo-layout-and-stack-conventions.md)), the Traefik route files,
   the Grafana alerts (memory pressure included), the resticprofile configuration, the
   Forgejo Actions workflows (written now, run in phase 2), `renovate.json` and CI adapted to
   `vms/`. The portfolio's `Dockerfile` moves into its own project. The old deployment keeps
   ignoring `vms/`. Each stack is deployed by Doco-CD in the nested Proxmox, one VM at a time,
   with synthetic data; only what needs an outside service is left unchecked there. Step 2.4 is
   played there too (the repo pushed to a Forgejo, `production` created by the workflow, the
   Doco-CD instances switched to it). The Immich and Nextcloud database migrations of step 2.5
   are rehearsed there with real database dumps, read from the old install, then deleted. Last,
   the nested Proxmox is rebuilt from nothing and every stack deployed again, without touching
   the code.
3. **Secrets Repo**, on the personal computer for now: every secret that is easy to replace is
   generated again; the keys that encrypt existing data are copied (Homarr's, and Nextcloud's
   `secret`); WireGuard keys and one pre-shared key per device are generated. The vault password
   and the recovery keys get their copies outside the home.
4. **Accounts:** a healthchecks.io account, the two Discord channels, and two new
   Cloudflare API tokens limited to the zone, one for Traefik (Zone:Read and DNS:Edit) and one for
   cloudflare-ddns (DNS:Edit).
5. **Exports and records:**
   - n8n workflows exported (webhook addresses removed).
   - The Cloudflare tunnel's ingress rules and the router's port forwards written down, to
     put them back on a rollback.
6. **Rehearsal**, one evening on the real hardware:
   - Before the old install shuts down, its network configuration matches the 2.5 GbE port
     by MAC, applied at the next boot only: the NVMe drives renumber the PCI buses, and with
     them the interface name (`enp3s0` became `enp5s0`).
   - Photograph the BIOS settings. Mount the two NVMe drives; unplug the SSD 870 and
     IronWolf #1.
   - Final BIOS settings: UEFI, CSM disabled. Install Proxmox from the answer file.
   - Dump the IOMMU groups. Pass the GPU through to a test VM that also mounts a dataset by
     virtiofs: both together, first.
   - Cable the server to the router's 10 Gbps port and check the 2.5 GbE link.
   - At the end: BIOS back to CSM and legacy boot, disks plugged back, the old Ubuntu boots
     unchanged. Proxmox stays installed on the NVMe drives.
   - A second evening only if something failed.
7. **Last step, 1 to 3 days before the outage:**
   - A full GitLab backup, kept off the server with its secrets file: the way back of
     [ADR 0003](../adr/0003-forgejo-as-the-forge.md). It restores only on the same version and
     edition.
   - The 20 projects imported with their issues and merge requests into a temporary Forgejo:
     a container on the old install, outside the repo, at the version the Forge VM will run
     and with its `SECRET_KEY` (Secrets Repo), so that its data, encrypted secrets included,
     moves as it is.
   - GitLab stopped.
   - **The freeze starts:** no CI, no Renovate, no deployment. Pushes go to the temporary
     Forgejo; an emergency is fixed by hand.

- **Done when:** the playbooks build the whole server from nothing in the nested Proxmox and
  Doco-CD deploys every stack of `vms/` there; the rehearsal passed (IOMMU, GPU and virtiofs
  together, link speed); the old install runs as before; the temporary Forgejo holds the 20 projects with their issues and merge requests;
  the GitLab backup is off the server.
- **Rollback:** before the outage, start GitLab again; the temporary Forgejo is dropped.

## 2. The outage

One continuous outage, from Ubuntu's shutdown to the reopening. Vaultwarden works only from
the clients' offline cache.

The data a stack needs is in place before Doco-CD first deploys that stack. Until the forge
is back, the Doco-CD instances read `main` from the GitHub mirror; the mirror's `main` is
brought up to date by hand before the shutdown, since GitLab no longer mirrors it.

1. **Start:**
   - Stop every service. Take the native dumps (Immich and Nextcloud databases, Vaultwarden,
     the temporary Forgejo).
   - One restic snapshot, the outage snapshot (about 37 GB): the dumps, the `immich` and
     `nextcloud` folders of IronWolf #1, and the Docker volumes that the new install copies
     from the SSD 870 (Plex, the *arr and qBittorrent, Seerr, Homarr, the temporary
     Forgejo). Its repository is on the SSD 870, with the dumps; it is then copied as it is to
     the personal computer (`E:\homelab-archive\`), and that copy passes a full check
     (data read) before the shutdown. Until the first nightly backup to B2 (phase 3), this
     copy is the only one of the data outside the server, beside `Server Backup Encrypted`
     on OneDrive.
   - Shut Ubuntu down.
2. **Host:**
   - BIOS in UEFI with CSM disabled; boot the Proxmox installed at the rehearsal. Ansible
     configures the host.
   - IronWolf #1 stays in ext4, mounted by the host. Its folders are renamed into the
     folders of the future datasets (`media`, `immich`, `nextcloud`), on the same filesystem,
     from a written list that also allows undoing them. The `samba` folder is created empty
     beside them, and `media/incomplete` inside `media`, with the owner of the media files
     (qBittorrent writes there as that user): finished downloads stay in `media/downloads`,
     where the libraries hardlink them. The
     old Immich database folder, the staging folder of the old backup script and the folders
     left by the triage (step 0.4) belong to no dataset: they stay aside and are not copied.
   - The SSD 870 stays plugged in; its LVM is mounted read-only by the host.
   - Network, firewall, VPN Server with the new keys, NUT. The UPS's USB cable can wait for
     phase 3: NUT's driver picks the UPS up on its own once it is plugged in.
   - Router: the WireGuard port forwarded to the host's address (the router does not list the
     host, which takes no DHCP lease, but forwards to its address all the same). Plex's port
     waits for the GPU VM: the router only forwards to a device it has seen.
3. **Platform VM,** on the old server's address: Traefik and CrowdSec (new bouncer key),
   cloudflared (ingress rules recreated by hand, every rule to `http://localhost:8000`,
   Traefik's `public` entrypoint), cloudflare-ddns. The Cloudflare DNS record of the private
   names: `*.<private-zone>` to the Platform VM's address.
4. **Forge and Runner VMs:**
   - The temporary Forgejo's data copied as it is (same version) from the SSD 870.
   - The Forge VM's Doco-CD starts from the GitHub mirror, then reads Forgejo.
   - The Secrets Repo and the issues repo are pushed to Forgejo.
   - The runners start. This repo made public, the `ci-bot` account, CI secrets and variables,
     the protection of `production`, push mirrors (this repo and the projects mirrored today),
     the Services VM's registry token and Discord notifications are set by hand
     (`.forgejo/README.md`); the schedules are in the workflow files. Renovate's account,
     tokens and variables wait for step 3.5.
   - The first pipeline on `main` creates `production`; Ansible then points every Doco-CD at
     Forgejo's `production`.
   - The freeze ends for CI; Renovate stays off.
5. **Personal Data VM:**
   - Restore the databases and Vaultwarden from the outage snapshot, read from the SSD 870
     (mounted read-only).
   - Immich: its database moves from Postgres 14 to the Postgres of the new stack, without the
     unused `vectors` extension (pgvecto.rs), which the new image lacks; Immich moves the file
     paths to its new location at its first start. Videos are converted by the CPU.
   - Nextcloud: from AIO to the official image, on the AIO's major version, with the user
     files in place and the database from the AIO dump. The App Store apps that hold data
     (Calendar, Contacts, Deck, Notes, Tasks) are installed again; Talk, the push service and
     the AIO's own app are disabled.
   - The nightly backups start, to a local repository on `rpool` (a disk other than
     IronWolf #1), with their healthchecks.io check. No copy leaves the server each night
     until B2 is opened (phase 3): a risk accepted for those weeks.
6. **GPU VM:** Plex with its metadata from the SSD 870, and 32400 forwarded to the VM; Immich machine learning with the new
   search model, then Smart Search run again on every photo; Ollama and Open WebUI empty, the
   default model downloaded.
7. **Reopening:** the owner checks the photos and their search, Vaultwarden and Nextcloud from
   a user's device, then decides to reopen. **The reopening is the point of no return.**

- **Done when:** the services of the Platform, Forge, Runner, Personal Data and GPU VMs work
  for the users, and a nightly backup to the local repository succeeded.
- **Rollback, until the reopening:** undo the renames from the written list, put the router's
  port forwards and the Cloudflare ingress rules back as written down, shut the host down, BIOS
  back to CSM and legacy boot, boot the old Ubuntu from the SSD 870. It comes back as it was
  during the freeze. After the reopening, problems are fixed forward.

## 3. Stabilization

1. **Monitoring VM:** Prometheus, Grafana with its alerts, Apprise, Dozzle; healthchecks.io
   receives the heartbeat. A test alert reaches each Discord channel.
2. **Media VM:** `downloads` and `seerr`, with their configuration from the SSD 870. The API
   keys of Radarr and Sonarr in the variables file are checked against their `config.xml`.
   Then, in the applications: qBittorrent keeps incomplete torrents in `/data/incomplete`;
   Seerr reaches Radarr and Sonarr at `host.docker.internal`, and Plex, like the *arr, at the
   GPU VM's address. Gluetun's logs show the forwarded port, and qBittorrent's interface
   answers through Traefik. The production override that empties the VM's dumps
   (`vms_overrides` in `ansible/inventories/prod/group_vars/all/vms.yml`, there since step 2.5
   because a missing dump fails the night) is removed, then `backups.yml` is run, so that the
   nightly backup takes its dumps.
3. **Services VM:** Homarr (board from the SSD 870), SearXNG, FlareSolverr, and the portfolio
   once its project's CI has released the image into the registry: a tag `v0.1.0`, the version
   `vms/services/portfolio` names. The project's `.gitlab-ci.yml` is then deleted. A search on
   SearXNG returns results (its engines answer through the tunnel), and so does a web search
   from Open WebUI, which reads it at the Services VM's address. Claude
   Code's SearXNG and FlareSolverr addresses on the personal computer are pointed at them;
   until then the `compare-prix` skill only works from a session on the old install.
4. **Checks on the whole server:** the UPS on USB, seen by NUT with its low-battery threshold,
   then a power cut test (NUT shuts the guests and the host down, the BIOS powers the server
   on again); a weekly vzdump, written to a `vzdump` folder on
   IronWolf #1 until the pool exists.
5. **Renovate:** its bot account, tokens and variables set (steps 4 to 7 of
   `.forgejo/README.md`), and branch automerge checked on Forgejo (it waits for the pipeline)
   before Renovate is turned back on, by the repository variable `RENOVATE_ENABLED`. Updates of the
   applications resume.
6. **Clean-up:** once every stack of `vms/` runs, the old folders (`stacks/`,
   `stacks-unused/`, `infrastructure/`, `deployments/`, `scripts/`,
   `ansible-ubuntu/`) and `.gitlab-ci.yml` are deleted from the repo. The old Cloudflare API
   token, shared by the old DDNS and Traefik, and the old Gmail app password of the portfolio
   are revoked.
7. **B2:** a Backblaze B2 bucket in Toronto with a key that cannot hard-delete and the 30-day
   lifecycle rule, and its own healthchecks.io check. The nightly backups send to B2 as well;
   the local repository stays beside it until the Backup Host replaces it. Once a night has
   reached B2, the copy of the outage snapshot on the personal computer can be deleted.
8. **Samba LXC:** created by `samba.yml`. From Windows, the owner's account writes to `files` and
   reads `media`. The folders left by the triage (tileserver, CS2 and building data, about
   490 GB) are moved into `samba`, so phase 4 copies them with it.

- **Done when:** every stack of architecture.md runs from `vms/`, the alerts reach Discord,
  Renovate merges on its own, the old folders are gone, a nightly backup to B2 succeeded, the
  file share answers from Windows.
  architecture.md becomes `Archived`.

## 4. Pool

Triggers, all three: the services are stable on Proxmox, a restore succeeded (the one of
phase 2 counts), and the three new IronWolf disks are bought and burned in. Planned outage
of the Media and Personal Data VMs only.

1. Create the `hdd` RAIDZ2 degraded: the three new disks plus a sparse file of the exact size
   of IronWolf #1, taken offline at once.
2. Create the datasets with their properties (architecture.md, section 3).
3. Copy each folder of IronWolf #1 into its dataset: a first pass with everything running,
   then a final pass with the Media and Personal Data VMs stopped. The `vzdump` folder too.
4. Point the virtiofs sources and the Samba LXC at the datasets; start the two VMs again and
   restart the GPU VM and the Samba LXC on the new sources.
5. Wipe IronWolf #1, then replace the sparse file with it in the pool. Only one more disk
   failure is tolerated until the resilver ends (a few hours).
6. The media quota, the sanoid snapshots and the `hdd` alerts start, from playbooks extended
   for the pool.

- **Done when:** the resilver is done, the pool is healthy with four disks, the services read
  and write the datasets, and sanoid took its first snapshots.
- **Rollback:** until IronWolf #1 is wiped, point the virtiofs sources back at its folders.
  After that, none: the B2 and local copies cover the Critical Data, the media is downloaded again.

## 5. After the pool

1. The one-way copy of OneDrive (about 800 GB) into its own location of the `nextcloud`
   dataset, excluded from the backups. It waits for the pool so it is not copied twice.
2. `Server Backup Encrypted` is deleted from OneDrive once 30 nights in a row reached B2 and
   the restore of phase 2 succeeded.

- **Done when:** the OneDrive copy is complete and visible in Nextcloud, and the old OneDrive
  backup is gone. This file becomes `Archived`.

## Backup Host, outside the sequence

At a time the owner picks, once the SSD 870 is free: no longer needed for the rollback (after
the reopening) nor as a read-only source (after phase 3). Until then, the nightly backups go
to B2 and to the local repository on `rpool`.

1. Unmount the SSD 870 and take it out of the server. Wipe it.
2. Put it in the Dell as its only disk. Install Ubuntu 26.04; Ansible, whose playbook for
   the Backup Host is written at this point, configures the rest:
   rest-server in append-only mode, its own pruning key, the firewall, the RTC wake before
   02:00 and Wake on LAN as the fallback.
3. Add the Backup Host to the nightly backups and its check to healthchecks.io, in place of
   the local repository on `rpool`, which is deleted after that night.

- **Done when:** a night sent the Critical Data to both repositories, and the Backup Host woke
  itself, pruned and powered itself off.
- **Rollback:** take the Backup Host out of the nightly backups; B2 alone keeps them going.
