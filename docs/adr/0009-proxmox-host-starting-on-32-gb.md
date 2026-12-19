# The new server runs Proxmox VE with one VM per role, and enters service on 32 GB

- **Date:** 2026-12-05
- **Status:** Superseded by 0010

Supersedes 0001.

## Context

The new server (Ryzen 9 3900X, no integrated GPU, one RTX 2080 Ti, 8 TB disks, two
NVMe, one SATA SSD) replaces a single Ubuntu + Docker + Ansible host. That host
has no isolation between workloads: CI jobs holding the Docker socket, torrent
traffic, Internet-facing services and critical personal data all share one kernel
and one Docker daemon, and a GitLab upgrade or a memory spike hits everything at once.

The goals for the new host layer: isolation between workloads, VM-level snapshots and
backups, room to experiment in a fresh VM without touching the rest, and Docker
Compose staying the unit of deployment.

ADR 0001 made 64 GB a prerequisite for entering service. The server has 32 GB. The
measured load of the old host averaged 7 GiB, 4.8 of it GitLab, which ADR 0003
replaces with Forgejo (about 0.7 GiB); the pressure comes from short peaks
(qBittorrent, FlareSolverr, CI jobs), not from the average. Adding a second
2 x 16 GB kit next to the first means four dual-rank modules from two kits on a
Ryzen 3000, the least stable memory layout for this platform.

## Decision

- **Hypervisor:** Proxmox VE (9.x) on bare metal. The host runs Proxmox, ZFS and
  guests only; it runs no Docker workloads.
- **Docker only inside VMs:** every Docker daemon lives in a QEMU VM. Docker inside
  LXC is not used (not recommended by Proxmox, and broken once already by a runc
  security fix). LXC is allowed only for small non-Docker services that need direct
  access to a host dataset, such as the Samba share.
- **ZFS is owned by the host:** the host holds every pool; VMs get virtual disks, and
  shared datasets are mounted into the VMs that need them. No NAS VM, no SATA
  controller passthrough.
- **GPU:** the 2080 Ti is passed through (VFIO) to a single GPU VM. With no
  integrated GPU, only one VM can own it, so every GPU consumer lives there.
  Experiment VMs never get the GPU.
- **One VM per role.** A workload gets its own VM only when at least one of these
  holds; otherwise it joins an existing VM:
  1. it has a different exposure or trust level (Internet-facing, untrusted code,
     torrent traffic);
  2. it is a failure domain that must survive the others;
  3. it owns a piece of hardware;
  4. it has its own lifecycle or backup policy.
- **Initial topology:**

  | VM | Holds | Criterion |
  |---|---|---|
  | Platform | Platform Infrastructure: tunnel, DDNS, reverse proxy, intrusion prevention (the VPN Server runs on the host, ADR 0007) | 1, 2 |
  | Monitoring | Metrics, dashboards, alerting | 2 |
  | Forge | The forge (repositories, registry) | 4 |
  | Runner | CI runners; holds no data and is rebuilt at will | 1 |
  | Media | VPN-tunneled downloads and the *arr automation | 1, 4 |
  | Personal Data | Photos, files, passwords (Immich server and database, Nextcloud, Vaultwarden) | 4 |
  | GPU | Media server, photo machine learning, local LLM | 3 |
  | Services | Everything else (dashboard, search, portfolio) | none (the remainder) |

- **Memory:** the server enters service on 32 GB.
  - The GPU VM has a fixed size: VFIO pins its memory, so it cannot be ballooned.
  - The other VMs use ballooning, each with a guaranteed minimum and a maximum. The
    minimums of all VMs, plus the host, the ZFS ARC and the GPU VM, fit in physical
    memory without overcommit; only the maximums overcommit. The sizes of each VM
    live in the spec, since changing them takes only a reboot of the VM.
  - At most one Experiment VM runs at a time, ballooned, with a small minimum, and it
    is stopped when not in use.
  - The host has no swap. Each VM has zram swap.
  - The VM is the only memory limit: containers get no memory limit of their own.
  - An alert on memory pressure, for the host and for each VM, goes to the alert
    channel. Sustained pressure is what triggers the move to 64 GB, which is not
    scheduled.
  - The move to 64 GB uses one matched kit (4 x 16 GB or 2 x 32 GB) replacing the
    current one, not a second kit beside it.
- **Automation:** creating, configuring and updating the VMs is automated (ADR 0004).
  This includes the ARC cap, computed as 10% of the installed memory (ADR 0002), so
  that it follows a memory upgrade.

## Consequences

- IOMMU groups must be dumped on the final BIOS before the GPU passthrough is relied
  on, and re-checked after every BIOS update.
- The reverse proxy can no longer discover services through Docker labels in other
  VMs (settled by ADR 0007).
- The deployment mechanism must target eight Docker hosts, not one (ADR 0005).
- The media library is mounted in both the Media VM (read-write, with downloads on the
  same dataset so hardlinks keep working) and the GPU VM (read-only).
- The photo service splits across two VMs: its server and data in Personal Data, its
  machine learning in the GPU VM, reached over the network.
- Two OS layers to patch: the Proxmox host and every guest.
- On 32 GB the GPU VM keeps 8 GB, which limits how much of the local LLM can fall
  back to system memory.
- The ARC is small on 32 GB (about 3.2 GiB); read caching of the data pool is modest
  until the upgrade.
- A memory spike inside a VM can trigger the out-of-memory killer in that VM, but no
  longer in the others.

## Alternatives rejected

- **Wait for 64 GB before entering service (ADR 0001):** delays the move for memory
  the measured load does not need yet, and the cheapest path to 64 GB is the least
  stable memory layout.
- **A fixed size for every VM:** each VM's page cache would hold memory the others
  need, and the sum of the peaks does not fit in 32 GB.
- **A memory limit on each container:** the VM already contains a spike to its own
  role, and per-container limits are numbers to keep up to date in every stack.
- **Swap on the host:** swap on a ZFS zvol can deadlock the host under memory
  pressure.
- **Ubuntu 26.04 LTS or Debian 13 + Docker + Ansible on bare metal:** lowest memory
  cost and the smallest change from today, but no isolation between workloads, no
  VM-level snapshots, and nowhere to experiment without touching production.
- **NixOS + Docker on bare metal:** best declarative host and rollback, but still one
  kernel and one Docker daemon for everything, so none of the isolation goals.
- **TrueNAS Community Edition:** locks the host and manages Docker through its
  middleware, and cannot give a VM the only GPU (it needs two).
- **TrueNAS in a VM on Proxmox:** needs SATA controller passthrough (all ports hang
  off the chipset, possibly with the boot disk), another VM with 8 to 16 GB pinned,
  and a boot-order dependency where every other VM mounts its data over NFS. The only
  gain is a ZFS UI.
- **Unraid:** paid, configured through GUI state, and relies on community plugins for
  Compose and NVIDIA, with a platform change announced for 8.x.
- **Proxmox with Docker in LXC sharing the GPU through the host driver:** saves memory,
  but it is a setup Proxmox advises against and has already broken, and it ties the
  NVIDIA driver to the fast-moving Proxmox kernel.
- **Fewer VMs (one Docker VM, or platform + applications):** cheaper in memory and
  upkeep, but it keeps CI jobs, torrents and critical data in the same failure and
  trust domain.
