# .forgejo: CI and Renovate on Forgejo

The Forgejo Actions workflows of this repo, run since the repo moved to the forge (step 2.4 of
`docs/new-server/migration.md`). GitHub does not run them: it reads `.github/workflows` only.

## Workflows

`workflows/ci.yml` runs on every push to a branch, `production` aside. A pull request shows the
result of its branch:

| Job | Checks |
|---|---|
| `compose-config` | `docker compose config` on every stack of `vms/`, against its VM's `.env.example`; a variable missing there fails |
| `shellcheck` | Every shell script, at `warning` severity |
| `gitleaks` | The whole git history for secrets |
| `ansible` | `ansible-lint` and a syntax check of every playbook, without the Secrets Repo (`ansible/.ansible-lint`, `ansible/requirements-ci.txt`) |
| `renovate-config` | `renovate.json` |
| `production` | Nothing: on a push to `main`, once the jobs above passed, moves `production` to that commit |

`production` only moves forward: a run whose commit is already in `production` leaves it alone,
and a push that is not a fast-forward fails. The job pushes as the account `ci-bot`, the only one
the protection of `production` lets push: Forgejo refuses the automatic token on a protected
branch (its pre-receive hook looks for a real user). No workflow runs on a push to `production`. Every Doco-CD instance deploys `production` (ADR 0005).

`workflows/renovate.yml` runs Renovate on a schedule in the workflow file: every hour from 01:30
to 03:30, America/Toronto, before the VMs' nightly updates. It does nothing until the repository variable `RENOVATE_ENABLED` is
`true`.

The jobs run on the runner whose jobs get no Docker socket (label `ci`), each in a pinned image
that Renovate updates. The other runner, `build`, hands its jobs the Runner VM's Docker socket:
only image builds use it (`ansible/roles/forgejo_runner`). Those images have no Node.js, so no job uses an action: each fetches its commit
with git and the automatic token.

## One-time setup in Forgejo

At step 2.4, once the repo is pushed, except steps 4 to 7, which only Renovate needs: they wait
for step 3.5, with `RENOVATE_ENABLED`. Secrets and variables are entered by hand, each with its
copy in the Secrets Repo (ADR 0006).

1. The Runner VM's runners are registered for the whole instance by Ansible (`vms.yml -e
   vm=runner`, once Forgejo runs): `runner-ci` with the `ci` label, `runner-build` with `build`.
2. The repo is public (*Settings > Repository*, visibility): the Doco-CD instances read it from
   the Forge VM's port 3000 without an account.
3. Create the account `ci-bot` (no email notifications), give it write access to the repo, and
   create its access token with the scope `repository` read and write: the secret
   `PRODUCTION_TOKEN` (step 6). In the repo's *Settings > Branches*, protect `production` (rule
   `production`): pushes allowed to `ci-bot` only. Any other account, the administrator
   included, can then neither push, force-push nor delete it (checked in the lab).
4. Create the bot account `renovate-bot` with a full name and an email address, give it write
   access to the repo, and create its access token with the scopes `repository` read and write,
   `user` read, `issue` read and write, `organization` read, and `package` read for the
   images of the Custom Apps.
5. Create a GitHub fine-grained token, public repositories read-only, no permission: Renovate
   reads release notes with it.
6. In the repo's *Settings > Actions > Secrets*:
   - `PRODUCTION_TOKEN`: `ci-bot`'s token.
   - `RENOVATE_TOKEN`: the bot account's token.
   - `RENOVATE_GITHUB_COM_TOKEN`: the GitHub token (Forgejo refuses a secret name that starts
     with `GITHUB_`; the workflow passes it to Renovate as `GITHUB_COM_TOKEN`).
   - `RENOVATE_HOST_RULES`: the bot's access to the registry,
     `[{"matchHost": "<forge host>", "username": "renovate-bot", "password": "<bot token>"}]`.
     The token is created signed in as the bot, in its *Settings > Applications*, with the scope
     `package` read only.
7. In *Settings > Actions > Variables*:
   - `RENOVATE_REGISTRY_ALIASES`: `{"${PORTFOLIO_REGISTRY}": "<forge host>/<owner>",
     "${JARVIS_REGISTRY}": "<forge host>/<owner>",
     "${HERMES_REGISTRY}": "<forge host>/<owner>"}`, the values of these keys in the variables of
     the Services and Assistant VMs, so that Renovate reads the images of the Custom Apps.
   - `RENOVATE_ENABLED`: left unset until step 3.5, then `true`.
8. Push mirror of the repo to the public GitHub repo (*Settings > Repository > Mirror*), branches
   `main` and `production`, synced on each push.
9. Registry credentials of the Services and Assistant VMs, for Doco-CD (ADR 0003): an access token of the owner
   with the scope `package` read only, in `doco_cd_registry_auths` of the Secrets Repo (the
   private name as key, the owner and the token), then `vms.yml -e vm=<name>`.
10. In the portfolio project's *Settings > Actions > Secrets*: `REGISTRY_TOKEN`, an access token
    of the owner with the scope `package` read and write. A tag `vX.Y.Z` there releases the
    image `portfolio:X.Y.Z` (the project's `.forgejo/workflows/ci.yml`). The same in the project
    `jarvis`, for the image `mail-gatekeeper:X.Y.Z`, and in the project `hermes`.
