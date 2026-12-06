# vms: the stacks of the new server

One folder per Role VM, one subfolder per stack: `vms/<vm>/<stack>/`
([ADR 0008](../docs/adr/0008-repo-layout-and-stack-conventions.md)). The Doco-CD instance of
each VM deploys every stack of its folder and of `vms/common/`, from the `production` branch
([ADR 0005](../docs/adr/0005-doco-cd-in-each-vm.md)); in the nested Proxmox, from the working
clone's `main` (`lab/README.md`). The old deployment ignores this folder.

- `<vm>/.env.example`: the keys of the VM's variables file, without values, prefixed with
  their stack's name. Ansible writes the file from it and from `vms/common/.env.example`, with
  the values of the Secrets Repo; a key without a value, or a value without a key, stops the run
  (`ansible/roles/doco_cd`). Doco-CD reads it for every stack of the VM.
- `common/`: what runs on every VM (metrics exporters, log agent). Ansible starts it on the
  Runner VM, which has no Doco-CD.
- No folder for the Runner VM: it has no Doco-CD.

Data and configuration delivered by Ansible live on the VM's data disk (`/var/lib/docker-data`),
which survives a recreated VM; the shared host folders are mounted on `/srv/<dataset>`.
