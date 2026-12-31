# Hermes reaches applications through one gateway of our own

- **Date:** 2026-12-31
- **Status:** Accepted

Adds to [0013](0013-one-local-hermes-with-a-mail-gatekeeper.md), which stays in force.

## Context

The owner wants Hermes to use their applications, their agenda and their films and series first, and to add others
easily. Hermes has ready-made connectors, but Nous Research hosts them: it and its provider hold the
accesses and receive what is read. Hermes also connects to MCP servers by itself; the accesses would then
be in the Assistant VM, beside a terminal and hostile content.

## Decision

- **One gateway**, agentgateway, in the Services VM (stack `connections`). Hermes has its address and one key.
- **The gateway holds the accesses** and lists the tools allowed to each client. What no rule names is hidden.
- **Two kinds of connection:** a ready-made MCP server, which is an entry in the gateway's file; or a small
  tool of our own, which is one Python file without dependencies.
- **Read only first.** The only action today is requesting a film or a series in Seerr.
- **The Mail Gatekeeper is a connection for the chats,** and still decides what they may read of an email. The
  two email jobs reach it directly, each with its own token, and get none of the rest. Neither do the scheduled
  tasks.
- **Our own code lives beside its stack** in this repo, when Python's standard library is enough: the small
  tools and the Mail Gatekeeper, whose project of its own spread its settings over three repos.

## Consequences

- Adding a connection changes one stack. Hermes, its image and its firewall flows stay as they are.
- The gateway and `tools` hold every access of the connections: a flaw there exposes them all. Seerr, Sonarr
  and Radarr have no read-only key, so our code is what limits them.
- A hostile email or page read in a chat could make Hermes read the agenda and leak it through the web, or
  request a film. It cannot change the agenda.
- Google's own server sees nothing that Google did not have already.
- If the gateway is down, the chats lose the connections, the email included. The sorting goes on.
- The Mail Gatekeeper's code is public, in the mirror. No image of ours means no security scan of it: the
  official Python image is updated by Renovate.
- agentgateway is young and changes fast: its version is pinned, and each update goes through `check.sh`.

## Alternatives rejected

- **Nous Research's connectors:** the accesses and the content at third parties.
- **Hermes connected to each service:** simpler, but the accesses beside hostile content, and a new
  version or configuration of Hermes for each connection.
- **MCPJungle:** set up by commands and a database rather than by a file of the repo.
- **Docker MCP Gateway, MetaMCP:** archived. **ContextForge, Obot:** made for organizations.
- **Ready-made servers for films and series:** too many tools for the local model, or only weeks old.
