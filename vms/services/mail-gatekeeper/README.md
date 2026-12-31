# mail-gatekeeper: the only access to the owner's mailbox

Gives Hermes the few actions it has on the email ([ADR 0013](../../../docs/adr/0013-one-local-hermes-with-a-mail-gatekeeper.md)).
It never sends, deletes, archives or moves a message. The code, its settings and its tests are in the
project `jarvis` on the Forge.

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

## Put it into service

A push to `main` deploys, so the variables always go first, with Ansible run from the branch before its
merge. Never two programs that sort: they would both label the same messages.

1. **Secrets Repo:** the `MAIL_GATEKEEPER_*` and `JARVIS_*` keys of `../.env.example` in
   `vm_env.services`; in `vm_env.assistant`, `HERMES_MAIL_GATEKEEPER_URL` and the three tokens again, as
   `HERMES_MAIL_*_TOKEN`. Dummy values in the lab's.
2. **Firewall, then the variables:** `host.yml`, `vms.yml -e vm=services`, `vms.yml -e vm=assistant`.
3. **Jarvis Server's stack leaves the repo.** Doco-CD stops nothing by itself: once this is deployed, in the
   Services VM, `docker compose -p jarvis down` (without `-v`: its volume serves to go back), then
   `docker ps -a` shows no `jarvis-` container any more. New messages wait.
4. **The gatekeeper gets the Gmail secret.** It reads the last 7 days again and skips what has a label.

Then check, during the day (from 23:00 to 06:00, Discord gets nothing):

- a message sent to oneself gets its label within 10 minutes, one with orders to the model too;
- `curl https://jarvis.<private-zone>/summary` answers 401, and the summary with
  `-H "Authorization: Bearer <JARVIS_API_TOKEN>"`;
- in a chat, Hermes finds an email, and never shows a login code;
- `llm-proxy-1` of the GPU VM stopped for more than an hour while a message waits: "Email sorting by
  Hermes stopped" says `no_answer`. Doco-CD starts a stopped container again: stop `doco-cd-app-1` of that
  VM first, and start both again afterwards.

## Go back to Jarvis Server

Possible for two weeks after the switch, while its image and its variables are kept. In this order, from a
branch, each commit pushed once the one before is seen deployed:

1. Revert the commit that gave the Gmail secret here: this gatekeeper cannot sort any more, which
   `gmail_denied` in its logs confirms.
2. Revert the commit that removed Jarvis Server, its alerts included. It reads the last 7 days again and
   skips what has a label.

## When the sorting stops

New messages wait and are sorted afterwards. The alert gives the cause:

| Cause | What to do |
|---|---|
| `gmail_denied` | Changing the Google password revokes the access: authorize the mailbox again, below |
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
