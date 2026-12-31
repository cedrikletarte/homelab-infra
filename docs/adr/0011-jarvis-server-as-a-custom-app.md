# Jarvis Server is a Custom App in the Services VM, and reaches Ollama through a proxy

- **Date:** 2026-12-24
- **Status:** Superseded by 0013
- **Amended:** 2026-12-28 (several labels per message, private labels file, mailbox reorganized once)

## Context

Jarvis gets automations that use the local LLM: sorting the owner's email first, then filing
invoices and writing a digest of what happened while the owner was away. Emails are hostile
input, and Gmail offers no permission that allows labelling a message without also allowing to
send one. "Never sends, never deletes" therefore rests on our own side.

Only Ollama needs the GPU. Its API has no password, so it is not published (the `llm` stack, in
the GPU VM), and the Proxmox firewall filters by VM, not by container.

## Decision

- **Engine:** a Custom App in Python, Jarvis Server, with one module per automation. Its code has
  its own repo on the Forge, apart from Jarvis Voice, which runs on the owner's personal computer.
- **Place:** the Services VM, as the stack `vms/services/jarvis/`. This adds a case to the
  topology of ADR 0010, it does not change it.
- **Mailbox secret:** held by a separate container of the stack, from the same image. It offers
  the rest of Jarvis Server only these actions: read, create a label, add or remove a label of
  Jarvis. The containers that handle the content of messages never get the secret, and the model
  gets neither the secret nor any tool.
- **Ollama:** still not published. A proxy in the `llm` stack asks for a token and lets only
  `/api/chat` through; the firewall opens its port to the Services VM only.
- **Sorting rules:** a Markdown file in plain language, written by the owner and read by the model
  before each pass. It names private senders, so it lives in the Secrets Repo and Ansible delivers
  it to the Services VM (ADR 0006).
- **Labels:** a message gets one nature (what it is), the groups it is about (a school, an employer)
  and "À traiter" when it expects an action. The groups name private organizations, so they are in
  a file of the Secrets Repo too, delivered with the rules.
- **Older messages:** the server only sorts what arrives. The rest of the mailbox is labelled once,
  by hand, with a command of the gatekeeper's container that renames, colours, adds and removes
  labels, after a backup of every label.
- **Limit of the labels:** Jarvis only creates, adds and changes the labels of its list, checked by
  the gatekeeper against the labels file. They have no prefix, as the owner prefers (amended
  2026-12-30; they were under `Jarvis/`), so a label the owner already had with the same name is
  shared. The owner's others are never changed: the owner removes those that are no longer useful.
- **Data kept:** a SQLite database with message and conversation identifiers, senders, labels and
  dates. No body and no subject, neither there nor in the logs, which Dozzle shows.
- **One exception, the Absence Summary:** a single file holds the few sentences written from the
  important messages. Each new version replaces it, it is deleted once read or after 7 days, and
  it stays out of the logs and the backups: it is kept in memory only, because the weekly vzdump
  copies the VM's disks, and written again after a restart if it had not been read. The owner's
  computer gets it through Private Access, with a token that only allows reading it and marking it
  as read.
- **Monitoring:** Jarvis Server publishes metrics, without senders, subjects or labels, and Grafana
  raises the alerts: no complete pass for an hour, with its cause, or an unreadable rules file. It
  does not write to Discord itself: a stopped program cannot report that it stopped.
- **Backups:** the database is not in the nightly copies. If it is lost, Jarvis Server starts from
  an empty one and reads the last 7 days of the inbox again, except the messages that already have
  one of its labels.

## Consequences

- The owner is the only maintainer of the engine.
- Root on the Services VM can still read the mailbox secret, then read and send email. The
  separate container protects against a flaw in the rest of Jarvis Server, not against that.
- The email text crosses the network between the two VMs without encryption, on the host's
  bridge.
- Jarvis only labels: the owner fixes a wrong label by hand, and Jarvis learns nothing from it. A
  new rule takes an edit in the Secrets Repo and an Ansible run, and the model may still misapply
  it.
- Finding out why a message was sorted wrongly means opening it in the mailbox.
- Chat and automations share one Ollama, which keeps one model in memory: using two different
  models makes them unload each other.

## Alternatives rejected

- **n8n:** covers every planned automation with ready-made nodes, but its workflows live in its
  database, it publishes security advisories often, it keeps the content of past runs by default,
  and nothing would limit what it does with the mailbox secret.
- **MailRules, inbox-zero:** the first uses IMAP and moves messages instead of labelling them;
  the second needs a public webhook, Postgres and Redis.
- **The GPU VM:** nothing to open between VMs, but Plex is exposed to the Internet there, next to
  the mailbox secret.
- **The Personal Data VM:** puts a program that reads hostile content next to the data that
  cannot be downloaded again.
- **A Role VM of its own:** the best isolation, for a fixed share of memory and one more guest to
  maintain.
- **Publishing Ollama's port to the Services VM:** every container of that VM could then delete
  or replace a model.
- **Open WebUI's authenticated relay to Ollama:** makes the automations depend on the chat
  interface, with a key made by hand and kept in its database.
