# The stacks are grouped by VM, and each one is self-contained

- **Date:** 2026-12-04
- **Status:** Accepted

## Context

ADR 0001 spreads the stacks over eight Role VMs, and ADR 0005 has each VM deploy its own. The
repo was laid out for one server: nothing in it says where a stack runs, some stacks group
unrelated applications, and they depend on networks and volumes created by hand and on a
Postgres instance they share. Several configuration files hold secrets, so only an example of
them is in git.

## Decision

- **Layout:** `vms/<vm>/<stack>/`. Each VM deploys every stack found in its folder. The repo and
  its history are kept.
- **Common services:** what runs on every VM (metrics exporters, log agent) is described once, in
  `vms/common/`. Ansible starts it on the Runner VM, which has no Doco-CD.
- **One stack per application,** with its own database and cache. Services that do not work
  without each other stay together, such as the downloads and their Gluetun.
- **No shared database.** Nextcloud gets its own Postgres, Open WebUI uses SQLite.
- **Volumes:** named volumes that Compose creates itself. Large files stay in the host's datasets,
  mounted by absolute path.
- **Networks:** each stack has its own. Stacks reach each other through a published port, which
  the Proxmox firewall opens only to the machines that need it.
- **Routes:** every Traefik route is a file kept with Traefik, one per service. Traefik reads no
  Docker labels and has no access to the Docker socket.
- **Variables and secrets:** one file per VM, outside the repo, written by Ansible. The repo holds
  a template without values. A variable is named after its stack.
- **Configuration files** are in git, with variables in place of private values. When a tool cannot
  read variables, its whole file lives in the Secrets Repo and Ansible delivers it.
- **Custom Apps:** the `Dockerfile` lives with the code it builds. Here, a Custom App is a stack
  like any other.
- **During the migration,** `vms/` sits on `main` next to the old folders, which are deleted after
  the cutover.

## Consequences

- Moving a stack to another VM means moving its folder and its data, and stopping the old
  containers by hand.
- `docker compose down -v` deletes the data of a stack: volumes are no longer protected by being
  declared external.
- A volume is named after its stack, so renaming a stack means copying its data.
- A missing or invalid variables file blocks the deployments of the whole VM.
- A service and its route are in two different folders, often deployed by two different VMs.
- Until the cutover, Renovate updates both copies of each stack.

## Alternatives rejected

- **A flat `stacks/` folder with a list per VM:** one more list to keep up to date by hand.
- **Starting a new repo:** loses the history, for nothing the new layout needs.
- **Keeping the Shared Database:** its only remaining client would be Open WebUI, in another VM.
- **One variables file per stack:** clearer ownership, but a configuration file in every stack to
  point to it.
- **Docker labels for the services of the Platform VM:** a second way to declare a route, and the
  Docker socket in a proxy exposed to the Internet.
- **A long-lived branch for the new layout:** it would fall behind the updates made on `main`.
