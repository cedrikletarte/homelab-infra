# mail-gatekeeper: the only access to the owner's mailbox

Gives Hermes the few actions it has on the email ([ADR 0013](../../../docs/adr/0013-one-local-hermes-with-a-mail-gatekeeper.md)).
It never sends, deletes, archives or moves a message. The code, its settings and its tests are in the
project `jarvis` on the Forge. **For now a dry run:** the Gmail secret here is invented.

## Change the sorting rules

    cd homelab-secrets && ansible-vault edit files/mail-rules.md      # then commit
    cd ../homelab-infra/ansible
    ansible-playbook mail-rules.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod

The rules are sentences in a Markdown list, 12 KiB at most, read before each run, every
5 minutes. They name the categories by their identifier in the project's `jarvis/labels.py`:

    - Messages from example.com and its subdomains are `personal`, except security and invoices.

A wrong label is corrected by hand in Gmail; the gatekeeper never comes back to a message.

## Change the labels

`files/mail-labels.json` of the Secrets Repo, encrypted like the rules, holds the names, definitions
and colours, and the private groups (a school, an employer). Its format is in the README of the
project `jarvis`. Deliver it with `mail-rules.yml`, then restart the gatekeeper, then Hermes: an
invalid file stops the gatekeeper, and its logs say why.

A label renamed there only is created anew. To rename the one that messages already have, or to
reorganize the whole mailbox, use `relabel` (same README) with Hermes's sorting job stopped,
after keeping what `relabel state` prints: it is the backup.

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
| `gmail_denied` | Expected during the dry run. Then: changing the Google password revokes the access: authorize the mailbox again, below |
| `gmail_unreachable` | Gmail or the Internet |
| `no_answer` | Hermes calls but does not sort: the stack `llm` of the GPU VM (Ollama, its proxy, the token), then Hermes's logs |
| `no_rules` | No valid rules file was ever delivered: `mail-rules.yml` |
| `internal_error` | The logs of `mail-gatekeeper-gatekeeper-1`, in Dozzle |
| `unknown` | Nothing failed, yet nothing moved: the same logs, then Hermes's |

"Hermes silent": Hermes is stopped, or its jobs are. After a long outage of the gatekeeper, Hermes may take
an hour to call it again: restart Hermes. "Model answers unusable": three emails in a row went to the owner
because Hermes's answers were invalid.

The logs never hold a sender, a subject or a text.

## Authorize the mailbox

Once, on <https://console.cloud.google.com>, signed in with the mailbox's account:

1. Open <https://console.cloud.google.com/auth/overview/personal>. This page creates the project and
   its OAuth client, in **Personal** mode; the usual consent screen does not offer it. The choice is
   final; an *External* app in testing loses its access after 7 days.
2. Choose a new project and the type **Desktop app**, and leave "Use this client for an AI-powered
   agent" unticked: the program calls Gmail itself. Download the JSON file at once: Google shows the
   secret only once.
3. Enable the Gmail API in that project.

Then, and each time the access must be given again, on the personal computer, in the project
`jarvis`:

    python3 -m jarvis authorize <the JSON file>

It opens the browser and prints the refresh token. Put it in `JARVIS_GMAIL_REFRESH_TOKEN` of the
Secrets Repo, with the file's `client_id` and `client_secret` in the two other keys, delete the
file, and run `vms.yml -e vm=services`. Doco-CD starts the containers again with the new values.

## If the Gmail secret leaks

Whoever has it can read and send email. First, revoke the access: Google account, *Security*, *Your
connections to third-party apps and services*, Jarvis, *Delete all connections*. Then delete the
OAuth client in Google Cloud, create another one, and authorize the mailbox again.
