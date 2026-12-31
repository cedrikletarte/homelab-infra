# hermes: the owner's assistant

One Hermes for everything ([ADR 0013](../../../docs/adr/0013-one-local-hermes-with-a-mail-gatekeeper.md)).
The image, its settings and its tests are in the project `hermes` on the Forge. For now: the chats, in
writing, and the two email jobs in a dry run (`../../services/mail-gatekeeper`). The voice comes with its own
variables.

## Put it into service

A push to `main` deploys, so the variables always go first, with Ansible run from the branch before its
merge.

1. **Secrets Repo:** `vm_ips.assistant`; `vm_env.assistant` (keys of `../.env.example`);
   `TRAEFIK_ASSISTANT_VM_IP` in `vm_env.platform`; `PROMETHEUS_ASSISTANT_VM_IP` and
   `DOZZLE_ASSISTANT_VM_IP` in `vm_env.monitoring`; `doco_cd_registry_auths` in
   `host_vars/assistant.yml`, as for the Services VM. The same keys in the lab's, with dummy values.
2. **Media VM at 6 GiB:** `vms.yml -e vm=media` writes the size, then stop and start the VM from Proxmox:
   downloads and Seerr are away for a minute. Watch its memory for a day; if it is short, 7 GiB
   there and 2 here.
3. **Firewall, then the VM:** `host.yml`, then `vms.yml -e vm=assistant`.
4. **Variables:** `vms.yml -e vm=platform` and `vms.yml -e vm=monitoring`. Until the merge, the Doco-CD of
   the new VM finds no stack and reports it at each poll: stop it there (`docker stop doco-cd-app-1`).
5. **Merge the branch**, then start that Doco-CD. They deploy Hermes, the route, FlareSolverr's port and
   the monitoring.
6. **Dumps:** `backups.yml`, once Hermes runs: before, the night's dump would fail.

Then check:

- `https://hermes.<private-zone>`: the sign-in on the phone, a question, a web search, a reminder.
- From the container, what is not listed is refused, and the rest answers:

      docker exec hermes-hermes-1 curl -m 5 -sko /dev/null -w '%{http_code}\n' https://<platform-vm-ip>   # 000
      docker exec hermes-hermes-1 curl -m 5 -so /dev/null -w '%{http_code}\n' http://<services-vm-ip>:7575   # 000
      docker exec hermes-hermes-1 curl -m 5 -so /dev/null -w '%{http_code}\n' http://<services-vm-ip>:8080   # 200

- The next night, `hermes.tar` is in the dumps.

## Update

Renovate's merge request says which version of our image. Its README says how a version is made. The
data is copied before a new version of Hermes starts, and kept 7 days in the volume. After the merge,
build Hermes Light again on the personal computer (`jarvis-voice`).

To go back, put the previous version here. If Hermes then refuses its database, see "Update Hermes" in the
image's README.

## Restore

`hermes.tar` holds the memory and the scheduled tasks, not the chats. In the VM, once Hermes has started
empty, with the file of the night wanted:

    docker stop hermes-hermes-1
    docker run --rm -i --volumes-from hermes-hermes-1 --entrypoint tar <the image> -C /opt/data -xpf - < hermes.tar
    docker start hermes-hermes-1
