# Handoff, 2026-12-15

> **Stage: Planning.** Where LABaPe stands after the Forgejo session of 2026-12-15 (batches F1-F5, the internal DNS, and the rotation and status fixes that followed), for whoever picks it up next. Read this first, then [Planning_Handoff-2026-11-12.md](Planning_Handoff-2026-11-12.md) (v0.8.0 to v0.8.4: disks, notifications, containers, WinRM and host keys, non-root, ACME), whose §4 lab state and §5 gotchas still apply unless this file says otherwise.

## 1. State

**Latest release:** v0.8.4 (2026-11-21)

`main` is ahead of v0.8.4 by the work below; the CHANGELOG's `[Unreleased]` lists it. pytest on SQLite: all pass (about 9 minutes).

| PR | What |
|---|---|
| #298-#300 | **Forgejo F1-F3** ([Planning_Forgejo.md](Planning_Forgejo.md), design §85-§87): compose service on the stack's PostgreSQL, on by default (a host under 2 GB asks), `git.<domain>` (the Director answers to `git.`; the lab KVM host uses `labgit.`), SSH on 2222, signs in through Authentik (groups `forgejo-admins` and `forgejo-users`, password form off), a break-glass admin (`labape-breakglass`, password revealed once and audited, resettable), dashboard row, mail to Mailpit, logs to syslog, backup and restore, update and post-update hook, installer answers and step |
| #301 | **F4, Web proxy** (design §88): Admin -> Web proxy adds extra Caddy sites through the update agent (snippets in `container/caddy/sites.d/`, names added to the web certificate, `caddy validate` before reload, rollback on failure) |
| #302 | **F5.1, mirror** (§89): `ctl.sh mirror`, a private pull mirror of LABaPe in the organization `labape` |
| #304 | **F5.2 and F5.5** (§90): environment definitions committed to `labape/environments` (best effort), the Source section on the environment page, the API's token `forgejo_api_token` |
| #305 | **F5.3 and F5.4** (§91): links to the mirrored documents on Admin -> Forgejo; a Forgejo Actions runner (`runner` profile, label `host`, no Docker socket) |
| #303 | Question 244 answered; the internal DNS batch **D1** in the backlog |

| #306-#308 | **Internal DNS D1a/D1c** ([Planning_Internal-DNS.md](Planning_Internal-DNS.md), design §92): CoreDNS on the stack (`labape-dns`), Admin -> DNS, names for the stack, environments' VMs and Forgejo, forwarding of the AD domains to their domain controllers |
| #309-#311 | **Status and rotation fixes**: only a failed deploy or destroy marks an environment failed (and wrongly failed ones are repaired); rotation backs off (1, 2, 4 ... 24 h), shows *waiting* while VMs are off, double-checks refusals, skips environments whose VMs are off |
| #312 | **Lost SSH key**: account rotation puts LABaPe's key back on a Linux VM through the guest agent (`guest-ssh-add-authorized-keys`; Rocky's agent blocks guest-exec) and retries once |
| next | A removed environment account's rotation policy is dropped (before, it failed forever) |

Migrations: **0046** (`kvm_hosts.alert_mail`, design §93). New agent actions: `forgejo` (`oidc`, `reset-admin`, `mirror`, `envrepo`, `runner`) and `webproxy`.

## 2. How much of it has been seen

| Thing | Checked how |
|---|---|
| F1-F5 server side | **Live on OZ** (each batch through the update agent): page over the platform certificate, OIDC sign-in, break-glass, mail, backup, the Web proxy sites, the mirror, the environments repository, a CI job on the runner |
| The pages (Forgejo, Web proxy, the Source section) | Type-checked by the image build (`deploy-web.sh`); **not seen in a browser** |
| A stack backup and restore with Forgejo; an agent update on a stack without Forgejo; a Podman/Quadlet install with Forgejo | **Not done** |

## 3. What's left (in order)

1. **Internal DNS gaps:** DHCP VMs' addresses, a monitoring row ([Planning_Internal-DNS.md](Planning_Internal-DNS.md)).
2. **Forgejo, remaining:** pulling environment content (Ansible roles, catalog overrides) from a repository into a deploy (§90 "not built"); container CI jobs; Quadlet units; rotating the OIDC secret from the Secrets page; the backup and restore drill.
3. **Release:** CHANGELOG `[Unreleased]` has F1-F5, DNS and the rotation fixes; the user-docs backlog lines (Forgejo, Web proxy, mirror, Source, CI runner) need guide sections at release.
4. Everything still open in [Planning_Handoff-2026-11-12.md](Planning_Handoff-2026-11-12.md) §3.

## 4. Lab state

| Thing | State |
|---|---|
| kvm1 / OZ | Runs the working tree deployed with `deploy-web.sh` (so `~/LABaPe-web` is dirty): redeploy from clean `main` when done. Forgejo at `labgit.jlm.abq` with the mirror, the `labape/environments` repository and the CI runner (`labape-forgejo-runner`) running |
| lab2 | `l2lin1` was rebuilt on 2026-12-15 (its `~/.ssh` was broken inside the guest; taint `null_resource.vm_from_template` and redeploy); all rotations pass. 7,250 failed `secret.rotate`/`secret.check` jobs (the retry loop) and their logs were deleted, the newest 20 kept; 91 other failed jobs remain as history |
| pi1 (the Director) | The primary stable stack; runs containers only, no VMs. Update agent reinstalled and the API and worker switched to the service user (uid 1005) on 2026-12-15; its own mail goes to its own Mailpit (`172.21.21.16:1025`, published for garagepc too) |
| Test data left | None known; the `zz-` test repositories, tokens and the `zzsrc` environment were removed |

## 5. Gotchas learned

1. A Caddyfile's global options block must come first: snippets and imports go after it.
2. Forgejo's contents API: POST makes a file, PUT changes one and needs its `sha`.
3. Docker resets an *empty* named volume's owner to the image's at every start; put a file in before the `chown`.
4. A `docker compose exec`/`run` inside a script that reads stdin from `ssh bash -s` eats the script: use `</dev/null`.
5. A VM made by the `null_resource` script isn't recreated just because its files are gone: delete the domain and disk, `tofu taint` it from the worker (set `PG_CONN_STR` from `$LABAPE_TOFU_PG_CONN_FILE`, workspace `lab2`), then redeploy.
6. The API container has no libvirt socket; anything using virsh must run as a worker job.
7. Forgejo CLI needs the data owner: `forgejo admin ...` runs as the service user inside its container; access tokens are rows in the `forgejo` database (`access_token`), deleted by name when a job ends.
