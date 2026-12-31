# The GPU VM takes 8 GiB of the host's spare memory to run a larger LLM

- **Date:** 2026-12-27
- **Status:** Accepted
- **Amended:** 2026-12-31 (no alert on the host's memory pressure any more)

An exception to [0010](0010-proxmox-host-with-fixed-vm-sizes-on-64-gb.md), which stays in force
for everything else.

## Context

The owner wants one model, good at everything, for the chat and for Jarvis's automations: Ollama
keeps one model in memory, so two would keep unloading each other. ADR 0010 gives the GPU VM
12 GiB, and leaves about 12 GiB of the host unassigned for its page cache and an Experiment VM.

`qwen4:35b-a3b` is a mixture-of-experts model: 36 GB on disk, of which 14 GB is a table read from
the SSD as needed. The rest is shared between the GPU and RAM. It was compared with `qwen3.5:9b`,
the model in place, on 2026-12-27: ten French texts, a few general questions, one run each,
Qwen4 with a little thinking and the other without.

| | `qwen4:35b-a3b` | `qwen3.5:9b` |
|---|---|---|
| Tokens per second | 18 to 30 | 70 to 78 |
| Median answer | 15 s | 2 s |
| General questions right | 5 of 5 | 3 of 5 |
| First call, model unloaded | 48 s | 9 s |

Qwen4 makes small mistakes in French; `qwen3.5:9b` writes well but got facts and roles wrong in
several texts. No real email was part of this comparison: the accuracy of the mail sorting is
still to be measured.

## Decision

- **Model:** `qwen4:35b-a3b` in Ollama, with its thinking on low. `qwen3.5:9b` stays downloaded, as
  the fallback.
- **Memory:** the GPU VM goes from 12 to 20 GiB, taken from the memory ADR 0010 left unassigned.
- **Experiment VM:** it no longer fits beside the GPU VM at 20 GiB. To run one, the GPU VM first
  goes back to 12 GiB, and uses `qwen3.5:9b` meanwhile.
- **Data disk:** the GPU VM's goes from 80 to 120 GiB. It was 90% full with both models.
- **VRAM:** Ollama is asked to leave 4 GiB to Plex and Immich, instead of 2. (2 GiB was tried again
  on 2026-12-30, and dropped: see the consequences.)
- **Prompt cache:** capped at 1 GiB. Its default, 8 GiB, filled the VM's memory and got the model
  killed.
- **Alert:** the host's low memory alert fires under 5% available instead of 10%. The VMs keep 10%.

## Consequences

- The host had 7 to 8% of its memory available during the trials and 17% at rest, against about
  23% before. The alert on memory pressure
  (PSI) stays for the VMs. The host's was removed on 2026-12-31: with the Assistant VM (ADR 0013), it
  reached 20 to 45% because the kernel regroups its free memory, while the VMs waited 0.03% of the time.
  The host's low memory alert still tells a real shortage.
- With 4 GiB asked for, about 2.8 GiB of VRAM is left with Qwen4 loaded; with 2 GiB, 0.9 GiB. A 4K
  Plex transcode takes about 750 MiB and an Immich search about 800 MiB: with 2 GiB asked for, each
  worked alone, but a transcode while Immich also ran its image models ran out of VRAM, and both
  failed. The model gained only about 2 tokens per second (from about 22 to 24).
- The first answer after 5 idle minutes takes most of a minute. Jarvis Server needs a timeout that
  allows it.
- Going back means the old sizes in `vm_table`, except the disk, which cannot shrink.

## Alternatives rejected

- **Keeping `qwen3.5:9b` alone:** much faster, and nothing to change, but it misunderstood simple
  requests.
- **`gemma4:26b`:** about 5 s per email in a VM of 12 GiB, short of memory at the time, and behind
  Qwen4 on independent benchmarks.
- **Strata instead of Ollama:** no faster here (about 24 tokens per second, against 23), three
  months old, and it checks the JSON it returns instead of constraining it.
- **Taking the memory from other VMs, or a smaller ZFS ARC:** none of them was measured with less.
