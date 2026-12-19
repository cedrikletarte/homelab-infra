# The new server runs Proxmox VE with one VM per role, each with a fixed memory size, on 64 GB

- **Date:** 2026-12-19
- **Status:** Accepted

Supersedes 0009.

## Context

The new server (Ryzen 9 3900X, no integrated GPU, one RTX 2080 Ti, 8 TB disks, two
NVMe, one SATA SSD) replaces a single Ubuntu + Docker + Ansible host. That host
has no isolation between workloads: CI jobs holding the Docker socket, torrent
traffic, Internet-facing services and critical personal data all share one kernel
and one Docker daemon, and a GitLab upgrade or a memory spike hits everything at once.

The goals for the new host layer: isolation between workloads, VM-level snapshots and
backups, room to experiment in a fresh VM without touching the rest, and Docker
Compose staying the unit of deployment.

ADR 0009 had the server enter service on 32 GB, with ballooning on every VM but the GPU
VM, and asked for one matched kit for a later move to 64 GB. Since 2026-12-18 the server
has 64 GB, reached the other way: a second 2 x 16 GB kit of another reference beside the
first, so four dual-rank modules on a Ryzen 3000, at 3200 MT/s, above the 2667 MT/s the
platform is specified for with that layout. Memtest86+ ran 4 full passes (6 h 48) on it at
that speed, with the timings in use (16-18-18-36), without an error.

With 64 GB, the maximums of all the VMs fit in memory at the same time, and ballooning
only has its drawbacks left:

- Proxmox starts every ballooned VM at its minimum and gives the rest back over 5 to
  10 minutes, so the containers all start in the smallest size. At the boot of 2026-12-19,
  Platform, Monitoring, Media and Services swapped in their first minutes (1.1 GiB in
  Media), then hardly at all.
- Proxmox takes memory back from the VMs once the host uses 80% of its own (about 50 GiB
  here), even though 12 GiB are still free.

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

- **Memory:** 64 GB, the two kits kept together at 3200 MT/s, with the timings that passed
  Memtest86+.
  - Every Role VM has a fixed size, with no automatic ballooning. The sizes of all VMs, plus
    the host and the ZFS ARC, fit in physical memory without overcommit. The size of each
    VM lives in the spec, since changing it takes only a reboot of the VM.
  - The VMs other than the GPU VM keep the balloon device, at their full size: it returns
    the memory they do not use to the host, and gives Proxmox their memory statistics. The
    GPU VM has none: VFIO pins its memory.
  - The memory left (about 12 GiB) is not handed out. It is the host's page cache, and the
    room for an Experiment VM: at most one at a time, of 8 GiB at most, stopped when not in
    use.
  - The host has no swap. Each VM has zram swap.
  - The VM is the only memory limit: containers get no memory limit of their own.
  - An alert on memory pressure, for the host and for each VM, goes to the alert
    channel. Sustained pressure in a VM is what triggers a larger size for it.
  - If the memory proves unstable, the first step is the looser timings of the first kit's
    profile (16-20-20-38), then 2666 MT/s, then a single kit or a matched one.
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
- The memory is not ECC and runs above its specified speed: an error can go unnoticed. The
  Memtest86+ run lowers that risk, it does not remove it.
- A VM can no longer borrow the memory another one does not use: a VM too small stays so
  until its size is changed and it reboots.
- The GPU VM's memory is taken in full as long as it runs, used or not.
- The ARC cap doubles with the memory (about 6.2 GiB).
- A memory spike inside a VM can trigger the out-of-memory killer in that VM, but no
  longer in the others.

## Alternatives rejected

- **Ballooning between a minimum and a maximum (ADR 0009):** it shared a memory too small
  for the sum of the peaks. On 64 GB that sum fits, and only the drawbacks above remain.
- **Ballooning with higher minimums, or a higher target than 80%:** two more numbers to
  keep right, for memory that nothing is short of.
- **One matched kit instead of the two (ADR 0009):** the price of a whole kit to fix an
  instability that the test did not find.
- **2666 MT/s, or the looser timings, from the start:** closer to the specifications, but
  it changes the one configuration that was tested.
- **Handing out the remaining memory to the VMs:** none of them is short of it, and the
  room for an Experiment VM would be gone.
- **Smaller sizes for the VMs that use little (Forge, Personal Data):** the measurements
  cover a few hours without the nightly backups, and nothing needs the memory saved.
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
