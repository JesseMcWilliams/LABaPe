# Changelog

LABaPe's releases. The web interface shows the installed release on the
admin dashboard and says when a newer one is published on GitHub.
Versions follow `vMAJOR.MINOR.PATCH`; the image is stamped with
`git describe --tags`.

## [Unreleased]

## [0.8.7] - 2026-12-20

A mailbox server (Stalwart) beside Mailpit: a real mailbox for each user in the internal email domain, a My mailbox page with app passwords you can list and remove, a changeable server name that opens that page in a browser, forwarding that works and relays through Settings -> Email, LABaPe's own mail through it, the mailbox volumes in the stack backup, and an installer step to set it up. Also a release check of every package (all Python and web packages brought up to date, including Vite 8), security updates to six pinned components (Authentik, Caddy, OpenBao, Mailpit, CoreDNS, OpenTofu), a narrow Authentik account for address sync, and the temperature chart on each KVM host's own page.

- **Packages brought up to date** (found by the new release check): every locked Python package (fastapi, cryptography, SQLAlchemy, ansible-core 2.22 and the rest) and the web build tools (vite 8, TypeScript 7, @vitejs/plugin-react 6), which also clears the known advisories in certifi, joserfc, opentelemetry-api, react-router, semver and vite. MUI stays on 7 (held in `dep_check.allow.json`: version 9 renames icons and props).
- **A release checks its packages** (`tools/helpers/dep_check.py`, run by `release.sh`; `--skip-deps` skips): every locked Python and npm package is looked up on PyPI, npm and OSV. A direct dependency behind the latest version, or any known vulnerability, stops the release; indirect ones that are behind are listed. A deliberate hold goes in `tools/helpers/dep_check.allow.json` with a reason. Debian packages, engine tools and images aren't covered.
- **The installer can set up the mailbox server** (`InstallMailbox`, `MailDomain`, `MailboxHostname`; step `Stack.Mailbox`; off by default, needs the update agent): it sets the internal email domain and asks the agent to start Stalwart, and LABaPe configures it in a few minutes. New `labape mailbox-enable` command.
- **My mailbox page for everyone who signs in** (user menu -> My mailbox, `/mailbox`): the server name, ports and the user's own mailbox address for a mail client, and a button for an app password (shown once). Someone whose address isn't in the internal domain is told why they have no mailbox. `GET /api/mailbox/info` now includes the signed-in user's `address`.
- **Browsing to the mailbox server's name opens the My mailbox page** (for example `https://mail.jlm.lan`): before, a browser landed on the web certificate's name error and then Authentik's sign-in, because the name had no web page. The name (`LABAPE_MAILBOX_HOSTNAME` in `container/.env`, set by the update agent when the server is set up or its name changed, `mailbox` action `name`) joins the web certificate and Caddy redirects it to `/mailbox` on the stack's own address.
- **Security updates to six pinned components** (found by checking the images and engine tools against their projects' published advisories): Authentik 2026.8.3 -> 2026.8.7 (critical: flow stages skipped on errors, request smuggling), Caddy 2.11.7 -> 2.11.9, OpenBao 2.7.1 -> 2.7.4, Mailpit v1.31.5 -> v1.35.1, CoreDNS 1.12.4 -> 1.15.0 and OpenTofu 1.12.6 -> 1.12.14 (the installer's `TofuVersion` default too). The SBOM is regenerated from a fresh image snapshot. The lower-risk ones (Packer, step CLI, Forgejo 15.0.14, PostgreSQL 17.12, nginx 1.30, `ansible.windows`) were left.
- **App passwords can be listed and removed** (My mailbox page; an admin can do the same for a user through `GET`/`DELETE /api/admin/mailbox/users/{id}/app-passwords`): the page lists a user's passwords by name (a secret is never shown again), shows how many of the server's 5 are used, and removes one after a confirmation. Making a new one is blocked at the limit instead of failing.
- **The mailbox server's name can be changed after set-up** (Admin -> Mail -> Mailboxes, *Server name* and *Change name*; `PUT /api/admin/mailbox/hostname`): the next pass issues a certificate for the new name from the platform CA and removes the old one. The name has to resolve to the stack (Admin -> DNS).
- **The mailbox server's mail is in the stack backup** (`stack-backup.sh` copies `labape-mailbox-data` and `labape-mailbox-etc`; `stack-restore.sh` brings them back and starts the server). **A user whose address changes keeps their mailbox:** the account is renamed (the sync remembers which account it made for whom); if the server refuses the rename, a new account is made and the old one stays, as before.
- **A mailbox server (Stalwart) beside Mailpit** (Admin -> Mail -> Mailboxes, design §95): a real mailbox for each user whose address is in the internal email domain, read over IMAPS (993) and sent through submission (465) with an app password LABaPe makes and shows once. LABaPe sets the server up itself (compose profile `mailbox`, the update agent's new `mailbox` action), gives it a platform-CA certificate, keeps one account per user, a catch-all to `postmaster`, and applies a user's forward-to address inside the server. Internal mail only; the domain must end in a known top-level domain or `.local`, `.lan`, `.internal`, `.test`, `.example`, `.corp`. `tools/helpers/live/api_call.py` calls any admin API path from the lab.
- **LABaPe's own mail can go through the mailbox server** (Admin -> Mail -> Mailboxes, *Send LABaPe's own mail through this server*, question 257): alerts, job and lease emails use an app password for the `labape` account on port 465 (platform-CA certificate); outside addresses leave through the server's relay. Off by default; the Email settings and the test-email buttons still use Settings -> Email.
- **Fixed: a user's forward in the mailbox server never took effect.** It was written as one of the server's global Sieve scripts; it is now the user's own JMAP Sieve script, replaced when the address changes and removed when it is cleared.
- **The mailbox server relays outside mail through Settings -> Email** (question 257): a forward to an outside address now leaves the lab through the same outgoing server the copier uses; with those settings off, delivery is direct again.
- **Authentik address sync uses its own narrow account** (question 256): `authentik-mailer` is made on first use with akadmin's stored password, holds no permissions, and is granted *view* and *change* on one user at a time, never an administrator. Replaces the use of `authentik-rotator`, which could only see `akadmin`.
- **The temperature chart moved to each KVM host's own Dashboard page** (Admin -> KVM hosts -> host -> Dashboard, 24 hours, 3 days or 7 days) from the main dashboard, where v0.8.6 put it. `GET /api/dashboard/temperatures` takes an optional `host`.

## [0.8.6] - 2026-12-16

Users' email (internal domain, editable address, pass-through forward, a copy to an outside address, and Authentik sending through Mailpit), internal DNS answers for DHCP VMs with a resolver alert, NVMe self-test warnings for old smartmontools, update catch-up with Admin -> What's new, a dashboard temperature chart, Set up Forgejo from Admin -> Forgejo, and per-stack syslog forwarding files.

- **A user's mail can be copied to an outside address (U3), and Authentik gets the address.** Admin -> Users -> Email has *Copy their mail to*: mail that reaches the user's internal address afterwards is copied there within a minute, through Settings -> Email (migration 0049). Saving an address also sets it in Authentik, through the elevated account `authentik-rotator`, so Forgejo and other apps have it.
- **Users' email addresses (plan `Planning_User-Email.md`, U1, U2, U4).** Admin -> Mail has an *Internal email domain*: a user who signs in with no address gets `username@domain`. Admin -> Users has an *Email* button to set a user's address (kept at sign-in) and to forward their mail outside through the stack's Mailpit relay (migration 0048). `tools/authentik-test/deploy.sh --mail-host` points Authentik's own mail at Mailpit.
- **Internal DNS answers DHCP VMs and is monitored.** A VM with no static address is answered at the address LABaPe found for it, and the stack raises an alert when its resolver stops answering.
- **An NVMe drive on smartmontools 7.3 says why it is never self-tested.** smartmontools before 7.4 can't run or read an NVMe drive's self-tests (the Pi's NVMe had none in its life), so the Self-tests page and alerts now warn "smartctl 7.3 can't run or read its self-tests" for such a drive, and a drive on 7.4 or newer reports its NVMe self-test log like an ATA drive's. The installer's `Prereq.SmartTests` step, with the answer `SmartctlBackports=true`, installs 7.4 from bookworm-backports on Debian 12 (keeping the host's `smartd.conf`); without it the step says what to do. On Admin -> Self-tests, a host with an NVMe drive has the choice in its dialog.
- **Updates catch a stack up, and Admin -> What's new says what happened (plan `Planning_Upgrade-Catch-Up.md`, design §94).** The release now carries `container/post-update.sh`: after every update it brings the update agent up to date (the agent that runs an update is the installed copy, which can be older than the release: the Director's was eight releases old and missed the Web proxy, Forgejo, DNS and mail actions) and leaves notes. An agent that predates the script is replaced through `stores.sh unseal`, which every agent runs from the new release, and the catch-up is queued as the agent's next request, so even a stale stack fixes itself on the update that brings this. **What's new** (Admin menu, and a dashboard banner until read) shows the changelog since the release you last read and the notes the update left (what it did, what it skipped, what is left for you), each dismissible; a notification rule can send them once (*Also send what's new after an update*, off by default; migration 0047). The page warns when the update agent is older than the release.
- **Forgejo is never started by an update.** On a stack that has none, the update leaves a note ("Forgejo is available") and Admin -> Forgejo -> Set up Forgejo does it. (`ctl.sh post-update` no longer sets it up.)
- **A temperature chart on the dashboard:** one chart above the KVM host cards with a line per host (its hottest sensor, every 5 minutes), for 24 hours, 3 days or 7 days; hover for every host's value at that time. `GET /api/dashboard/temperatures`.
- **Set up Forgejo from Admin -> Forgejo** on a stack that has none (a stack installed before Forgejo, or one that skipped it): give the name (the page suggests `git.<domain>`) and the update agent adds it to the web certificate, starts Forgejo, makes the break-glass administrator and sets up sign-in. Before this it was a command on the host.
- **Two stacks that manage the same host each keep their own log forwarding.** A host registered in two stacks (the Director's own host, also watched by another stack) had one forwarding file and certificate folder, so the stack that applied last won and the other one received nothing (the Director got only its containers' logs, none of the host's own). Each stack now writes `90-labape-forward-<its web name>.conf` and `labape-tls-<its web name>/`; an older untagged file is replaced only when it points at the same collector. Turn forwarding off and on for the host once on each stack (or wait for the certificate's renewal) to switch to the new files.
- **Admin -> Web proxy reads Caddy by itself** the first time it is opened on a stack whose update agent has not read it yet (it showed an empty list until Read again was pressed).

## [0.8.5] - 2026-12-15

Adds Forgejo git hosting in the stack (sign-in through Authentik, a mirror of LABaPe, environment definitions as a record, a CI runner), a Web proxy page, an internal DNS resolver (including forwarding of AD domains), a host's own mail to another stack's Mailpit, a gentler and clearer secret rotation, the update agent refreshing itself, and drive chart and Admin search improvements. The Admin guide gains sections 24 to 26.

- **Admin search:** a search box above the Admin menu finds an admin page or a Settings section by its name, its description or related words (such as "port", "smart", "smtp") and opens it.
- **Chart hover:** hovering a drive chart shows a marker and the exact date, time (to the second) and value of the nearest reading.
- **Which DNS names to create:** a new Admin guide section (23) lists each name a stack needs (web name, alternative names, Forgejo, Web proxy sites, hosts), what does not need one, and where to put them (router such as a UniFi Dream Machine, DNS server, or the stack's resolver); Admin -> DNS points to it.
- **A drive's charts open larger:** click a chart on the drive details page for a bigger version in a dialog, with its own range buttons (7 days to 1 year) and From/To dates to narrow it.
- **Linked stacks' backups work with the non-root API, and updates catch the same leftovers:** at every start the API and worker hand LABaPe's own folders under the data root (download and upload folders, `packer-build`, the file cache, linked backups, template metadata) to the service user when a root-run release left them root-owned.
- **The update agent refreshes itself after a successful update.** Until now the copy installed once kept running forever (a stack installed in October still had October's agent, without the rollback fix, the non-root switch or the newer actions); a reinstall was the only way.
- **A host's own mail can go to another stack's Mailpit** (a host's *Alert mail server* field, for a host a Director looks after); the heartbeat then doesn't look for it in this stack's Mailpit. Migration 0046. **Admin → Mail → Mail from other hosts** publishes the stack's mail port on its address (through the update agent) so other stacks' hosts can send to it.
- **A removed environment account's rotation policy is dropped** instead of failing forever.
- **A Linux VM that lost LABaPe's SSH key is repaired automatically** during account rotation: the key is put back through the guest agent (no SSH, no password) and the rotation retried once; if the agent can't, the error says why.
- **Rotations held back show as "waiting"** on the Secrets pages and the environment's password panel; environments wrongly marked failed by the old rule are put back to deployed; a failed account rotation says why.
- **Rotation is gentler and clearer.** Retries back off (1, 2, 4, 8, 16 hours, then daily) instead of hammering every hour; a rotation or check waits while the environment's VMs are off (it says so) instead of failing with a password message; a refusal is checked twice a minute apart before it counts (a VM still starting refuses too); deleted accounts are no longer rotated; a failed environment's VMs can be started again.
- **A failed rotation no longer fails the environment.** Only a failed deploy or destroy marks an environment failed (before, any linked job did, and rotation then refused it every hour for good).
- **DNS: Active Directory domains (batch D1c, design §92).** The internal DNS forwards each environment's AD domain to its domain controllers (a setting, on by default); the stack's own records still win.
- **Internal DNS (batch D1, design §92).** Admin -> DNS runs a CoreDNS resolver (profile `dns`) that answers the stack's names, the Web proxy's sites, every environment VM and manual records, and forwards the rest upstream; the records follow the environments automatically.
- **Documents and a CI runner in Forgejo (batch F5, design §91).** Admin -> Forgejo links to the mirrored guides and design documents, and sets up a Forgejo Actions runner (`runs-on: host`, jobs run in its own container with no Docker socket).
- **Environment definitions in Forgejo and a Source section (batch F5, design §90).** LABaPe commits each environment's definition to `labape/environments` when it changes; the environment page links to the file, its history and the latest commit. Set up from Admin -> Forgejo.
- **Forgejo mirror of LABaPe (batch F5, item 1, design §89).** Admin -> Forgejo -> Mirror the LABaPe repository makes a private organization `labape` and a pull mirror of this stack's repository that Forgejo refreshes every 8 hours.
- **Web proxy (batch F4, design §88).** Admin -> Web proxy shows what Caddy serves and adds or removes extra sites (a name, an upstream, anyone or signed-in admins only); the update agent writes them as Caddy snippets, adds the names to the web certificate, checks them with `caddy validate` and reloads, putting the previous set back if the check fails.
- **Forgejo operations (batch F3, design §87).** A Forgejo row on the dashboard and an **Admin -> Forgejo** page (address, health, set up sign-in, show or reset the break-glass password); Forgejo mails through the stack's Mailpit; the stack backup and restore carry its database and volumes; the update agent keeps a copy of its database before an update and, on a stack without Forgejo, sets it up afterwards when it can (`container/forgejo/ctl.sh post-update`). A finished `-init` container no longer raises a monitoring alert.
- **Forgejo sign-in (batch F2, design §86).** People sign in to Forgejo through the stack's provider (Authentik): the installer's `Stack.Forgejo` step (or `container/forgejo/ctl.sh oidc`, or the update agent's new `forgejo` action) makes the client, limits it to the groups `forgejo-admins` and `forgejo-users` and turns the password form off. The break-glass administrator's password and the client secret are kept in the platform store; Admin API to reveal (audited) and reset the password. `labape forgejo-secret get|put`.
- **Forgejo in the stack (batch F1, plan `Planning_Forgejo.md`, design §85).** Git hosting as a compose service (`labape-forgejo`, Forgejo 15 LTS, rootless, run as the service user) with its database in the stack's PostgreSQL, its own name (`git.<domain>` by default; installer answers `InstallForgejo`, `ForgejoHostname`, `ForgejoSshPort`), the platform CA's certificate (the name joins the web certificate), git over SSH on port 2222, and a break-glass administrator. Sign-in through the stack's provider follows in F2.
- Self-tests: the scheduled `smartd` line no longer has Debian's `-n standby`, so a sleeping drive is woken for its test instead of skipping it (idle drives on OZ never ran one). The install step rewrites the line on the next run.

## [0.8.4] - 2026-11-21

ACME clients get a 90-day certificate by default (it was one day) and the lifetime is a setting; certificates they get directly from the CA now show in the Certificates list. The CA's database moved to the stack's PostgreSQL: ACME clients register again once.

### Added

- **The ACME lifetime is a setting** (Certificates → CA): the default and longest lifetime, in days, that ACME clients such as Home Assistant's Let's Encrypt add-on or certbot get (they can't ask for one). The update agent applies a change to the CA (`ca_lifetime`: `step ca provisioner update acme`, then a CA restart), and the tab shows what the CA really has, with **Apply to the CA** when it differs.
- **Certificates that ACME clients get directly from the CA now appear in the register** (source `acme`; `ca` for other direct requests), with a **Refresh from the CA** button and an automatic copy every few minutes. For that the CA's database moved from step-ca's Badger file to a database (`stepca`) of the stack's PostgreSQL (`container/ca/init.sh`; the stack backup and restore carry it, a rotated database password recreates the CA). **The first start after the switch begins with an empty CA database**: ACME clients register again. Caddy does so by itself; Home Assistant's add-on needs its `/data/letsencrypt/accounts` folder deleted once, then a restart. The old Badger folder stays in the CA volume.

### Fixed

- **ACME certificates from the platform CA lasted one day.** `container/ca/init.sh` set lifetimes only on the `labape-runner` provisioner; `acme` kept step-ca's built-in 24 hours, and an ACME client (Home Assistant's Let's Encrypt add-on, certbot) can't ask for another, so it renewed daily (Caddy's certificate too). The `acme` provisioner now defaults to 90 days (at most 90), set on every start so an existing CA is corrected; a lifetime an admin already set on it is kept.

## [0.8.3] - 2026-11-17

The API and worker now run as the host's service user instead of root (a drop-privileges entrypoint; existing Docker installs are migrated by the update agent), drives with no SMART no longer get a never-tested warning, and the admin guide covers the Self-tests page.

### Changed

- **The API and worker no longer run as root.** The image starts through `container/entrypoint.sh`, which gives the host's service user (`LABAPE_UID`, `LABAPE_GID` in `container/.env`) a passwd entry and ownership of the folders the containers write (once, marked by `.labape-owner`), then drops to that user with the kvm, libvirt and data-root groups (`LABAPE_EXTRA_GIDS`). `setup.sh` writes the keys on a new install; the update agent writes them once before the first `up` on an existing Docker install; without them the containers stay root, as before. `guacd` runs as the same uid; `ping` keeps its file capability. Rootless Podman is unchanged (root in the container is already the service user). The read-only root filesystem and `cap_drop` are a later step.

## [0.8.2] - 2026-11-16

Adds the SMART self-test schedule: a stack default with per-host overrides, an Admin -> Self-tests page and a host panel, warnings that know what is scheduled and skip drives without SMART, plus a clearer update dialog.

### Added

- **SMART self-test schedule, first part (plan: Planning_SMART-Self-Test-Schedule.md):** the host's `smartd.conf` is now read at collection, so a drive's "never tested" warning says whether a self-test is scheduled and when the first is due (an info note until a scheduled time has passed, then a warning that smartd may be unable to test the drive, for example a USB bridge that needs `-d sat`), and says plainly when none is scheduled or smartd isn't running. A stack default schedule (Settings section `selftests`) and per-host overrides with a list of drives to leave out are stored; `Prereq.SmartTests` takes them from the answers (`SmartSchedule`, `SmartSkip`) and owns one marked block of `smartd.conf`, replacing it when the schedule changes and giving the original `DEVICESCAN` line back when the tests are switched off. **Admin → Self-tests** lists every host's schedule, what its `smartd.conf` really has, the next run and each drive's last result, and edits the stack default or one host (schedule, drives to leave out, the warning switch); the same panel is on a host's Drives section. Saving queues a short setup job that runs only the self-test step, and the monitoring tick re-applies a schedule a host doesn't have (every few hours at most).

### Changed

- A drive that has no SMART at all (a USB flash stick) no longer gets a "no self-test has ever run" warning, and the "scheduled but nothing ran" warning names that case beside the USB bridge that needs `-d sat`; found on the Pi.

- **The update dialog labels the status it shows:** a finished run's status now reads "Last run (already finished, not the current state)" with the kind of run (update or rollback), the versions and when it started and finished; a run started from the dialog reads "This run". A failed run has a **Show details** button that reads the end of the update agent's log for that run (new admin-only `GET /api/admin/update/log`), and names the log's place on the host.

## [0.8.1] - 2026-11-12

A patch release: rolling back across a release that added tables now works (the restore empties the schema and loads the dump in one transaction), the Roll back choice asks for confirmation, the web certificate's nightly renewal script is executable, and Apply host setup (a host's alert and disk steps, by button and after an update) is included.

### Fixed

- **Rolling back across a release that added tables:** the restore of the pre-update backup stopped with "cannot drop constraint kvm_hosts_pkey" (a newer table pointed at an older one) and left the stack stopped in maintenance. It now empties the schema and loads the dump in one transaction, so it works whatever the newer release added and a failure leaves the database as it was. The web interface asks to confirm before a rollback.
- **The web certificate's nightly renewal failed with "Permission denied"** on a host whose checkout came from git: `container/caddy/web-tls.sh` was committed without its executable bit. It is executable now and its systemd unit runs it with `bash`; an existing host picks the unit up when `web-tls.sh setup` is run again.

### Added

- **Apply host setup:** a KVM host's **SSH access** section has a button that runs the installer's alert and disk steps (mail to the stack's Mailpit, RAID and SMART alerts, weekly self-tests, the diagnostic sudo rule) on the host again, as a job. LABaPe also queues it by itself for every host after an update of the stack that changes those steps (a failed run waits a day; the Setting `hostsetup.auto` turns it off). Design §83.

## [0.8.0] - 2026-11-12

LABaPe 0.8.0 adds the disk and notification work that followed OZ's failed drive (SMART self-tests, a Notifications page, a daily heartbeat and digest, guided drive replacement and re-add), a Containers page for any Docker or Podman host with history charts and rootless Podman, WinRM listeners on the platform CA's certificate and strict SSH host-key checks in Ansible's later runs, and removes the Hyper-V remnants (KVM/libvirt only).

### Added

- **Internal: Hyper-V remnants removed** (question 218): `tofu/backends/hyperv`, `tofu/modules/{vm,network}/hyperv`, the renderer's Hyper-V branch and the provider's SBOM row. KVM (libvirt) is the only backend.
- **Internal: `release.sh` runs the backend tests on PostgreSQL** before it makes the release branch (`--skip-postgres` skips); standard-library imports moved from inside functions to the top of their modules; a plan for running the containers as the service user, not root ([Planning_Root-Image.md](Claude_Docs/Planning_Root-Image.md), not built).
- **Internal: the three code files over 1,000 lines are split** (no behaviour change): the installer's `steps.py` into `steps.py`, `steps_base.py` and `steps_stack.py`; the job worker's `runner.py` into `runner.py` and `runner_prepare.py` (preparing a job's engine directory and commands); and the environments API into `environments.py` and `environments_vms.py` (the VM, account, lease, snapshot, power and move routes, same URLs).
- **The Containers page also shows the access account's own (rootless) Podman containers:** marked `rootless · <user>`, with their images and volumes, logs and live stats (run as that user). They are shown, not changed: no start, stop, restart, update or clean-up, and the newer-image check leaves them out.
- **Fix: a Debian VM's package install no longer fails on a package the mirror has since replaced** (a stale index gave a 404 on `firefox-esr`): the apt install of the chosen packages now refreshes an index older than ten minutes and tries once more if a fetch still fails.
- **Ansible's later runs check the VMs against their records:** the runs LABaPe makes against deployed VMs after the deploy (VM key and password changes, rotations) now hold a VM with a recorded SSH host key to that key (a VM with no record is still accepted), and a Windows VM on a platform-CA certificate to the CA (`validate` against the platform root). A changed key fails that VM with the same hint as the console: `labape vm-identity forget <address>` if it was rebuilt outside LABaPe. The deploy's own first contact is unchanged: it records the VMs afterwards.
- **A Windows VM's WinRM listener answers with its platform-CA certificate, and LABaPe checks it against the CA:** the `labape_cert` role binds the HTTPS listener to the certificate in place (the previous thumbprint is kept and put back if the listener does not answer), and the daily renewal moves the listener to the renewed certificate. Commands and text sessions to such a VM validate the certificate against the platform root and the VM's address instead of pinning one certificate (which a renewal would have broken); a VM with a self-made certificate keeps the pin. The record says which (`ca` or a fingerprint).
- **Container CPU and memory history:** every 5-minute read of a host's containers keeps each running container's CPU and memory for 7 days; a container's dialog on the Containers page has a **History** tab with two charts (6 hours to 7 days).
- **The backend tests can run on PostgreSQL** (`tools/helpers/test-postgres.sh`: a throwaway postgres container on the lab host, through an SSH tunnel; or `LABAPE_LOCAL_DOCKER=1`). The first run found a real bug, fixed here: a signed-in user with no groups (any non-admin whose sign-in carries none) made every ownership lookup fail on PostgreSQL, because an empty group list was replaced by a NUL placeholder that PostgreSQL rejects.
- **The CA signs only the addresses an environment is entitled to, and a setting widens that:** an environment that names no network now gets certificates only for the addresses LABaPe allocated to it (before, any address in any network). Certificates → What may be requested has a new **Extra ranges for environments** list (CIDR): a deploy job may also put addresses from these in its VMs' certificates, so the platform CA can serve an environment on a network LABaPe doesn't manage, such as a user's own range. An environment whose DHCP VMs relied on the old behaviour needs its network named (or the range listed).
- **More review fixes (batch B1, part 2):** `/api/hosts/{id}/resources` answers only for hosts the caller may see; an unexpected error while opening a remote session shows only that it failed (the detail is in the API log); and the API-token form and 19 Settings fields now say what they do.
- **Security and robustness fixes from the project review (batch B1, part 1):** the API description (`/api/docs`, `/api/openapi.json`) is for signed-in admins only; an upload with a missing, zero, negative, over-200-GB or non-numeric length, bad metadata or a bad offset is refused with a clear message instead of failing with a server error; the Caddy and PostgreSQL images are pinned to `caddy:2.11.7` and `postgres:17.11-alpine` instead of floating tags (newer versions are a deliberate change now, and the Containers page's newer-image check says when one exists); and a session that ends while a page is open (expired, signed out elsewhere, account disabled) returns to the sign-in page with a notice instead of leaving half-working widgets.
- **Disabling a user now ends their open sessions:** a browser SSH/RDP/VNC session closes within about 5 seconds, and any open console text session of their tokens is closed at once (before, only the tokens were revoked and a running session carried on).
- **Container extras:** Monitoring warns when a host holds more than a set amount of container images nothing uses (Settings → Monitoring, default 20 GB, 0 = off); the Containers page can pull and recreate a whole compose project in one step (**Update <project>**, as far as the host's change level allows); and a weekly, off-by-default check per host marks containers whose image tag has a newer digest at its registry (digests only, nothing is pulled). A per-host switch (host settings → "Check that its alerts arrive") turns the daily heartbeat off for a host without a mail program.
- **Guided drive replacement (Drive Pools → Replace a drive…):** for a degraded md array it names the drive to pull by serial and model, warns while the surviving drive holds the only copy, offers only free whole disks at least as large as the drive it must match, then (after typing the new drive's serial) copies the surviving drive's partition table to it with new disk and partition ids, adds the partition to the array and lets it rebuild. The power-down and the swap stay manual.
- **A daily check that each host's alerts can arrive, and a daily digest:** once a day the stack has every host send itself a heartbeat the way mdadm and smartd would (its own mail program to Mailpit, and a syslog line) and looks for both; two misses in a row raise a warning that names the dead path (no mail program, mail lost, syslog lost). Switch: Settings → Monitoring. A Notifications rule can also ask for the digest (open alerts, what cleared in the last day, sent at Settings → Monitoring's digest hour, UTC, and only on a day with something to say).
- **A Notifications page (Admin):** channels (email, webhook with Slack, Teams, Discord or generic JSON bodies, ntfy, syslog) and rules (level, hosts, categories, quiet hours in UTC, reminders for alerts still open, the all-clear), a Test button per channel and a log of the last 100 sends. Webhook addresses and ntfy tokens go to the secret store and are never shown again. The built-in email list and syslog switch keep working unchanged; a channel that cannot deliver raises its own alert.
- **Scheduled SMART self-tests, and a warning when a drive isn't being tested:** the installer's new `Prereq.SmartTests` step gives smartd's `DEVICESCAN` a weekly short test (Sunday 02:00) and a monthly long one (the 1st, 03:00) when it has no schedule. Drives and volumes shows each drive's last self-test; a drive that has never been tested, hasn't been for two weeks of running, or whose last test failed raises a warning (an error for a failed test). OZ's failed drive had had none for about 40,000 hours.
- **A clean-up for containers, images and volumes:** the Containers page previews what could be removed (stopped containers, images nothing uses, volumes no container refers to) with the space it frees, and removes only what you tick. Removing volumes deletes their data and needs the word `delete`; the runtime refuses anything still in use; the LABaPe stack's own containers and volumes are never offered.
- **Containers can be started, stopped, restarted and recreated from the Containers page:** each host has a setting for what the page may change (nothing by default; the containers you tick; those and any created later; or all), and the LABaPe stack's own containers are never changed from it. Quadlet containers are changed through their systemd unit; recreate pulls the compose service's image first. Every change is confirmed and audited.
- **A Containers page for every host with Docker or Podman:** the containers (state, health, image, compose service, ports, mounts, CPU and memory), the images and the volumes, read every 5 minutes and on Refresh, with logs and live stats on request (capped, secrets masked, never stored). It only reads: nothing is changed from it. Alerts for a host's down, unhealthy or restarting containers can be switched off per host.
- **Drive Pools can re-add a drive that was failed out of an array:** each former member gets a **Re-add** button that first reads the drive's own health (passed; no reallocated, pending or uncorrectable sectors). A clean drive goes back with `mdadm --re-add` (only what changed is copied); a drive that fails the check needs its name typed to confirm, and a **full rebuild** option wipes its old label and copies everything. Recorded in the audit log as `host.pool.re-add` with the reasons.
- **A degraded drive pool names the missing drive:** Drive Pools shows each member's serial number, the empty slot, the drive that was failed out (found by the array label it still carries, with its serial and model) and, for a RAID 1 or RAID 10, which drive now holds the only copy.
- **A host's own mail reaches the stack's Mailpit:** the installer's new `Prereq.AlertMail` step installs `msmtp-mta` (Debian) and points it at Mailpit, whose SMTP port the stack now publishes on `LABAPE_MAIL_BIND` (default localhost; the installer sets the host's address). Prepare sends a KVM host the stack's address.
- **smartd's disk warnings reach Mailpit too:** the new `Prereq.SmartAlerts` step installs the `mail` command (`bsd-mailx`, or `mailx` on the RHEL family) that smartd's runner needs on top of the `Prereq.AlertMail` mail program, makes sure `smartd` runs, and sends a test message. On OZ every warning (3,800 pending sectors, ATA errors) had failed with "Your system does not have /usr/bin/mail".
- **The service user can read disk health with sudo:** the new `Prereq.DiagSudo` step adds a checked sudoers rule for `smartctl` and `mdadm --detail`/`--examine` (read-only), so a failing drive can be looked at without a password.
- **Disks in a RAID array give up on a bad sector after 7 seconds:** the new `Prereq.RaidDiskTimeouts` step writes a udev rule that sets SCT error recovery control on SATA disks (the setting is lost at power-off), so md can rewrite the sector from the mirror instead of waiting out the disk's own retries.
- **The installer reports a degraded software RAID:** the new `Prereq.RaidAlerts` step makes `mdadm --monitor` write array events to syslog (and so to the stack's collector) on hosts with arrays; it asks before replacing an existing `PROGRAM` line in `mdadm.conf`. OZ's `/data` had run degraded for days with the alert mail going nowhere.

## [0.7.0] - 2026-10-24

v0.7.0 is the release that came out of a project review of security, code, features and guides. API tokens now end with their owner (a person deactivated or removed in Authentik loses their personal tokens within 15 minutes), `breakglass revoke` ends open sessions, and commands, text sessions and browser SSH on a VM check its SSH host key (WinRM checks its certificate) against what was recorded after the deploy. Grants and role bindings are tied to the account rather than a name. New: an Admin → Users page with Disable and Enable, and a Sharing panel to share an environment with a user or group and hand it over. Download from URL refuses addresses on the stack itself, the web server sends browser security headers, and a CSV export no longer lets a cell run as a formula. Every decision was run against the lab stack, which found and fixed four bugs. An existing stack runs **Fix** on the dashboard's directory check once, so the Directory token's role can view users. Needs migrations 0036-0038.

### Added

- **Drives and volumes flags a drive with a SMART warning:** an alert on top, a tinted row with a chip, and "check it" beside a passed health (#249).
- **Browser security headers** from the stack's Caddy: HSTS, `nosniff`, `Referrer-Policy` and `frame-ancestors 'self'`.
- **Tooltips** on the remaining action buttons (drive pool actions, quotas, certificates, templates, parts, and others); the Help links for Environment templates and the stack's mail server open their own sections.

### Security

- **Download from URL refuses more addresses** (question 199): loopback and unspecified addresses, `localhost`, single-label names (how the stack's own services are reached, e.g. `labape-openbao`) and the stack's own container network, as well as link-local ones. The lab's other networks stay allowed.
- **User grants and role bindings belong to the account, not the name** (question 200): they are tied to the account's provider and stable id at its next sign-in (or when made, if the account is known), so a name later given to a different account picks up nothing. Needs migration 0038.
- **A personal API token stops working when its owner is deactivated or removed in the sign-in provider** (question 196). The worker asks Authentik every 15 minutes (through the Directory settings' API token) about everyone who owns a live personal token; a deactivated or missing account is marked disabled, its personal tokens are revoked, and its sessions and tokens are refused. A later sign-in clears the mark. If Authentik can't be asked, nothing changes. Needs migration 0036.
- **`labape breakglass revoke` ends break-glass sessions that are already open** (question 197), not only the credentials nobody has used yet; an open session is refused at its next request.

- **Commands, text sessions and browser SSH on a VM check the VM's SSH host key, and WinRM commands check its certificate** (question 198). The keys and the WinRM certificate's SHA-256 are recorded right after a deploy (or at the first connection when there is no record); later connections must match, and a mismatch is refused with an explanation. A deploy forgets the old record, a destroy removes it, and `labape vm-identity list|forget ADDRESS` handles a VM rebuilt outside LABaPe. Ansible's own deploy-time connections are unchanged. Needs migration 0037.

- **Users page (Admin → Users)** (question 202): who has signed in and when, their roles, active personal tokens and open remote sessions, with Disable / Enable. Disabling turns an account off in LABaPe only: its sessions stop at the next request, its personal tokens are revoked, and it can't sign in here until enabled.
- **Share an environment and hand it over** (question 201): an owner or admin shares an environment with a user or a group (they see it; their roles still limit what they can do) and can hand ownership to another account, keeping the previous owners as users or not. A viewer therefore sees the environments shared with them.

### Fixed

- **The security headers are in every Caddyfile variant** (`Caddyfile.labape-ca` and `Caddyfile.names` as well); the stack's own platform-CA certificate setup had not got them.
- **The Directory token's Authentik role can view users** (the fix and the test blueprint), which the check that an account owning an API token is still active needs; an existing stack runs Fix on the directory check once.
- **Browser SSH checks the VM's host key with the one entry guacd reads** (its negotiated ECDSA key first), not several; a key learned at first use is tied to its environment and removed with it.
- **A CSV export neutralizes cells a spreadsheet would run as a formula** (a text cell starting with `=`, `+`, `-` or `@` gets a leading quote).

## [0.6.2] - 2026-10-23

v0.6.2 checks and fixes a KVM host's VM, template and files folders when you change them (a preview first, then the owner, mode and mount are fixed, never what is inside), and fixes converting a VM to a template on a remote KVM host, which failed on a deleted SSH key path.

### Added

- **A host's VM, template and files folders are checked and fixed when you change them:** saving a different path on a KVM host's settings looks at it on the host (the mount, the folders above, who can write and read it, free space, SELinux) and fixes what it can (creates it, owner, group and mode on that folder only, never what is inside), after showing what it would change. A problem it can't fix, such as a read-only drive, stops the save. **Check folders** and **Fix folders** buttons do the same for the folders as typed. AppArmor is reported (and the rule to add if it logged a denial), never changed. It works on hosts reached over SSH with an access account.

### Fixed

- **Converting a VM to a template on a remote KVM host** failed with "no such identity ... jobs/<id>/.labape-remote/ssh-key": the stored inventory named the key path of the deploy job's folder, removed when that job ended. The job now uses its own key path.

## [0.6.1] - 2026-10-23

v0.6.1 adds template history and lets a stack copy by itself what a job needs from a linked stack. A template's History button lists its versions, compares any two in plain sentences and restores an older one as a new version. A deploy or template build whose OS has no ISO on this stack now takes one from a linked stack that has it (and a deploy takes the installers of the applications you chose), as the first step of the job, with progress in its log: the stack no longer fails and waits for a manual Copy here. A missing ISO is also said plainly, before anything is created. On the New environment form a host group's Count of 0 asks whether to remove the group, and each group has a Remove host group button. The store Fix that gives LABaPe a new login now finishes when the command-line vault on the host has drifted, with a warning and a command to rebuild it.

### Added

- **A stack copies by itself what a job needs from a linked stack:** a deploy or template build whose OS has no ISO here gets one from a linked stack that has it (the default there, else the newest by name), and a deploy gets the installers of the chosen applications that Files lacks. The copy is the job's first step, with progress and resume in its log, and cancelling the job stops it. Nothing is copied that is here already, and a stack that doesn't answer is skipped.
- **Template history:** a **History** button on each template lists its versions, compares any two in plain sentences and restores an older one as a new version (nothing is rewritten). See Web-Interface-Guide §14.
- **`store_get.py vault-pass --rebuild`** replaces a command-line vault that nothing can open (the vault password was rotated more often than the store keeps previous ones) with the store's current vault, keeping the old file.

### Changed

- **New environment:** a host group's **Count** of 0 asks whether to remove the group (Cancel puts the count back to 1), and each group has a **Remove host group** button where there was a small icon.
- **The store Fix "give LABaPe a new login"** runs the stores' full setup; when the update agent runs it, a command-line vault that has drifted is a warning with the rebuild command, no longer a reason to stop. OpenBao's `labape-cli` policy may read the engine's vault (Conjur's already could).

### Fixed

- **A deploy from an ISO that isn't on the host** stopped with virt-install's "Must specify storage creation parameters for non-existent path" and left a half-made VM; it now checks first and says which ISO is missing and what to do (add it under Files, or copy it from a linked stack). A **template build** with no ISO for the OS says the same, in terms of the web interface instead of `os_iso_paths`.

## [0.6.0] - 2026-10-23

v0.6.0 adds environment templates and Fix buttons. A template is an environment's host groups without its name, host, VM names, addresses and accounts, with the few values you fill in when you start from it: save one from any environment, start a new environment from one (the form is filled in and warns about what the chosen host or catalog lacks), use the three starters, build templates out of other templates (parts, with prefixes, values for a part's groups, and a part that follows the latest version or is pinned to one) and move them between stacks as YAML. The admin Dashboard's failing checks (Directory group search, Email, Syslog, Platform CA, OpenBao, Conjur) now offer a Fix that asks for what it needs, repairs the integration and keeps nothing it was given; the CA and store fixes use a new update agent action, so reinstall the agent after updating. Browser SSH and RDP sessions copy and paste text both ways, recordings play again and can be played offline with a downloadable player, the VM key rotation waits for deploys, certificate attributes work against the real CA, and links are readable on the dark theme.

### Added

- **Environment templates** (Environments → Templates): **Save as template** on an environment (its host groups without its name, host, VM names, addresses and accounts, plus the values you fill in when starting from it), **Start from a template** on the New environment form (fills the form; notes what the chosen KVM host or the catalog lacks, and copies a linked stack's template at deploy), three starters (*Domain with members*, *Three-tier Linux (standalone)*, *Kerberos lab*), templates made of **parts** (a prefix on each part's host group names, values set for a part's groups, a part that follows the latest version or is **pinned** to one), and YAML **Export**, **Export all** and **Import**. Migrations 0033 to 0035. See Web-Interface-Guide §14.
- **Fix buttons on the admin Dashboard's checks:** a failing Directory (group search), Email (SMTP), Syslog, Platform CA, OpenBao or Conjur check offers **Fix**. It asks for what it needs (an Authentik admin token used once, the mail or syslog server, nothing for a restart), repairs the integration and keeps nothing it was given. The CA and store fixes restart the service (a store is unsealed again) or give LABaPe a new store login, through a new **update agent** action (`restart_service`). See Web-Interface-Admin §12.1.
- **Copy and paste in browser SSH and RDP sessions**, as text in both directions, with a **Paste** button (RDP: Ctrl+V; SSH: Ctrl+Shift+V or a middle click).
- **A recording player for download** on Remote sessions: one HTML file that plays a downloaded `.guac` recording offline.
- **The Dashboard says why a KVM host's VM storage could not be read** (a missing path, no permission on a folder) with a link to the help on the permissions it needs.

### Changed

- **Upgrading:** reinstall the update agent after updating (`deploy/update-agent/install.sh` on the host; the agent runs from a copy), or the new CA and store Fix buttons are refused. The VM key rotation now waits (up to 30 minutes) for environments that are deploying.

### Fixed

- **Session recordings did not play** in the browser (`guacamole-common-js` 1.5.0 never stores a Blob given to its recording player): they stream through a tunnel now, and the display is attached once the dialog has opened.
- **Certificate attributes** (extended key usages, Signing, Encryption) never worked against the real CA: the template flag name, the name of the template data and the command to run were wrong. Tried live: a request for Client authentication, Code signing and Signing comes out with exactly those usages.
- **A VM that was deploying when the VM key rotated** kept the previous key: the VM account page and browser SSH failed with "Permission denied". The rotation waits for deploys, and those two use an earlier key that works to add the current one.
- **A cancelled linked copy** was recorded as failed instead of cancelled.
- **Links** (drive names, Open Mailpit, others) were unreadable on the dark theme.

- **The handoff is part of a release:** `release.sh` refuses a release whose newest `Planning_Handoff-*.md` hasn't changed since the previous release (`--skip-handoff` overrides) and the release stamps its `**Latest release:**` line.

## [0.5.7] - 2026-10-22

v0.5.7 fixes the update dialog and banner (the dialog no longer shows the last run's status after Continue, and the Dashboard banner says an update is running), adds the read-only CA auditor role and puts the CA roles on API tokens, adds certificate tools to the MCP server, ships a Claude skill for LABaPe, and makes each release attach the Claude Desktop bundle and the skill. Certificate attributes and linked-stack copies from v0.5.6 are still unit-tested only.

### Added

- **CA roles for API tokens:** `ca_requester`, `ca_admin` and the new read-only **`ca_auditor`** (Authentik group `labape-ca-auditors`) can be put on a token (an admin's token may carry all three), and the MCP server has certificate tools (`list_certificates`, `get_certificate`, `ca_info`, `request_certificate`, `revoke_certificate`) offered by those roles. The CA auditor sees every certificate and the CA tab and changes nothing.
- **A Claude skill** for LABaPe (`skills/labape/SKILL.md`): the rules and workflow for using the MCP tools and the certificate tools.
- **Releases attach the AI files:** `release.sh` builds the Claude Desktop bundle for the MCP server (`labape-mcp-X.Y.Z.mcpb`) and the Claude skill (`labape-skill-X.Y.Z.zip`) from the tagged tree and attaches them to the GitHub release; a test keeps the skill naming every MCP tool and role.

### Fixed

- **Update dialog and banner:** after **Continue** the dialog shows "Waiting for the update agent to start…" instead of the last run's status, and drops an error from the API restarting; while an update runs the Dashboard banner says so (version, step) and its button reads **Update running…** instead of **Check now**.

## [0.5.6] - 2026-10-21

v0.5.6 adds a Help section (the guides served inside the web interface, with a link from every page), linked stacks' templates and files (listed, copied, and chosen in the New environment form), a Certificates page with attributes and an Issued column, saving an environment as a draft and duplicating one, a domain member or standalone choice per host group, local accounts bound to chosen VMs, Rotate overdue now, Add host, drive pages with SMART history, and Playwright browser tests. The certificate attributes and linked copies are covered by unit tests only and have not been run against a live CA or between two stacks; the notes say how to try them.

### Added
- **Revoked and expired API tokens** are hidden from the Tokens page unless **Show revoked and expired** is ticked, and are removed after a retention period (Settings → History → *Revoked and expired tokens (days)*, default 30).
- New environment: group names are checked as they are typed (and two names that differ only in case are flagged), and the minimum disk for the OS shows at once instead of on Create.
- The accounts dialog and the account chips show the VM names beside each role.
- Secrets: a rotation past its date by more than an hour is **overdue**: the row is tinted, the Next date shows an "overdue" chip, the section tab counts them and a warning lists them (rotations that restart a service wait for the maintenance window).
- The top bar stays at the top of the window while the page scrolls.
- **Certificates** page for the platform CA (top bar): the certificates you requested and those of your environments (CA administrators, admins and auditors see all), a details dialog with the PEM, **Request** (a CSR, or LABaPe makes the key and shows it once), **Renew…**, and for CA administrators **Revoke…**, the allowed names and lifetimes, and the CA's health and provisioners. Two new roles, `ca_admin` and `ca_requester` (Authentik groups `labape-ca-admins` and `labape-ca-requesters`). Every certificate LABaPe signs, including a deploy's VM certificates and the stack's own, is recorded.
- **Add host** on a deployed environment's page: more VMs in a host group, or a new group that copies an existing one, with optional VM names. It runs the checks of a new environment (names, capacity, quotas, software), updates the environment and starts a redeploy that creates only the new VMs.
- Secrets: **Rotate overdue now** on the overdue warning rotates every overdue secret one at a time, restarting services as needed, outside the maintenance window. It asks first and says plainly which rotations stop services; it stops at the first failure and a banner follows the run, through the restarts.
- **Drive pages with history**: click a drive in Drives and volumes (or the "Drive details" button on a drive's alert, or the link in the dashboard's alert list) for its SMART attributes, layout and charts of pending, reallocated and uncorrectable sectors, temperature and wear over 7 days to a year, with a table of when the numbers moved. SMART is now read every 6 hours (was daily) and on Read now; readings are kept 365 days (Settings → History → Drive history).
- **Certificates** table has an **Issued** column; the Dashboard marks the stack you are connected to (**you are here**, a highlighted border) and no longer dims it.
- **Domain member or standalone** per host group: a **Domain** choice on each non-domain-controller group of the New environment form (shown when the environment has a domain controller). A standalone group's VMs are left out of the domain join.
- **Save as draft** on the New environment form: the environment is kept (status new) without deploying, using no quota or addresses; **Edit draft** and **Deploy** on its page. **Duplicate** starts a new environment from a copy of any environment's host groups.
- **Accounts on chosen VMs:** the environment accounts dialog has **Only these VMs** under a local account's roles; blank keeps today's behaviour (every VM of the roles).
- **Certificate attributes:** a request can ask for code signing, email protection, time stamping, OCSP signing, smart-card logon, client authentication and the key usages Signing and Encryption; the register shows each certificate's **Uses**. Off until a CA administrator ticks **The CA applies extra attributes** after running `container/ca/enable-attributes.sh` once (not yet run against the live CA).
- **Help:** a Help item in the top bar opens the user guides, served by the stack (no file access needed), and every page has a **Help for this page** link to its section.
- **Linked stacks' templates and files:** Files → **Linked stacks** lists what each linked stack offers, with **Copy here**; the New environment form's Template drop-down also offers a linked stack's templates, which are copied here when the environment is deployed.

### Fixed
- The Secrets page no longer warns about overdue secrets that **Rotate overdue now** would skip (an environment that is not deployed, an elevated account not set yet, a store not ready): the warning and the plan use one rule.
- Saving a **published** catalog package that includes a draft item is refused (as publishing it already was); a draft package may still hold drafts.
- A filter drop-down (Jobs, Catalog, Environments, Files, Errors, Syslog and the rest) applies as soon as a choice is made, without pressing **Filter**.
- The host-load bars on the New environment form and the host pages line up when a caption wraps.
- New environment: the **Role** box offers only the roles of the group's OS and follows an OS change; two groups named alike but for case are flagged as group names (not as a clash of VM names); a catalog option already chosen is no longer offered again.
- Environment accounts: switching off the last Linux host of an account also clears its passwordless sudo, and a refusal names the account.
- The API token dialog does not offer destroyed environments, and its limit errors use the boxes' names.

## [0.5.5] - 2026-10-20

Environment records can be deleted once destroyed, a local Linux environment account can have passwordless sudo, a disk below the OS minimum is refused when the environment is created, and the installer no longer depends on the caller's umask or HOME. Also three fixes found in live testing, and the user guides brought up to date: the session log plays only browser recordings and offers every recording, an API console session's text transcript included, for download; Drive Pools no longer offers the small partition ZFS makes on each of its disks as a free drive; running a command as a domain account on a Windows VM now signs in over NTLM (WinRM refused it over Basic); and the 2026-10 features (time zones, Windows sign-on, Preview redeploy, the console role and API, the MCP server and its Claude Desktop bundle, the catalog's Contents picker) are now in the Web Interface and Command Line guides.

### Added
- **Delete** on a destroyed (or never deployed) environment's page: its record, stored secrets, password rotations, snapshot records and grants go, and its name is free again; its jobs and the audit log stay (`DELETE /api/environments/{id}`).
- Environment accounts: **Sudo, no password** for a local account on Linux hosts, so scripted root work (the console API's **run a command**) needs no password. One managed file, `/etc/sudoers.d/90-labape-accounts`, written at the next deploy and removed when no account has it.

### Fixed
- New environment: a disk below the OS's minimum (Windows 11: 64 GB) is refused when the environment is created, instead of failing the deploy's plan.
- Installer: it sets its own umask (022) and, as root, root's own `HOME`, so a caller's `umask 077` or `sudo -E` no longer leaves files the service user can't read or owns; and `git describe` runs as the checkout's owner, so `.git/index` is no longer left owned by root.
- Session log: an API console session's recording is a text transcript, which the player can't open ("can't access property 'size'"). **Play** now shows only for a browser session's recording, and every recording has a **Download** button.
- Console API: **run a command** as an environment's domain account (or the domain admin) on a Windows VM failed with "the specified credentials were rejected": it signed in with WinRM Basic, which takes local accounts only. A domain login now uses NTLM.
- Drive Pools: the drives offered for **Add** no longer include the small empty partition (9) that ZFS makes on every whole disk it uses; a partition is offered only when nothing else on its disk is in use.

## [0.5.4] - 2026-10-19

Console and management access for other AIs and scripts. An API token with the new `console` role can run a command on a VM and open interactive text sessions (a shell, a VM's serial console or, for admin tokens allowed it, a KVM host's shell), within the environments and limits set on the token; everything is audited and the session log shows each use. An MCP server (`labape mcp`, `POST /mcp`, or a Claude Desktop bundle built with `tools/helpers/build_mcpb.py`, which also works with the Microsoft Store version of Claude Desktop) offers the same, plus environment and job tools, by the token's roles. Also: Preview redeploy, a contents picker for catalog packages, every catalog choice for a host group limited to its OS, mixed-case host group names with one role per group, and fixes for sign-in and SSH/RDP sessions on a stack name written with capitals or an alternative name.

### Added
- **Preview redeploy** on an environment's page: a job runs OpenTofu's plan without applying it and lists what a redeploy would do to each VM (reinstalled, created, removed or kept) and why a VM would be reinstalled (its image or template, CPU, memory, disk, network, host, storage or install answers). The command line has the same as `deploy.sh ... --plan-only <file>` (design §56.1).
- **Console access for other AIs and scripts** (design §59, `Reference_Console-API-And-MCP.md`). A new `console` role and, on an API token: the environments it may reach (or all its owner can use), whether it must name an account, an admin-only option for KVM host consoles, and limits (calls per minute, session length, output size). With it: run a command on a VM and get the exit code and output (`POST /api/environments/{id}/vms/{vm}/exec`: SSH on Linux, WinRM PowerShell on Windows); interactive text sessions (`/api/console/sessions`: a shell, a VM's serial console or, for allowed tokens, a KVM host's shell; input, output by long poll or event stream); every call is a session-log row and an audit event, and a text transcript is kept when recording is on (a new `labape-transcripts` volume, purged with the recordings).
- **An MCP server** over the same API, with no new authority: `labape mcp` (stdio) and `POST /mcp` (HTTP), offering only the tools the token's roles allow (consoles, environment and job reads, deploy, plan, refresh, destroy).
- **A Claude Desktop bundle** for it: `python tools/helpers/build_mcpb.py` builds an `.mcpb` that asks for the LABaPe address and the token, needs only Python, and works with the Microsoft Store version of Claude Desktop.
- **Catalog → Packages → New package** has a **Contents** picker for services, applications and other packages (with a Windows/Linux filter) instead of raw JSON.
- A host group's **name may mix upper and lower case** (1-12 letters and digits, unique without case) and a host group has **one role**, a single choice.

### Fixed
- The MCP server's session tools (`session_input`, `session_output`, `close_session`) take the session as `session`: the Claude desktop app's bridge dropped an argument named `session_id`, so every call failed with "missing argument(s): session_id". `session_id` is still accepted.
- A fresh install no longer leaves akadmin's first password in plain text in `tools/authentik-test/.env`: a new installer step, `Stack.AuthentikAdmin`, stores it in the secret store once the stack is up and blanks the line. A password already stored (perhaps rotated) is never replaced (`labape authentik-admin-import --keep-existing`).
- Secrets → Health: a secret that rotates daily (the OIDC client secret) showed "not in use"; it now says **by rotation**. When that rotation is only a reminder (no elevated account chosen), the secret is checked weekly instead of never.
- Signing in on a stack name written with capitals (`LABAPE_ALT_NAMES=OZ.jlm.abq`) failed at Authentik with "redirect_uri_no_match": browsers lowercase the host and Authentik compares redirect addresses exactly. `sync-redirects.sh` now lowercases each name.
- Opening an SSH or RDP session on any stack name other than the main one was refused with "Cross-origin request refused": the write check and the Guacamole tunnel compared the browser's origin with the single public address. Both now accept the public URL's scheme and port on any of the stack's names.
- Every catalog choice for a new host group is limited to the group's OS: packages were offered for any OS, and changing a group's OS kept choices that no longer fit. A package is offered where any of its items fits and skips the others there.

## [0.5.3] - 2026-10-16

Fixes signing in to Windows machines: the Secrets page and the credentials sheet now show the user name to type (with copy buttons) instead of the secret's name, the downloaded .rdp file names the VM, and the browser RDP window no longer comes up blank on a reconnected session.

### Fixed
- An environment's Secrets page has a **Sign in as** column: the user name to type for each account (COMPUTER\Administrator for a Windows member's local account, DOMAIN\user for a domain account), instead of leaving people to type the secret's name (`windows_admin`). The downloaded .rdp file and the credentials sheet name the VM too: a bare `Administrator` on a domain-joined VM is looked up in the client's own domain, so direct RDP failed. Each user name has a copy button, and the environment's credentials sheet shows the Windows local Administrator as `.\Administrator` and each per-VM password with its `COMPUTER\Administrator` user name above it (and masked). The browser session also asks for its size again once connected and fits a reconnected session to the window.

## [0.5.2] - 2026-10-16

Windows sign-on (Kerberos) for people on domain-joined machines, sign-in that stays on the name the browser used, a time zone for every new environment (which also fixes Windows VMs running hours behind real time), deleting a KVM host, an installer prompt for your own Authentik administrator login, elevated-account health checks, and the decision to drop Hyper-V support.

### Changed
- Hyper-V support will be dropped (question 175): LABaPe supports KVM (libvirt) only. The Hyper-V backend is no longer maintained and gets no new features; the documentation says so. Its removal isn't scheduled.

### Added
- Windows sign-on (Kerberos): Authentik's Kerberos source with the AD domain's users and groups lets people on domain-joined Windows machines sign in to LABaPe without a password (design §58). Sign-in now stays on the name the browser used (the stack's address, host name or FQDN) and Authentik's redirect addresses follow the stack's names. The domain side is a manual recipe for now (`tools/helpers/` Kerberos proof).
- A new environment has a **Time zone** (default: your browser's; design §57). Its VMs show that zone and keep a UTC hardware clock; Windows VMs no longer run hours behind real time.
- The Redeploy confirmation and the user guide say what a redeploy keeps and when it reinstalls a VM (its image or template, size, network, host or storage, or its install answers, including the answer files a LABaPe update changes), instead of "existing VMs aren't reinstalled".
- A KVM host can be deleted (its Settings → Delete host): it is hidden everywhere at once, listed under Deleted hosts where an admin can restore it, and removed for good after a retention period (Settings → History, 30 days by default). A host that is the primary file host, runs this stack, has jobs queued or running, or is used by an environment can't be deleted. Nothing changes on the host itself.
- The installer asks for your own Authentik administrator login (user name, email, and a password prompted once before anything runs, never saved) and creates it with the Authentik that comes with LABaPe, as a superuser and a LABaPe administrator, so akadmin isn't the login people use; akadmin stays for LABaPe's own checks and rotation. `tools/authentik-test/create-admin.sh USER EMAIL` does the same on a stack that is already installed. For an unattended install give the password in `LABAPE_AUTHENTIK_ADMIN_PASSWORD`.
- Elevated accounts (Secrets → Add elevated account) are listed on the Secrets page and checked weekly: LABaPe asks Authentik whether the stored token still works. When Authentik refuses it, the stored akadmin password signs in, sets a new key on the token, and the new key is stored.

### Fixed
- The rotations that call the Authentik API (the directory token, the OIDC client secret) failed with "certificate verify failed" when Authentik is served with a platform-CA certificate; they now trust the platform CA like the directory search does.

## [0.5.1] - 2026-10-15

Operations round: KVM host Update and Reboot, every stack container's logs in the stack syslog, container admin pages, Drive Pools (mdadm, ZFS, LVM) with alerts and actions, paged Audit log and User errors, the Authentik administrator's password in the secret store (check, rotate, reveal), and update fixes (installer files no longer block updates; the agent unseals OpenBao after bringing the stack up).

### Added
- The Authentik administrator's (akadmin) password is on the Secrets page (Stack): kept in the secret store, checked by signing in, rotated through the Authentik API with an elevated account (monthly), and shown to admins with **Reveal** (audited). `labape authentik-admin-import` stores an existing one; `deploy.sh` does it for a new stack and grants the rotation account its permission.
- A **Drive Pools** section on a host's page (shown when the host has a Linux RAID array, ZFS pool or LVM volume group): state, size, drives, rebuild and check progress, with confirmed actions (check/scrub, stop, repair, take a drive out, add a drive, ZFS offline/online). A degraded, failed or rebuilding pool raises a Monitoring alert.
- The Stack section of a stack host has an **Admin page** button per container that has a web interface (Mailpit, OpenBao, Authentik, and the syslog collector's Syslog page): a popup says how to sign in, then the page opens in a new tab.
- Every stack container (and the throwaway Authentik) sends its output to the stack's syslog collector through Docker's syslog log driver; Podman installs and installs without the collector log locally instead (the installer's `compose.override.yaml`). `deploy-web.sh` unseals OpenBao after recreating services.
- KVM host Dashboard: **Update** (apt or dnf upgrade) and **Reboot**, each after a confirmation, run as jobs. A reboot waits for the host's running jobs and keeps new ones off it.
- The Audit log and User errors pages are paged like the other lists (rows per page from your profile, previous/next, the total); the API takes `offset` and returns the total (`X-Total-Count` on the audit log, `total` in the errors).

### Fixed
- A web update that recreated OpenBao left it sealed: the API answered 503 to its login, the worker restarted forever, the health check failed and the rollback failed the same way. The update agent now runs `stores.sh unseal` after it brings the stack up (and after a rollback does).
- An install made by `install-labape.py` could never update from the web interface: the update agent called its checkout dirty because of the installer's own `container/compose.override.yaml` (and `.env` backups). Those files are now git-ignored and the agent looks at tracked changes only.

## [0.5.0] - 2026-10-15

The stack now runs its own mail server, Mailpit, with an Admin -> Mail page and forwarding to real inboxes; alerts default to its inbox. The project is licensed AGPL-3.0-only, the Python dependencies are locked with hashes, and the software bill of materials is regenerated on every release. Updates now recreate Caddy when its bind-mounted Caddyfile changed.

### Added
- A stack's monitoring alerts go to a Mailpit inbox (`alerts@<host name>`) until real recipients are set, and Settings → Email and Monitoring link to the Mailpit page.
- Every stack runs its own mail server, Mailpit, in the base install. Settings →
  Email is set to it the first time the stack starts (unless you had set up
  Email yourself), so alerts and job emails are caught and can be read with
  nothing configured. **Admin → Mail** shows it, opens its web page (admins
  only, at `/mail/`), sends a test email, and sets up forwarding to real inboxes
  through an SMTP server you give it, for the addresses and domains you list.
- The Python packages in the image are locked: `container/requirements.txt`
  pins every one (LABaPe's dependencies, Ansible and pywinrm) with hashes,
  for amd64 and arm64, and the image build installs from it, checking the
  hashes. Rebuilds now repeat, and the Debian copies of `requests`,
  `urllib3`, `certifi` and `idna` (old) are replaced by the locked ones.
  `tools/helpers/lock-python.sh` refreshes the lock.
- LABaPe is licensed under the GNU Affero General Public License v3
  (`LICENSE`); the web interface has a footer linking to the source, as the
  license asks of a network service.
- The release script (`tools/helpers/release.sh`) also takes the lab image's inventory, regenerates the software bill of materials for the new version
  and attaches the CycloneDX file to the GitHub release.
- A software bill of materials: `Claude_Docs/Reference_SBOM.md` lists every
  Python and npm package, container image, engine tool, Ansible collection,
  provider and plugin LABaPe uses, with versions, licenses and what each is
  for, and `sbom/labape.cdx.json` is the same in CycloneDX form for scanners.
  `tools/helpers/sbom.py` regenerates both, and a test fails when they're
  out of date.
- VMs read their own secrets: a VM signs in to OpenBao with its platform
  certificate and reads the secrets its owners stored for it, and the
  shared ones whose VM list names it (`sudo labape-secret get NAME` on
  Linux, `Get-LabapeSecret NAME` on Windows). Each shared secret's VM list
  is set on the environment's Secrets panel; other VMs can't read it.

## [0.4.0] - 2026-10-15

LABaPe 0.4.0 spreads environments over several KVM hosts and moves running VMs between them, signs people in across linked stacks, and makes secrets something people and tests can use: every secret is checked and recovered where it can be, Windows VMs get a password of their own per account, environment secrets are on their page and in OpenBao (with its own sign-in), and the browser connects as any of the environment's accounts, RDP, SSH, xrdp or VNC. Environments can have a lab mail server (Mailpit); Catalog → Updates downloads new .NET, Chrome, KeePassXC and PuTTY versions weekly for offline installs; Claude Code is in the catalog; each KVM host keeps its files beside its VMs; and every list pages, filters and exports.

### Fixed
- A changed Caddyfile reaches the running Caddy: the file is bind-mounted, so
  replacing it (git, or `deploy-web.sh`) left the container on the old one.
  The update agent and `deploy-web.sh` now recreate Caddy when they differ.
- The image build retries the Packer plugin installs (a dropped connection
  made Packer crash and the build fail).
- OpenBao's sign-in page offers **OIDC** (your LABaPe account), not only a
  token.
- OpenBao's web UI no longer asks for a client certificate (a smart card
  prompt on Windows), and its tile in Authentik opens OpenBao's sign-in at
  the stack's host name instead of `localhost`.
- Rotating a Windows Administrator password no longer depends on a
  detached change finishing in its first second: a detached process lost
  its access to the account database once WinRM closed the shell that
  started it. The change now runs in the same shell.
- Destroying an environment now also clears its own accounts' passwords
  and any value a rotation was trying, not only its Administrator
  passwords, credentials sheet and inventory.
- Preparing a host that had no NetworkManager (e.g. a Debian cloud image)
  no longer leaves it without DNS servers.
- A template copied to a host that had it once before no longer fails
  with a duplicate-key error.
- KVM and stack hosts never sleep. A desktop install's login screen
  suspended kvm1 15 minutes after boot, stopping its VMs and the web stack.
  The installer's new `Prereq.NoSleep` step and a host's access-account
  setup mask the sleep targets (the installer also sets logind to ignore
  idle, the suspend key and the lid), and a host's page warns when it can
  still sleep.

### Changed
- Drive space alerts: **Free space below (%)** in Settings → Monitoring
  (default 20%), for every host and every filesystem, and a host can set its
  own. It replaces "Disk full at (%)", which only covered stack hosts (KVM
  hosts warned at a fixed 90% full); a saved value isn't carried over.
- `stores/stores.sh setup` makes the stack's OpenBao the default store for
  new environments' secrets when it first connects LABaPe to it (a later
  choice in Settings → Secret stores stays).
- Settings is in sections with a list on the left: Sign-in, Stack, Updates
  and backups, Environments, Files, Secrets, Remote access.
- Releases are cut with `tools/helpers/release.sh`: the CHANGELOG section,
  the version in `app/pyproject.toml` and `web/package*.json` (both had
  stayed at 0.2.0), the docs' "the release after" wording, optionally the
  `.docx` guides, the signed tag and the GitHub release.
- Authentik is served over HTTPS on port 9445 by the stack's Caddy, with
  the web interface's certificate, and LABaPe signs in through it (it used
  plain HTTP on 9000). Existing stacks: see the admin guide.
- The user and admin guides cover everything since v0.2.0: monitoring,
  backups and rebuilding a stack, linked stacks, quotas, leases, snapshots,
  accounts, remote access, the syslog collector, tokens and metrics.

### Added
- New catalog applications: .NET 8 and 10 (runtime, hosting bundle, SDK),
  Google Chrome, KeePassXC, PuTTY and Claude Code. On Windows they install
  from the newest copy Catalog → Updates downloaded (offline), or from
  Chocolatey until there is one; on Linux from the vendors' repositories.
  Claude Code installs through npm for every user and updates itself
  weekly. Catalog applications can also be EXE installers and npm packages.
- Catalog → **Updates**: download sites checked weekly (and on demand);
  new versions land in Files → Installers with the vendor's hash checked,
  and only the newest few of each are kept. Sources can be Microsoft's .NET
  feed, a GitHub release, a fixed link, a page that links the newest
  version, or a Chocolatey package; admins add their own. .NET 8 and 10
  (runtime, hosting bundle, SDK), Chrome, KeePassXC and PuTTY are there to
  start.
- A mail server per environment: the catalog service **Mail server
  (Mailpit)** on a Linux VM catches what the environment's VMs send to it
  (port 25) and shows it in a web UI (port 8025, HTTPS, user `mailpit`, its
  password on the Secrets panel). Nothing leaves unless an admin sets
  Settings → **Lab mail relay**, and then only to the recipients listed.
- Desktop sessions on Linux VMs: a host group can have **xrdp** (a desktop
  over RDP for every account, local or domain) and **VNC** (a desktop of
  its own for each local account), set when creating the environment or on
  its page (then Redeploy). The Secrets panel's **Connect** offers them.
- **Connect as an account**: on the environment's Secrets panel, an
  account's **Connect** opens RDP or SSH in the browser signed in as that
  account (a local account on its VM; a domain account on the member
  servers, the domain controllers for domain admins, and the Linux VMs),
  its password filled in by LABaPe. Linux VMs accept password sign-in for
  accounts (LABaPe's admin user stays key-only) after their next redeploy.
- Each KVM host has a **Files path** on its settings (by default beside its
  VM folder: `/data/VMs/LABaPe` -> `/data/Files`, with `ISOs`, `Installers`
  and `Other`): the copies jobs need are kept there instead of a hidden
  cache, and changing it moves the files.
- The environment's Secrets panel pages like the other lists and has a
  search box and filters (group, VM, store).
- Every host LABaPe sets up gets `smartmontools`, `lm-sensors` (its chips
  detected once, automatically) and `ethtool`: the installer on every
  profile, and a host's access setup for hosts installed before.
- People can use OpenBao itself: its web UI and `bao login -method=oidc`,
  signing in with their LABaPe account (`LABAPE_OPENBAO_PEOPLE=yes`,
  `stores/stores.sh setup`). Owners read their environment's folder and
  change `user/` and `vm/`; admins read every environment's. LABaPe keeps
  the owners in OpenBao in step; the policies come from a fixed template
  that `stores.sh` writes when the update agent asks, so LABaPe can't grant
  itself anything new.
- An environment's secrets on its page: owners and admins see every
  secret of the environment, show or copy any (each audited), and store,
  replace or delete their own, for the whole environment or one VM. In
  OpenBao each environment's secrets sit in a folder of their own,
  `env/<environment>/` (`accounts/` for LABaPe's, `user/` and `vm/<vm>/`
  for the owners'); existing ones move there the next time they're read.
  A new secret joins its environment's store.
- A password of its own per VM: each Windows member server's
  Administrator and `labape-admin2`, and each of the environment's own
  local accounts on each VM, get a unique password, stored per VM. A
  redeploy gives deployed environments theirs; the credentials sheet lists
  them per VM, and rotation and the secret checks work per VM. Domain
  controllers keep the domain's.
- Recovery pairs: environments with Windows hosts get a second admin,
  `labape-admin2` (in the domain and on each member server), whose
  password LABaPe keeps and rotates apart from Administrator's; each of a
  pair sets the other's password again when it's lost, so the domain
  Administrator is now recoverable.
- Secrets in tabs: Stack, KVM hosts (with each host's access account) and
  Environments, whose secrets filter by environment, store, VM, local or
  domain, password or key, and last change. Cleared values (spent job
  tokens, destroyed environments) are hidden unless asked for.
- Secret health: each secret is checked (every quarter of its rotation
  period, at least daily; weekly when LABaPe doesn't rotate it) and shows
  **Recoverable** yes/no. A failed check on a recoverable secret puts a
  working value back (an earlier value, or a new one set with another
  credential); otherwise it raises an alert. **Check now** on Secrets.
- A stack answers on its web name, host name, FQDN and address with one
  certificate from the platform CA carrying all of them as SANs, on the
  web interface and Authentik, renewed daily when due
  (`container/caddy/web-tls.sh`, installer step `Stack.WebTls`).
- A KVM host's Drives and volumes hide loop devices unless **Show loop
  devices** is ticked. Host setup and the installer install lm-sensors
  (temperatures), and a host's page says when it's missing.
- Paged lists (Environments, Jobs, Files, Catalog, Syslog): 50 rows by
  default, each user's own page size kept in their profile. Exports ask
  for this page, rows from-to or all: Environments and Files as CSV, Jobs
  as JSON or CSV. Environments have filters.
- Files: an OS filter on every tab (the OSes that tab's files are for);
  a file's OS is given when it's uploaded or downloaded (required for
  installers), and other files can carry OS targets too. Catalog and
  Networks lists have filters.
- Sign-on between linked stacks (Admin → Linked stacks → Sign-on): an
  admin lets a linked stack's users sign in here with their own accounts,
  per link and per side. They appear as `<user>@<stack>` and keep their
  role groups. Each Authentik trusts the other's platform CA.
- Move a host group to another KVM host while its VMs run (environment
  page → VMs → Move host group): live migration with the disks copied,
  then a deploy records the new host.
- One environment over several KVM hosts: each host group can name its
  own KVM host on the new-environment form. Each host's part runs on that
  host in its own OpenTofu workspace, then Ansible runs once over all the
  VMs. Power, snapshots, VM details and consoles go to each VM's own host.
- A logo (Settings → Branding): PNG, JPEG or WebP, in the top bar, on the
  sign-in page and as the tab icon.
- Best-fit placement: Suggest best host on the new-environment form ranks
  the KVM hosts (memory, CPU, running jobs, templates there) with reasons;
  the API places an environment created without a host on the best one.
  Optionally, every template is copied to every KVM host daily.
- An environment's own accounts: domain users and local users on chosen
  roles' hosts, created at deploy with generated passwords, listed on the
  credentials sheet and rotated weekly (environment page → Accounts).
- Quotas (Admin → Quotas): limits on vCPUs, memory, VM disk and environments
  per user, group or everyone, checked when an environment is created or
  deployed again; users see theirs on the Environments page.
- Environment leases (off until an admin turns them on): reminder emails
  before the end, the VMs shut down at the end, destroyed (or kept) after a
  grace period; owners extend, admins set any end or none.
- VM snapshots: take, revert and delete on the VM page (internal libvirt
  snapshots with memory, BIOS VMs), and optionally a snapshot of every VM
  before a deploy changes an environment (Settings → VM snapshots).

### Fixed
- Destroying an environment whose VMs had snapshots failed: the teardown
  now drops libvirt's snapshot records with the VM.

## [0.3.0] - 2026-10-14

Everything since v0.2.0: the update agent with signed releases and
rollback, secret rotation, OpenBao and Conjur in the stack, the admin area
and VM operations, browser SSH/RDP and consoles, the syslog collector,
remote and ARM stack hosts, monitoring with alerts, full-stack backups with
install from a backup, linked stacks with an overall dashboard and backup
copies, API tokens and Prometheus metrics.

### Added
- Prometheus metrics at `/api/metrics` (hosts, environments, jobs, alerts,
  linked stacks, backup ages), read with an auditor service token.
- API tokens: personal tokens (act as you, never with more than your current
  roles) and admins' service tokens, with an expiry of at most a year, for
  scripts and CI (`Authorization: Bearer`); writes made with a token are
  audited. User menu → API tokens.
- Full backups to linked stacks: each stack sends its newest checked
  archive to every linked stack, which keeps it (still sealed) on its
  primary file host with its own retention; Settings lists what was sent
  and the copies kept for others.
- All stacks on the dashboard: totals across every linked stack (a machine
  two stacks share counted once) and a card per stack that opens its own
  dashboard; stacks that stopped answering show their last data.
- Linked stacks: Admin → Linked stacks links two LABaPe stacks with a
  one-time code (the other stack's CA is checked against it); each reads
  the other's summary every minute (hosts, environments, jobs, alerts),
  keeps the last one when it stops answering, and raises an alert.
- Install from a backup: `install-labape.py --from-backup ARCHIVE
  --backup-key-file KEY` makes a new machine the stack that was backed up
  (same address, CA, secrets, OpenBao, Authentik users, data);
  `deploy/stack-restore.sh` puts a backup back onto an installed stack.
  `--restore-drill` keeps the copy in maintenance mode.
- Full-stack backups: the update agent writes the whole stack (every
  database, OpenBao, the platform CA, configuration and bootstrap secrets)
  into one archive encrypted with a backup key kept apart from it, checks
  it (hashes, test-loads the LABaPe and Authentik databases), daily and on
  demand, listed and downloadable in Settings, watched by monitoring.
- Alert handling: acknowledge an alert, silence its condition for a while
  (with a reason), no alert announcements during maintenance mode (they go
  out when it ends if still open), and an alert when alert emails can't be
  sent, cleared when the mail server works again.

### Changed
- Audit events go to syslog over one kept-open TCP/TLS connection instead
  of one connection per event.

### Removed
- The update agent's file-based rotation of the engine vault password and
  VM key (phase R2): the worker rotates them in the secret store. An install
  that still has them as files is told to run `stores.sh setup` first.
- `tools/secrets-test/` (throwaway OpenBao and Conjur used while building
  the store providers): the stack's own stores replaced it. The store
  live-test scripts now check the stack's stores.

### Changed
- New installs get the web interface's certificate from LABaPe's platform CA
  (installer answer `Tls=labape-ca`, the default), so browsers need to
  trust one root (Admin dashboard → download the root), the same one the
  VMs' certificates chain to. `internal` (Caddy's own CA) and ACME remain.
- Pages use the full width of the browser window (no 1,200 px cap), so
  wide tables and remote sessions get the room.
- The dashboard leaves out disabled KVM hosts.
- Preparing a KVM host copies only the installer and the few examples its
  steps read (jobs bring their own files), and a re-run removes what older,
  fuller copies left in `/opt/labape-kvm` (its state, logs and generated
  configuration stay).
- KVM hosts get `smartmontools` (disk health) from the installer and from
  Set up access.

### Fixed
- The stores' setup could fail on a fresh OpenBao ("cannot write to
  readonly storage"): it now waits for the node to become active after the
  unseal.
- A service the installer left out (e.g. Conjur) could still be started by
  its own compose profile: the override now replaces the profiles.
- Changing the web interface's host name (e.g. from an address to its DNS
  name) works by re-running the installer's steps: the platform CA adds the
  new name, the stack's Authentik updates its redirect URI, and Stack.Setup
  no longer copies engine secrets back onto disk once they're in the store.
- Destroying a VM on a KVM host LABaPe prepared no longer fails on the
  disk cleanup (it needed sudo the service user doesn't have).
- A new install always has a primary file host (the Files page could
  otherwise keep files on the stack host).
- Set up access joins the account to sshd's `AllowGroups` group when there
  is one (Raspberry Pi OS).
- A download from a URL served compressed no longer shows its progress
  against the compressed size.
- Redeploying an environment whose VMs were off (after a host reboot)
  starts them, domain controllers first, instead of waiting 45 minutes for
  DHCP addresses that couldn't come.
- VM guest details: an empty value from the guest agent (a Windows loopback's
  MAC address) no longer swallows the next line.
- The installer's `Storage.Dirs` gives the VM and template folders to the
  service user, so jobs on a freshly installed host can write there.
- Long jobs the worker runs itself (VM power, host install) keep their
  heartbeat, so they're no longer marked failed after two minutes.
- Audit syslog over TLS ends the connection with a TLS close_notify, and
  trusts the platform root as well as the system roots, so a collector with
  a platform certificate (the Syslog collector service) verifies without
  turning verification off. TLS 1.2 is the minimum.

### Added
- Monitoring for the hosts that run a LABaPe stack, and the stacks
  watching each other: a role per host (KVM, stack or both) with matching
  sections, containers, volumes, backups, certificates and database sizes,
  peer stacks probed every minute, and alerts that start and clear on the
  dashboard, to syslog and by email (Settings → Monitoring).
- The web stack runs on ARM (arm64, e.g. a Raspberry Pi 5): the image
  builds there, Conjur is left out (no arm64 image), Debian 12 and an
  existing Docker CE install are handled.
- The web stack can run on a machine that isn't the primary file host:
  the Files page then keeps every file on the primary over SSH (uploads
  and downloads stream there; nothing is staged on the stack host), and
  templates built on other hosts are copied to the primary.
- A primary file host: one KVM host holds every file (ISOs, installers,
  template images); a job on another host gets copies of the ones it needs
  (checked, kept for next time), waiting a configurable time when the
  primary is unreachable. Templates on the primary can be used on every
  host. A host can read the files from a share instead. Applications with
  local installers now work on remote KVM hosts.
- KVM hosts on Rocky and Alma Linux 9 or later (the installer's kvm
  profile, so Prepare works there too): dnf packages, libvirt's modular
  daemons, SELinux labels for the storage folders, Ansible on Python 3.12.
- The installer reuses its saved answers on every run (an update asks only
  new questions; `--fresh` asks again), shows every answer for a yes before
  it starts when anything was asked, and offers each optional service:
  Conjur (OpenBao is always installed), the syslog collector, remote access,
  the update agent and Authentik. Not chosen means parked in
  `container/compose.override.yaml`. With Authentik installed it's the
  sign-in provider; otherwise a throwaway Authentik for the first sign-in
  is the default.
- Preparing a KVM host from the web interface takes its networks from
  Admin → Networks (bridge, NIC and address per network) and attaches them
  to the host afterwards; the host gets no command-line setup unless asked
  (jobs bring their own files), and templates aren't asked.
- A syslog collector in the stack: rsyslog on UDP/TCP 514 and TLS 6514
  (client certificates from the platform CA required by default) with its
  own PostgreSQL, a **Syslog** tab for admins and auditors (filters, paging,
  live view), retention (30 days by default) and forwarding to SIEMs over
  UDP, TCP or TLS with facility and severity filters (Admin → Settings →
  Syslog collector). The audit trail goes there by default on new installs
  and can present LABaPe's client certificate. KVM hosts can send their own
  logs to it over TLS (Prepare does it by default; a switch on the host's
  SSH access section).
- A details page for each VM of an environment: Dashboard (state, size,
  24-hour load), Disks and volumes, NICs and OS from the QEMU guest agent
  (no login), Accounts and Groups read and changed live by the
  environment's owners and admins (SSH on Linux, WinRM on Windows;
  audited, LABaPe's own accounts protected), and a Console section: the
  VM's VNC console (Windows and Linux workstations) and serial console
  (Linux) in the browser through the KVM host's access account, plus a
  copyable virt-viewer command.
- SSH and RDP in the browser through guacd (in the stack, behind LABaPe's own
  tunnel; credentials never reach the browser): RDP to Windows VMs, SSH to
  Linux VMs (owners and admins) and to KVM hosts (admins), plus a .rdp file
  for native clients. Optional session recording, idle timeout, a session
  log, and a new **auditor** role that reads the audit log and the session
  log and plays recordings.
- Windows hosts get Remote Desktop on (Network Level Authentication
  required, firewall rules on) through the new `windows_rdp` role.
- KVM host administration over SSH: a dedicated access account (default
  `localadmin01`, key-only, passwordless sudo) set up once from an admin
  login typed in and never stored; a details page with Dashboard (warnings,
  24-hour trends), Drives and volumes (with SMART), NICs, OS, Accounts,
  Groups and VMs; metrics every 5 minutes kept 7 days; admins manage the
  host's accounts and groups; **Prepare this host** runs the installer's kvm
  profile on a new Debian host as a job and points LABaPe at it.
- VM power: start, shut down (clean, with an optional force off after a
  timeout), restart and force off, for one VM or a whole environment
  (owners and admins). A whole-environment start follows each host group's
  start order (domain controllers first by default), waiting for each
  group's guest agents and an optional delay; shutdowns go in reverse.
- Files: every tab says what its files are for and has filters (name, size,
  SHA-256, description, date added; Templates by name, OS, host). Installers
  list the OSes they target, generic (Any, Windows, Linux), by family or
  exact OS; the catalog and deploy forms refuse an installer on an OS it
  doesn't target. Existing installers get targets from their extension
  (migration 0007).
- The maintainer's release signing key (Ed25519) in `deploy/allowed_signers`,
  so the update agent can accept signed release tags. `install.sh` now also
  replaces a host's comments-only signer list (the placeholder) with the
  repository's.
- **Admin** area: KVM hosts, Networks, Settings, Secrets, Audit log and User
  errors in one place, listed on the left (admins only); old links redirect.
- Jobs page filters (environment, type, state, requested by, dates), kept in
  the URL; environments are shown by name. Users still see only their own
  jobs and those of environments they can access.
- User errors get the audit log's kind of filters (user, where, message,
  source, status, dates) and a JSON export; the audit log gets a date range.
- Catalog → Requests has a **New request** button.
- `container/stores/set-secret.sh NAME`: sets one of the stack's bootstrap
  secrets where the stack reads it (and in the platform store once they've
  moved there). The installer and the test Authentik use it for the OIDC
  client secret.
- **Syslog collector** catalog service (Linux only): rsyslog receiving UDP and
  TCP on 514, TLS on 6514 and mutual TLS on 6515 with the host's platform
  certificate (TLS 1.2/1.3). Remote messages go to `/var/log/remote/`. Existing
  catalogs get it through migration 0006. Reverse DNS lookup of senders is a
  role option, `syslog_collector_dns_lookup`, off by default.
- Catalog services can name a vetted Ansible role (`linux.role`) for
  configuration that packages and units can't express; it runs after the
  platform certificates.

### Changed
- Template refreshes install every available Windows update (all
  categories), not only security, critical and rollup updates.
- An environment's rotated Windows passwords are two secrets,
  `environment/<id>/windows_admin` and `.../domain_admin`, instead of one
  JSON value; existing ones are converted automatically.
- `tools/helpers/ship.sh` merges with `--delete-branch` and prunes.
- Rotating the engine's vault password also gives the command line's vault
  on the same host (`secrets.vault.yml` and `~/.labape-vault-pass`) the
  new password, so both keep working. `deploy/update-agent/install.sh
  --cli-vault FILE|none [--vault-pass-file FILE]` says which vault.
- The credentials sheet lists the domain Administrator in its own
  section, and a domain controller's inventory entry uses
  `domain_admin_password`.
- One job runs per environment at a time.
- A Linux VM's reinstall check uses the SSH key it was created with, so
  rotating the VM key doesn't reinstall running VMs.
- Every action shows a short tooltip, and every action that changes
  something asks first in a dialog with a fuller note (Continue or
  Cancel); the browser's confirm boxes are gone.
- Hosts, Networks, catalog items, files and templates follow the
  Environments pattern: a list with Add at the top right, and each name
  opening the entry's own page, where editing happens. Non-admins see
  Hosts and Networks read-only, limited to what they can use.

### Fixed
- The admin dashboard's Platform CA row showed the last secret store's
  check instead of the CA's.
- Linux VMs cloned from a template resolve their own name: the template's
  `127.0.1.1 template` line in `/etc/hosts` is rewritten to the VM's name at
  every deploy (no reinstall). `sudo` no longer warns "unable to resolve
  host" and `hostname -f` works.
- Firefox installs on Debian (as `firefox-esr`); the deploy of a Debian VM
  with the default software manifest no longer fails. Catalog entries can
  name a package per distribution (`apt: {package: ..., distributions:
  {Debian: ...}}`), and a migration updates the web catalog's seeded entry.
- Seven shell scripts (the update agent's installer and script, the
  rollback script, the platform CA scripts and two libvirt helpers) are
  executable in the repository again; `install.sh` and
  `labape-rollback.sh` failed with "Permission denied" when run directly.

### Added
- Which store holds LABaPe's own secrets is configurable: `LABAPE_PLATFORM_STORE`
  (`openbao`, the default, or `conjur`) in `container/.env`, installer
  answer `PlatformStore`. Re-running `container/stores/stores.sh setup`
  moves the engine and bootstrap secrets and the command line's login to
  the chosen store and deletes the old copies. Conjur gains hosts
  `labape/agent` (owns `labape/host`) and `labape/cli` (read permits).
- The master key, database password and connection strings, CA password
  and OIDC client secret move into OpenBao (`labape-host/bootstrap/`,
  only the update agent's login reads it). The stack reads a memory-only
  copy (`LABAPE_SECRETS_DIR`), refilled at boot by `labape-stores.service`
  before it starts the stack; the agent's rotations write OpenBao too
  (`container/stores/hostsecrets.py push|pull|same`).
- The engine's vault password, vault and VM SSH key (with its previous keys)
  live in OpenBao: `stores.sh` imports them (`labape engine-secrets
  import|status|check`), every job reads them from there, and the worker
  rotates them instead of the update agent. The command line reads them
  with its own read-only login (`~/.config/labape/store.env`,
  `scripts/lib/store_get.py`, `scripts/lib/cli-secrets.sh`) and re-encrypts
  its own vault when the password was rotated.
- OpenBao and Conjur Open Source run in the LABaPe stack (`stores` compose
  profile), set up by the installer's new `Stack.Stores` step
  (`container/stores/stores.sh`, also for existing installs): certificates
  from the platform CA, OpenBao unsealed at boot by a user unit, LABaPe's
  store settings and logins filled in. `labape stores-configure` sets them.
- Dated template versions (`<name>-YYYY.MM`): a monthly refresh of each
  template's newest version, scheduled by the worker, and retention that
  keeps the newest 3 versions by default and deletes older ones once no
  environment or VM uses them (Settings → Templates).
- Delete on a template's page: a `template.delete` job that refuses while
  an environment uses the template or any VM on the host is built on it.
- Windows Server Datacenter as an option (Standard stays the default): the
  Build a template form and `build-template.sh --datacenter`, and
  `windows_datacenter` on a direct-ISO host group. Templates record their
  `sku`; migration `0005` adds the column.
- `requires_gui: true` on a catalog application marks software that needs
  a desktop. Firefox has it, so Windows Server Core hosts skip it instead
  of failing the deploy.
- External secret stores, step 1 (design §25): Settings → Secret stores
  connects OpenBao or HashiCorp Vault (KV v2, AppRole) and CyberArk Conjur
  (host and API key), with Test connection and a check on the admin
  dashboard. Their logins are kept in the built-in store.
- External secret stores, step 2: every stored secret names the store it
  lives in and links the rotation policy that changes it. Secrets → Stored
  secrets lists them and moves them between stores (copied, read back,
  switched, then the old copy deleted); changing a secret's store on its
  page moves it too. Settings → Secret stores sets the default store for
  new environment secrets. Store logins, elevated accounts and job tokens
  stay built-in.
- External secret stores, step 3: LABaPe rotates its own logins to the
  stores every 24 hours (OpenBao/Vault AppRole secret ID, Conjur host API
  key), once the store is set up. A secret can be marked as rotated by its
  external store only when it lives in one.
- The admin guide has the steps for cleaning up outside copies of LABaPe's
  store logins once LABaPe rotates them.
- `labape ca-sign`: signs a certificate request with the platform CA from the
  host's command line, for services on the LABaPe host itself.
- `Claude_Docs/Reference_Secrets-Backend-Requirements.md`: what a new secrets
  backend and its provider must offer.
- User guides: `User_Docs/Web-Interface-Guide.md` (everyone who signs
  in), `User_Docs/Web-Interface-Admin.md` (admins) and
  `User_Docs/Command-Line.md`, linked from the README.
- Secret rotation: the OIDC client secret rotates daily through the Authentik
  API with an elevated Authentik token, is checked at the token endpoint
  (put back if it fails), and takes effect at the next sign-in with no
  restart. Secrets that need an elevated account (this one and the
  directory token) are reminders until one is chosen, instead of failing
  every hour.
- Secret rotation (phase R2): the engine's Ansible vault password and the
  VM bootstrap SSH key rotate daily through the host agent, with no
  restart and no maintenance mode. The new key is added and checked on
  the deployed Linux VMs first, then swapped in for the web stack and the
  command line (`~/.ssh`); the 7 previous keys are kept and still tried.
  New CLI command: `labape push-vm-key`.
- Lab password rotation (phase R4): each deployed environment's Windows
  Administrator and domain Administrator passwords rotate weekly by
  default, changeable or off on the environment's page (DSRM never). The
  change is checked by signing in, all hosts or none; the inventory,
  credentials sheet and later deploys follow.
- Settings → VM accounts: the admin account made on new Linux VMs
  (default `labape`), recorded per environment.
- Secret rotation (phase R3): the master key, the PostgreSQL password and
  the CA password rotate through the host's update agent (weekly, in the
  maintenance window, or with Rotate now), with health checks that
  include a CA signing probe and full rollback on failure.
- Updates from the web interface: Check now offers the newest release,
  a newer pre-release, or a rollback to the previous version, each with
  its notes. A host-side agent (user systemd unit) applies only signed
  tags, with maintenance mode, a database backup, the previous image on
  standby, health checks and automatic rollback.
  `deploy/labape-rollback.sh` goes back further by hand. New CLI commands:
  `labape maintenance`, `backup`, `restore`, `health`.
- Secret rotation (phase R1): a Secrets page listing every internal
  secret with its store, class, interval and status; scheduled rotation
  as jobs with retries and audit; elevated accounts for secrets that
  can't rotate themselves; the built-in store now uses data keys
  (envelope encryption) that rotate daily without a restart; the worker's
  SSH key for remote hosts and the Authentik directory token rotate too.
- Maintenance mode: changes pause (503 with the reason) while reads,
  status and live logs keep working; the worker starts no new jobs and
  pauses scheduled work; banner on every page; turn on now or schedule
  it; a weekly maintenance window with advance notice.
- Database migrations (Alembic): existing databases are stamped at the
  baseline on first start; `labape db-status`; the dashboard shows the
  database revision. A database newer than the code stops startup with
  an explanation instead of failing later.
- Platform CA (step-ca) in the stack: web-interface deploys give every
  VM a certificate (key made on the VM, CSR signed through the API with
  a per-job token, renewed daily by a timer or scheduled task) and the
  LABaPe root in its trust store. The web interface can take its own
  certificate from the CA over ACME (`LABAPE_CADDYFILE=Caddyfile.labape-ca`).
  Root download and CA health on the dashboard.
- Remote KVM hosts over SSH (`qemu+ssh://user@host/system`): jobs run
  on the host with its own toolchain (state through an SSH tunnel), host
  stats and the template library come over SSH, and the host page shows
  the worker's key and a connection check. `labape worker-key`.
- Installer profiles: `install-labape.py --profile full|kvm|web`.
- Files: download a file from a URL as a worker job (resumable, HTTPS
  only unless allowed, link-local addresses refused), and check
  downloads and uploads against a vendor's SHA-256, SHA-1, SHA-512 or
  MD5. Settings > Downloads (allow HTTP, proxy).
- Settings > Branding: rename the app (top bar, browser title, sign-in
  page, emails). The app name links to the dashboard.

## [0.2.0] - 2026-10-11

This is the first tagged release. It covers everything built so far.

### Command line (OpenTofu, Ansible, Packer)
- Environments on libvirt/KVM (recommended) and Hyper-V. Windows Server
  2019/2022/2025, Windows 10/11, Rocky 9, Ubuntu 24.04/26.04 and
  Debian 13 install unattended from an ISO or clone from a template.
- Domain services: AD DS promotion, Windows and Linux domain join,
  directory objects (OUs, groups, users), software from a catalog.
- Base images: Packer builds, promote-to-template and template refresh.
- Network catalog with static pools, DHCP discovery and address refresh.

### Web interface (container stack)
- Authentik (OIDC) sign-in, roles from groups, break-glass access, audit
  log, KVM host registration, deploy and destroy with live job logs.
- Networks and IP address management.
- Files: resumable uploads, ISOs, installers, the template library, and
  build, refresh and promote jobs.
- Catalog of services, applications and packages, with requests and
  YAML import/export.
- Settings: file locations, daily database backups, history retention,
  syslog forwarding of the audit trail, SMTP job emails, and Authentik
  group search.
- **Dashboard** (new landing page): KVM host CPU, RAM, free space and
  disk activity, and environments with each VM's state, CPU, RAM, free
  disk and disk activity, all with 24-hour trends. Admins also see every
  host and environment, sign-in methods, secrets back ends, SMTP and
  syslog health, and the installed version against the latest release.

### Installer
- `deploy/install-labape.py`: a from-scratch install of the KVM host and
  the web stack, step by step, with an answers file.

### Changed
- Every VM created by virt-install gets a qemu-guest-agent channel, and
  Ansible installs the agent: `qemu-guest-agent` on Linux, the virtio-win
  guest tools on Windows. This lets the dashboard show free space inside
  the guest and whether the agent responds.
