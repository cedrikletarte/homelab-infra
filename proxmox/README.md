# Proxmox install

The unattended install of Proxmox VE on the Hypervisor Host, used for the nested Proxmox of
`lab/`, the rehearsal and the outage (`docs/new-server/migration.md`). Only the disks and the
network differ between environments, and they come from the inventory.

- `answer.toml.j2`: the answer file of Proxmox's automated installer, as a template. It holds
  no secret: the root password (as a hash), the address and the domain come from the Secrets
  Repo when it is rendered. ZFS RAID1 with `ashift=12` on the two selected disks, fixed
  address, stable interface names (`nic0`...), power-off at the end.
- `prepare-iso.yml`: downloads the Proxmox ISO (checked against its SHA-256), renders the answer
  file in a temporary folder, and runs `build-iso.sh` in a disposable `debian:trixie`
  container, which installs `proxmox-auto-install-assistant` from Proxmox's repository,
  validates the answer file and writes the prepared ISO next to the original.
- `build-iso.sh`: the container's side.

    ansible-playbook proxmox/prepare-iso.yml -i ansible/inventories/<env> -i ../homelab-secrets/inventories/<env>

Needs Docker and `ANSIBLE_VAULT_PASSWORD_FILE`. The prepared ISO holds the root password hash:
it stays in `proxmox_iso_dir`, outside every repo. A new Proxmox release means a new
`proxmox_iso_name` and `proxmox_iso_sha256` in `prepare-iso.yml`.

## Variables, per environment

| Variable | Lab | Prod |
|---|---|---|
| `ansible_host`, `proxmox_network_prefix`, `proxmox_network_gateway`, `proxmox_network_dns` | lab switch, DNS `1.1.1.1` | LAN, outside the router's DHCP range, DNS the router |
| `proxmox_fqdn`, `proxmox_root_password` | dummy | Secrets Repo |
| `proxmox_install_disk_list` or `proxmox_install_disk_filter` (`property`, `value`) | `[sda, sdb]` | `[nvme0n1, nvme1n1]`: the SSD 870 and IronWolf #1 are unplugged during the install |
| `proxmox_network_filter` (`property`, `value`), required even with one NIC | `ID_NET_NAME_MAC`, the VM's static MAC | `ID_NET_NAME_MAC`, the onboard 2.5 GbE port's MAC (`proxmox_network_mac`, Secrets Repo) |
| `proxmox_iso_dir`, `proxmox_iso_output` | `<lab-dir>`, `proxmox-ve-auto-lab.iso` | `<lab-dir>`, `proxmox-ve-auto-prod.iso`, written to the USB key in DD mode |
