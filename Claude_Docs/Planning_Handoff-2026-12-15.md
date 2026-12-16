# Handoff, 2026-12-15

> **Stage: Planning.** Where LABaPe stands after the Forgejo session of 2026-12-15 (batches F1-F5, the internal DNS, and the rotation and status fixes that followed), for whoever picks it up next. Read this first, then [Planning_Handoff-2026-11-12.md](Planning_Handoff-2026-11-12.md) (v0.8.0 to v0.8.4: disks, notifications, containers, WinRM and host keys, non-root, ACME), whose §4 lab state and §5 gotchas still apply unless this file says otherwise.

## 1. State

**Latest release:** v0.8.4 (2026-11-21)

`main` is ahead of v0.8.4 by the work below; the CHANGELOG's `[Unreleased]` lists it. pytest on SQLite: **776 passed, 4 skipped** (about 9 minutes).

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
| #313 | A removed environment account's rotation policy is dropped (before, it failed forever) |
| #314, #315, #317 | Backlog reviewed: built items removed, the older handoffs' leftovers and the Pi's check results added |
| #316 | **A host's own mail to another stack's Mailpit** (design §93, migration 0046): the host form's *Alert mail server*; Admin -> Mail -> Mail from other hosts publishes the mail port (agent action `mail`); the heartbeat skips this stack's Mailpit for such a host |
| #318 | **The update agent refreshes itself** after a successful update (the Director ran October's copy for 8 releases) |
| #319-#321 | **Non-root leftovers:** every container start hands LABaPe's own folders under the data root (download and upload folders, `packer-build`, `.labape-files`, `installers`, `files`, `backups`, template metadata) to the service user when a root-run release left them root-owned, so every update catches them |
| #322 | `files_ops.py` helper: installers get the `any` target |

Migrations: **0046** (`kvm_hosts.alert_mail`, design §93). New agent actions: `forgejo` (`oidc`, `reset-admin`, `mirror`, `envrepo`, `runner`), `webproxy`, `dns` and `mail` (`listen`).

## 2. How much of it has been seen

| Thing | Checked how |
|---|---|
| F1-F5 server side | **Live on OZ** (each batch through the update agent): page over the platform certificate, OIDC sign-in, break-glass, mail, backup, the Web proxy sites, the mirror, the environments repository, a CI job on the runner |
| The pages (Forgejo, Web proxy, the Source section) | Type-checked by the image build (`deploy-web.sh`); **not seen in a browser** |
| A stack backup and restore with Forgejo; an agent update on a stack without Forgejo; a Podman/Quadlet install with Forgejo | **Not done** |

## 3. What's left (in order)

0. **Added 2026-12-16** (all merged): drive chart dialog (#324), DNS names guide §23 (#325), admin search box and chart hover readout (#326), the users' email plan (#327). **Next feature:** users' email, [Planning_User-Email.md](Planning_User-Email.md): U1 default internal domain and editable address, U2 pass-through forward switch, U3 forward-to address, U4 Authentik sends through Mailpit, M2 a mailbox server (Stalwart is the leading candidate). Questions 245-248 are open (next number 249). Done by hand: adm.jesse added to `forgejo-users` and `forgejo-admins` in OZ's Authentik. The UDM's DNS menu path isn't known; §23 says to search for "DNS". The new pages (chart dialog, hover, admin search) were looked at by the user on OZ; the Forgejo, Web proxy and Source pages still weren't.
1. **Next, small:** the dashboard's heartbeat warnings for garagepc and pi1 should clear after the next daily heartbeat (confirm); the Director's Fix and the garagepc folder check, the half-made `Single1` VM on garagepc, the self-test pages and NVMe self-tests on the Pi, the new pages in a browser (the user's); the next update on the Director is the first real test of the agent's self-refresh and of the entrypoint's folder hand-over.
2. **Internal DNS gaps:** DHCP VMs' addresses, a monitoring row ([Planning_Internal-DNS.md](Planning_Internal-DNS.md)).
3. **Forgejo, remaining:** pulling environment content (Ansible roles, catalog overrides) from a repository into a deploy (§90 "not built"); container CI jobs; Quadlet units; rotating the OIDC secret from the Secrets page; the backup and restore drill.
4. **Release (2026-12-16):** the user guide sections for Forgejo (§24), the Web proxy (§25), the DNS resolver (§26), apply host setup, the alert mail server, ACME, the drive charts and the Admin search are written in `Web-Interface-Admin.md`, and their backlog lines removed (only the Hyper-V WSL guides line is left). Release next with `tools/helpers/release.sh` (needs `deploy-web.sh` from clean `main` first for the SBOM). After it: the small items in item 1, then U1.
5. Everything still open in [Planning_Handoff-2026-11-12.md](Planning_Handoff-2026-11-12.md) §3.

## 4. Lab state

| Thing | State |
|---|---|
| kvm1 / OZ | Runs the working tree deployed with `deploy-web.sh` (so `~/LABaPe-web` is dirty): redeploy from clean `main` when done. Forgejo at `labgit.jlm.abq` with the mirror, the `labape/environments` repository and the CI runner (`labape-forgejo-runner`) running |
| lab2 | `l2lin1` was rebuilt on 2026-12-15 (its `~/.ssh` was broken inside the guest; taint `null_resource.vm_from_template` and redeploy); all rotations pass. 7,250 failed `secret.rotate`/`secret.check` jobs (the retry loop) and their logs were deleted, the newest 20 kept; 91 other failed jobs remain as history |
| pi1 (the Director) | The primary stable stack; runs containers only, no VMs. Update agent reinstalled and the API and worker switched to the service user (uid 1005) on 2026-12-15; its own mail goes to its own Mailpit (`172.21.21.16:1025`, published for garagepc too) |
| garagepc | Its own mail goes to the Director's Mailpit; its file folders (`/data/installers`, `/data/OS_Images`, `/data/files`, `.labape-files`) are owned by `labape` and writable; the Director keeps its files there |
| Test data left | None known; the `zz-` test repositories, tokens and the `zzsrc` environment were removed |

## 5. Gotchas learned

1. **Docker-published ports bypass firewalld** (INPUT filtering): a rich rule for one host on a published port does nothing; limiting a port needs a `DOCKER-USER` rule. The stack's mail port is therefore open to the whole network once published.
2. **`docker exec ... id` shows root** in the API and worker even when the process runs as the service user (the entrypoint drops privileges for the main process only): use `docker top`.
3. **An installed copy of the update agent is not the repo's:** after changing `labape-update.sh`, `deploy-web.sh` reinstalls it on OZ; other hosts get it from the release's update (since #318) or `deploy/update-agent/install.sh --repo <dir>`.
4. A Caddyfile's global options block must come first: snippets and imports go after it.
5. Forgejo's contents API: POST makes a file, PUT changes one and needs its `sha`.
6. Docker resets an *empty* named volume's owner to the image's at every start; put a file in before the `chown`.
7. A `docker compose exec`/`run` inside a script that reads stdin from `ssh bash -s` eats the script: use `</dev/null`.
8. A VM made by the `null_resource` script isn't recreated just because its files are gone: delete the domain and disk, `tofu taint` it from the worker (set `PG_CONN_STR` from `$LABAPE_TOFU_PG_CONN_FILE`, workspace `lab2`), then redeploy.
9. The API container has no libvirt socket; anything using virsh must run as a worker job.
10. Forgejo CLI needs the data owner: `forgejo admin ...` runs as the service user inside its container; access tokens are rows in the `forgejo` database (`access_token`), deleted by name when a job ends.
