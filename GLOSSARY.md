# Homelab Infrastructure

This repo describes and orchestrates a self-hosted homelab: a small fleet of Docker-based services running on personal hardware, exposed selectively to the public internet and to a private LAN/VPN.

## Language

### Service layers

**Platform Infrastructure**:
The networking and security substrate every other service depends on: reverse proxy, public tunnel, intrusion prevention.
_Avoid_: Core services, base stack

**Community Stack**:
A self-hosted service built from an official or community-maintained Docker image, orchestrated via its own `docker-compose.yml` with no build step. The default shape for any new service.
_Avoid_: App, service (when the distinction from Custom App matters)

**Custom App**:
An application whose image is built by the CI of a project of the owner, either written by the owner or an official image with the owner's code added. This repo only runs it.
_Avoid_: Stack (a Custom App is not a Community Stack)

### Hosts

**Hypervisor Host**:
The physical server. It runs the hypervisor, the storage pools, the guests and the few services that must not depend on a guest (VPN Server, backups, UPS shutdown, disk monitoring), never a Community Stack.
_Avoid_: Server, node, host (alone)

**Role VM**:
A guest on the Hypervisor Host with its own Docker daemon, dedicated to one role (Platform, Monitoring, Forge, Runner, Media, Personal Data, GPU, Services, Assistant). A workload gets its own Role VM only for a different trust level, a failure domain that must survive the others, hardware ownership, or its own lifecycle or backup policy.
_Avoid_: Docker VM, app VM

**Platform VM**:
The Role VM that holds Platform Infrastructure.
_Avoid_: Edge VM (Edge Rules already names the Cloudflare filtering)

**GPU VM**:
The one Role VM that owns the GPU; every workload that needs the GPU runs there.
_Avoid_: Compute VM, Plex VM

**Personal Data VM**:
The Role VM that holds data that cannot be downloaded again (photos, files, passwords), under the strictest backup policy.
_Avoid_: Storage VM, data VM

**Assistant VM**:
The Role VM that runs Hermes, apart from the others because it reads hostile content and can run commands.
_Avoid_: Hermes VM, Jarvis VM

**Experiment VM**:
A throwaway guest for trying things without touching the Role VMs. It never gets the GPU.
_Avoid_: Test VM, sandbox

**Backup Host**:
A separate physical machine on the LAN that holds the local copy of the critical data, written append-only by the Hypervisor Host and pruned only from the Backup Host itself. It runs no Community Stack and is powered off between backups.
_Avoid_: Old server, backup server, NAS

### Network & access

**VPN Server**:
The inbound WireGuard endpoint that grants direct remote access to the LAN. It does not depend on any Role VM.
_Avoid_: WireGuard (the term names the role, not the tool)

**Gluetun**:
The outbound VPN role a Community Stack adopts when it needs its own traffic tunneled through a VPN provider, independent of the VPN Server. Each stack that needs it runs its own instance of the role.
_Avoid_: VPN client, egress proxy

**Public Access**:
Reachability from the internet, through Platform Infrastructure's tunnel and reverse proxy, for services meant to be used from outside. Plex is the one exception, reached through a port opened on the router.
_Avoid_: External access

**Private Access**:
Reachability only via the VPN Server or the LAN. The only access level permitted for administration and management interfaces.
_Avoid_: Internal access, admin access

**Edge Rules**:
The Cloudflare WAF rules (geo-block, login rate limit) that filter Public Access before traffic reaches the tunnel. Configured in the Cloudflare dashboard.
_Avoid_: Cloudflare firewall, WAF config

### Data

**Critical Data**:
The data that cannot be downloaded or rebuilt and is therefore copied every night to both the Backup Host and an off-site provider. Media, the file share and copies of files whose original lives elsewhere are not part of it.
_Avoid_: Important data, personal data

**Dedicated Database**:
The database instance that belongs to a single stack. No database is shared between stacks.
_Avoid_: Local database, private database

### Delivery

**Forge**:
The service that holds the git repositories and their merge requests, runs their CI and stores the images of the Custom Apps.
_Avoid_: Git server, GitLab (the term names the role, not the tool)

**Production Branch**:
The branch holding only commits that passed CI, and the only one the Role VMs deploy from. Nobody pushes to it by hand.
_Avoid_: Deploy branch, release branch

**Secrets Repo**:
The private repo that holds every secret and private value of the homelab, encrypted. Unlike this repo, it is never pushed to GitHub.
_Avoid_: Vault (confused with Vaultwarden), private repo

### Assistant

**Jarvis**:
The owner's personal assistant as a whole: the chat, the automations and the voice, all running on the owner's own machines.
_Avoid_: Bot, AI (alone)

**Hermes**:
The agent that is Jarvis's only engine: it answers the owner, in writing and by voice, and runs the automations, with the local LLM.
_Avoid_: Jarvis (the whole assistant), Jarvis Server (the program it replaces)

**Mail Gatekeeper**:
The owner's own program, without AI, that is the only one with access to the owner's mailbox. It offers Hermes a few actions, and decides the labels itself.
_Avoid_: Jarvis Server, gatekeeper (alone, when it may be unclear)

**Connection**:
An application that Hermes may use for the owner, such as their agenda, with the few actions allowed on it. All of them go through one gateway in the homelab, never through a service of Hermes's makers.
_Avoid_: Connector (the hosted ones of Nous Research), plugin, integration

**Jarvis Server**:
The Custom App that sorted email and wrote the Absence Summary before Hermes and the Mail Gatekeeper. It goes away with the switch to them.
_Avoid_: Hermes, engine

**Jarvis Voice**:
The part of Jarvis that listens and speaks on the owner's personal computer. It is not part of the homelab.
_Avoid_: Chatterbox (the term names the role, not the tool)

**Absence Summary**:
The short paragraph that tells the owner, back at the computer, which important emails arrived since the last one they read. Hermes writes it, the Mail Gatekeeper checks and keeps it, Jarvis Voice reads it aloud.
_Avoid_: Digest, morning summary

### Tracking

**Issue Tracker**:
Where this repo's issues and planning maps live: a beads workspace (`.beads/`) kept beside the owner's working clone of the repo, never committed to this repo and never pushed to GitHub; its export is kept in its own private repo on the Forge. Its tickets may therefore hold the private values this repo writes as placeholders.
_Avoid_: beads (the term names the role, not the tool)
