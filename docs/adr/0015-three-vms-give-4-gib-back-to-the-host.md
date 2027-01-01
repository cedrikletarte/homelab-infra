# Personal Data, Forge and Runner give 4 GiB back to the host

- **Date:** 2027-01-01
- **Status:** Accepted

Adds to [0010](0010-proxmox-host-with-fixed-vm-sizes-on-64-gb.md), which stays in force: fixed sizes, no
ballooning, no overcommit. Only its refusal of smaller sizes changes.

## Context

ADR 0010 refused smaller sizes for the VMs that use little, for two reasons: the measurements covered a few
hours without the nightly backups, and nothing needed the memory. Neither holds any more.

- **The host is short.** Since the GPU VM's 8 GiB more (ADR 0012) and the Assistant VM (ADR 0013), it went
  down to 5.1% of its memory available in the week before 2027-01-01. Its alert fires under 5%.
- **The measurements cover 13 days**, nightly backups and updates included. Used is the total minus what is
  available, its highest value in Prometheus:

  | VM | Size | Highest use |
  |---|---|---|
  | Personal Data | 6 GiB | 2.4 GiB |
  | Runner | 4 GiB | 1.6 GiB |
  | Forge | 3 GiB | 0.9 GiB |

A VM that uses little does not give the rest back: on the host, every VM takes nearly its whole size, since
Linux fills the free memory of the guest with its page cache. A smaller size is the only way to get it.

## Decision

- **Personal Data:** 4 GiB instead of 6.
- **Forge:** 2 GiB instead of 3.
- **Runner:** 3 GiB instead of 4.
- **The 4 GiB stay with the host.** They are not handed out to another VM.

## Consequences

- The host has about 8 GiB beyond the VMs, its own use and the ARC, instead of 4.
- At their highest use so far, the three VMs would keep between a third and a half of their memory available.
  Their alert fires under 10%.
- Their page cache and their zram swap, half of the memory, shrink with them.
- A large import of photos or a heavier image build than those of the 13 days may need more. The alerts on
  memory (pressure, little left) tell it, and the old size comes back with one line and a stop and start.

## Alternatives rejected

- **A smaller GPU VM:** it looks nearly empty, but the part of the LLM kept in RAM is there, as page cache.
- **A smaller Media VM:** it used up to 4.3 GiB of its 6, with FlareSolverr's browser.
- **A smaller ARC:** it answers 75 to 80% of the reads.
