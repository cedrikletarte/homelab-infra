# jarvis: Jarvis Server

Labels the owner's email, with the LLM of the GPU VM
([ADR 0011](../../../docs/adr/0011-jarvis-server-as-a-custom-app.md)). It never sends, deletes,
archives or moves a message. The code, its settings and its tests are in the project `jarvis` on
the Forge.

## Change the sorting rules

    cd homelab-secrets && ansible-vault edit files/mail-rules.md      # then commit
    cd ../homelab-infra/ansible
    ansible-playbook mail-rules.yml -i inventories/prod -i ../../homelab-secrets/inventories/prod

The rules are sentences in a Markdown list, 12 KiB at most, read before each pass, every
5 minutes. They name the categories by their identifier in the project's `jarvis/labels.py`:

    - Messages from example.com and its subdomains are `personal`, except security and invoices.

A wrong label is corrected by hand in Gmail; Jarvis never comes back to a message.

## Change the labels

`files/mail-labels.json` of the Secrets Repo, encrypted like the rules, holds the names, definitions
and colours, and the private groups (a school, an employer). Its format is in the README of the
project `jarvis`. Deliver it with `mail-rules.yml`, then restart both containers: an invalid file
stops them, and their logs say why.

A label renamed there only is created anew. To rename the one that messages already have, or to
reorganize the whole mailbox, use `relabel` in the gatekeeper (same README), after keeping what
`relabel state` prints: it is the backup.

## Put it into service

Each step is checked before the next one. A push to `main` deploys, so the variables always go
first, with Ansible run from the branch before its merge.

1. **Image:** in the project `jarvis`, the secret `REGISTRY_TOKEN`, then the tag of the version in
   `compose.yaml`. Add `JARVIS_REGISTRY` to Renovate's aliases (`.forgejo/README.md`, step 7).
2. **Proxy:** `LLM_PROXY_TOKEN` (`openssl rand -hex 32`) in `vm_env.gpu` of the Secrets Repo, and a
   dummy value in the lab's. Run `host.yml` (firewall) and `vms.yml -e vm=gpu`, then merge the
   branch of the proxy. From the Services VM:

       curl -i http://<gpu-vm-ip>:11435/api/chat -H "Authorization: Bearer <token>" \
         -d '{"model": "qwen4:35b-a3b", "messages": []}'                       # 200
       curl -i http://<gpu-vm-ip>:11435/api/chat -d '{}'                       # 404: no token
       curl -i http://<gpu-vm-ip>:11435/api/tags -H "Authorization: Bearer <token>"   # 404

   From another VM, the port does not answer.
3. **Server, without the mailbox:** the seven `JARVIS_*` keys of `vms/services/.env.example` in
   `vm_env.services`, with invented Gmail values, dummy values in the lab's, and
   `files/mail-rules.md` and `files/mail-labels.json` in the Secrets Repo. Run `host.yml`, `vms.yml -e vm=services` and
   `mail-rules.yml`, then merge the branch of the stack. After an hour, the alert "Email sorting
   stopped" says `gmail_denied`. A rules file emptied, then delivered, raises "Email rules
   unreadable" after 15 minutes.
4. **The mailbox:** authorize it (below) and turn off the Gmail filters that do the same work. Send
   yourself a few messages, one of them with orders to the model. Then stop the proxy
   (`docker stop llm-proxy-1` in the GPU VM): a new message waits, and is sorted once it is back.
   Doco-CD starts it again within 5 minutes; for a longer outage, stop `doco-cd-app-1` there first,
   and start both again afterwards. Both alerts are of normal severity: from 23:00 to 06:00, Discord
   gets nothing.

5. **Absence Summary:** run `host.yml`, then merge the branch of the route.
   `curl https://jarvis.<private-zone>/summary` answers 401, and the summary with
   `-H "Authorization: Bearer <JARVIS_API_TOKEN>"`; `/metrics` answers 404 with the token. On the
   personal computer, put the address and the token in the `.env` of `jarvis-voice`, and run
   its `setup-summary.sh`.

At the first start, only the messages that arrive afterwards are sorted.

## Where the values come from

All in the Secrets Repo, `inventories/prod/group_vars/all/vm-env.yml`; the sorting rules and
the labels are in `files/mail-rules.md` and `files/mail-labels.json`.

| Key | How to get it |
|---|---|
| `LLM_PROXY_TOKEN` (`gpu`) and `JARVIS_MODEL_TOKEN` (`services`) | `openssl rand -hex 32`, the same value in both |
| `JARVIS_MODEL_URL` | `http://{{ vm_ips.gpu }}:11435` |
| `JARVIS_API_TOKEN` | `openssl rand -hex 32`; the same value is `JARVIS_SERVER_TOKEN` in the `.env` of `jarvis-voice` |
| `JARVIS_REGISTRY` | The same value as `PORTFOLIO_REGISTRY` |
| `JARVIS_GMAIL_CLIENT_ID`, `JARVIS_GMAIL_CLIENT_SECRET` | The JSON file of the OAuth client, below |
| `JARVIS_GMAIL_REFRESH_TOKEN` | Printed by `python3 -m jarvis authorize`, below |

To replace one, change it everywhere it is written, then run `vms.yml -e vm=services`, and
`vms.yml -e vm=gpu` for the proxy's token. The secrets and variables of the CI (`REGISTRY_TOKEN`,
`RENOVATE_*`) are in `.forgejo/README.md`.

## Authorize the mailbox

Once, on <https://console.cloud.google.com>, signed in with the mailbox's account:

1. Open <https://console.cloud.google.com/auth/overview/personal>. This page creates the project and
   its OAuth client, in **Personal** mode; the usual consent screen does not offer it. The choice is
   final; an *External* app in testing loses its access after 7 days.
2. Choose a new project and the type **Desktop app**, and leave "Use this client for an AI-powered
   agent" unticked: the program calls Gmail itself, the model has no tool. Download the JSON file
   at once: Google shows the secret only once.
3. Enable the Gmail API in that project.

Then, and each time the access must be given again, on the personal computer, in the project
`jarvis`:

    python3 -m jarvis authorize <the JSON file>

It opens the browser and prints the refresh token. Put it in `JARVIS_GMAIL_REFRESH_TOKEN` of the
Secrets Repo, with the file's `client_id` and `client_secret` in the two other keys, delete the
file, and run `vms.yml -e vm=services`. Doco-CD starts the containers again with the new values.

## When the sorting stops

New messages wait and are sorted afterwards. The alert gives the cause:

| Cause | What to do |
|---|---|
| `gmail_denied` | Changing the Google password revokes the access: authorize the mailbox again, as above. The JSON file was deleted: add a new secret to the client in Google Cloud, and download it |
| `gmail_unreachable` | Gmail, the Internet, or the container `jarvis-gatekeeper-1` |
| `model_unreachable` | The stack `llm` of the GPU VM: Ollama, its proxy, the token. Or the model answers nonsense: `JARVIS_MODEL` in `compose.yaml` sets the fallback, `qwen3.5:9b` |
| `no_rules` | No valid rules file was ever delivered: `mail-rules.yml` |
| `internal_error` | The logs of `jarvis-server-1`, in Dozzle |
| `pass_stuck` | A pass never ended: restart `jarvis-server-1` |

The logs never hold a sender, a subject or a text. To see why a message got its label, open it in
Gmail.

## If the Gmail secret leaks

Whoever has it can read and send email. First, revoke the access: Google account, *Security*, *Your
connections to third-party apps and services*, Jarvis, *Delete all connections*. Then delete the
OAuth client in Google Cloud, create another one, and authorize the mailbox again.

## Go back

Delete `vms/services/jarvis/` (Doco-CD stops the stack), then delete its labels in Gmail
(those of the labels file; the owner already had some of them):
the messages stay as they are. Revoke the access as above.
