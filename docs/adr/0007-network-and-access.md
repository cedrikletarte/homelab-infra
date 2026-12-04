# The VMs share the LAN behind the Proxmox firewall, and the VPN runs on the host

- **Date:** 2026-12-04
- **Status:** Accepted

## Context

ADR 0001 spreads the services over eight Role VMs. The reverse proxy can no longer read the
Docker labels of the other VMs, and some of those VMs are trusted less than others (CI jobs,
torrents). The router offers few settings and the switch none.

ADR 0001 also places the VPN Server and a local DNS server in the Platform VM. With the VPN
there, an outage of that VM removes the remote access needed to repair it.

## Decision

- **Network:** every VM is on the LAN, with a fixed address set by Ansible. There is no VLAN
  and no second network between the VMs.
- **Firewall:** the Proxmox firewall refuses every connection to a VM except those listed in
  Ansible. The Runner and Media VMs cannot open connections to the rest of the LAN either,
  apart from listed exceptions. The Backup Host accepts only the Hypervisor Host and the
  owner.
- **Reverse proxy:** one Traefik, in the Platform VM. The routes to the other VMs are files in
  this repo, with addresses and the domain kept in variables.
- **Private Access by name:** private services have HTTPS names such as
  `grafana.home.example.com`. They are public DNS records that point to the private address of
  Traefik. There is no local DNS server. These names are not served through the public tunnel.
- **VPN Server:** WireGuard, on the Hypervisor Host instead of the Platform VM, configured by
  Ansible, with one pre-shared key per device. Only the owner uses it, and by default only the
  traffic meant for the LAN goes through it.
- **Ports open on the router:** WireGuard, to the host, and Plex, to the GPU VM. Everything
  else that is public goes through the Cloudflare tunnel.

This is an exception to ADR 0001 for the place of the VPN Server and for the local DNS server.
The rest of ADR 0001 stands.

## Consequences

- A service that must talk to another VM needs a firewall rule, and a routed service needs a
  route file besides its stack.
- The Proxmox interface and SSH stay reachable by address, even when the Platform VM or the
  Internet is down. The private names do not work without Internet.
- The private address of Traefik is visible in public DNS. It cannot be reached from the
  Internet.
- A WireGuard port faces the Internet on the host itself. It does not answer anyone without a
  valid key, but a flaw in WireGuard would expose the host.
- The VPN is found through a DNS record updated from the Platform VM. If the home address
  changes while that VM is down, the VPN must be reached by address.
- Plex is exposed to the Internet, so the GPU VM is too.
- Cloudflare may limit an account that sends many photos or large files through it. At home or
  through the VPN, the private names avoid it, and its 100 MB limit per upload.

## Alternatives rejected

- **Tailscale:** no open port, works on networks that block VPNs, and little upkeep, but the
  company learns which devices connect to which, and when. The owner wants a VPN that tells
  nobody anything.
- **Headscale:** no outside company, but one more service, which needs its own public port.
- **WireGuard in the Platform VM:** lost together with that VM.
- **traefik-kop:** keeps the routes in the labels of each stack, but every VM writes to the same
  Redis, so a compromised VM could take over the address of another service.
- **One Traefik per VM:** seven more proxies, each needing its own link to CrowdSec.
- **A second network between the VMs:** the firewall already separates them, for two network
  cards and two addresses per VM.
- **A local DNS server:** a single point of failure for the whole home, on a router that hardly
  lets its clients use one.
