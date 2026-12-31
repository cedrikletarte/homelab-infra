# mail-gatekeeper: the only access to the owner's mailbox

Gives Hermes the few actions it has on the email ([ADR 0013](../../../docs/adr/0013-one-local-hermes-with-a-mail-gatekeeper.md)).
It never sends, deletes, archives or moves a message. The code, its settings and its tests are in the
project `jarvis` on the Forge. **For now a dry run:** Jarvis Server (`../jarvis`) still sorts the email,
and the Gmail secret here is invented.

The sorting rules and labels are the same files as Jarvis Server's: `../jarvis/README.md` says how to
change them. After a change of the labels, restart the gatekeeper, then Hermes.

## Put the dry run into service

A push to `main` deploys, so the variables always go first, with Ansible run from the branch before its
merge.

1. **Secrets Repo:** `MAIL_GATEKEEPER_SORTING_TOKEN`, `MAIL_GATEKEEPER_SUMMARY_TOKEN` and
   `MAIL_GATEKEEPER_CHATS_TOKEN` in `vm_env.services` (`openssl rand -hex 32` each); in `vm_env.assistant`,
   `HERMES_MAIL_GATEKEEPER_URL` and the first two again, as `HERMES_MAIL_SORTING_TOKEN` and
   `HERMES_MAIL_SUMMARY_TOKEN`. Dummy values in the lab's.
2. **Firewall, then the variables:** `host.yml`, `vms.yml -e vm=services`, `vms.yml -e vm=assistant`.
3. **Merge the branch.**

Then see each alert, during the day (from 23:00 to 06:00, Discord gets nothing):

- after an hour, "Email sorting by Hermes stopped" says `gmail_denied`: this is the expected state;
- `hermes-hermes-1` stopped for 35 minutes: "Hermes silent", and the alert above goes quiet;
- `mail-gatekeeper-gatekeeper-1` stopped for 15 minutes: "Metrics source down".

Doco-CD starts a stopped container again: stop `doco-cd-app-1` of that VM first, and start both again
afterwards. `no_answer` (the proxy of Ollama stopped) and "Model answers unusable" need waiting emails, so
they are seen at the switch.

## When the sorting stops

New messages wait and are sorted afterwards. The alert gives the cause:

| Cause | What to do |
|---|---|
| `gmail_denied` | Expected during the dry run. Then: the mailbox must be authorized again, `../jarvis/README.md` |
| `gmail_unreachable` | Gmail or the Internet |
| `no_answer` | Hermes calls but does not sort: the stack `llm` of the GPU VM (Ollama, its proxy, the token), then Hermes's logs |
| `no_rules` | No valid rules file was ever delivered: `mail-rules.yml` |
| `internal_error` | The logs of `mail-gatekeeper-gatekeeper-1`, in Dozzle |
| `unknown` | Nothing failed, yet nothing moved: the same logs, then Hermes's |

"Hermes silent": Hermes is stopped, or its jobs are. After a long outage of the gatekeeper, Hermes may take
an hour to call it again: restart Hermes. "Model answers unusable": three emails in a row went to the owner
because Hermes's answers were invalid.

The logs never hold a sender, a subject or a text.
