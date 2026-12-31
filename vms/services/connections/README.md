# connections: the applications Hermes may use

One gateway (agentgateway) between Hermes and the owner's applications, without Nous Research's
hosted connectors ([ADR 0014](../../../docs/adr/0014-one-gateway-for-the-connections-of-hermes.md)).

    Hermes ── gateway ──┬── tools: our own small tools (tools/*.py) ── agenda, films and series
                        ├── the Mail Gatekeeper (../mail-gatekeeper)
                        └── ready-made MCP servers ── Google Calendar

| Connection | Tools Hermes sees | Goes through |
|---|---|---|
| Agenda | `home_agenda`: read only, every calendar | Google's MCP server |
| Films and series | `home_media_search`, `home_media_calendar`, `home_media_request` | Seerr, Sonarr, Radarr |
| Email | `mail_search_emails`, `mail_read_email`: read only, login codes hidden | The Mail Gatekeeper, which alone has the mailbox |

The jobs that sort the email and write the Absence Summary do not go through here.

## Add a connection

Hermes only knows the gateway: nothing changes in it, nor in its firewall flows. Read `gateway.yaml` first.

**The application has a good MCP server** (a few precise tools, over HTTP):

1. In `gateway.yaml`, a target with its address and `backendAuth`, and a rule that names each allowed
   tool for the client `hermes`. Only the tools that read, to begin with.
2. Its access: a variable in `compose.yaml` and in `../.env.example`, the value in the Secrets Repo.
   Give the key the least rights at the application itself: it is the only limit that holds when a server
   has one tool that does everything.

**It has none, or too many tools, or one call per item:** a file in `tools/`, which `server.py` finds by itself.

    from server import Refused, tool
    NEEDS = ("THING_URL", "THING_KEY")     # left out without them
    def thing_search(title): ...           # returns a short text
    TOOLS = [tool(thing_search, "What it does, for the model.", {"title": {"type": "string"}}, ["title"])]

Its variables go to the service `tools`. An application of another VM needs a firewall flow from the
Services VM (`ansible/group_vars/all/vms.yml`). Add its test in `tests/`.

**Then, in both cases:**

1. `./check.sh`.
2. Variables and firewall with Ansible, from the branch: `host.yml` if a flow changed, `vms.yml -e vm=services`.
3. Merge. Once deployed, restart Hermes if it does not see the new tools.

What was learned from the trials: the local model handles a few tools with a short answer well. It writes
one call per calendar when it has to (2 min 44 s, against 35 s with `agenda`), and gets lost with a server
that asks it to write programs (Cloudflare's). Each tool also takes room in every question.

## Google's access

One for all the Google connections, read only. In Google Cloud, a project in
[personal mode](https://developers.google.com/workspace/calendar/api/guides/configure-mcp-server#quick-setup), a
client of type "Desktop app" marked for an AI-powered agent, its JSON file downloaded. Then `./authorize.py
<file>`, and the three values into the Secrets Repo.

## Put it into service

1. **Secrets Repo:** the `CONNECTIONS_*` keys of `../.env.example` in `vm_env.services`; in
   `vm_env.assistant`, `HERMES_CONNECTIONS_URL` and `HERMES_CONNECTIONS_KEY`. Dummy values in the lab's.
2. `host.yml`, then `vms.yml -e vm=services` and `vms.yml -e vm=assistant`.
3. Merge this stack, then the version of Hermes that knows `CONNECTIONS_URL`.

Check from the Assistant VM: `curl -X POST http://<Services VM>:8091/mcp` answers 401; from another machine,
nothing answers.

## When something fails

- `docker logs connections-tools-1` says which connections are ready or left out.
- `docker logs connections-gateway-1`: `backend authentication failed` is Google refusing the access:
  authorize again.
- A service that is down only takes its own tools away. A new access, or a changed variable, needs the
  containers to be created again.
