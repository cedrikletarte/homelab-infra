# Ansible: the new server

Configures the Proxmox server of `docs/new-server/architecture.md`: the Hypervisor Host, its
guests and their tooling, from the owner's personal computer, never from the server or from CI
([ADR 0004](../docs/adr/0004-ubuntu-vms-managed-by-ansible.md)). The Proxmox install itself
(answer file, ISO) is in `proxmox/`, the nested Proxmox in `lab/`. CI only checks this folder,
without the Secrets Repo: `ansible-lint` (`.ansible-lint`, with the findings kept on purpose in
`.ansible-lint-ignore`) and a syntax check of every playbook (`.forgejo/README.md`).

## Setup, once

- ansible-core 2.21, with proxmoxer 2.3 for the `community.proxmox` modules, which run on the
  personal computer (Debian's proxmoxer is too old):
  `uv tool install ansible-core --with proxmoxer --with requests`. Then the collections below,
  into `~/.ansible/collections`:

      ansible-galaxy collection install --no-deps -r requirements.yml

- The Secrets Repo cloned next to this repo, as `../homelab-secrets`
  ([ADR 0006](../docs/adr/0006-secrets-in-a-private-repo.md)).
- The vault password in `~/.config/homelab/vault-password` (`ansible.cfg` reads it) and
  Ansible's SSH key in `~/.ssh/id_ed25519_ansible`. The owner's own key, for a person's logins,
  in `~/.ssh/id_ed25519_server` (`group_vars/all/ssh.yml`).
- `qrencode` (`sudo apt install qrencode`), to show a VPN configuration as a QR code.

## Use

Run from this folder (`ansible.cfg` is read from the current folder), with both sources of one
environment's inventory, `lab` or `prod`. There is no default inventory, so every command names
its environment:

    ansible-playbook site.yml -i inventories/lab -i ../../homelab-secrets/inventories/lab

    # What would change, without changing it: on prod, a clean state reports changed=0.
    ansible-playbook site.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod --check --diff

    # The monthly maintenance (host, then the VMs one at a time), after a notice to the users.
    ansible-playbook update.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod

    # One VM only, created or brought back to its desired state.
    ansible-playbook vms.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod -e vm=forge

    # Homarr's API key only, after it changed.
    ansible-playbook homarr-api-key.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod

    # Jarvis's sorting rules only, after a change to mail-rules.md in the Secrets Repo.
    ansible-playbook mail-rules.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod

    # The Samba LXC only, created or brought back to its desired state.
    ansible-playbook samba.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod

    # Recreate a VM on a fresh system disk, keeping its data disk; once it works, drop the old
    # system disk.
    ansible-playbook recreate-vm.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod -e vm=forge
    ansible-playbook recreate-vm.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod -e vm=forge -e drop_old_system_disk=true

    # Every Doco-CD on another source of the repo (doco_cd_sources): the GitHub mirror while the
    # forge is down, then back to Forgejo (without -e: the inventory's default). During the
    # outage, before production exists, the mirror's main: -e doco_cd_source=github-main.
    ansible-playbook doco-cd-source.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod -e doco_cd_source=github

    # A device's VPN configuration, written to ~/.local/state/homelab/vpn-clients/ (nothing on
    # the server changes). Import it, the phone by QR code, then delete the file.
    ansible-playbook vpn-clients.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod
    qrencode -t ansiutf8 < ~/.local/state/homelab/vpn-clients/phone.conf

On the host, as root, the backups (`pve_backups`):

    systemctl start homelab-backup.service          # the nightly backup, now
    journalctl -u homelab-backup.service            # what the last one did
    # -n names the repository: local (prod until the Backup Host), b2 (prod), lab (the lab).
    resticprofile -c /etc/homelab-backup/profiles.yaml -n local snapshots

    # Restore a folder in place, or elsewhere with another --target; a dump is read with `dump`.
    resticprofile -c /etc/homelab-backup/profiles.yaml -n local restore latest --target / --include <path>
    resticprofile -c /etc/homelab-backup/profiles.yaml -n local dump latest /var/lib/homelab-backup/dumps/<vm>/<name> > <file>

In the lab, `lab/rebuild.yml -e lab_restore=true` first brings the host back to "Proxmox
installed, before Ansible", to replay `site.yml` from nothing (`lab/README.md`).

## Layout

- `site.yml`: the desired state of the whole server, idempotent. It imports one playbook per
  part: `host.yml`, then `vms.yml` (creates the Role VMs on the host, then configures them),
  then `homarr-api-key.yml` (Homarr's API key, on the Services VM), then `mail-rules.yml` (Jarvis's
  sorting rules, there too), then `samba.yml` (the Samba LXC, created and configured like the VMs), then `backups.yml` (the host's backups, and their
  access to the VMs' dumps).
- Operations, outside `site.yml`: `update.yml` (upgrades the host, reboots it onto a new
  kernel, then each VM in turn, and Doco-CD), `recreate-vm.yml` (a VM on a fresh system disk),
  `vpn-clients.yml` (writes the devices' VPN configurations on the personal computer),
  `doco-cd-source.yml` (points every Doco-CD at another source of the repo).
- `group_vars/`: values shared by both environments that tie roles together, such as the
  host's firewall rules (`group_vars/pve/firewall.yml`) and the table of the Role VMs
  (`group_vars/all/vms.yml`, `vm_table`; an inventory changes it through `vms_overrides`). They
  win over the inventories' group_vars.
- `inventories/<env>/`: the public part of each inventory: hosts, groups named after roles
  (`pve`, `vms` with one host per Role VM, `lxc` with the Samba LXC), values that are not private. The private part (addresses, subnets, secrets) is
  `inventories/<env>/` of the Secrets Repo, the second `-i` source. The lab declares only what
  differs from production.
- `roles/`: one role per subject, named after what it configures.

| Role | Configures |
|---|---|
| `pve_base` | Package repositories (no-subscription), SSH by key only, the owner's key, no swap, KSM, `/etc/network/interfaces` (vmbr0 on the address of the inventory) |
| `pve_zfs` | ARC cap at 10% of the memory, autotrim on `rpool` |
| `pve_gpu` | When a Role VM takes the GPU (production): nothing of the host's on it, nouveau blacklisted and `initcall_blacklist=sysfb_init` on the kernel command line (systemd-boot or GRUB); without one, both removed. A needed reboot is reported, not done |
| `pve_ironwolf` | IronWolf #1 (ext4) mounted on `/mnt/ironwolf1` until the `hdd` pool, by its UUID; never formatted (the lab formats its blank stand-in) |
| `pve_wireguard` | VPN Server: `wg0` from the Secrets Repo's keys and devices, IP forwarding, the tunnel's traffic NATed behind the host |
| `pve_ups` | NUT: driver, local `upsd`, `upsmon` that shuts the host down on low battery (lab: `dummy-ups`) |
| `pve_monitoring` | node-exporter (port 9100) with Debian's textfile collectors (SMART, NVMe, ZFS pools, pending updates), a UPS collector, unit states; smartd's self-tests and warnings |
| `pve_firewall` | Proxmox firewall: incoming refused by default, the `management` IP set (`lan_subnet` and the VPN), the host's rules, one `<vmid>.fw` per Role VM (with the ports of `vms/common/` for the Monitoring VM, and the outgoing limits of `lan_out`, plus Doco-CD's own flows, `vm_lan_out_doco_cd`) and for the Samba LXC |
| `pve_vm` | The Role VMs of `vm_table`: Ubuntu's cloud image, creation (system disk imported from it, empty data disk, cloud-init), memory, CPUs, address, the GPU (PCI mapping) and the shared folders (directory mappings, read-only bind mounts) |
| `ubuntu_base` | In each VM: guest agent, zram swap, data disk on `/var/lib/docker-data`, shared folders on `/srv/<name>`, SSH by key only, the owner's key, nightly updates in the VM's slot |
| `nvidia` | In the GPU VM, before `docker`: Ubuntu's server driver (open modules, no DKMS, NVENC and NVDEC), nouveau kept off, NVIDIA's container toolkit in the nightly updates, `nvidia-persistenced` started before Docker |
| `docker` | Docker from Docker's repository, its major version held; its and containerd's data on the data disk; in the GPU VM, NVIDIA's runtime as the default |
| `doco_cd` | Doco-CD at a pinned version, its poll configuration (one of `doco_cd_sources`) and night window, the VM's variables file built from `vms/<vm>/.env.example` and `vm_env`, and registry credentials where a Custom App runs |
| `forgejo_runner` | On the Runner VM: Forgejo's runner binary (pinned, checked by its sha256), the runners `ci` (no Docker socket for its jobs) and `build` (the socket, for image builds), one systemd service each, registered offline in the Forge VM's Forgejo with the secrets of the Secrets Repo; a weekly cleanup of old images and build cache |
| `common_stacks` | On a VM without Doco-CD (the Runner): the stacks of `vms/common/`, copied from the working clone and started |
| `gluetun_watchdog` | On a VM whose stacks have a Gluetun (`vm_table`'s `gluetun`), before `doco_cd`: PIA's WireGuard generator, each instance's configuration generated when missing, and the watchdog that repairs a dead one, every minute |
| `homarr_api_key` | On the Services VM: Homarr's API key (`homarr_api_key` in the Secrets Repo), readable by `vm_admin_user` only, for the owner's command that sets Homarr's appearance. Nothing when the value is missing, as in the lab |
| `mail_rules` | On the Services VM: the Mail Gatekeeper's sorting rules, `files/mail-rules.md` and `files/mail-labels.json` of the Secrets Repo, in a folder of the data disk that its stack mounts. Nothing in the lab |
| `pve_samba` | The Samba LXC of `samba_lxc` (`group_vars/all/samba.yml`): Proxmox's Ubuntu 26.04 template, an unprivileged container, its address, memory, and one mount point per share (`media`'s maps the owner's account to the \*arr's uid and gid, `disk_owner`); the `samba` folder owned by its owner's account |
| `samba` | In the Samba LXC: SSH by key only, Samba (SMB 3 on port 445, no NetBIOS) with the shares `files` and `media` for the owner's account only, its password, nightly updates (`ubuntu_base`'s, at its own slot) |
| `pve_backups` | restic (Debian) and resticprofile (pinned), one profile per repository (the role: B2; prod: B2 and a local repository on `rpool`; the lab: a local repository); the nightly backup at 02:00 (the VMs' dumps over SSH, then one snapshot, retention, healthchecks.io) and the weekly check; the weekly vzdump to IronWolf #1; each job's result in the metrics |

## Notes

- **Role VMs:** `pve_vm` creates a VM once, then only corrects the settings that differ from
  `vm_table` (`qm set`), so a clean run changes nothing; memory and CPU changes apply at the VM's
  next reboot, a disk only grows. A new VM, like a new Samba LXC, has new host keys: `pve_vm` and
  `pve_samba` forget the old key of its address when they create it. Before creating one, they
  ask who answers at its address (`arping -D` from the host, on the guest's bridge) and stop on
  a reply, with the address and the MAC that answers: a reset router or a device on an old
  lease holds it. A guest that exists is not probed. The private part (`vm_ips`, `vm_prefix`, `vm_gateway`,
  `vm_dns`, `vm_admin_user`, `vm_env`, `vm_dataset_paths`) is in the Secrets Repo or the
  inventory. A shared folder that does not exist stops the run (except in the lab, which creates
  them); the GPU needs its PCI mapping, made at the rehearsal from the IOMMU groups. The `nvidia`
  role runs only where `gpu` is true, so never in the lab: it reboots the VM onto a new driver and
  stops if `nvidia-smi` sees no GPU. A new driver branch is started by hand (`nvidia_driver_branch`).
- **What lives on the data disk** (`/var/lib/docker-data`): Docker's and containerd's data,
  Doco-CD's files and the variables file. When the VM is recreated, Docker starts the old
  containers as soon as it is installed, before anything else is written: a file a container
  mounts must already be there. A file Ansible delivers for a stack goes there too.
- **Doco-CD** reads its poll configuration only when it starts: Ansible restarts it when the file
  changes. Doco-CD also keeps the variables file it read when it started: Ansible
  restarts it when the file changes too.

- **The Samba LXC** holds no data: its shares are host folders (`vm_dataset_paths`: `samba`,
  `media`), and its Samba password comes from the Secrets Repo (`samba_user`, `samba_password`,
  and `samba_ip`). It is rebuilt with `pct stop 109 && pct destroy 109` on the host, then `samba.yml`; it is not
  in the vzdump. Ansible reaches it over SSH as root, by its key. Unprivileged, its uid N is
  100000 + N on the host: the files of `samba` belong to 101000 there. Those of `media`
  keep the \*arr's 1006:1004: its mount point maps the owner's account to them (Proxmox's `idmap`),
  so what the owner writes there is theirs to manage too. The shares are mapped by
  address (`\\<samba-ip>\files`, `\\<samba-ip>\media`): no NetBIOS, no network discovery.
- **Backups:** every night the host asks each VM for the dumps of `vm_table`'s `backup_dumps`
  (a command run as root in the VM that writes the dump on its output; each stack ticket adds
  its own), over SSH with its own key, which `backups.yml` authorizes in those VMs only. The dumps
  land in `/var/lib/homelab-backup/dumps/<vm>/<name>`, then restic sends one snapshot to each
  repository: the dumps, `/etc/pve` and the `immich` and `nextcloud` folders. A failed dump
  fails the night (healthchecks.io, metrics), but the rest is still saved. Restore a tar of
  Seerr, Plex or Homarr with the container stopped: delete the live database with its
  `-wal` and `-shm` files, extract the tar over the stack's data folder (for Plex, `Library/Application
  Support/Plex Media Server`), keeping the owners. Prod has two
  repositories (`inventories/prod/group_vars/pve/backups.yml`): `local`, in
  `/var/lib/homelab-backup/restic-local` (`rpool`, not IronWolf #1), kept until the Backup
  Host, and `b2`. restic encrypts everything on the host before sending it: Backblaze never
  has the password. Each repository has its own healthchecks.io check. The repositories'
  values are in the Secrets Repo: `restic_local_password`, `healthchecks_backup_local_url`;
  `restic_b2_password`, `restic_b2_repository` (`s3:<endpoint>/<bucket>/<path>`),
  `restic_b2_key_id`, `restic_b2_application_key`, `healthchecks_backup_b2_url`. The metrics
  are `homelab_backup_success`, `homelab_backup_last_run_timestamp_seconds` and
  `homelab_backup_last_success_timestamp_seconds`, by `job` (`dumps`, `restic-<repository>`, `restic-check-<repository>`, `vzdump`).
- **Gluetun** (`gluetun_watchdog`): each stack's configuration is in
  `/var/lib/docker-data/gluetun/<stack>/` (`wg0.conf`, `server_names`), which the stack mounts
  read-only on `/gluetun/wireguard/`. Ansible generates it only when a file is missing, since each
  one registers a new key at PIA (`pia_user`, `pia_password` in the Secrets Repo); delete both to
  get a new one at the next run. The watchdog (`gluetun-watchdog.timer`, as root, every minute,
  values in `/etc/gluetun-watchdog/env`) restarts the containers on Gluetun's network that started
  before it, and writes a new configuration when Gluetun has been unhealthy for 10 minutes with
  the host online, at most once an hour, then restarts Gluetun and its neighbours. Where port
  forwarding is on, a healthy Gluetun without a forwarded port for 10 minutes gets the same
  repair, and a new port; a forwarded port nobody listens on for 2 minutes is given to
  qBittorrent again (Gluetun's up command). A repair goes
  to the activity channel, a failure to the alerts channel (`apprise_alerts_urls`), through
  Apprise. In the VM:

      journalctl -t gluetun_watchdog                       # what it did
      sudo bash -c 'set -a; . /etc/gluetun-watchdog/env; set +a; DRY_RUN=1 /usr/local/lib/homelab/gluetun-watchdog'
      sudo bash -c 'set -a; . /etc/gluetun-watchdog/env; set +a; /usr/local/lib/homelab/pia-wireguard servers ca_toronto'

  The lab's generator is fake (`pia-wireguard-fake`): a valid configuration for a server that
  does not exist, so Gluetun stays unhealthy there and the repair can be watched.
- **IronWolf #1** is mounted with `nofail`, so the host boots without it; its empty mount point is
  immutable, so nothing writes the disk's files onto the system disk, and the vzdump storage
  refuses to write when it is not mounted. Its UUID is `ironwolf1_uuid` in the Secrets Repo.
- **Files in `/etc/pve`** (Proxmox's cluster filesystem) refuse the chmod that the template
  and copy modules always do. `pve_firewall` renders them in `/var/lib/homelab-ansible/` and
  copies them in with `cp` when they differ.
- **The network is not changed over SSH:** `pve_base` stops if vmbr0's address or the bridge
  port differ from the inventory. Change them at the console, then in the inventory.
- **The firewall checks Ansible's own address** before it writes anything: a run from outside
  the `management` IP set stops instead of locking itself out.
- **The VPN is reloaded, not restarted:** a change of keys or devices applies without cutting the
  tunnel. A change of its subnet or port needs `systemctl restart wg-quick@wg0`, from home.
- **The lab** has no UPS and no SMART: NUT reads a simulated UPS (`/etc/nut/ups.dev`; set
  `ups.status: OB LB` to play an outage, which shuts the host down) and smartd stays off.
  `upsmon -c fsd` tests the shutdown chain without editing the file.
  It has no GPU either: `-e '{"pve_gpu_passthrough": true}'` tries `pve_gpu` on its GRUB (a
  JSON value, so the flag stays a boolean); the next run without it takes the settings away.
