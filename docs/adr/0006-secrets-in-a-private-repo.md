# Secrets live in a private repo that Ansible delivers to the VMs

- **Date:** 2026-12-04
- **Status:** Accepted

## Context

This repo is mirrored publicly, so it holds no secret and no real IP address, domain, user
name or path. Those values sit today in untracked files in the server's clone. ADR 0005
removes that clone, and ADR 0004 gives Ansible its own variables and keys, which must be
recoverable without the owner's personal computer.

Doco-CD can decrypt secrets committed to the repo it deploys. On a public mirror that
ciphertext could never be taken back, so its encryption would have to hold for as long as
the secrets matter. On 2026-12-02 the NSA asked for an immediate move to post-quantum
cryptography, citing undisclosed weaknesses found by AI. The affected algorithms are not
named; 256-bit elliptic curves, which age keys use, are the most likely ones.

## Decision

- **Where:** a second, private repo (the Secrets Repo), hosted on Forgejo and cloned on the
  owner's personal computer. It is never pushed to GitHub.
- **What:** every secret, plus the private values that are not secrets (IP addresses,
  domain, real paths, Ansible inventory) and a copy of Ansible's SSH key.
- **Encryption:** Ansible Vault, on whole files, with one long random password. It relies on
  AES-256 and no public-key cryptography.
- **Delivery:** Ansible, run from the personal computer, copies to each VM only the files
  that VM needs. Doco-CD reads them there.
- **The vault password** is kept on the personal computer, with two copies that survive the
  loss of everything at home.
- **CI secrets** are entered by hand in Forgejo, with a copy in the Secrets Repo. CI has
  access to neither the Secrets Repo nor its password.
- **Vaultwarden** stays for people only.
- **Renewal:** during the migration, every secret that is easy to replace is replaced. Keys
  that encrypt existing data are kept. After that, a secret changes only when in doubt.

## Consequences

- Changing a secret takes an Ansible run, and a stack that needs a new secret must receive it
  before its commit is deployed.
- Doco-CD should redeploy a stack whose variables changed on the VM without a new commit. To
  be checked before relying on it.
- Switching the VMs to the GitHub mirror needs nothing more: the secrets are already there.
- Secrets are in clear text on the VM that uses them: root on a VM reads that VM's secrets.
- After losing everything at home, the Secrets Repo is restored from the off-site backup,
  then opened with the vault password. Losing every copy of that password loses the secrets.
- The password must stay random: Ansible Vault protects a weak one poorly.

## Alternatives rejected

- **Encrypted in this repo with SOPS and age:** the least work, since a push would deploy the
  secret with its stack, but the ciphertext is public forever. Post-quantum age keys reduce
  the risk without removing it.
- **SOPS in the private repo, read by Doco-CD:** a decryption key on every VM, and GitHub as a
  fallback would also need a copy of the private repo.
- **Infisical or OpenBao:** one more service, to restore before all the others.
- **Vaultwarden as the source:** needs a master password stored on the VMs.
