# mail-gatekeeper: the only access to the owner's mailbox

Gives Hermes the few actions it has on the email ([ADR 0013](../../../docs/adr/0013-one-local-hermes-with-a-mail-gatekeeper.md)).
It never sends, deletes, archives or moves a message. The code is in
`mail_gatekeeper/`, in Python's standard library only: no image to build, a push to `main` deploys it.

## Change the sorting rules

    cd homelab-secrets && ansible-vault edit files/mail-rules.md      # then commit
    cd ../homelab-infra/ansible
    ansible-playbook mail-rules.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod

The rules are sentences in a Markdown list, 12 KiB at most, read before each run, every
5 minutes. They name the categories by their identifier in `mail_gatekeeper/labels.py`:

    - Messages from example.com and its subdomains are `personal`, except security and invoices.

A wrong label is corrected by hand in Gmail; the gatekeeper never comes back to a message.

## Change the labels

`files/mail-labels.json` of the Secrets Repo, encrypted like the rules, holds the names, definitions
and colours, and the private groups (a school, an employer):

    {
      "base": {"invoice": {"name": "Factures", "color": "green"}},
      "groups": {"school": {"name": "École", "definition": "About the school.", "color": "purple"}}
    }

`base` can give another `name`, `definition` or `color` to a label of `mail_gatekeeper/labels.py`.
Deliver the file with `mail-rules.yml`, then restart the gatekeeper, then Hermes: an invalid file stops the gatekeeper, and its logs say why.

A label renamed there only is created anew. To rename the one that messages already have, or to
reorganize the whole mailbox, use `relabel` (below) with Hermes's sorting job stopped,
after keeping what `relabel state` prints: it is the backup.

## Put it into service

A push to `main` deploys, so the variables always go first, with Ansible run from the branch before its
merge. Never two programs that sort: they would both label the same messages.

1. **Secrets Repo:** the `MAIL_GATEKEEPER_*` keys of `../.env.example` in `vm_env.services`; in
   `vm_env.assistant`, `HERMES_MAIL_GATEKEEPER_URL` and the tokens of the two jobs again, as `HERMES_MAIL_*_TOKEN`.
   Dummy values in the lab's.
2. **Firewall, rules, then the variables:** `host.yml`, `mail-rules.yml`, `vms.yml -e vm=services`,
   `vms.yml -e vm=assistant`.
3. **Merge.** It reads the last 7 days and skips what has a label.

Then check, during the day (from 23:00 to 06:00, Discord gets nothing):

- a message sent to oneself gets its label within 10 minutes, one with orders to the model too;
- `curl https://jarvis.<private-zone>/summary` answers 401, and the summary with
  `-H "Authorization: Bearer <MAIL_GATEKEEPER_API_TOKEN>"`;
- in a chat, Hermes finds an email, and never shows a login code;
- `llm-proxy-1` of the GPU VM stopped for more than an hour while a message waits: "Email sorting by
  Hermes stopped" says `no_answer`. Doco-CD starts a stopped container again: stop `doco-cd-app-1` of that
  VM first, and start both again afterwards.

## What it serves

| Port | For | Content |
|---|---|---|
| 8090 | Hermes | One MCP address and one token per use |
| 8080 | The owner's computer | The API of the Absence Summary |
| 9090 | Prometheus | Metrics, without a sender, a subject or a label |

| Use | Tools |
|---|---|
| `/sorting/mcp` | `next_email`, `classify` |
| `/summary/mcp` | `read_important_emails`, `submit_summary` |
| `/chats/mcp` | `search_emails`, `read_email`, for the owner's chats, through the gateway (`../connections`): never spam, trash nor drafts |

In the chats, only the sender and the time are shown of a message labelled "Sécurité" or "À vérifier",
not sorted yet, or where the code finds a login code or a link that opens an account (`mail_gatekeeper/chats.py`).
It hides too much rather than too little, and may still miss one in a badly sorted message.

`GET /sorting/waiting` and `GET /summary/waiting`, with the same tokens, answer `{"waiting": n}`: the
script that runs before each job of Hermes asks it, and does not wake the model for zero. **Asking starts
a run**: 5 emails at most, and an email left without an answer in the previous run is counted as failed.
Reading the mailbox may take a minute after an outage.

Hermes keeps the description of the tools it got when it connected: restart it after a change of the
labels file. The owner's rules come with the first email of each run instead, so they are always current.

`mail_gatekeeper/sorting.py` holds the sorting, `mail_gatekeeper/summary.py` the summary, `mail_gatekeeper/prompts.py` what the model
is told, `mail_gatekeeper/labels.py` the labels and `mail_gatekeeper/mailbox.py` the limit of what is done in the mailbox.

## Reorganizing the whole mailbox

`python -m mail_gatekeeper relabel state` and `relabel change`, by hand in the container: the first prints which
messages have which labels (keep it: it is the backup), the second renames, colours, adds and removes
labels of the list from a plan (`mail_gatekeeper/relabel.py`). Stop Hermes's sorting job meanwhile. The owner's
other labels never change.

## The Absence Summary

Hermes writes it ahead of time, as soon as an important message is missing from it, but waits up to 30
minutes for the sorting of a backlog to end. A fixed sentence, which only counts the messages, replaces a
text refused twice, and serves meanwhile when nothing came within 15 minutes.

The API, with `Authorization: Bearer <MAIL_GATEKEEPER_API_TOKEN>`:

- `GET /summary`: `{"nothing": false, "version": "…", "written": 1790000000.0, "en": "…", "fr": "…"}`.
  When there is nothing to say, `nothing` is true, `version` and `written` are null, and the texts
  say so. Answers 503 while something remains to be said and is not written yet.
- `POST /summary/read` with `{"version": "…"}`: marks that version as read. What arrived after it
  is in the next summary. Answers 409 to an unknown version.

## Change the code

    tests/run.sh      # the whole suite, about 10 seconds; needs Python only

It runs the real program between an invented Gmail and an invented Hermes (`simulators/`), and only looks
at what Gmail, Hermes, Prometheus and the PC would see. It says nothing about how well the model sorts.
The CI runs it before each deployment. Every email here is invented: never add a real one, this repo
is mirrored publicly.

`mail_gatekeeper/sorting.py` holds the sorting, `summary.py` the summary, `prompts.py` what the model is told,
`labels.py` the labels and `mailbox.py` the limit of what is done in the mailbox.

## Go back to Jarvis Server

Until 2027-01-14, while its image (project `jarvis` on the Forge) and its variables are kept. In this order,
each commit pushed once the one before is seen deployed:

1. Remove this stack, then, in the Services VM, `docker compose -p mail-gatekeeper down` (without `-v`).
2. Revert the commit that removed Jarvis Server (6e5c267), its alerts included. It reads the last 7 days
   again and skips what has a label.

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

Then, and each time the access must be given again, on the personal computer, in this
folder:

    python3 -m mail_gatekeeper authorize <the JSON file>

It opens the browser and prints the refresh token. Put it in `MAIL_GATEKEEPER_GMAIL_REFRESH_TOKEN` of the
Secrets Repo, with the file's `client_id` and `client_secret` in the two other keys, delete the
file, and run `vms.yml -e vm=services`. Doco-CD starts the containers again with the new values.

## If the Gmail secret leaks

Whoever has it can read and send email. First, revoke the access: Google account, *Security*, *Your
connections to third-party apps and services*, Jarvis, *Delete all connections*. Then delete the
OAuth client in Google Cloud, create another one, and authorize the mailbox again.
