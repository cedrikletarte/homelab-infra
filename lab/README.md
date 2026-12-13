# Lab: the nested Proxmox

A Proxmox VE installed in a Hyper-V VM on the owner's personal computer, where the playbooks
of `ansible/` are developed and replayed from nothing without touching the production. It
has its own inventory (`ansible/inventories/lab/`, plus `inventories/lab/` of the Secrets
Repo) with smaller VMs, no GPU passthrough, dummy secrets, and nothing that reaches a real
outside service. See `docs/new-server/migration.md`, step 1.1.

Private values are placeholders here: `<lab-dir>` (the lab folder on the Windows data disk,
apart from the triage copies), `<lab-subnet>`, `<lab-gateway>` (Windows on the lab switch),
`<lab-host-ip>`. Their values are in the Secrets Repo, `inventories/lab/host_vars/hypervisor.yml`.

## The VM

| Item | Value |
|---|---|
| Hyper-V VM | `homelab-lab-pve`, Generation 2, Secure Boot with the "Microsoft UEFI Certificate Authority" template |
| CPU, memory | 8 vCPUs, 12 GiB static (nested virtualization requires static memory); WSL capped at 8 GiB and gives its page cache back (`wslconfig.example`) |
| Disks | two 100 GiB dynamic VHDX, installed as ZFS RAID1 like the two NVMe drives; one 50 GiB VHDX, attached after the install, that plays IronWolf #1 |
| Network | internal switch `homelab-lab` with a NAT to the Internet; Windows at `<lab-gateway>`, Proxmox at `<lab-host-ip>`, static MAC, MAC spoofing on (else the guests on `vmbr0` get no network) |
| From WSL | WSL keeps its NAT networking (mirrored networking fails on this computer); Windows routes between WSL's interface and the lab switch |
| Files | `<lab-dir>`: the Proxmox ISO, the prepared ISO, and the VM's folder with its disks |

Files:

- `setup-host.ps1`: setup, elevated: "Hyper-V Administrators", switch, NAT, routing between
  WSL and the switch, and `<lab-gateway>:9418` forwarded to the git daemon in WSL.
- `rebuild.ps1`: destroys and rebuilds the VM, or restores its checkpoint. Run by `rebuild.yml`.
- `rebuild.yml`: prepares the ISO (`proxmox/prepare-iso.yml`), rebuilds, waits for SSH.
- `wslconfig.example`: the `.wslconfig` that leaves room for the VM.
- `git-daemon.sh`: serves the working clone read-only to the lab's Doco-CD instances.

## Setup, once

1. Docker Desktop: Settings, Resources, WSL integration, enabled for the WSL distribution
   (`proxmox/prepare-iso.yml` runs a Debian container).
2. In an elevated PowerShell:
   `powershell -ExecutionPolicy Bypass -File <path-to-clone>\lab\setup-host.ps1 -Subnet <lab-subnet> -GatewayAddress <lab-gateway>`
3. Copy `wslconfig.example` to `%USERPROFILE%\.wslconfig`.
4. Sign out of Windows and in again: the group membership and the `.wslconfig` take effect.

WSL's network interface is created again at each start of WSL, and loses its routing: after a
sign-out, a reboot or `wsl --shutdown`, run `setup-host.ps1` again (step 2), and
`lab/git-daemon.sh start`. `rebuild.yml` checks the routing first and stops if it is missing.

## Use

From the repo root, in WSL, with `ANSIBLE_VAULT_PASSWORD_FILE` set:

    # From nothing: prepared ISO, new VM, unattended install (about 10 minutes), checkpoint,
    # then Ansible reaches the host. Destroying the old VM first can take half an hour: Hyper-V
    # merges the checkpoint into the disks it is about to delete, slower the more the lab holds.
    ansible-playbook lab/rebuild.yml -i ansible/inventories/lab -i ../homelab-secrets/inventories/lab

    # Then the whole server, once (about 70 minutes for the eight VMs and the Samba LXC). With
    # this, step 1.1's Done when, apart from the stacks. Now that vms/ holds the stacks, every
    # Doco-CD deploys them as soon as its VM exists, which this one pass cannot hold: play
    # site.yml's playbooks in its order instead, host.yml, then vms.yml -e vm=<name> one VM at
    # a time (the next once the last has settled, the others stopped), samba.yml, and
    # backups.yml -e vm=<name> for each VM with dumps (see "The Role VMs and their stacks").
    cd ansible && ansible-playbook site.yml -f 2 -i inventories/lab -i ../../homelab-secrets/inventories/lab

    # Back to the checkpoint "Proxmox installed, before Ansible", in seconds, to replay a playbook.
    ansible-playbook lab/rebuild.yml -i ansible/inventories/lab -i ../homelab-secrets/inventories/lab -e lab_restore=true

## The Role VMs and their stacks

`ansible/site.yml` (or `vms.yml`) creates the Role VMs in the nested Proxmox, smaller than on the
real server and without the GPU (`ansible/inventories/lab/group_vars/all/vms.yml`), at the lab
addresses of the Secrets Repo. All eight together fill the nested Proxmox (about 10 of its
12 GiB): build them with `-f 2` (two configured at a time, else SSH and sudo time out), then
work on one VM with `-e vm=<name>` and stop the VMs not in use. The disks are the other limit:
two VMs pulling their images and starting their stacks at once saturate the lab's I/O (its disks
are dynamic VHDX files), first starts that write a lot (Grafana's database migrations, CrowdSec)
outlast their start period, and Doco-CD restarts them until they make it. Create and deploy one
VM at a time, and wait until it settles before the next. Their Doco-CD instances follow the working clone's `main`, not
`production`: a local commit is deployed within a minute, nothing is pushed. The clone is served
over `git://` by a git daemon in WSL; Windows forwards `<lab-gateway>:9418`, on the lab switch,
to it (`setup-host.ps1`):

    lab/git-daemon.sh start     # after each start of WSL; also stop, status

Only the clone's own repository is served, read-only: not the issues repo in `.beads/`. The lab
deploys every stack except `cloudflared` and `cloudflare-ddns`, which would reach real outside
services, and `nvidia-gpu-exporter`, which needs a GPU (`doco_cd_excluded_stacks`). The other
stacks of the GPU VM run on the CPU, Ollama with a very small model. There is no night window
in the lab.

Nothing leaves the lab, notifications included: Grafana's alerts and heartbeat, and Apprise's
relay of the notifications of Doco-CD and of the Gluetun watchdog, go to port 9999 of the
Monitoring VM (the lab's Secrets Repo). The Gluetun watchdog's generator is fake too: PIA is never
reached (`ansible/README.md`). To see them, start a listener there by hand, and stop it afterwards:

    docker run --rm -p 9999:8080 mendhak/http-https-echo:43   # each request in its log

Without a tunnel, the Gluetun of `downloads` (and of `searxng`) never becomes healthy, and Doco-CD
counts a deployment as done only once every service with a healthcheck is healthy: in the lab,
these stacks' deployments always end failed and are retried at each poll, without recreating
anything. Their containers run all the same, and the interfaces behind Gluetun answer through
Traefik. Under the real tunnel, only a deployment made during a VPN outage fails this way, and
the next poll finishes it.

Memory runs out once the stacks run: a VM with a shared folder (virtiofs) never gives its
memory back to the balloon, and when the nested Proxmox is full its kernel kills whole VMs.
Platform, Personal Data (up to 6 GiB) and GPU (4 GiB) do not fit together: to test Immich's
machine learning, Personal Data runs at its minimum for the test
(`qm set 106 --memory 3072 --balloon 0`, which the next `vms.yml` undoes). On the CPU, Ollama's
32k context does not fit in the GPU VM's 4 GiB either: chat with a variant of the small model
made with `PARAMETER num_ctx 2048` (`ollama create`).

The lab's host keys change at each rebuild: they are kept in `~/.ssh/known_hosts_homelab_lab`,
apart from the real ones. The rebuild forgets the old key of the host, and `pve_vm` and `pve_samba`
those of the guests they create. The web UI is at
`https://<lab-host-ip>:8006`, user `root`, password in the Secrets Repo.

## The lab's Forgejo, and step 2.4

The Forge VM's Forgejo has one user, `lab` (password in the Secrets Repo, `forgejo_lab_admin`),
created by hand after its first deployment:

    ssh <admin-user>@<forge-vm-ip> sudo docker exec forgejo-forgejo-1 \
      forgejo admin user create --admin --username lab --password <password> --email lab@lab.test --must-change-password=false

Its private name has no DNS record in the lab and Traefik's certificate is self-signed there:
every VM resolves the name in `/etc/hosts`, Docker trusts the registry without checking it, and
the runners and their jobs do the same (`ansible/inventories/lab/group_vars/vms/forgejo.yml`).
From WSL, name Traefik's address for git and curl:

    git -c http.curloptResolve=<forgejo-name>:443:<platform-vm-ip> -c http.sslVerify=false push https://<forgejo-name>/lab/homelab-infra.git main

Step 2.4 is played in the lab as `.forgejo/README.md` says: the repo `lab/homelab-infra` public,
the account `ci-bot` and its token (`PRODUCTION_TOKEN`, copied in the Secrets Repo,
`forgejo_ci_secrets`), `production` protected, the runners registered (`vms.yml -e vm=runner`,
once Forgejo runs), then `main` pushed: the workflow `ci` creates `production`. Then the running
Doco-CD instances read Forgejo, and go back to the working clone:

    cd ansible
    ansible-playbook doco-cd-source.yml -i inventories/lab -i ../../homelab-secrets/inventories/lab --limit platform,forge -e doco_cd_source=forgejo
    ansible-playbook doco-cd-source.yml -i inventories/lab -i ../../homelab-secrets/inventories/lab --limit platform,forge

The portfolio's image comes from that registry: `lab/portfolio:<version>`, pushed by hand or by
the project's CI, pulled by the Services VM's Doco-CD with `doco_cd_registry_auths` (a token of
`lab` that reads packages, in the Secrets Repo).

A rebuilt lab has a new, empty Forgejo: before the Services VM, create the user `lab` (above),
push the image again (`docker save` of the image kept in WSL, `docker load` then `docker push`
in the Forge VM, which trusts the registry), and replace the token in the Secrets Repo
(`inventories/lab/host_vars/services.yml`) with a new one of scope `read:package` (API
`POST /api/v1/users/lab/tokens`): the old one died with the old Forgejo.

To remove the lab: delete the VM in Hyper-V, then `<lab-dir>`; the switch and the NAT go with
`Remove-NetNat homelab-lab` and `Remove-VMSwitch homelab-lab` (elevated).
