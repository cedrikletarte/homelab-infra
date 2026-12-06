# Ansible: the new server

Configures the Proxmox server of `docs/new-server/architecture.md`: the Hypervisor Host, its
guests and their tooling, from the owner's personal computer, never from the server or from CI
([ADR 0004](../docs/adr/0004-ubuntu-vms-managed-by-ansible.md)). The old Ubuntu install's roles
are in `ansible-ubuntu/`. The Proxmox install itself (answer file, ISO) is in `proxmox/`, the
nested Proxmox in `lab/`.

## Setup, once

- ansible-core 2.21, installed with `uv tool install ansible-core` (add the collections below
  to that tool's environment, or to `~/.ansible/collections`):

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

    # The monthly maintenance, after a notice to the users.
    ansible-playbook update.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod

    # A device's VPN configuration, written to ~/.local/state/homelab/vpn-clients/ (nothing on
    # the server changes). Import it, the phone by QR code, then delete the file.
    ansible-playbook vpn-clients.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod
    qrencode -t ansiutf8 < ~/.local/state/homelab/vpn-clients/phone.conf

In the lab, `lab/rebuild.yml -e lab_restore=true` first brings the host back to "Proxmox
installed, before Ansible", to replay `site.yml` from nothing (`lab/README.md`).

## Layout

- `site.yml`: the desired state of the whole server, idempotent. It imports one playbook per
  part: `host.yml` for now.
- Operations, outside `site.yml`: `update.yml` (upgrades the host, reboots it onto a new
  kernel), `vpn-clients.yml` (writes the devices' VPN configurations on the personal computer).
- `group_vars/`: values shared by both environments that tie roles together, such as the
  host's firewall rules (`group_vars/pve/firewall.yml`). They win over the inventories' group_vars.
- `inventories/<env>/`: the public part of each inventory: hosts, groups named after roles
  (`pve`...), values that are not private. The private part (addresses, subnets, secrets) is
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
| `pve_firewall` | Proxmox firewall: incoming refused by default, the `management` IP set (`lan_subnet` and the VPN), the host's rules |

## Notes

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
