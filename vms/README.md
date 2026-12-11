# vms: the stacks of the new server

One folder per Role VM, one subfolder per stack: `vms/<vm>/<stack>/`
([ADR 0008](../docs/adr/0008-repo-layout-and-stack-conventions.md)). The Doco-CD instance of
each VM deploys every stack of its folder and of `vms/common/`, from the `production` branch
([ADR 0005](../docs/adr/0005-doco-cd-in-each-vm.md)); in the nested Proxmox, from the working
clone's `main` (`lab/README.md`). The old deployment ignores this folder.

- `<vm>/.env.example`: the keys of the VM's variables file, without values, prefixed with
  their stack's name. Ansible writes the file from it, with the values of the Secrets Repo; a
  key without a value, or a value without a key, stops the run (`ansible/roles/doco_cd`). CI
  checks every stack of the VM against it: a variable missing there fails (`.forgejo/README.md`).
  Doco-CD reads it for every stack of the VM, once, when it starts: Ansible restarts it when the
  file changes. A new key therefore goes in with Ansible first, and only then in the commit of
  the stack that uses it; the other way round, the stack is deployed with an empty value.
- `common/`: what runs on every VM: `node-exporter`, `cadvisor` and `dozzle-agent`. Their ports
  (9100, 9080, 7007) are opened to the Monitoring VM only (`vm_common_ports`, in
  `ansible/group_vars/all/vms.yml`). They take no variables: on the Runner VM, which has no
  Doco-CD, Ansible starts them without a variables file (`ansible/roles/common_stacks`), as its
  working clone has them, at each run of `vms.yml` or `update.yml`. A stack name of `common/`
  must not be used again in a VM's folder.
- No folder for the Runner VM: it has no Doco-CD.
- `platform/traefik/routes/`: one route file per service, whatever VM it runs on. Traefik reads
  a value there with `{{ env "NAME" }}`: the value goes into the `traefik` service's
  `environment` (`platform/traefik/compose.yaml`) and its key into `platform/.env.example`. A
  private route uses the `private` entrypoint only (TLS and the `*.<private-zone>` certificate
  come with it); a public route uses `public`, which adds CrowdSec, and needs an ingress rule in
  the Cloudflare dashboard. The target VM's firewall opens the service's port to the Platform
  VM (`firewall_rules`).

Data and configuration delivered by Ansible live on the VM's data disk (`/var/lib/docker-data`),
which survives a recreated VM; the shared host folders are mounted on `/srv/<dataset>`.
