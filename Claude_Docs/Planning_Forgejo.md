# Plan: Forgejo in the stack (2026-12-15)

> **Stage: Planning.** Forgejo as one more service of the stack, behind Caddy with the platform CA's certificate, signing in through the stack's OIDC provider, with git over SSH. The user's answers to the first round are recorded in §1; 237-243 are answered; what is still open is question 244 (an internal DNS) in [Planning_Questions.md](Planning_Questions.md). F1 (design §85), F2 (§86), F3 (§87) F4 (§88, the Web proxy page) and F5 (§89-§91: a mirror of LABaPe, environment definitions with a Source section, documents and a CI runner) are built; what's left is in §6 (pulling content into a deploy, container CI jobs).

## 1. Decisions so far (user, 2026-12-15)

| # | Decision |
|---|---|
| 1 | Forgejo is an **OIDC client of the stack's provider** (Authentik today). LABaPe creates the client with its Authentik admin token and keeps the client secret in the platform store (OpenBao), under the rotation machinery. |
| 2 | **OIDC only**: with LDAP or AD as the stack's sign-in, Forgejo shows "needs an OIDC provider". |
| 3 | Roles come from the token's `groups` claim: a Forgejo admin group and a Forgejo user group. Local registration and password sign-in are off; one **break-glass local admin** exists, its password in the store. |
| 4 | TLS is Caddy's, with the platform CA's certificate. A **management page** shows what Caddy serves and lets an admin add other entries. |
| 5 | The host name defaults to `git.<domain>` at install (`git.jlm.abq`). The instance on the Director answers to that name; the one on this lab's KVM host (Willow) is `labgit.<domain>`. |
| 6 | The platform root is trusted by environment VMs and hosts (the CA roles already do it), so HTTPS clones work. |
| 7 | **On by default** (the user means to keep the project's own files in it). |
| 8 | A `forgejo` database in the stack's PostgreSQL; git data in a named volume `labape-forgejo`, in the stack backup. |
| 9 | Runs as the service user (`LABAPE_UID/GID`, like the API). Image: Forgejo's rootless **LTS** release, pinned, in the SBOM. |
| 10 | **SSH is needed** for git. |
| 11 | Plan to use it where it makes sense (§6). Mail through Mailpit, logs to the syslog collector, secrets in OpenBao. |

## 2. Shape

```
browser / git over HTTPS -> Caddy (labgit.<domain>, web certificate) -> labape-forgejo:3000
git over SSH             -> host port 2222 (published by compose)    -> labape-forgejo (built-in SSH server)
labape-forgejo -> postgres (database forgejo) | labape-mailpit (mail) | syslog collector | Authentik (OIDC)
```

| Piece | Plan |
|---|---|
| Compose | A `labape-forgejo` service (rootless image, pinned LTS), volume `labape-forgejo`, `user:` from `.env`, secrets as files (`forgejo_db_password`, `forgejo_secret_key`, `forgejo_internal_token`, OIDC client secret) read from the store's tmpfs copy like the others. Configuration by `FORGEJO__section__key` variables, with `*__FILE` for secrets. |
| Name and certificate | The Forgejo name joins `LABAPE_ALT_NAMES`, so `web-tls.sh` puts it in the one web certificate's SANs. Caddy gets a site block that matches the name and proxies to Forgejo; the LABaPe site keeps its own names. |
| Auth source | Forgejo keeps OIDC sources in its database, so the stack's start step runs `forgejo admin auth add-oauth` (or `update-oauth`) idempotently with the discovery URL, client id and the secret from the store; the platform root is trusted through `SSL_CERT_FILE`. Auto-registration on, admin group and restricted group from the claim. |
| Authentik client | Created by LABaPe with the admin token (as for LABaPe's own client): redirect URI `https://<forgejo name>/user/oauth2/authentik/callback`, groups scope, a `forgejo-admins` and a `forgejo-users` group. The OIDC rotator learns this second client. |
| Break-glass | A local admin created at first start by `forgejo admin user create`, password generated into the store; a LABaPe admin action shows or resets it (audited). Password login stays off for everyone else. |
| SSH | Built-in SSH server on 2222 inside the container, published on the host's 2222 (setting `forgejo.ssh_port`); clone URLs show the port. Host keys live on the data volume so they survive recreation. Caddy can't proxy it, so the name must resolve to the stack host's address. |
| Backup and restore | The database comes with the PostgreSQL dump; the volume is added to `deploy/stack-backup.sh`/`stack-restore.sh`. A rollback restores both. |
| Health | A dashboard row (HTTP `/api/healthz`, version, OIDC source present, SSH port answering), an update through the agent with the stack, an alert when it is down. |
| Installer | Answer `InstallForgejo` (default yes), `ForgejoHostname`; a `Stack.Forgejo` step after `Stack.Auth`; the stack's own update brings it to existing installs. |

## 3. The Caddy management page (batch F4)

A new **Admin → Web proxy** page, read first, then writes.

| Part | Plan |
|---|---|
| Read | The sites Caddy serves (name, upstream, certificate expiry and issuer, which are LABaPe's own and which are added), from the Caddyfiles and Caddy's admin API on loopback. |
| Add | An admin adds an entry: name, upstream (`host:port`), optional auth (none, or the stack's sign-in through `forward_auth` as for Mailpit). It is written as a snippet in `caddy/sites.d/<name>.caddy`, which the Caddyfile imports. |
| Certificate | An added name is added to the web certificate's SANs (`LABAPE_ALT_NAMES`) and the certificate renewed before the site goes live. |
| Safety | The snippet is validated (`caddy validate`) before a reload, the previous set is kept for an undo, the stack's own entries (LABaPe, Forgejo, Mailpit) can't be removed or edited, and every change is audited. The work runs through the update agent, since the compose files are the service user's. |

## 4. Batches

| Batch | What | Verified by |
|---|---|---|
| F1 | Compose service, volume, database, secrets, installer answers and step, Caddy site and SAN, SSH port, SBOM, break-glass admin | Live on the lab: page loads over the platform certificate, a local admin signs in, `git clone` over HTTPS and SSH |
| F2 | OIDC: the Authentik client, the auth source, groups to admin and user, the rotator, password login off | Sign in through Authentik as an admin-group and a user-group account; the secret rotates |
| F3 | Dashboard row and health, mail, syslog, backup and restore, update and rollback, docs (design section, admin guide, backlog line) | A backup restored on a throwaway stack; an update and a rollback |
| F4 | The Web proxy page (§3) | Add and remove an entry live; a bad snippet is refused without touching the running config |
| F5 | Where Forgejo makes sense for LABaPe itself (§6), one item at a time | Per item |

## 5. Risks

1. **Name resolution.** Nothing in the stack creates DNS records (question 244 proposes an internal DNS service); `labgit.<domain>` must resolve to the stack host before the first sign-in (the OIDC redirect uses it). The installer and the dashboard row should say so.
2. **One certificate.** All names share the web certificate, so adding a name renews it; Caddy must pick the change up without a restart (it reads the files on a reload).
3. **SSH port 22 is the host's.** Forgejo's SSH therefore sits on another port; users have to put it in `~/.ssh/config` or the clone URL.
4. **Existing installs get it on update** (default on): a Pi Director with little memory should not be surprised, hence question 240 (answered: under 2 GB asks, default off).
5. **Forgejo upgrades run migrations on start;** a rollback must restore the database dump taken before the update (the agent already does this for the stack's database).

## 6. Where Forgejo could serve LABaPe (batch F5, ideas, none decided)

1. The project's own repository mirrored or hosted there, with the release signers' tags. **Built 2026-12-15 as a pull mirror (design §89).**
2. Environment definitions and Ansible content (roles, `package_catalog.yml` overrides) kept in a repo an environment can pull from. **Definitions are committed as a record (design §90); pulling content into a deploy is not built.**
3. The stack's documents and generated guides kept in a wiki or repo. **Built as links to the mirrored documents (design §91); no wiki, no generated guides.**
4. Forgejo Actions runners as a lab service (a separate batch and a question of its own). **Built, host label only (design §91).**
5. A "Source" tab on an environment linking to its repository. **Built as a Source section (design §90).**

Each needs its own question when it is picked up (question 243).
