# The VMs run Ubuntu LTS and Ansible manages the host and every VM

- **Date:** 2026-12-04
- **Status:** Accepted

## Context

ADR 0001 splits the workloads over eight Role VMs and requires their creation,
configuration and updates to be automated. ADR 0002 puts every VM disk on the host's
NVMe pool. The Backup Host is one more machine to manage, powered off most of the time.

The goals, in order: easy to troubleshoot, a VM that is simple to recreate, and little
upkeep. The owner already uses Ansible on a single Ubuntu server.

## Decision

- **Guest OS:** Ubuntu 26.04 LTS in every Role VM and on the Backup Host. One OS to know
  and to patch.
- **One tool:** Ansible configures the Proxmox host, creates the VMs (with the
  `community.proxmox` collection, from Ubuntu's cloud image and cloud-init) and
  configures them.
- **Two disks per VM:** a disposable system disk and a data disk that holds Docker's
  data. The Runner VM has no data disk.
- **Recreating a VM is one command:** it replaces the system disk with a fresh one,
  configures it and starts the VM on the same data disk. The old system disk is kept
  until the new one is known to work.
- **Where it runs:** the owner starts Ansible from a personal computer (Fedora, or
  Windows with WSL as a fallback), never from the server. CI only checks the files.
- **VM updates:** automatic at night, Docker and the NVIDIA driver included, with
  reboots one VM at a time and outside the backups. Major versions of Docker and new
  NVIDIA driver branches are started by hand. The Backup Host updates itself while it is
  awake for a backup.
- **Host updates:** started by hand about once a month, with one command and a notice to
  the users, since a host reboot stops everything.
- **Host install:** Proxmox's automated installer, with an answer file in this repo that
  holds no secrets and selects only the two NVMe drives.

## Consequences

- There is no state file to protect, but also no full preview of VM changes, and a
  machine can drift from the repo between two runs.
- The collection has no module for PCI and directory mappings (the GPU, the shared
  datasets): those are created with Proxmox's own command line, from Ansible.
- Updating a VM's definition does not touch its existing disks: a resize is its own task.
- A Proxmox snapshot covers both disks of a VM. Rolling one back also rolls back the data.
- The data disks live on the NVMe pool: they survive a VM being recreated, not a
  reinstall of the host, which needs the VM backups.
- The HDD pool is created once, by a guarded task that a reinstall never runs again.
- The personal computer holds root access to every machine: its keys and the variables
  Ansible needs must be recoverable without it.
- Moving to the next Ubuntu LTS is done by recreating the VMs one at a time.

## Alternatives rejected

- **NixOS:** fully declarative, with a rollback at boot, but harder to troubleshoot (most
  instructions found online do not apply as they are) and a new release every six months.
  Disposable system disks give most of the same benefit.
- **Debian 13:** as good for seven of the VMs. Its packaged NVIDIA driver (550) is no
  longer maintained and has known security issues; the alternative is NVIDIA's own
  repository, with a module rebuilt at every kernel update. Ubuntu ships a maintained,
  prebuilt driver.
- **Debian everywhere except the GPU VM:** a second OS to know, for no gain.
- **Flatcar or Fedora CoreOS:** every configuration change means rebuilding the VM, and
  NVIDIA support is weak.
- **OpenTofu with the bpg/proxmox provider:** shows a plan before acting, but replacing a
  VM destroys its disks unless they belong to a second, placeholder VM, a setup its
  documentation calls experimental. It is also one more tool, with frequent breaking
  releases.
- **Ansible run by the CI:** would give the Runner VM, isolated because it is not trusted,
  root access to every machine.
