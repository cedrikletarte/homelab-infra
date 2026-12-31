# One local Hermes is the whole assistant, and only the Mail Gatekeeper reaches the mailbox

- **Date:** 2026-12-30
- **Status:** Accepted. The chats reach the gatekeeper through the gateway of
  [0014](0014-one-gateway-for-the-connections-of-hermes.md), and its code is now in this repo.

Supersedes 0011. An exception to [0010](0010-proxmox-host-with-fixed-vm-sizes-on-64-gb.md) for the
Media VM's memory, and a new Role VM under its criteria; 0010 and
[0012](0012-the-gpu-vm-takes-8-gib-more-for-the-llm.md) stay in force.

## Context

ADR 0011 gave the email sorting its own program, Jarvis Server, which calls the local LLM itself. The
chat was Open WebUI, and the voice a third program on the owner's computer. Each new use meant more
code of our own, and none of them shared memory, reminders or tools.

Hermes Agent does all of it with the local LLM. In trials on 2026-12-30, with Hermes on the owner's
computer and the model on the server, it sorted 200 real emails about as well as Jarvis Server (the
owner's own label found for 83 of 110, against 87), in 17 s per email against 12. It was judged good
enough by the owner as an assistant in French and English, and by voice.

Emails are still hostile input, and Gmail still offers no permission to label without also being able
to send. Unlike Jarvis Server, Hermes also has a memory, the web, a terminal and access to the
owner's computer.

## Decision

- **Engine:** one Hermes for everything: email sorting, Absence Summary, chats in writing and by
  voice. It uses the local LLM only.
- **Place:** a Role VM of its own, the Assistant VM: 3 GiB of memory, 2 vCPUs. It is another trust
  level (hostile content and a terminal). The Media VM goes from 8 to 6 GiB to make room. Its
  outgoing flows to the LAN are refused, except a short list.
- **Mailbox:** the Mail Gatekeeper, a Custom App without AI in the Services VM, is the only program
  with the Gmail secret. It also keeps the state of the sorting, the fixed rules, the metrics and
  the API of the Absence Summary. It replaces Jarvis Server.
- **What Hermes gets from it:** a few tools over MCP, with one token per use. The sorting gets the
  next email and gives an opinion; the gatekeeper decides the labels. The Absence Summary job reads
  the important messages and submits a text, which the gatekeeper checks. The chats search and read,
  never change. Nothing sends, deletes, archives or moves a message, and only the labels of the
  owner's file are used.
- **Tools per use:** the two email jobs have the gatekeeper's tools and nothing else: no web, no
  terminal, no owner's computer.
- **Ollama:** still not published. The proxy in front of it lets Hermes through with its own token,
  on `/v1/chat/completions` only. In the end, Hermes is its only client. One request at a time: a
  question may wait about 20 s behind an email.
- **Access:** Private Access only, through Traefik, with a token for the desktop application and a
  password for the phone. Whoever signs in has all the owner's rights.
- **Voice:** wake word, transcription and voice run on the owner's computer; Hermes calls them there.
- **Image:** built by a project of our own from the official one, at a pinned version, with our
  plugins. Updates are merged by hand.
- **Rules and labels:** still private files of the Secrets Repo, delivered by Ansible
  ([0006](0006-secrets-in-a-private-repo.md)), now to the gatekeeper.
- **Data kept by the gatekeeper:** as before, identifiers, senders, labels and dates, never a subject
  or a body; the text of the Absence Summary in memory only. Neither is backed up.
- **Data kept by Hermes:** the conversations of the email jobs for an hour, the owner's chats for 90
  days unless pinned. The Assistant VM is not in the weekly vzdump; the nightly copy holds only the
  memory and the reminders.
- **Monitoring:** the gatekeeper is the witness. Grafana alerts when Hermes stops calling it, when
  the sorting makes no progress for an hour, and when the model's answers are unusable.
- **Switch:** direct, never both sortings at once. Jarvis Server stays ready to restart for two
  weeks.

## Consequences

Risks the owner accepted:

- **One program holds the Gmail secret and handles the content of emails.** ADR 0011 kept them apart.
  A flaw in the gatekeeper could expose the secret, which also allows sending email.
- **Hermes keeps email text on disk**, which ADR 0011 forbade: an hour for the jobs, 90 days or more
  for what was read in a chat. A sentence of an email noted in its memory would reach the nightly
  copies, off-site included.
- **A hostile email read in a chat** may get an extract out through the web, run a command on the
  owner's computer, or write to the memory, which the sorting then reads. Lists of tools and separate
  tokens prevent mistakes of the model; they are not a boundary against a compromised Hermes. That
  Hermes could still not send, delete, or use a label outside the list.
- Email text crosses the host's bridge without encryption, and the voice crosses the LAN the same way.

Also:

- Root on the Services VM can still read the Gmail secret.
- A failure of the model only shows at the next email or question.
- Our plugins read Hermes's internals, and Hermes releases often: each update has to be tried.
- Acting inside applications and websites by voice is lost with the old voice program.
- The host keeps about 1 GiB less free memory.

## Alternatives rejected

- **Keeping Jarvis Server beside Hermes:** the better isolation, but two engines to maintain, and
  automations of our own to write one by one.
- **Giving Hermes the Gmail secret, or a ready-made Gmail connector:** nothing would then stop a
  hostile email from having messages sent or deleted.
- **A separate Hermes for the emails:** safer, but memory and maintenance for a second instance.
- **The Services VM for Hermes:** next to the Gmail secret, with the whole LAN in reach.
- **The GPU VM:** Plex is exposed to the Internet there, and its memory is short.
- **Two requests at once on the LLM:** a question asked during a sorting is written at 3 to 4 tokens
  per second.
- **Messaging services to reach Hermes from the phone:** the conversations would go through their
  servers.
