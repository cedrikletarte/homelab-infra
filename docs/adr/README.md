# Architecture decision records

One file per decision: `NNNN-short-title.md`, numbered in order, never renumbered.

## Format

```markdown
# The decision, stated as a sentence

- **Date:** 2026-10-10
- **Status:** Accepted

Context, the decision and why, the alternatives that were rejected.
```

- **Date** is the day the decision was recorded. It never changes.
- **Status** is `Accepted`, or `Superseded by NNNN` once a later decision replaces this one.

## An accepted ADR is never edited

To change a decision, write a new ADR that states the whole new decision and starts its text with `Supersedes NNNN.`, then change the old ADR's status line to `Superseded by NNNN`. That status line is the only edit an accepted ADR ever gets: its text stays as it was, so the history of why things changed stays readable.

A new decision that only adds to an older one (an exception, a new case) does not supersede it: it is a new ADR that refers to the older one, and both stay `Accepted`.

## Index

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-proxmox-host-with-one-vm-per-role.md) | The new server runs Proxmox VE, with Docker only inside one VM per role | Superseded by 0009 |
| [0002](0002-storage-layout.md) | The host boots from an NVMe mirror and keeps all data on one RAIDZ2 pool | Accepted |
| [0003](0003-forgejo-as-the-forge.md) | Forgejo replaces GitLab as the forge, with its CI in the Runner VM | Accepted |
| [0004](0004-ubuntu-vms-managed-by-ansible.md) | The VMs run Ubuntu LTS and Ansible manages the host and every VM | Accepted |
| [0005](0005-doco-cd-in-each-vm.md) | Each VM deploys its own stacks with Doco-CD, from a branch that only CI moves | Accepted |
| [0006](0006-secrets-in-a-private-repo.md) | Secrets live in a private repo that Ansible delivers to the VMs | Accepted |
| [0007](0007-network-and-access.md) | The VMs share the LAN behind the Proxmox firewall, and the VPN runs on the host | Accepted |
| [0008](0008-repo-layout-and-stack-conventions.md) | The stacks are grouped by VM, and each one is self-contained | Accepted |
| [0009](0009-proxmox-host-starting-on-32-gb.md) | The new server runs Proxmox VE with one VM per role, and enters service on 32 GB | Superseded by 0010 |
| [0010](0010-proxmox-host-with-fixed-vm-sizes-on-64-gb.md) | The new server runs Proxmox VE with one VM per role, each with a fixed memory size, on 64 GB | Accepted |
| [0011](0011-jarvis-server-as-a-custom-app.md) | Jarvis Server is a Custom App in the Services VM, and reaches Ollama through a proxy | Superseded by 0013 |
| [0012](0012-the-gpu-vm-takes-8-gib-more-for-the-llm.md) | The GPU VM takes 8 GiB of the host's spare memory to run a larger LLM | Accepted |
| [0013](0013-one-local-hermes-with-a-mail-gatekeeper.md) | One local Hermes is the whole assistant, and only the Mail Gatekeeper reaches the mailbox | Accepted |
| [0014](0014-one-gateway-for-the-connections-of-hermes.md) | Hermes reaches applications through one gateway of our own | Accepted |
| [0015](0015-three-vms-give-4-gib-back-to-the-host.md) | Personal Data, Forge and Runner give 4 GiB back to the host | Accepted |
