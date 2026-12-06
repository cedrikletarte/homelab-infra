# Ansible: the new server

Configures the Proxmox server of `docs/new-server/architecture.md`: the Hypervisor Host, its
guests and their tooling, from the owner's personal computer, never from the server or from CI
([ADR 0004](../docs/adr/0004-ubuntu-vms-managed-by-ansible.md)). The old Ubuntu install's roles
are in `ansible-ubuntu/`. The Proxmox install itself (answer file, ISO) is in `proxmox/`, the
nested Proxmox in `lab/`.

## Setup, once

- ansible-core 2.21, with proxmoxer 2.3 for the `community.proxmox` modules, which run on the
  personal computer (Debian's proxmoxer is too old):
  `uv tool install ansible-core --with proxmoxer --with requests`. Then the collections below,
  into `~/.ansible/collections`:

      ansible-galaxy collection install -r requirements.yml

- The Secrets Repo cloned next to this repo, as `../homelab-secrets`
  ([ADR 0006](../docs/adr/0006-secrets-in-a-private-repo.md)).
- The vault password in `~/.config/homelab/vault-password` (`ansible.cfg` reads it) and
  Ansible's SSH key in `~/.ssh/id_ed25519_ansible`.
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

    # Recreate a VM on a fresh system disk, keeping its data disk; once it works, drop the old
    # system disk.
    ansible-playbook recreate-vm.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod -e vm=forge
    ansible-playbook recreate-vm.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod -e vm=forge -e drop_old_system_disk=true

    # A device's VPN configuration, written to ~/.local/state/homelab/vpn-clients/ (nothing on
    # the server changes). Import it, the phone by QR code, then delete the file.
    ansible-playbook vpn-clients.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod
    qrencode -t ansiutf8 < ~/.local/state/homelab/vpn-clients/phone.conf

In the lab, `lab/rebuild.yml -e lab_restore=true` first brings the host back to "Proxmox
installed, before Ansible", to replay `site.yml` from nothing (`lab/README.md`).

## Layout

- `site.yml`: the desired state of the whole server, idempotent. It imports one playbook per
  part: `host.yml`, then `vms.yml` (creates the Role VMs on the host, then configures them).
- Operations, outside `site.yml`: `update.yml` (upgrades the host, reboots it onto a new
  kernel, then each VM in turn, and Doco-CD), `recreate-vm.yml` (a VM on a fresh system disk),
  `vpn-clients.yml` (writes the devices' VPN configurations on the personal computer).
- `group_vars/`: values shared by both environments that tie roles together, such as the
  host's firewall rules (`group_vars/pve/firewall.yml`) and the table of the Role VMs
  (`group_vars/all/vms.yml`, `vm_table`; an inventory changes it through `vms_overrides`). They
  win over the inventories' group_vars.
- `inventories/<env>/`: the public part of each inventory: hosts, groups named after roles
  (`pve`, `vms` with one host per Role VM), values that are not private. The private part (addresses, subnets, secrets) is
  `inventories/<env>/` of the Secrets Repo, the second `-i` source. The lab declares only what
  differs from production.
- `roles/`: one role per subject, named after what it configures.

| Role | Configures |
|---|---|
| `pve_base` | Package repositories (no-subscription), SSH by key only, no swap, KSM, `/etc/network/interfaces` (vmbr0 on the address of the inventory) |
| `pve_zfs` | ARC cap at 10% of the memory, autotrim on `rpool` |
| `pve_wireguard` | VPN Server: `wg0` from the Secrets Repo's keys and devices, IP forwarding, the tunnel's traffic NATed behind the host |
| `pve_ups` | NUT: driver, local `upsd`, `upsmon` that shuts the host down on low battery (lab: `dummy-ups`) |
| `pve_monitoring` | node-exporter (port 9100) with Debian's textfile collectors (SMART, NVMe, ZFS pools, pending updates), a UPS collector, unit states; smartd's self-tests and warnings |
| `pve_firewall` | Proxmox firewall: incoming refused by default, the `management` IP set (`lan_subnet` and the VPN), the host's rules, one `<vmid>.fw` per Role VM |
| `pve_vm` | The Role VMs of `vm_table`: Ubuntu's cloud image, creation (system disk imported from it, empty data disk, cloud-init), memory, CPUs, address, the GPU (PCI mapping) and the shared folders (directory mappings, read-only bind mounts) |
| `ubuntu_base` | In each VM: guest agent, zram swap, data disk on `/var/lib/docker-data`, shared folders on `/srv/<name>`, SSH by key only, nightly updates in the VM's slot |
| `docker` | Docker from Docker's repository, its major version held; its and containerd's data on the data disk |
| `doco_cd` | Doco-CD at a pinned version, its poll configuration and night window, and the VM's variables file built from `vms/*/.env.example` and `vm_env` |

## Notes

- **Role VMs:** `pve_vm` creates a VM once, then only corrects the settings that differ from
  `vm_table` (`qm set`), so a clean run changes nothing; memory and CPU changes apply at the VM's
  next reboot, a disk only grows. The private part (`vm_ips`, `vm_prefix`, `vm_gateway`,
  `vm_dns`, `vm_admin_user`, `vm_env`, `vm_dataset_paths`) is in the Secrets Repo or the
  inventory. A shared folder that does not exist stops the run (except in the lab, which creates
  them); the GPU needs its PCI mapping, made at the rehearsal from the IOMMU groups.
- **What lives on the data disk** (`/var/lib/docker-data`): Docker's and containerd's data,
  Doco-CD's files and the variables file. When the VM is recreated, Docker starts the old
  containers as soon as it is installed, before anything else is written: a file a container
  mounts must already be there. A file Ansible delivers for a stack goes there too.
- **Doco-CD** reads its poll configuration only when it starts: Ansible restarts it when the file
  changes. A changed variables file is read at the next deployment.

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
