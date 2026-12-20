# Handoff, 2026-12-15

> **Stage: Planning.** Where LABaPe stands after the Forgejo session of 2026-12-15 (batches F1-F5, the internal DNS, and the rotation and status fixes that followed), for whoever picks it up next. Read this first, then [Planning_Handoff-2026-11-12.md](Planning_Handoff-2026-11-12.md) (v0.8.0 to v0.8.4: disks, notifications, containers, WinRM and host keys, non-root, ACME), whose §4 lab state and §5 gotchas still apply unless this file says otherwise.

## 1. State

**Latest release:** v0.8.6 (2026-12-16)

v0.8.5 contains everything in the table below. **After it (PR #330, branch `2026-12-16-catch-up-whatsnew`, not released: the user said no release yet)** the CHANGELOG's `[Unreleased]` lists: per-stack syslog forwarding files, Set up Forgejo on Admin -> Forgejo, the Web proxy page's first automatic read, a dashboard temperature chart (one line per KVM host), and the update catch-up with Admin -> What's new (§1.1). pytest on SQLite: **789 passed, 4 skipped** (about 9 minutes). Migration **0047** (`notification_rules.send_whatsnew`) is the only new one.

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

### 1.1 The 2026-12-16 session (after v0.8.5)

| Item | What |
|---|---|
| Release | v0.8.5 cut with `tools/helpers/release.sh 0.8.5` after the guide sections (Admin guide §24 Forgejo, §25 Web proxy, §26 DNS, apply host setup, alert mail server, ACME, drive charts, Admin search). It needs a Python env with `app` installed plus `requests` and `pywinrm` (`PYTHON=<venv>/Scripts/python.exe`) and `LABAPE_LAB_SSH`/`LABAPE_LAB_KEY` from `Live-Testing.local.md`; `requests` is missing from `app/pyproject.toml` (worth adding) |
| Syslog | The Pi is registered in two stacks (the Director's and OZ's); both wrote the same rsyslog file, so the last one won and the Director got none of its host's logs. Files and certificate folders are now per stack (`90-labape-forward-<web name>.conf`, `labape-tls-<web name>`); an older untagged file is replaced only when it points at the same collector. OZ's side is applied to the Pi; **the Director's own forwarding isn't: after it runs this release, turn forwarding off and on for its own host** |
| Update catch-up (design §94, plan [Planning_Upgrade-Catch-Up.md](Planning_Upgrade-Catch-Up.md)) | `container/post-update.sh run` after every update (steps `agent`, `forgejo`); `post-update.sh bridge` from `stores.sh unseal` replaces an agent that predates it and queues a `post_update` request. **Never run through a truly old agent**: the Director's agent was replaced by hand on 2026-12-16 (it was the October copy: the Dec-15 "reinstall" hadn't taken). Updates no longer start Forgejo; they leave a note. Questions 249-252 answered |
| What's new | Admin -> What's new, a dashboard banner, notes in `update/whatsnew.json`, a per-rule notification switch |
| Forgejo | `POST /api/admin/forgejo/deploy {hostname}` and a form on Admin -> Forgejo when it isn't set up; the agent's `forgejo ensure NAME`. The Director's Forgejo containers run with no name (compose started them) |
| Web proxy | The page asks the agent to read Caddy when it has never been read (the Director showed an empty list) |
| Dashboard | `GET /api/dashboard/temperatures`, one chart of the hottest sensor per host (24 h, 3 d, 7 d) |

### 1.2 Later on 2026-12-16 (PR #331, merged; OZ redeployed from clean `main`, `v0.8.5-5-gec98d75`)

| Item | What |
|---|---|
| NVMe self-tests | smartmontools before 7.4 can't run or read NVMe self-tests (Debian 12 has 7.3), so the Pi's NVMe never had one. The collector reads `nvme_self_test_log` and each drive's `smartctl` version; `disk_warnings` warns for an NVMe drive on an older smartctl; `Prereq.SmartTests` installs 7.4 from bookworm-backports (`-o Dpkg::Options::=--force-confold`, or dpkg stops at the `smartd.conf` prompt) when the answer `SmartctlBackports` is true, which is a per-host checkbox in the Self-tests dialog (`nvme_backports` in the host override). Done by hand on the Pi; its short test passed. Troubleshooting log has the entry |
| Lab clean-up | `Single1` (garagepc) and its 40 GB disk deleted; `docker image prune` and `builder prune` on kvm1 (build cache 78 GB) and pi1; tagged images such as `labape:previous` kept |
| Tooling | `tools/helpers/lab-live.sh host_exec.sh <host id> '<cmd>'` runs a command on any registered host through OZ's worker (use `sudo -n docker ...`); `lab-live.sh show_api.py` needs a big max-chars for a drive's history. Tests need a venv (`python -m venv`, `pip install -e app pytest requests pywinrm`); the full suite: 793 passed, 4 skipped |

### 1.3 Later still on 2026-12-16 (PR #333, merged)

Users' email U1, U2, U4 ([Planning_User-Email.md](Planning_User-Email.md) §6, migration **0048**) and the DNS gaps (DHCP VMs' found addresses, a resolver alert; [Planning_Internal-DNS.md](Planning_Internal-DNS.md) D1b). Suite: 798 passed, 4 skipped. **Not seen live or in a browser** (Users' Email dialog, Mail's domain field). Questions 245-248 answered the same day; **U3** (`mailforward.py`, migration **0049**) and the **Authentik address sync** (`authentik_mail.py`) are built (PR #334, merged). Left: M2 (Stalwart beside Mailpit, a plan of its own), the installer passing `--mail-host`.

### 1.4 2026-12-17 (PR #340, merged)

| Item | State |
|---|---|
| M2 mailbox server | **Built and run live on OZ** (design §95, [Planning_Mail-Server.md](Planning_Mail-Server.md) §6-§7): Stalwart v1.3.1 as compose profile `mailbox`, the agent's `mailbox` action, `app/labape/mailbox.py` (JMAP client, bootstrap, certificate, accounts, Sieve forward, catch-all, app passwords), `app/labape/api/mailbox.py`, `web/src/pages/MailboxSection.tsx` on Admin -> Mail. From nothing to IMAPS login and mail delivery ran unattended from the worker. Left: the page in a browser, a mail client, OIDC directory, a page for every user, the switch for LABaPe's own mail, Caddy page, installer answer, backup of the volumes. Questions **255-257** (domain TLD, Authentik change-user permission, outside delivery) wait for you; next number 258 |
| U3 (copy to an outside address) | **Seen live** on OZ in Mailpit mode: a message to a user with a forward-to address was copied once and tagged `forwarded` within two minutes. With the mailbox server on, the Sieve script does it instead |
| Authentik address sync | Superseded: it first failed live (the rotator account sees only `akadmin`); fixed in §1.5 |
| Internal DNS gaps | Both already built and tested; **seen live:** DHCP VMs' found addresses answer (`l2lin1.lab2...`, `l2win1.lab2...`). The resolver alert is code-tested only. DNS was switched on for the check and off again |
| Lab clean-up | `docker image prune` and `builder prune` on kvm1 and pi1 (the unused-image alerts were mostly cleared by the last session; ~4 GB each is left in unused tagged images). OZ's internal domain was set to `jlm.lan` for the test and put back to empty; users 2 and 3's addresses were cleared (they refill at next sign-in); the mailbox server was switched off then; it is on again since §1.5 |
| Tooling | `tools/helpers/live/api_call.py`; `deploy-web.sh` doesn't reinstall the agent (run `deploy/update-agent/install.sh --repo ~/LABaPe-web` on OZ after changing it) |

### 1.5 2026-12-17 and 2026-12-18 (PRs #341-#344, all merged; not released, in `[Unreleased]`)

| Item | State |
|---|---|
| Questions 255-257 and the rest answered | [Planning_Questions.md](Planning_Questions.md) (#341): D255 internal domain `jlm.lan`, D256 a second, narrower Authentik account, D257 relay outside mail through Settings -> Email, D221 option 1 default with option 2 settable (already built), D225 yes. Next question number: see that file |
| Authentik address sync (D256, #342) | A narrow `labape-mailer` service account (role `labape-mail-sync`, view and change on one user at a time, never a superuser; `elevated.ensure_mailer`, `grant_user`). **Seen live:** the sync said "updated". A 403 on the user list means "not granted yet" |
| Relay for outside mail (D257, #343) | Stalwart relays addresses outside the internal domain through Settings -> Email (`x:MtaRoute` `labape-relay` and the outbound strategy). **Seen live:** a forward to an outside address reached Mailpit through it. A real outside relay is not tried |
| Forwards (#343) | Each forward is the user's **own** JMAP `SieveScript` (the global `x:SieveUserScript` ignores the account, so the old forwards never fired); removing one deactivates, then destroys. Regression-tested |
| LABaPe's own mail through the server (#344) | Admin -> Mail switch "Send LABaPe's own mail through this server": the `labape` account's app password (secret `mailbox/own-mail`), login on `labape-mailbox:465` over SSL trusting the platform CA, From `labape@<internal domain>` (Stalwart refuses other senders). `mailbox.smtp_for(db)` is used by leases, maintenance, notifications and stackmon. **Seen live 2026-12-18:** a mail from the worker and a notification-channel test both arrived in Mailpit from `labape@jlm.lan`. **Not seen:** a real alert or digest, delivery into a local `jlm.lan` mailbox, a mail client, a real outside relay |
| Tests | Backend suite 819 passed, 4 skipped |

### 1.7 2026-12-18 to 2026-12-20, the mailbox leftovers (PRs #350-#353, all merged; not released, in `[Unreleased]`)

| Item | State |
|---|---|
| Backup and restore | `stack-backup.sh` copies `labape-mailbox-data` and `labape-mailbox-etc`; `stack-restore.sh` restores them and starts the `mailbox` profile (a plain `up -d` skips it). A hot copy of Stalwart's store may lose the last few seconds of mail. **Not run:** a real backup and restore drill |
| Rename | A user whose address changes keeps their mailbox: the sync keeps `owners` (user id -> account name) in the mailbox settings and renames the account; a refused rename makes a new account as before. **Seen live on OZ:** Stalwart v1.3.1 accepts it, the account kept its id and mail, IMAPS login worked under the new name |
| My mailbox page | `/mailbox` (user menu), `web/src/pages/MyMailbox.tsx`: server, ports, the user's own address (`GET /api/mailbox/info` now returns `address`) and an app password shown once. `npm run build` passes on the Windows box (Node 24 is installed there; `npm ci` takes about 4 minutes). **Not seen in a browser**; the Help link points at a guide section that doesn't exist yet (backlog line) |
| Installer | `InstallMailbox` (off by default), `MailDomain`, `MailboxHostname`; step `Stack.Mailbox` after `Stack.UpdateAgent` runs `labape mailbox-enable` in the API container (sets the internal domain if empty, asks the agent to start Stalwart). **Not run on a real install** |
| Live checks on OZ | Submission on 465 and IMAPS on 993 into a local `jlm.lan` mailbox; a channel test mail from `labape@jlm.lan` landed in one; `tools/helpers/live/mailbox_check.py` does the round trip. `mail.jlm.lan` doesn't resolve from the lab, so the helper falls back to the stack's address |
| Dropped | The OIDC directory for Stalwart (user's decision, 2026-12-19): little benefit over app passwords. Recorded in [Planning_Mail-Server.md](Planning_Mail-Server.md) §7 |
| Still not seen | A real alert or digest through the new own-mail path (a notification rule ignores alerts announced before it was made, so one needs a genuinely new alert), a real mail client, a real outside relay |
| Server name (#351) | Admin -> Mail -> Mailboxes has *Server name* and *Change name* after set-up (`PUT /api/admin/mailbox/hostname`, `mailbox.set_hostname`); the next pass issues a certificate for the new name from the platform CA and `_drop_stale_certificates` removes this server's older ones. **Seen live on OZ:** `mail2.jlm.lan` and back, the certificate on 993 followed. Stalwart's own `defaultHostname` (its greeting) is not changed |
| App passwords (#352) | The My mailbox page lists the user's app passwords (descriptions only, `x of 5`) with Remove and a confirmation; routes `GET`/`DELETE /api/mailbox/app-passwords[/{id}]` and per user for admins (`/api/admin/mailbox/users/{id}/app-passwords`). The server's limit is 5 per account. **Seen live on OZ** through the admin routes (five leftover "zz live check" passwords on `labape-dev` removed). `mailbox_check.py` still makes one each run: remove it afterwards |
| Name in a browser (#353) | `https://mail.jlm.lan` used to hit Caddy on 443 with the web certificate (name error) and then LABaPe's Authentik sign-in. Now `LABAPE_MAILBOX_HOSTNAME` (in `container/.env`, set by the update agent: mailbox actions `enable`, `restart` and `name` carry the `hostname`) joins the web certificate (`web-tls.sh`), is passed to Caddy (compose), and all three Caddyfiles redirect it (302) to `/mailbox` on `LABAPE_HOSTNAME` (on OZ that is its IP). **Seen live on OZ.** Left in place when the server is turned off. The agent copy on a stack is only replaced by an update (gotcha 3) |
| Merging | #353 conflicted with #352 (both edited the CHANGELOG, backlog, mail plan and `test_mailbox.py`); resolved by merging `main` into the branch, keeping both sides |

### 1.8 2026-12-20, release prep: dependencies and the six security bumps (PR #355, merged; not released, in `[Unreleased]`)

| Item | State |
|---|---|
| dep_check | Clean (50 Python, 176 npm packages). MUI 7.3.11 is held on purpose for the MUI 9 port; about 50 indirect npm packages and starlette 1.11.0 -> 1.11.2 are behind with no advisory |
| Bumped (#355) | Authentik 2026.8.3 -> 2026.8.7, Caddy 2.11.7 -> 2.11.9, OpenBao 2.7.1 -> 2.7.4, Mailpit v1.31.5 -> v1.35.1, CoreDNS 1.12.4 -> 1.15.0, OpenTofu 1.12.6 -> 1.12.14 (image and the installer's `TofuVersion` default). SBOM regenerated from a fresh image snapshot taken on OZ |
| Seen live on OZ | Authentik upgraded (server and worker healthy, OIDC sign-in and the address sync work); OpenBao AppRole sign-in and KV read; Mailpit test mail and admin route; Caddy and the `mail.jlm.lan` redirect; OpenTofu plan-only on lab2 (no changes). **CoreDNS** was run standalone with LABaPe's Corefile (the DNS profile is off on OZ), so its in-stack run is not seen. The full test suite was not run |
| Left behind | Packer 1.16.1 (1.16.3), step CLI 0.30.2 (0.31.1), Forgejo 15.0.13 (15.0.14), Postgres 17.11-alpine (17.12-alpine), nginx 1.28-alpine (1.30.9-alpine), ansible.windows 3.8.0 (3.9.2), community.general 13.4.0 (14.1.0, a major: its own change). Forgejo runner stays on 12.x (pairs with Forgejo 15). step-ca's latest stable was not determined |
| Left on OZ | `~/authentik-pre-2026.8.7.dump` (20 MB, the Authentik database before the upgrade): delete once the upgrade is accepted |

### 1.6 2026-12-18, the package check (PRs #346-#348, merged; not released, in `[Unreleased]`)

| Item | State |
|---|---|
| Release package check (#346) | `tools/helpers/dep_check.py`, run by `release.sh` (a dry run too; `--skip-deps` skips): every locked Python (`container/requirements.txt`) and npm (`web/package-lock.json`) package against PyPI, the npm registry and OSV. A **direct** dependency behind the latest, or **any** known advisory, stops the release (exit 1; exit 2 when a registry can't be reached, never treated as clean); indirect ones that are behind are only listed. Holds go in `tools/helpers/dep_check.allow.json` with a reason. **Not covered:** Debian packages, engine tools (OpenTofu, Packer), Ansible collections, OpenTofu providers and third-party images: look at those by hand at a release. No unit test for the script |
| Packages brought up to date (#347) | `lock-python.sh --upgrade` (needs `pip install uv`) plus `ansible-core==2.22.1` in `container/requirements.in`; `npm update`, then vite 8, TypeScript 7 and @vitejs/plugin-react 6 (the web build passes). The advisories in certifi, joserfc, opentelemetry-api, react-router, semver and vite are gone. **MUI is held on 7** (allowlist): v9 renames icons and props, so the build fails in seven files (backlog row "MUI 9"). Checked: pytest 813 passed, 4 skipped on SQLite; **817 passed, 6 skipped on PostgreSQL**; the image built on the lab and `/api/health` answered. **Not seen:** the Vite 8 bundle in a browser |
| Backlog (#348) | Rows "MUI 9" and "Authlib and httpx2" (Authlib warns its httpx integration is deprecated for `httpx2`) |
| SBOM | `sbom.py` was re-run, but its Python part comes from `sbom/image-snapshot.json`, which is still the old image: the release's `sbom_snapshot.py` retakes it (deploy `main` first) |

## 2. How much of it has been seen

| Thing | Checked how |
|---|---|
| F1-F5 server side | **Live on OZ** (each batch through the update agent): page over the platform certificate, OIDC sign-in, break-glass, mail, backup, the Web proxy sites, the mirror, the environments repository, a CI job on the runner |
| The pages (Forgejo, Web proxy, the Source section) | Type-checked by the image build (`deploy-web.sh`); **not seen in a browser** |
| A stack backup and restore with Forgejo; an agent update on a stack without Forgejo; a Podman/Quadlet install with Forgejo | **Not done** |

## 3. What's left (in order)

00. **Added 2026-12-20 (later):** release prep: dep_check is clean and the six security bumps are merged (§1.8). Left before `release.sh`: sign in on the Vite 8 build in a browser, the `release.sh` dry run, then the version bump and handoff stamp; the lower-risk image bumps in §1.8 can go in first or wait.
00. **Added 2026-12-20:** #350-#353 are merged and OZ runs clean `main` (image rebuilt, agent reinstalled). Look in a browser at the My mailbox page (list and Remove, the server name's *Change name*) and at `https://mail.jlm.lan` redirecting to it. The mailbox leftovers that are left are only live ones: a real mail client, a real outside relay, a real alert through the own-mail path, a backup and restore drill with the mailbox volumes, the installer step on a real install; then the release. **Added 2026-12-18:** before a release run `python tools/helpers/dep_check.py` (a failure there stops `release.sh`); open the lab's web interface once to see the Vite 8 build render and sign in; the MUI 9 port is in the backlog. The release of #341-#348 is next once the mailbox leftovers in item 1 are settled.
00. **Earlier queue:** v0.8.6 is being released (2026-12-16; #330, #331, #333 and #334 are all merged into it). After the Director updates, check that What's new shows the notes, that the agent hash matches, that the Web proxy lists Caddy's sites, and toggle the Director's own host's log forwarding. **Done 2026-12-16 (branch `2026-12-16-mail-host-m2`, not yet merged):** the installer passes Authentik's mail host, and M2 is planned in [Planning_Mail-Server.md](Planning_Mail-Server.md) (questions 253-254 answered: OIDC, internal only; next number 255). Then: see U3 and the Authentik address sync live (not yet run against a real stack), M2 (Stalwart, a plan of its own), the installer passing `--mail-host`, then the small items in 1. **Checked 2026-12-16 after the Director updated:** version 0.8.6, the agent's hash matches the release, What's new holds the Forgejo note, Caddy's config validates (`sites.d` empty; the Web proxy page not seen). Still open: the Director's own log forwarding (no file for its own stack yet; toggle it off and on) and looking at What's new and Web proxy in its browser. **To fix:** the temperature chart sits on the main dashboard; it belongs on each host's page (Admin -> KVM hosts -> host -> Dashboard).
0. **Added 2026-12-16** (all merged): drive chart dialog (#324), DNS names guide §23 (#325), admin search box and chart hover readout (#326), the users' email plan (#327). **Next feature:** users' email, [Planning_User-Email.md](Planning_User-Email.md): U1 default internal domain and editable address, U2 pass-through forward switch, U3 forward-to address, U4 Authentik sends through Mailpit, M2 a mailbox server (Stalwart is the leading candidate). Questions 245-248 are open (next number 249). Done by hand: adm.jesse added to `forgejo-users` and `forgejo-admins` in OZ's Authentik. The UDM's DNS menu path isn't known; §23 says to search for "DNS". The new pages (chart dialog, hover, admin search) were looked at by the user on OZ; the Forgejo, Web proxy and Source pages still weren't.
1. **Next, small** (and from 2026-12-18: the mailbox server's leftovers: done in §1.7 except the live ones, and the OIDC directory is dropped; then a release): checked 2026-12-16: the heartbeat warnings have cleared; the Director updated to v0.8.5 and runs as the service user with its folders handed over. Still open: the Director's Fix button and the garagepc folder check, (checked 2026-12-16 later: garagepc's `/data/installers`, `OS_Images` and `files` are `labape`-owned and writable, and `Single1` is gone, only `pivm1` and `test1` remain; the Pi's NVMe now has its hand-run short self-test and smartd's schedule runs the next on Sunday 02:00, so look then; the Pi's self-test pages weren't looked at) and the Forgejo, Web proxy, Source, temperature and What's new pages in a browser (the user's). Open alerts: kvm1 SMART self-test ages (scheduled, drives asleep), unused container images on kvm1 (72 GB) and pi1 (56 GB), kvm1 sdd's 77 reallocated sectors.
2. **Internal DNS gaps:** DHCP VMs' addresses, a monitoring row ([Planning_Internal-DNS.md](Planning_Internal-DNS.md)).
3. **Forgejo, remaining:** pulling environment content (Ansible roles, catalog overrides) from a repository into a deploy (§90 "not built"); container CI jobs; Quadlet units; rotating the OIDC secret from the Secrets page; the backup and restore drill.
4. **Release:** v0.8.5 is out (F1-F5, DNS, rotation fixes and their guide sections). For the next one the backlog has the temperature chart, What's new and the catch-up (Admin guide §9), Set up Forgejo and the per-stack forwarding files.
5. Everything still open in [Planning_Handoff-2026-11-12.md](Planning_Handoff-2026-11-12.md) §3.

## 4. Lab state

| Thing | State |
|---|---|
| kvm1 / OZ | **2026-12-20 (later): clean `main` at #355** (`6f254e0`, image `v0.8.6-44-g6f254e0`; the six security bumps are running). Before that, at #353 (`86c4b99`; `deploy-web.sh` from clean `main` reset the clone and rebuilt the image; the update agent was reinstalled; `container/.env` has `LABAPE_MAILBOX_HOSTNAME=mail.jlm.lan`; mailbox server on, domain `jlm.lan`). Earlier: the stack clone `~/LABaPe-web` was reset to `main` at #348 (2026-12-18; two stray untracked items there, `container/caddy/sites.d.prev/` and `tools/helpers/live/restore_access.py`); the update agent was reinstalled at #344 (nothing in it changed since); the image is the `deploy-web.sh` build `v0.8.6-21-gc60644a`, which has the new Python lock and vite 8 (rebuild only for a release or the version stamp). **Mailbox server on, internal domain `jlm.lan`, own mail on**; test Authentik keeps the `labape-mailer` account, its role and a grant on `labape-dev` (intended). Forgejo at `labgit.jlm.abq` with the mirror, the `labape/environments` repository and the CI runner (`labape-forgejo-runner`) running |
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
11. **The agent that runs an update is the installed one, not the release's.** Anything new in the agent reaches a stack only after the update that installs it, so new host-side work goes in `container/post-update.sh` (the release's own script) and the agent just calls it.
12. **Anything LABaPe writes to a host under a fixed name is shared by every stack that manages the host** (the syslog forwarding was; the `Prereq.*` mail and SMART steps still are: the last stack's setting wins).
13. **Git Bash rewrites a leading-slash argument** (`/admin/forgejo`) passed to a Windows program: tests that run shell scripts with such arguments see `C:/Program Files/Git/...`. Pass paths without the leading slash.
14. The Pi has 8 GB, so Forgejo fits there; its unconfigured containers started because Compose starts everything not parked, not because anything chose to.
15. **Stalwart:** `x:SieveUserScript` is global, use JMAP `SieveScript` per account; an active script must be deactivated (`onSuccessDeactivateScript`) before it is destroyed; it refuses a sender other than the logged-in account's address; its schema is at `/api/schema` behind a 302 (`curl -L`).
16. **Heartbeats don't test LABaPe's own mail:** hosts send them through their own mail program to Mailpit. Test the own-mail path with a notification channel's test button (add a `zz-` email channel, test, delete).
17. **`tools/helpers/lab.sh` needs `LABAPE_LAB_SSH` and `LABAPE_LAB_KEY`** in the shell (user and host are in `Live-Testing.local.md`); `lab-live.sh` fails without them too.
18. **The package check needs the network and a venv for the tests:** `test-postgres.sh` takes `PYTHON=<venv>/Scripts/python.exe` (it needs `psycopg`); a venv made with `pip install -e app pytest requests pywinrm` installs from `pyproject`'s lower bounds, not the lock, so only the image build proves the lock installs. `pytest -x` stops first at `test_sbom.py` after any dependency change: run `sbom.py`.
