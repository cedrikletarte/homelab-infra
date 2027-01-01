# New server: target architecture

- **Status:** In execution

What the new server looks like once the migration is done: what is configured, with
which values. The reasons for a decision live in its ADR in `docs/adr/`; this file only
links to it. A decision without an ADR gets one sentence of reason when the value would
surprise without it. How to get there is in [migration.md](migration.md).

While this file is `Draft` or `In execution`, it is the reference for the values below,
and it is corrected whenever reality contradicts it. Once it is `Archived`, at the end of
the stabilization, the code is the source of truth: the Ansible inventory (VM sizes, ARC,
datasets) and `vms/` (stacks).

Private values (addresses, domain, user names, real paths, serial numbers) are written as
placeholders such as `<platform-vm-ip>`. Their real values are in the Secrets Repo
([ADR 0006](../adr/0006-secrets-in-a-private-repo.md)).

## 1. Hardware

### In place

| Part | Model |
|---|---|
| CPU | AMD Ryzen 9 3900X (12 cores, 24 threads, no integrated GPU) |
| Motherboard | ASUS ROG Crosshair VIII Hero WiFi (X570), 8 SATA ports |
| Memory | 64 GB DDR4-3200 non-ECC: two 2 x 16 GB Corsair kits, of two references (CMW32GX4M2E3200C16, CMW32GX4M2Z3200C16); the server entered service on the first one |
| GPU | NVIDIA RTX 2080 Ti 11 GB |
| NVMe | 2 x Samsung 9100 Pro 1 TB, on the onboard M.2 slots (PCIe 4.0) |
| HDD | 4 x Seagate IronWolf 8 TB CMR (ST8000VN004 or equivalent) |
| Case | Fractal Define 7 |
| UPS | CyberPower GX1500U-FC, USB to the Hypervisor Host |
| Router | Bell Hub 4000; the server is cabled to its 10 Gbps port (2.5 GbE link) |

- **BIOS:** UEFI boot with CSM disabled. The IOMMU groups are dumped on the final BIOS
  before the GPU passthrough is relied on, and again after every BIOS update
  ([ADR 0010](../adr/0010-proxmox-host-with-fixed-vm-sizes-on-64-gb.md)).
- **Power:** the server is on the UPS; the router and the switch are not. The BIOS powers
  the server on when the power comes back.
- **Not on the new server:** the Samsung 870 500 GB SATA SSD goes to the Backup Host
  ([ADR 0002](../adr/0002-storage-layout.md)).

### Planned purchases

| Purchase | Trigger | Notes |
|---|---|---|
| 3 x IronWolf 8 TB CMR | Before the pool phase of the migration; buying time is free | Ideally from two sellers, for different batches. Burned in on arrival (long SMART test and a destructive write test), while the warranty can still be used. |

Nothing else is bought: no disk for the Backup Host (it reuses the SATA SSD), no 2.5 GbE
switch (the server uses the router's fast port).

## 2. Hypervisor Host

- **Proxmox VE 9.x** on bare metal, running only Proxmox, ZFS and guests
  ([ADR 0010](../adr/0010-proxmox-host-with-fixed-vm-sizes-on-64-gb.md)).
- **Install:** Proxmox's automated installer, with an answer file in this repo that holds
  no secret and selects only the two NVMe drives
  ([ADR 0004](../adr/0004-ubuntu-vms-managed-by-ansible.md)).
- **Configuration:** Ansible, run from the owner's personal computer, never from the server
  or from CI ([ADR 0004](../adr/0004-ubuntu-vms-managed-by-ansible.md)).
- **ZFS ARC:** capped at 10% of the installed memory, set by Ansible so it follows a memory
  upgrade (about 6.2 GiB on 64 GB).
- **Swap:** none on the host. KSM stays enabled.
- **Packages:** Proxmox's no-subscription repository; the enterprise ones are turned off.
- **SSH:** by key only, root included; the Proxmox UI keeps root's password.
- **Firewall:** the Proxmox firewall is enabled for the host and every guest, and refuses
  every connection that section 4 does not list
  ([ADR 0007](../adr/0007-network-and-access.md)).
- **VPN Server:** WireGuard on the host, one pre-shared key per device, owner only, LAN
  traffic only by default (full tunnel available per device)
  ([ADR 0007](../adr/0007-network-and-access.md)). The tunnel uses an uncommon subnet,
  `<vpn-subnet>`, so it does not clash with the network a device connects from. Its traffic
  reaches the LAN behind the host's address, since the router has no route to the tunnel: the
  guests see a device as the host. Each device's configuration is written on the personal
  computer by an Ansible operation, the phone's shown as a QR code, and deleted once imported.
- **UPS:** NUT, with the UPS on USB, read by the host only. On battery, the host shuts the
  guests down and then itself when the battery level reaches 50%. The threshold is a starting
  value, adjusted once the runtime is measured. The UPS then cuts its output and restores it
  when the power comes back, so the server starts again even if the power returned during the
  shutdown.
- **Also on the host:** the Samba LXC (section 5), the backup jobs (restic, sanoid, vzdump,
  section 9) and the metric exporters (section 10), all installed by Ansible since the host
  has no Docker.
- **Updates:** started by hand about once a month, with one command and a notice to the
  users. The same maintenance updates Doco-CD and the CI runners
  ([ADR 0004](../adr/0004-ubuntu-vms-managed-by-ansible.md),
  [ADR 0005](../adr/0005-doco-cd-in-each-vm.md)).

## 3. Storage

Layout and dataset properties: [ADR 0002](../adr/0002-storage-layout.md).

### Pools

| Pool | Disks | Layout | Holds |
|---|---|---|---|
| `rpool` | 2 x NVMe 1 TB, whole drives | ZFS RAID1, from the installer | Proxmox and every VM disk |
| `hdd` | 4 x 8 TB | RAIDZ2 (about 14 TiB) | The datasets below |

- `ashift=12` on both pools, `autotrim=on` on `rpool`.
- Scrub: Proxmox's default monthly scrub of both pools.
- No special vdev, L2ARC, SLOG or encryption at rest.

### Datasets on `hdd`

All datasets: `compression=lz4`, `atime=off`. Each one is created with its properties
before any data is written.

| Dataset | Holds | `recordsize` | Snapshots (sanoid) | Mounted in |
|---|---|---|---|---|
| `media` | Libraries and finished downloads | 1M | No | Media VM (read-write), GPU VM (read-only), Samba LXC (read-write) |
| `media/incomplete` | Torrents in progress | 16K | No | Media VM (read-write) |
| `immich` | Photo originals | 1M | Daily, kept 30 days | Personal Data VM |
| `nextcloud` | Nextcloud user files | default | Daily, kept 30 days | Personal Data VM |
| `samba` | The file share | default | Daily, kept 30 days | Samba LXC |
| `vzdump` | Weekly VM backups | default | No | Host only |

- `media/incomplete` is ADR 0002's `media-incomplete`, nested under `media` so that one
  quota covers the whole media branch.
- **Quota:** on `media`, set to keep about 15% of the pool free, raised at each expansion.
- **Growth:** one disk at a time, by RAIDZ expansion.

## 4. Network and access

Network, firewall, reverse proxy, DNS and VPN: [ADR 0007](../adr/0007-network-and-access.md).

### Addresses

Every machine is on the LAN, with a fixed address set by Ansible. There is one Proxmox
bridge, no VLAN and no second network. The homelab's addresses are below the router's DHCP
range, which starts at `<dhcp-range-start>`, so the router never leases them to another
device: the router does not reserve an address for a device that never took a lease, which
a guest with a fixed address never does. Ansible refuses to create a guest whose address
already answers on the LAN. The range is the router's configuration, redone by hand if the
router is reset or replaced.

Each guest's MAC is fixed in Ansible from its vmid (`guest_mac_prefix`), so that a guest
created again is the same device for the router, whose port forwards name a device.

| Machine | Address |
|---|---|
| Hypervisor Host (Proxmox UI, SSH, WireGuard) | `<host-ip>` |
| Platform VM | `<platform-vm-ip>` |
| Other Role VMs | `<monitoring-vm-ip>`, `<forge-vm-ip>`, `<runner-vm-ip>`, `<media-vm-ip>`, `<personal-data-vm-ip>`, `<gpu-vm-ip>`, `<services-vm-ip>`, `<assistant-vm-ip>` |
| Samba LXC | `<samba-ip>` |
| Backup Host | `<backup-host-ip>` |

### Ports open on the router

| Port | To | For |
|---|---|---|
| `<wireguard-port>`/udp | Hypervisor Host | VPN Server |
| 32400/tcp | GPU VM | Plex |

Everything else that is public goes through the Cloudflare tunnel.

### Public Access

- **Tunnel:** cloudflared in the Platform VM, on the VM's own network, a remotely managed
  tunnel whose ingress rules live in the Cloudflare dashboard. Every ingress rule points to
  Traefik's public entrypoint, `http://localhost:8000`.
- **Edge Rules:** geo-block and login rate limit in the Cloudflare dashboard, unchanged.
- **Uploads:** Cloudflare refuses requests above 100 MB. Large files are sent through the
  private names, at home or over the VPN.

### Private Access

- **Names:** `<service>.<private-zone>`, where `<private-zone>` is `home.<domain>`: one public
  DNS record at Cloudflare, `*.<private-zone>`, that points to Traefik's LAN address. No local
  DNS server.
- **The VPN name** `<vpn-name>` is kept up to date by cloudflare-ddns in the Platform VM.
- **Administration by address:** the Proxmox UI and SSH to every machine stay reachable by
  address, without the Platform VM or the Internet.

### Traefik

- One Traefik, in the Platform VM, with two entrypoints: `public`, plain HTTP published on the
  VM's loopback only, so that cloudflared is its only client (Cloudflare speaks TLS to the
  visitor), and `private`, HTTPS on the LAN address. Port 80 on the LAN address redirects to
  `private`.
- One route file per service, in `vms/platform/traefik/routes/`, with addresses and the
  domain read from the VM's variables file by Traefik's templating. No Docker labels, no
  Docker socket ([ADR 0008](../adr/0008-repo-layout-and-stack-conventions.md)).
- One wildcard certificate, `*.<private-zone>`, from Let's Encrypt through the Cloudflare DNS
  challenge, since the private names cannot be reached by an HTTP challenge; the names of the
  services stay out of the Certificate Transparency logs. Traefik and cloudflare-ddns each
  have their own Cloudflare token.
- CrowdSec, in Traefik's stack, reads the access log of the `public` entrypoint only (the LAN
  is not logged) and blocks through its bouncer in Traefik, which the entrypoint applies to
  every public route. The visitor's address is the `Cf-Connecting-Ip` header that cloudflared
  sets: Traefik only sees cloudflared.

### Firewall flows

Every flow not listed is refused. The Runner, Media and Assistant VMs cannot open connections to the
rest of the LAN apart from the flows below. Forgejo's web UI, API and registry have one
address, its private name (`ROOT_URL`), so everything but SSH git and Doco-CD's reads reaches
it through Traefik.

| From | To | For |
|---|---|---|
| The whole LAN, the VPN | Every machine, Proxmox API | SSH, Ansible, Proxmox UI |
| Internet | Hypervisor Host | WireGuard |
| Internet, LAN, VPN | GPU VM | Plex |
| LAN, VPN | Platform VM (Traefik `private`) | Private names |
| LAN, VPN | Forge VM (port 2222) | SSH git |
| LAN, VPN | Samba LXC | File share |
| Platform VM (Traefik) | Each routed service | Routes |
| Monitoring VM | Every VM, the host | Exporters, Doco-CD metrics, Dozzle agents, Traefik, CrowdSec, Mail Gatekeeper metrics |
| Every VM with Doco-CD | Monitoring VM (Apprise) | Deployment notifications |
| Every VM with Doco-CD | Forge VM | Reading the repo, without an account and without Traefik |
| Runner VM, Services VM, Assistant VM | Platform VM (Traefik `private`), then Forge VM | Registry (push from Runner, pull from the others). In the Assistant VM, Docker only: refused to the containers |
| Runner VM | Platform VM (Traefik `private`), then Forge VM | Fetching jobs, checkouts, pushing `production` |
| Personal Data VM (Immich) | GPU VM | Immich machine learning |
| Services VM (Homarr) | GPU VM, Media VM | Plex, qBittorrent, Prowlarr, Radarr, Sonarr |
| Services VM (`connections`) | Media VM | Seerr, Radarr, Sonarr |
| Services VM (Homarr) | Hypervisor Host | Proxmox API, read-only |
| Media VM (Seerr, the *arr) | GPU VM | Plex |
| Assistant VM (Hermes) | GPU VM | The proxy in front of Ollama |
| Assistant VM (Hermes) | Services VM, Media VM, Monitoring VM | SearXNG, the Mail Gatekeeper and the gateway of the connections, FlareSolverr, Prometheus |
| Assistant VM (Hermes) | Owner's personal computer | The voice: transcription and speech |
| Owner's personal computer | Services VM | FlareSolverr |
| Hypervisor Host | Every VM | SSH for backup dumps |
| Hypervisor Host | Backup Host | rest-server |

Nothing else reaches the Backup Host.

## 5. VMs

Topology and sizing rules: [ADR 0010](../adr/0010-proxmox-host-with-fixed-vm-sizes-on-64-gb.md),
[ADR 0012](../adr/0012-the-gpu-vm-takes-8-gib-more-for-the-llm.md) for the GPU VM's memory,
[ADR 0013](../adr/0013-one-local-hermes-with-a-mail-gatekeeper.md) for the Assistant VM and the Media VM's,
and [ADR 0015](../adr/0015-three-vms-give-4-gib-back-to-the-host.md) for the sizes of Personal Data, Forge and Runner.
Guest OS and tooling: [ADR 0004](../adr/0004-ubuntu-vms-managed-by-ansible.md).

| VM | RAM (GiB) | vCPUs | System disk | Data disk | Host datasets (virtiofs) | GPU | Doco-CD |
|---|---|---|---|---|---|---|---|
| Platform | 2 | 2 | 20 GiB | 10 GiB | none | no | yes |
| Monitoring | 3 | 2 | 20 GiB | 30 GiB | none | no | yes |
| Forge | 2 | 2 | 20 GiB | 40 GiB | none | no | yes |
| Runner | 3 | 6 | 60 GiB | none | none | no | no |
| Media | 6 | 4 | 20 GiB | 40 GiB | `media`, `media/incomplete` (read-write) | no | yes |
| Personal Data | 4 | 6 | 20 GiB | 50 GiB | `immich`, `nextcloud` | no | yes |
| GPU | 20 | 6 | 20 GiB | 120 GiB | `media` (read-only) | RTX 2080 Ti | yes |
| Services | 3 | 2 | 20 GiB | 20 GiB | none | no | yes |
| Assistant | 3 | 2 | 20 GiB | 30 GiB | none | no | yes |
| **Total** | **46** | | | | | | |

- **Memory:** every VM has a fixed size, with no automatic ballooning. The VMs (46 GiB), the
  host (about 2.5 GiB) and the ARC (6.2 GiB) leave about 8 of the 62.7 GiB the host sees, for
  its page cache. Every VM but the GPU VM, whose memory VFIO pins, keeps
  the balloon device, at its full size. A new size applies once the VM is stopped and started
  from Proxmox; a reboot from inside the VM does not apply it.
- **vCPUs and disk sizes** are starting values: the CPU overcommit is harmless at the measured
  load, and a disk grows with one setting (it cannot shrink). The Runner's system disk is
  large because it holds the image build cache; the GPU VM's data disk holds the LLM and
  Immich models.
- **GPU VM:** the whole 2080 Ti is passed through (VFIO). It is the machine's only GPU, so
  the host keeps no driver or framebuffer on it: nouveau is blacklisted and the kernel starts
  with `initcall_blacklist=sysfb_init` (without them, the VM does not see the GPU). The read-only `media` comes from a
  read-only bind mount on the host, since virtiofs has no read-only option. If virtiofs and
  the GPU passthrough do not work together in this VM, NFS from the host replaces virtiofs
  there.
- **Samba LXC:** not a VM: an unprivileged container on the host with no Docker, Ubuntu 26.04
  from Proxmox's template, 512 MiB and 1 vCPU
  ([ADR 0010](../adr/0010-proxmox-host-with-fixed-vm-sizes-on-64-gb.md) allows LXC for this case). It
  shares `samba` as `files` and `media` as `media`, both read-write (in `media` it writes as the
  *arr's uid and gid, since they own the library), to the owner's account only, over SMB 3 on port 445. The shares are mapped by
  address: no NetBIOS and no network discovery. It holds no data and is rebuilt by Ansible,
  so it is not in the vzdump. It updates itself at night, in the slot after the VMs'.
- **Experiment VM:** at most one at a time, of 8 GiB at most, stopped when not in use,
  never the GPU, no Doco-CD. The GPU VM goes back to 12 GiB while it runs (ADR 0012).

### Settings common to every VM

- Ubuntu 26.04 LTS, from Ubuntu's cloud image and cloud-init, created and configured by
  Ansible.
- Two disks on `rpool`: a disposable system disk, and a data disk (none on the Runner) for
  Docker's and containerd's data, and for the files Ansible writes for the containers (Doco-CD's
  and the variables file): when the VM is recreated, Docker starts the containers again before
  Ansible writes anything else. Recreating a VM is one command that replaces the system disk
  and keeps the previous one until the new one works.
- zram swap sized at half of the VM's memory.
- QEMU guest agent, so that vzdump can freeze the filesystems.
- Automatic updates at night, Docker and the NVIDIA driver included, with reboots one VM at a
  time after the backups (section 9). Docker major versions and new NVIDIA driver branches are
  started by hand.
- `vms/common/`: node-exporter, cAdvisor and the Dozzle agent, one stack each, without
  variables. Doco-CD deploys it on every VM that has Doco-CD; Ansible starts it on the Runner
  VM.
- One variables file per VM, written by Ansible outside the repo (section 8).
- Docker's networks in a range of their own, apart from the LAN and the VPN: Docker's default
  ranges reach the LAN's after a few stacks.

## 6. Services

Stack conventions: [ADR 0008](../adr/0008-repo-layout-and-stack-conventions.md). Every
application is a stack in `vms/<vm>/<stack>/`, with its own Dedicated Database and cache.

Data: **Critical** is copied every night (section 9); **media** is re-downloadable;
**none** holds nothing that is not rebuilt or downloaded again.

| VM | Stack | Contains | Access | Data |
|---|---|---|---|---|
| Platform | `traefik` | Traefik, route files, CrowdSec (Traefik's bouncer blocks everything without it) | Private (dashboard) | none |
| Platform | `cloudflared` | Cloudflare tunnel | none | none |
| Platform | `cloudflare-ddns` | DDNS for the VPN name | none | none |
| Monitoring | `prometheus` | Prometheus | Private, behind a login in Traefik | none |
| Monitoring | `grafana` | Grafana, provisioned dashboards and alerts | Private | none |
| Monitoring | `apprise` | Notification relay for Doco-CD | none | none |
| Monitoring | `dozzle` | Dozzle UI, actions disabled | Private, behind its own login | none |
| Forge | `forgejo` | Forgejo LTS, SQLite, registry | Private (web, SSH git) | Critical |
| Media | `downloads` | Gluetun, qBittorrent, Sonarr, Radarr, Lidarr, Prowlarr, Recyclarr, FlareSolverr | Private | media; configuration Critical |
| Media | `seerr` | Seerr | Public (tunnel) | Critical |
| Personal Data | `immich` | Immich server, Postgres, Valkey | Public (tunnel), private | Critical |
| Personal Data | `nextcloud` | Nextcloud (official image) and its cron, Postgres, Valkey | Public (tunnel), private | Critical |
| Personal Data | `vaultwarden` | Vaultwarden | Public (tunnel), private | Critical |
| GPU | `plex` | Plex (Plex Pass) | Public (router port) | Critical, without the metadata (rebuilt from media) |
| GPU | `immich-ml` | Immich machine learning | none (reached by Immich) | none |
| GPU | `llm` | Ollama, a proxy in front of it | none (reached by Hermes) | none |
| GPU | `nvidia-gpu-exporter` | GPU metrics | none (reached by Prometheus) | none |
| Services | `homarr` | Homarr | Private | Critical |
| Services | `searxng` | SearXNG, its own Gluetun | Private | none |
| Services | `portfolio` | Portfolio (Custom App) | Public (tunnel) | none |
| Services | `mail-gatekeeper` | Mail Gatekeeper (our own code) | Private (the Absence Summary only) | none (rebuilt from the mailbox) |
| Services | `connections` | The gateway of Hermes's connections (agentgateway), our own tools | none (reached by Hermes) | none |
| Services | `flaresolverr` | FlareSolverr for Claude Code | Private (one machine) | none |
| Assistant | `hermes` | Hermes (Custom App), the owner's assistant | Private | Memory and scheduled tasks Critical |
| Host | Samba LXC | Shares `samba` and `media` | Private | none (`samba` is not Critical, section 9) |

### Notable settings

- **Immich:** machine learning runs in the GPU VM with the `ViT-B-16-SigLIP__webli` search
  model, chosen for French queries. Videos are converted by the CPU in the Personal Data VM;
  only machine learning uses the GPU; both, and the address of machine learning, are settings of
  Immich's administration, kept in its database. Originals live in the `immich` dataset, the
  database, thumbnails and converted videos on the VM disk. Its own Postgres 18.
- **Nextcloud:** the official image in an ordinary compose file, without the Docker socket,
  with its own Postgres 18 and a second container of the same image for the background jobs. Its
  settings are a configuration file in the repo, which wins over the `config.php` Nextcloud
  writes; the AIO's `secret`, `passwordsalt` and `instanceid` come from the variables file. Major
  versions are merged by hand, one at a time. Nextcloud Talk is not installed and port
  3478 is never opened. A one-way copy of OneDrive (its originals stay on OneDrive) lives in a
  separate location of the `nextcloud` dataset, excluded from the backups.
- **Vaultwarden:** for people only, never a source of secrets for the infrastructure
  ([ADR 0006](../adr/0006-secrets-in-a-private-repo.md)).
- **GPU in the containers:** the GPU VM runs Ubuntu's server driver (open kernel modules,
  prebuilt for Ubuntu's kernel) and NVIDIA's container toolkit, whose runtime is Docker's
  default there: a container gets the GPU by setting `NVIDIA_VISIBLE_DEVICES`, and the same
  compose file runs on the CPU in the nested Proxmox.
- **Plex:** transcodes on the GPU (NVENC) and reads `media` read-only. It runs on the VM's own
  network rather than its stack's, as on the old install, to tell local clients from remote
  ones; the firewall only lets 32400 in.
- **Ollama:** default model `qwen4:35b-a3b`, split between the GPU and RAM, with `qwen3.5:9b` as
  the fallback ([ADR 0012](../adr/0012-the-gpu-vm-takes-8-gib-more-for-the-llm.md)); one model in
  memory, unloaded after 5 minutes, 4 GiB of VRAM asked to be left free for Plex and Immich
  (`LLAMA_ARG_FIT_TARGET`). Its API is not published: Hermes reaches it
  through a proxy that asks for a token and lets only `/v1/chat/completions` through (ADR 0011). One request at a time, of 65,536 tokens.
  Models are downloaded again, not backed up. `nvidia-persistenced` runs before the containers
  start. The GPU keeps its stock power limit (260 W).
- **Gluetun** (in `downloads` and `searxng`): PIA over WireGuard, much faster than OpenVPN;
  port forwarding for `downloads`, handled by Gluetun. Pinned to a release tag, updated by
  hand. Its configuration, `wg0.conf` and the PIA server name (`SERVER_NAMES_SECRETFILE`),
  lives on the VM's data disk, outside the repo and the backups. An Ansible role installs the
  generator (`pia_wireguard.sh`) and a watchdog, run every minute by a systemd timer. The
  role generates the configuration when it is missing. The watchdog makes a new one when
  Gluetun has been unhealthy for 10 minutes (PIA retired the server or dropped the key), then
  restarts Gluetun and the containers that share its network, without Doco-CD. It does the
  same for a healthy Gluetun that has had no forwarded port for 10 minutes, and drops the
  saved port signature: v3.41.3 alters one PIA signature in ten, and keeps it. It gives the
  port to qBittorrent again when nobody listens on it. It also
  restarts any of those containers started before Gluetun, which lose their network
  otherwise. Repairs go to the activity channel, failures to the alerts channel, through
  Apprise.
- **Downloads:** the `media` dataset is `/data` in every container, as on the old install, so
  the paths in the copied databases still hold. qBittorrent keeps torrents in progress in
  `media/incomplete` (`/data/incomplete`) and moves them to `/data/downloads` when finished,
  where the *arr hardlink them into the libraries. Seerr, a stack of its own, reaches Radarr
  and Sonarr through their ports published on the VM.
- **SearXNG:** no limiter, so no Valkey: the instance is private. No contact URL either, which
  Wikipedia, Wikidata and OpenStreetMap require: those engines stay off, and the instance stays
  anonymous, as on the old install. JSON results for Hermes and Claude Code.
- **Homarr:** the old install's database and its encryption key are kept, the board redone for
  this server: one tile per service, by its private name (Seerr by its public one, Proxmox
  by the host's address). No Docker socket, so no container widget: the host, the VMs and the
  Samba LXC show through Homarr's Proxmox integration instead, with the read-only account
  `homarr@pve` (role `PVEAuditor`, made by `pve_base`) and an API token made by hand, which
  only Homarr keeps (encrypted).
- **Mail Gatekeeper:** what Hermes sorts the email through
  ([ADR 0013](../adr/0013-one-local-hermes-with-a-mail-gatekeeper.md)), in place of Jarvis Server
  ([ADR 0011](../adr/0011-jarvis-server-as-a-custom-app.md)). Only it has the Gmail secret. It serves
  the Absence Summary, which the owner's personal computer reads at `jarvis.<private-zone>` with a
  token. Its sorting rules are a file of the Secrets Repo, delivered by `ansible/mail-rules.yml`.
- **Connections:** what Hermes reaches the owner's applications through
  ([ADR 0014](../adr/0014-one-gateway-for-the-connections-of-hermes.md)). The gateway holds every access and lets through
  the tools it names, nothing else. Adding one: `vms/services/connections/README.md`.
- **Dozzle:** the UI in the Monitoring VM reads the agent of every VM. Logs can hold secrets
  and the private names are open to the whole LAN: Dozzle has one read-only account, and
  Prometheus, which has no login, gets one from Traefik. Grafana has its own.
- **Unhealthy containers:** restarted by Doco-CD (its default), databases included; no
  autoheal. Except in `downloads` and `searxng`, where Doco-CD's restart is turned off
  (`.doco-cd.yml`): a plain restart of Gluetun cuts off the containers that share its
  network, and Gluetun repairs a short outage by itself. The Gluetun watchdog takes over there.

### Every stack

- The stack is named after its folder; no `container_name`.
- A healthcheck whenever the image allows one.
- `cap_drop: ALL` and `no-new-privileges`, as today.
- Images pinned to a version, updated by Renovate.
- Named volumes created by Compose; large files in the host datasets, by absolute path.
- One network per stack; between stacks, a published port opened by the firewall to the
  machines that need it.

### Removed

GitLab (replaced by Forgejo), Portainer (replaced by Dozzle), Nextcloud AIO (replaced by the
official image), n8n (each tool notifies Discord directly), Nextcloud Talk, Webmin, the
shared Postgres, the WireGuard container (the VPN Server moves to the host), the
smartctl-exporter container (the host's exporters replace it), and the bash scripts of
`scripts/` (replaced by Doco-CD, restic, NUT, smartd and Grafana alerts).

## 7. Delivery

Forge and CI: [ADR 0003](../adr/0003-forgejo-as-the-forge.md). Deployment:
[ADR 0005](../adr/0005-doco-cd-in-each-vm.md). Repo layout:
[ADR 0008](../adr/0008-repo-layout-and-stack-conventions.md).

- **Forgejo** (LTS line) in the Forge VM, one user, registration closed. It holds the 19
  personal projects, this repo, the Secrets Repo and the issues repo.
- **Issues repo:** the Issue Tracker's export, a private repo kept inside the tracker's folder
  in the owner's working clone, on the personal computer, and never pushed to GitHub. It is
  pushed at the end of each working session, and its backup is Forgejo's.
- **CI:** Forgejo Actions, with two runners in the Runner VM, installed by Ansible and registered
  for the whole instance: `ci`, whose jobs get no Docker socket, for ordinary jobs, and `build`,
  whose jobs get the VM's Docker socket, for image builds only. Both start their jobs' containers
  on the VM's Docker. Every Sunday, the unused images and build cache more than a week old are
  removed.
- **Path of a commit:** `main` → pipeline passes → CI moves `production` to that commit. Only
  CI moves `production`.
- **Doco-CD** in every VM except Runner, at a pinned version updated by Ansible. Each instance
  polls `production` about every 5 minutes, discovers the stacks in its own `vms/<vm>/` folder
  and only redeploys the stacks whose files changed. Removing a stack from the repo deletes
  nothing.
- **Night window:** no deployment between 01:00 and 06:00. What was merged during the night is
  deployed from 06:00.
- **Doco-CD's source:** this repo is public on Forgejo, and each instance reads it from the Forge
  VM's port 3000 without an account, not through Traefik, so that a broken Traefik can still be
  fixed by a deployment.
- **GitHub mirror:** Forgejo push-mirrors `main` and `production` of this repo to the public
  GitHub repo. When Forgejo is down, an Ansible command switches every Doco-CD to the mirror.
- **Renovate:** a scheduled CI job. Automerge only after the pipeline passes.
- **Custom Apps:** each project's CI builds a versioned image into the Forgejo registry;
  Renovate updates the version here, outside the night window. The `Dockerfile` lives in the
  project it builds.
- **CI checks** the Ansible files but never runs Ansible.
- **Notifications:** deployment failures go to the alerts channel, successes to the activity
  channel (section 10). A failure is fixed by a revert in git.

## 8. Secrets

[ADR 0006](../adr/0006-secrets-in-a-private-repo.md).

- **Secrets Repo:** on Forgejo and on the owner's personal computer, never on GitHub,
  encrypted with Ansible Vault. It holds every secret, every private value (addresses, domain,
  real paths, the private part of the Ansible inventory) and a copy of Ansible's SSH key.
- **On each VM:** Ansible writes that VM's variables file, on the data disk, and the
  configuration files that cannot use variables. Doco-CD reads them by absolute path. The
  repo holds a template without values in `vms/<vm>/.env.example`; `vms/common/` takes no
  variables. Variables are prefixed with their stack's name. Ansible builds
  the file from those templates, taking each value from the Secrets Repo or the inventory: a key
  without a value, or a value without a key, stops the run.
- **On the host:** the restic repository passwords, the rest-server credentials, the B2 key and
  the SSH key used for the backup dumps (generated on the host, never copied out).
- **CI secrets:** entered by hand in Forgejo, with a copy in the Secrets Repo.
- **Vault password and backup recovery keys:** on the personal computer, plus two copies that
  survive the loss of the home. Their locations are known to the owner and not written here.

## 9. Backups

The Hypervisor Host drives every backup; no VM holds backup credentials.

### Critical Data

| Source | Captured as |
|---|---|
| Immich | Postgres dump from the Personal Data VM, plus the `immich` dataset |
| Nextcloud | Postgres dump from the Personal Data VM, plus the `nextcloud` dataset without the OneDrive copy |
| Vaultwarden | Its data, from the Personal Data VM |
| Forgejo | `forgejo dump` from the Forge VM: repositories, database, configuration, LFS and the registry's packages |
| *arr, qBittorrent | Each *arr's own backup (configuration and database), qBittorrent's configuration and torrents, from the Media VM |
| Seerr | A copy of its database, and its settings, from the Media VM |
| Plex | A copy of its databases (libraries, watch history), and its preferences, from the GPU VM; not its metadata |
| Homarr | A copy of its database, and the certificates it trusts, from the Services VM; its encryption key is in the Secrets Repo |
| Hermes | Its memory and scheduled tasks, from the Assistant VM; not the chats |
| Proxmox | `/etc/pve` on the host |

SQLite databases are copied by SQLite itself, never as the live file.

Not backed up: `media`, `samba`, the OneDrive copy in Nextcloud, and every stack marked
**none** in section 6. A disaster loses the file share; RAIDZ2 and the snapshots protect it
against everything else.

### Nightly copies

- **Tool:** restic, through resticprofile, started by a systemd timer, its configuration in
  this repo (Ansible). The host asks each VM over SSH, with its own key, for its dumps and keeps
  them on its system disk until the next night; it then sends one snapshot (the dumps,
  `/etc/pve` and the datasets, read directly) to each of two independent repositories:
  - **Backup Host:** rest-server in append-only mode; pruning runs on the Backup Host with its
    own key.
  - **Backblaze B2, Toronto region,** through the S3 API, with a key that cannot hard-delete and
    a lifecycle rule that keeps hidden files 30 days. restic encrypts everything on the host
    before sending it, with a password Backblaze never has.
  - **Until the Backup Host exists:** a local repository on `rpool` stands in for it, on a disk
    other than IronWolf #1, pruned by the host after each backup. It is deleted once the
    Backup Host takes its place.
- **Schedule:** from 02:00, after the Backup Host has woken up, then the VM updates and
  reboots from 04:00; done before 06:00.
- **Failures:** a failed dump fails the night, but the rest is still sent.
- **Retention:** 7 daily, 4 weekly, 12 monthly, on both repositories; on B2, applied (forget
  and prune) after each backup.
- **Checks:** a weekly `restic check` of both repositories, Sundays at noon.

### On the host

- **vzdump:** weekly, Sundays at 00:30, every VM except the Runner and the Assistant VM, into the `vzdump` dataset
  (until the pool exists, a `vzdump` folder on IronWolf #1), 2 versions kept. It is there to
  rebuild quickly after a host reinstall, not as an off-site copy.
- **sanoid:** daily snapshots of `immich`, `nextcloud` and `samba`, kept 30 days.

### Restore tests

A real restore of one application into an Experiment VM, twice a year.

## 10. Monitoring

- **Stack:** Prometheus and Grafana in the Monitoring VM. Alert rules are Grafana alerts
  provisioned from this repo; no Alertmanager, no Loki. Logs are read in Dozzle.
- **Exporters:** node-exporter and cAdvisor in every VM (`vms/common/`), nvidia_gpu_exporter in
  the GPU VM, Doco-CD's own metrics. On the host, installed by Ansible from Debian's packages:
  node-exporter, with Debian's textfile collectors for SMART, NVMe, the ZFS pools and datasets
  (health, fill, quotas) and pending updates, a small collector for the UPS (read from NUT),
  and the state of the VPN and NUT services; smartd runs the self-tests (short daily, long
  monthly) and writes its warnings to the metrics instead of mailing them. Traefik and CrowdSec
  publish their own metrics in the Platform VM. Debian packages no
  SMART or NUT exporter, hence the textfile collectors.
- **Discord, two channels:** `<alerts-channel>` (needs an action) and `<activity-channel>`
  (deployments, updates, CrowdSec's bans). Grafana, CrowdSec, Forgejo and Doco-CD (through
  Apprise) write to them directly. No "all is well" message.
- **Night:** non-urgent alerts are held from 23:00 until 06:00; urgent ones (failed disk, power
  outage) are sent at once. A VM that is not back by 06:00 raises an alert.
- **healthchecks.io** (free plan): receives a heartbeat from an always-firing Grafana alert,
  which tests the whole chain, and the result of each of the two nightly backups. It notifies
  by Discord and by email when one is missing. Check names reveal nothing about the homelab.
- **No status page.** Planned outages are announced in an existing conversation with the
  users.
- **Dashboards:** the "Homelab overview" dashboard is rebuilt without the table n8n used to
  fill.

### Alerts

| Area | Alert |
|---|---|
| Memory | Pressure on the host or in a VM: PSI, or less than 10% available (5% on the host) for 15 minutes. |
| ZFS | Pool health (a failed or replaced disk shows as DEGRADED until the resilver ends), pool fill, media quota |
| Disks | SMART failures and failed self-tests (a smartd warning in the last day) |
| UPS | On battery, low battery while on battery, NUT losing contact with the UPS |
| GPU | GPU not visible in the GPU VM after a reboot |
| Updates | Failed nightly update, reboot pending, VM not back, host updates pending |
| Containers | Unhealthy for more than 15 minutes |
| Deployment | A Doco-CD instance stopped, a failed deployment |
| Backups | A night without a successful copy to either repository (healthchecks.io), failed weekly check, failed vzdump, failed sanoid run, Backup Host SSD fill |
| Access | VPN Server down, certificates close to expiry |

The Backup Host is off outside the backup window: it never raises an "offline" alert.

## 11. Backup Host

Defined in `GLOSSARY.md`; OS and tooling as the VMs
([ADR 0004](../adr/0004-ubuntu-vms-managed-by-ansible.md)).

- **Machine:** the old server, a Dell OptiPlex 790 (i5-2400, 16 GB), with the Samsung 870
  500 GB SSD as its only disk.
- **OS:** Ubuntu 26.04 LTS, configured by Ansible like the rest. No Docker, no Community Stack.
- **Role:** the local copy of the Critical Data only, through rest-server in append-only mode,
  pruned by the Backup Host itself with its own key and the same retention as B2.
- **Power:** off between backups. It wakes itself every night by RTC alarm before 02:00 and
  powers off once the backup is in and pruning is done. Wake on LAN is the fallback. It is not
  on the UPS and runs no NUT client.
- **Updates:** security updates while it is awake.
- **Network:** reachable only from the Hypervisor Host and the owner (section 4).
- **Not here:** the forge, the monitoring, a status page, the admin workstation.
