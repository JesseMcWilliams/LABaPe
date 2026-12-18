# Troubleshooting log

Detailed, blow-by-blow investigation history for bugs that took real
back-and-forth against live infrastructure to run down — kept for the
record because the ruled-out alternatives are as useful as the fixes.
[README.md](../README.md)'s Known Gaps section links here for anything
beyond a one-line summary.

## M1-M6: archived

The closed M1-M6 history (libvirt and Hyper-V bring-up, the Windows
answer-file rounds, domain services, directory objects, workstations,
templates and Packer) is in [Archive_Testing_Troubleshooting-Log-M1-M6.md](./Archive_Testing_Troubleshooting-Log-M1-M6.md).
References to this log from code comments about those milestones point there.

## M10 phase 10a (web interface)

The container stack (`container/`) ran on the lab host under Docker with
a throwaway Authentik (`tools/authentik-test/`). Verified there:
- **Sign-in:** OIDC sign-in for the three test users, with roles taken
  from their Authentik groups.
- **Permissions:** a viewer is refused when creating an environment, and
  can't see another user's environment or its credentials.
- **Host registration:** a KVM host registered through the API.
- **Jobs:** a Rocky template clone deployed and destroyed through the
  API, with OpenTofu state in PostgreSQL, the live log streamed over SSE,
  and cancel through the API. The deploy got through plan, the network
  check, apply, inventory generation and Ansible's connection to the
  clone. Ansible then failed at `linux_common`'s package step, because of
  the bridged-traffic problem below.
- **Break-glass, live through Caddy:**
  - A one-time credential signed in once, and its reuse was refused.
  - A `--local-only` credential was refused on the public listener, even
    with a spoofed `X-LABaPe-Local` header, and accepted on
    `https://localhost:8443`.

### Installing Docker cut bridged VMs off from the LAN (2026-10-10)

The UI's test clone could ping the KVM host but not the LAN gateway,
and DNS queries to the gateway timed out, so `dnf` couldn't resolve the
Rocky mirrors. lab1's long-lived `linsrv1` has the same problem. This
was first blamed on the router, wrongly.

The cause is Docker, installed on the host the same day. The Docker
daemon loads `br_netfilter`, which sets
`net.bridge.bridge-nf-call-iptables = 1`, so frames crossing a Linux
bridge go through iptables. Docker also sets the FORWARD policy to DROP.
A VM on `br0` reaching the host is INPUT and passes; a VM reaching the
gateway is bridged FORWARD traffic and is dropped.

Fix on any KVM host that also runs Docker, as root: stop filtering
bridged traffic, and load `br_netfilter` at boot so the setting applies
after it (Claude_Docs/Planning_Web-Interface-Design.md §20.6). The
alternative, `iptables -I DOCKER-USER -i br0 -o br0 -j ACCEPT` per bridge,
doesn't survive a reboot without extra tooling. Applied on the lab host
the same day (by hand: it needs root, beyond the automation user's scoped
sudo). lab1's `linsrv1` reached its gateway and resolved names again right
away. `container/README.md` lists it as a host prerequisite.

Separately, `rocky9-packer-2026.10.1`'s `/etc/resolv.conf` still lists
`nameserver 10.0.2.3`, QEMU's user-mode DNS from the Packer build, ahead
of the real server. NetworkManager runs with `dns = none`, so nothing
rewrites the file. That isn't the cause above, but it adds a timeout to
every lookup. `template_finalize` should clear the file.

### Authentik refused every grant for a blueprint-made provider

Authorize failed with `invalid_request` ("The request is otherwise
malformed"). Authentik's log said "Invalid grant_type for provider:
authorization_code". Authentik 2026.8's OAuth2 provider has a
`grant_types` list, and a provider created by a blueprint gets an empty
one, which allows no grant at all. The test blueprint now sets
`grant_types: [authorization_code, refresh_token]`. A provider made in the
Authentik UI doesn't hit this, because the form fills the list in.

### Caddy failed the TLS handshake when reached by IP address

With `LABAPE_HOSTNAME` set to an IP address, `curl https://<ip>/` got
"tlsv1 alert internal error". Clients send no SNI for IP addresses, so
Caddy had no name to pick a certificate by. The fix is the
`default_sni {$LABAPE_HOSTNAME}` global option in `container/caddy/Caddyfile`.

### virt-install couldn't import `gi` inside the image

`virt-install` starts with `#!/usr/bin/env python3`. In the image, the
app's venv comes first on `PATH`, so virt-install ran under the venv's
Python and failed with "No module named 'gi'". The venv is now created
with `--system-site-packages`, so it sees Debian's `python3-gi` and
`python3-libvirt`.

### The vault's SSH key path belongs to the CLI host

`deploy.sh` reads `ansible_ssh_private_key_path` from the vault, and that
names a path under the CLI user's home, which doesn't exist in the
container. `deploy.sh` and `destroy.sh` now honor
`LABAPE_SSH_PRIVATE_KEY_PATH` ahead of the vault. The job runner sets it
to its copy of the key pair from `container/engine-secrets/ssh/`.

### `safe-undefine.sh` needed sudo, which the container doesn't have

The destroy job undefined the VM, then failed with "sudo: command not
found" while removing its disk and seed ISO. On the CLI host,
`sudo -n rm` is needed because the files sit in a root-owned directory.
The job runner is root in its container, so the script now runs plain
`rm` when it's already root.

### A disk smaller than the template broke the clone

A host group asked for `disk_gb = 20` from a template with a 40 GB
virtual size. The clone dropped to a dracut emergency shell ("/dev/mapper/
rlm_template-root does not exist"): the overlay truncated the disk, so the
root LV's tail was missing. `create-from-template.sh` now raises a smaller
request to the template's size and prints a warning.

### Operational: cancelled jobs left zombie processes

Cancelling a job (SIGTERM to its process group) worked, but the killed
tools' children became zombies under the worker. As PID 1, the worker
doesn't reap orphans. The app containers now run an init process:
`init: true` in compose, `RunInit=true` in the Quadlets.

### Operational: syncing a Windows checkout gave CRLF line endings

Copying this Windows working tree to the host with `tar` shipped CRLF
endings from `core.autocrlf`: "env: 'bash\r': No such file". Sync from a
git tree instead. Build a temporary index with `git add -A`, write it
with `git write-tree`, and pipe
`git -c core.autocrlf=false archive <tree>` to the host. This needs no
commit.

The `-c core.autocrlf=false` matters. `git archive` applies
`core.autocrlf` to its output, so without it every text file lacking an
explicit `eol=lf` attribute (`.tf`, `.tpl`, `.yml`) arrived with CRLF
endings. That changed the rendered answer files, and a lab1 plan from
that copy wanted to replace all three VMs. With the flag, the plan
matched the host's own checkout (no infrastructure changes). The phase
10a image built earlier that day came from such a copy; images built
from a Linux checkout aren't affected.

### Operational: scripts committed without the executable bit (2026-10-12)

Seven `.sh` files were committed from the Windows checkout as mode
100644: `container/ca/init.sh`, `container/ca/repass.sh`,
`deploy/labape-rollback.sh`, `deploy/update-agent/install.sh`,
`deploy/update-agent/labape-update.sh` and the two
`tofu/modules/vm/libvirt/scripts/lib/` helpers. On the lab host,
`~/LABaPe-web/deploy/update-agent/install.sh` then failed with
"Permission denied" after a `git reset --hard`; `bash install.sh` worked.
Windows has no executable bit, so git keeps whatever mode the index
already had, and a new file starts as 100644. Fixed with
`git update-index --chmod=+x`. For a new script, run that before the first
commit (or check with `git ls-files -s -- '*.sh'`).

### Secrets test stores bring-up (2026-10-12)

`tools/secrets-test/` was developed on `secretsdev` (VM `secdev1`, Debian 13,
deployed through the web interface so it had a platform certificate).
- **OpenBao 2 has no `file` storage.** The container restarted with "unknown
  storage type file". It uses one-node Raft storage now (`cluster_addr` set).
- **`bao status` exits 2 when sealed.** Under `pipefail`, piping it into the
  "initialized?" check made a sealed, initialized OpenBao look uninitialized,
  and the script tried `operator init` again (refused). It reads the JSON
  output instead, and refuses to initialize while `.env` holds an unseal key.
- **OpenBao stayed down after a reboot.** It exits 0 when the host shuts down,
  and `unless-stopped` didn't restart it; the other containers came back. It
  uses `restart: always`, and the boot unit runs `docker compose up -d`
  before unsealing.
- **`conjurctl policy load` prints created roles' API keys on stderr.** One
  test host key reached a session transcript before the output was
  captured; the next run issued the host a new key through the admin API, and
  the printed one then got 401. The script captures the output now and never
  shows it.
- **The minimal Debian clone had no `curl`**; the script installs `curl`,
  `openssl` and `python3` when missing.
- **A Debian clone's own host name didn't resolve (fixed).** `/etc/hosts`
  still had `127.0.1.1 template` from the Packer build, so `sudo` warned
  "unable to resolve host secdev1" and `hostname -f` failed. cloud-init's
  `update_etc_hosts` only runs with `manage_etc_hosts`, but fixing it in the
  clone seed would change every Linux clone's seed hash and reinstall
  existing VMs on their next deploy (design §24.3). So `site.yml` fixes it
  instead, in a play right after "Wait for connection": an existing
  `127.0.1.1` line becomes `127.0.1.1 <vm>.<domain_name> <vm>` (RHEL-family
  hosts have no such line and are left alone). Existing clones pick it up at
  their next deploy, with no reinstall. Checked on `secdev1`: the line was
  rewritten, `hostname -f` answered `secdev1.labape.test`, `sudo` stopped
  warning, and a second run changed nothing.

### Other setup notes

- **PostgreSQL password file:** PostgreSQL reads its password file as
  uid 70, so `container/setup.sh` makes the files in `container/secrets/`
  0644 inside a 0700 directory.
- **pydantic patterns:** pydantic's Rust regex engine has no look-ahead,
  so the environment name's `test-` exclusion is a validator, not part of
  the pattern.
- **Host-only break-glass:** this can't rely on a loopback client IP,
  because behind the runtime's port publishing a host-local browser
  arrives from the bridge gateway. Caddy's loopback-only listener
  (`127.0.0.1:8443`) adds an `X-LABaPe-Local` header instead, and the
  public listener strips it.

## Networks and IP address management (2026-10-10)

Built per Claude_Docs/Planning_Web-Interface-Design.md §20, and tested on
the new lab VLAN (`br1`, DHCP scope and static pool as in §20.6):

- **lab1 unchanged:** lab1 planned no infrastructure changes under the
  new engine. Its only diff was the same sensitivity marking a plan from
  the host's own `main` shows. It also passed the policy check as the
  legacy one-network catalog.
- **Policy refusal:** a profile whose offset landed inside the DHCP
  scope was refused by `check_ip_policy.py` before anything was created
  ("172.21.48.100 is inside lab-vlan48's DHCP scope").
- **CLI deploy** (`deploy.sh --test`, two Rocky clones):
  - the static one took 172.21.50.8 from the pool (per-network offset 520);
  - the DHCP one's lease (172.21.48.58) was found through the host's ARP
    table;
  - `site.yml` ran clean on both, including EPEL and package installs;
  - destroy left nothing behind.
- **Web UI deploy:**
  - the `lab-vlan48` catalog entry was limited to `labape-deployers` and
    attached to `kvm1` on `br1` as the default;
  - a domain controller on DHCP was refused;
  - the static VM was allocated 172.21.50.1 and the DHCP VM was
    discovered at 172.21.48.120;
  - Ansible was clean, and destroy released the allocation (0 left on
    the network).

## Network follow-ups, lab2 and the installer (2026-10-10)

`lab2` is lab1's replacement on `lab-vlan48`, built through the web UI
from templates: a static DC, plus a DHCP Linux member and a DHCP Windows
member.

### DHCP discovery rejected the Windows VM

`l2win1` was in the host's ARP table, but discovery never accepted it.
The confirmation step required a ping reply, and Windows' firewall drops
ICMP echo. Confirmation is now "probe, then the same MAC must still map
to that address": the probe makes the kernel re-resolve the entry,
whether or not the guest answers it.

Separately, `virsh domifaddr --source arp` sometimes came back empty
while the host's neighbor table had REACHABLE entries for the same MACs.
The table held only 7 entries, so this isn't truncation. Discovery now
reads `/proc/net/arp` directly when it runs on the KVM host (the CLI), and
only goes through libvirt from the worker container, with retries
between looks.

### A cloned Rocky member kept its template's DNS, and the realm join failed

The join role set the NetworkManager connection's DNS to the DC
(`ipv4.ignore-auto-dns`), but `/etc/resolv.conf` still listed the template's
resolvers. cloud-init configures clones with NetworkManager `dns = none`,
so NetworkManager never writes that file. `realm discover` then found no
SRV records ("No such realm found").

The role now checks `/etc/resolv.conf` after the NetworkManager change. If
the file doesn't list exactly the DCs, the role writes it directly; in
that mode neither NetworkManager nor DHCP touches it.

### Ansible Galaxy failures broke image builds

Two builds in a row failed installing the collections:
- one on a corrupted response cache ("Missing expected 'results' in
  ansible-galaxy cache");
- one on a download timeout.

The Dockerfile and the installer now use `--no-cache --timeout 120` and
three attempts. The Dockerfile also installs Ansible and the collections
in a layer before the app is copied in, so app changes no longer
re-download them.

### Debian template clones had no default route and kept the build's DNS

A static clone of `debian13-packer-2026.10` (the installer test VM) came
up with only its connected route and with `nameserver 10.0.2.3`:
- **Default route:** cloud-init's ifupdown (eni) renderer turns the v2
  `routes:` entry into `post-up route add default gw ...`, and Debian 13
  doesn't ship `route` (net-tools), so it failed silently (`|| true`).
- **DNS:** the renderer's `dns-nameservers` lines need the `resolvconf`
  package, which isn't installed either, so the template's
  `/etc/resolv.conf` (written by dhcpcd during the Packer build) stayed.

Fixed for Debian (preseed-family) clones only:
- the network config uses `gateway4`, which renders as ifupdown's own
  `gateway` line;
- static clones write `/etc/resolv.conf` through cloud-init `write_files`.

Rocky and Ubuntu clone seeds render byte-identically to before, checked
with `tofu console` for static and DHCP, so existing clones (`lab2`)
aren't replaced. Earlier Debian clone tests didn't catch this because
they only checked SSH from the host, which is on the same subnet.

### Installer on a fresh VM (2026-10-10)

`deploy/install-labape.py` was run as root on a fresh Debian 13 clone
with nested KVM, a second NIC on `br1`, Podman, and the throwaway
Authentik. Fixes found, all re-run with `--step`/`--resume`:
- **Package check:** dpkg reports a missing package as
  `unknown ok not-installed`, which also *ends with* "installed", so
  `Prereq.Packages` skipped `python3-venv` and `curl`. The check now
  requires the exact status `install ok installed`. `Tools.Ansible` also
  recreates a venv that was made without pip.
- **Compose provider:** `podman-compose` (the Python implementation)
  passed compose.yaml's `${LABAPE_MAX_KVM_HOSTS:-4}` through literally
  in the shared `x-labape` block, so the app wouldn't start. Podman now
  uses the Docker Compose v2 binary as `podman compose`'s provider
  (package `docker-compose` plus `podman.socket`).
- **Leftovers:** containers and a network left by the `podman-compose`
  attempt (`labape_default`, without Compose's labels) blocked the new
  provider and had to be removed by hand. That only matters when
  switching providers.
- **Smoke test temp directory:** `Smoke.Cli`'s temporary directory was
  root's while the check runs as the service user; it's now chowned to
  that user.
- **Authentik with Podman:** `tools/authentik-test/deploy.sh` hard-coded
  `docker compose`. It now honors `$COMPOSE` and falls back to
  `podman compose` when Docker isn't installed.

### Operational: the API and worker raced to create new tables

After an upgrade added tables (`templates`, `user_errors`), the worker
died at startup with `duplicate key value violates unique constraint
"pg_type_typname_nsp_index"`. The API and the worker had both run
`create_all` at the same moment, and both tried to create the same new
table. Docker restarted the worker, so no harm was done. `init_db` now
takes a PostgreSQL advisory lock around `create_all`.

### Firefox didn't install on Debian 13 (found 2026-10-11, fixed 2026-10-12)

While testing batch G (the guest agent), a Debian 13 template clone failed
`linux_common`'s apt install with "No package matching 'firefox' is
available". Debian ships Firefox as `firefox-esr`, while Ubuntu's `firefox`
is a transitional package. `ansible/package_catalog.yml` names one apt
package for every apt distribution, so the default software manifest's
Firefox fails on Debian. Everything else in the run completed. A fix needs
per-distribution names in the catalog (for example `apt: {debian:
firefox-esr, default: firefox}`). The Rocky and Windows hosts in the same
run were clean.

**Fixed (2026-10-12).** A package-manager spec may now be
`{package: <name>, distributions: {<ansible_facts['distribution']>: <name>}}`;
`linux_common` picks the distribution's name and falls back to `package`.
The repository catalog's Firefox uses it (`Debian: firefox-esr`). Web jobs
merge the database catalog over the file, and the web catalog was seeded
from the old entry, so migration `0003_firefox_debian` updates the seeded
Firefox entry (only while it's still as seeded). It blocked the secrets
dev VM (`secretsdev`), whose first deploy failed here before the platform
certificate step; the redeploy installed `firefox-esr` and got its
certificate.

### Remote KVM hosts: libvirt refused the host key; the scripts wanted the .pub (2026-10-11)

Two problems came up while bringing up batch J against the lab host
registered as `qemu+ssh`:

- **Host key.** `virsh --connect qemu+ssh://...` failed with "Host key
  verification failed". libvirt's ssh transport doesn't take the
  worker's `StrictHostKeyChecking=accept-new`; it only reads
  `known_hosts`. On a first contact, virsh ran before any of the worker's
  own ssh calls had recorded the key. `hostio.Host.prime()` now runs
  `ssh ... true` (accept-new) once per host before libvirt calls, with
  HOME set to the job HOME so both use the same `known_hosts`.
- **Key pair.** The first remote deploy stopped at "ssh-key.pub not
  found": `deploy.sh` checks that the VM SSH key has its `.pub` beside
  it. The runner now ships both into `.labape-remote/`.

### Platform CA bring-up (2026-10-11)

- **step-ca image init leaks the password.** The image's
  `DOCKER_STEPCA_INIT_*` first-start init echoes the provisioner password
  into the container log. LABaPe needs that password to sign, so
  `container/ca/init.sh` runs `step ca init` itself, with the Docker
  secret, and logs only the root fingerprint.
- **Port 9443 taken.** The test Authentik publishes HTTPS on 9443, so
  the CA's renewal port defaults to 9444.
- **Caddy kept its own certificate for an IP address.** The global
  `acme_ca` option is ignored for IP identifiers, which Caddy never sends
  to an ACME CA by default. An explicit `tls { issuer acme { dir ...;
  trusted_roots ... } }` in the site block makes it use step-ca (which
  supports IP identifiers).
- **`include_tasks` with `==` in a free-form template.** `include_tasks:
  "{{ 'a.yml' if x == 'y' else 'b.yml' }}"` failed with "Invalid options
  for include_tasks", because the `=` made Ansible parse the string as
  `key=value` options. Use `include_tasks: {file: "{{ ... }}"}`.
- **Redeploying during a job kills it.** `deploy_web.sh` recreates the
  worker, so a deploy job running at the time died and stale-job recovery
  marked it failed. Retrying it was safe (OpenTofu state was intact), but
  don't redeploy the stack while a job is running.

### A syntax error in cli.py crash-looped the stack (2026-10-11)

An edit to `cli.py` made through a shell heredoc turned `
` inside an
f-string into a real newline. pytest passed, because no test imports
`cli.py`. The image built, and the API and worker crash-looped at start,
with the web interface down for about five minutes. `tests/test_imports.py` now imports
every module. Python edits go through files or the Edit tool, never
inline heredocs with escapes (the same trap as earlier in the session).

### Maintenance mode: a cached flag let a job start (2026-10-11)

The first live test of maintenance mode queued a job straight into the
database right after turning maintenance on, and the worker ran it. The
worker read the flag through the same 5-second cache the API uses, so it
still saw "off". The worker now reads the flag fresh before every claim;
the API keeps the cache (the process that changes the flag clears it).

### Authentik: setting a token's key needs add_token on the token (2026-10-11)

Rotating the directory token got 403 from `POST
/api/v3/core/tokens/labape-directory/set_key/`. What didn't work:

- A role with the global `set_token_key` permission (which the API docs
  name) was refused. Authentik checks object permissions on the token, and
  the `set_key` action goes through its generic `ObjectPermissions`, which
  maps POST to `add_token`.
- Granting it through the blueprint failed. An entry-level `permissions:`
  block on the token raised "For global permissions, first argument must be
  in format app_label.codename", and the failed validation stopped the
  **whole** blueprint applying. An earlier attempt with `!KeyOf` also failed
  validation ("failed to find entry ... and a model instance"; `!Find`
  resolves). Token entries also need `user` and `intent` on update.

What worked: `deploy.sh` runs `role.assign_perms([...view_token, add_token,
set_token_key], obj=token)` in `ak shell`, on the directory token only.
The failed rotation in between kept the old token, as designed.

### Secret rotation R3 bring-up (2026-10-11)

- **`step crypto jwe encrypt` has no `--password-file`.** It only prompts.
  `step ca provisioner update --private-key ... --password-file` didn't
  re-encrypt the provisioner key with the new password either; the script's
  own check caught that before the real `ca.json` was touched. The
  provisioner key (a PBES2-HS256+A128KW / A256GCM compact JWE) is now
  re-encrypted by `labape ca-repass` with `cryptography`, cross-checked
  against the step CLI in both directions.
- **Dry runs of `step ca provisioner update` need `defaults.json`**; without
  it the CLI asks for `--ca-url`.
- **A stale data-key cache.** `_data_keys` was keyed by id alone. In the test
  suite (tables recreated, ids reused) a new key with an old id encrypted
  with the stale key, and the value then didn't decrypt. It's now keyed by id
  and wrapped value.
- **Heredoc escapes again.** `b"\x00"` written through a shell heredoc
  became a real NUL byte in `ca.py` ("source code string cannot contain null
  bytes"). It was fixed with a script file. The rule stands: Python edits go
  through files or the Edit tool.

### Secret rotation R2/R4 bring-up (2026-10-12)

- **A Windows password change that "failed" had worked, and the password
  was lost.** The first live rotation of `lab2`'s local Administrator ran
  `win_user` connected as that Administrator over Basic auth. The module
  set the password, then its next request (sent with the old password)
  was rejected, so it reported FAILED. The rotation treated that as
  "nothing changed" and dropped the new value, and `l2win1` then rejected
  the stored password. It was put back through the domain admin over NTLM
  (`net user` showed "Password last set" at the job's time).
  Reference_Credentials.md §9 already warned about exactly this, and it
  wasn't read first. Now the change runs detached (`async`, `poll: 0`) and
  signing in decides; the candidate password is stored before anything
  changes.
- **ansible-core 2.19+ has no built-in `json` stdout callback** (it's in
  `ansible.posix`), so the first VM-key push failed ("Could not load
  'json' callback plugin"). The old key stayed, as designed. `ansible -o`
  (oneline) works but is deprecated for removal in 2.23. Ad-hoc calls now
  go through a generated playbook and parse PLAY RECAP.
- **A comment edit in a clone seed would have replaced every Linux
  clone.** The clone reinstall hash covers the rendered user-data, comments
  included (the Windows one strips comments). The comment was put back;
  all four Linux answer files render byte-identically for `labape`.
- **A rotated VM key reinstalled a Linux clone.** The end-to-end redeploy
  of `lab2` after the rotations succeeded, but OpenTofu replaced
  `l2lin1`'s `null_resource.vm_from_template`: the clone seed (and the ISO
  answer files) carry the public key, and the reinstall trigger hashes
  them. The Windows password had been masked for exactly this reason; the
  key never rotated before R2. Fixed by hashing with the key each VM was
  created with (`terraform_data.creation_ssh_key`, `ignore_changes`).
  `l2lin1` was rebuilt from its template and redeployed cleanly; it was a
  test VM.
- **`tofu init` for the Hyper-V backend fails** in the image: the
  `taliesins/hyperv` provider isn't in the OpenTofu registry. It's not
  related to this change; libvirt validates.

### Syslog collector bring-up (2026-10-12)

Design §27 (Planning_Web-Interface-Design.md). Deployed as environment `syslog1` (Rocky 9, rsyslog 8.2510, SELinux enforcing) and tested with LogaPe's syslog sink from the Windows development machine.

1. **TCP messages arrived 5-20 s late; UDP and TLS were immediate.** A raw probe that kept its TCP connection open showed a 5 s gap between sending and rsyslog's receive time, so the delay was on the collector. The cause was rsyslog's reverse-DNS lookup of each new sender (`imptcp`), which is slow for the development machine's address on this network. Reverse DNS is now a role option, `syslog_collector_dns_lookup`, off by default (`global(net.enableDNS="off")`): the lines already record the sender's address (`from=`), not its name. Afterwards a probe arrived in 31 ms.
2. **rsyslog asks every TLS client for a certificate,** including on the `authMode="anon"` port (6514). On the `x509/certvalid` port (6515), a client without a certificate completes the handshake and is dropped only then ("did not provide a certificate, not permitted to talk to it"). This matters to senders, not to the role: LogaPe now treats a close right after the handshake as a failed send.
3. **Observation, not run down:** twice, a second `sudo -n` in the same SSH command as the `labape` user on `syslog1` failed with "a password is required", while six in a row worked later. If it recurs, look at the VM's sudoers and sssd before blaming the role.

### Audit syslog over TLS: no close_notify, platform certificates not trusted (2026-10-12)

1. **A reset could drop the message.** `notify.send_syslog` closed the raw socket right after sending, without a TLS close. With unread data in its receive buffer (TLS 1.3 session tickets), closing sends a TCP reset, and the collector's pending read then fails ("connection was forcibly closed"; rsyslog: "non-properly terminated"), which can lose the message it had already received. Found while writing the TLS pytest. Fixed: `unwrap()` sends close_notify first.
2. **A platform certificate didn't verify.** The sender trusted only the container's system roots, so a collector with a platform certificate (the Syslog collector service) worked only with verification off. It now also trusts the platform root (`ca.root_pem()`), with TLS 1.2 as the minimum. Live: Settings → Syslog pointed at `syslog1:6514` (TLS, verification on); the settings change and the test message arrived with no TLS errors on the collector.

### KVM host access and Prepare bring-up (2026-10-13)

Design §28.4, live on the throwaway Debian 13 VM `kvmtest1` (nested KVM).

1. **"Refused the password":** LABaPe's VMs allow key sign-in only (`PasswordAuthentication no`). Correct for them, and the error now says it may be the cause. The live script turns password sign-in on for the test only.
2. **The install job never started:** the worker skips jobs on disabled hosts, and a host is prepared before it's enabled. `host.install` now runs regardless.
3. **Jobs marked failed after two minutes:** jobs the worker runs itself didn't update their heartbeat, so `recover_stale` failed the long install ("the worker running this job stopped"). `runner.beat()` now keeps it (and the power job's) alive and reports Cancel.
4. **No metrics on a disabled host:** the collector filtered on `enabled`, which is about deploys. It now watches every host with access.
5. **Installer: missing `secrets.vault.example.yml`, then "Destination not writable":** the image lacked the repo-root example, and `Config.Secrets` runs ansible-vault as the service user, who must own the repository copy. The image now carries the file; the job installs to a stable `/opt/labape-kvm` owned by the service user (a per-job folder also lost the installer's progress and the host's vault between runs).
6. **Installer bug, older than this work:** `Storage.Dirs` created the VM and template folders as root without giving them to the service user, so **Check** reported them not writable on a fresh host. Fixed in the installer; it showed only on a host that didn't have the folders already.

## Redeploy with VMs off (2026-10-13)

1. **lab2's redeploy waited 45 minutes and failed:** "no DHCP address found for l2lin1, l2win1". All three lab2 VMs had been shut off since the host reboot on 2026-10-12 (libvirt autostart isn't set). `tofu apply` only replaced l2lin1's cloud-init seed file, so nothing started the VMs, and DHCP discovery waited for leases that couldn't come. `scripts/deploy.sh` now runs `scripts/lib/start_stopped_vms.py` after the apply: it starts every one of the environment's VMs that is shut off or crashed (domain controllers first) and logs each, before DHCP discovery and Ansible.

## Stack syslog collector (Y1, 2026-10-13)

1. **rsyslog refused `conninfo="host=... dbname=..."`:** "parameter 'conninfo' contains whitespace, which is not permitted" (rsyslog 8.2504). The libpq URI form has no spaces: `conninfo="postgresql:///syslog?host=/run/syslog-db&user=rsyslog_writer"`.
2. **garagepc (Ubuntu 24.04) sent nothing:** "CA certificate could not be accessed ... Permission denied". Ubuntu runs rsyslogd as the `syslog` user and confines it with an enforced AppArmor profile that allows reads only under `/etc/rsyslog.d/`; the certificates were in a root-only `/etc/labape-syslog`. They now go to `/etc/rsyslog.d/labape-tls/` (0750, group `syslog` where it exists; the key 0640). Debian runs rsyslogd as root, so kvm1 had worked.

## Installer services and answer file (Y2a, 2026-10-13)

1. **`Stack.UpdateAgent` failed on a fresh install:** "Permission denied: container/update/agent.json". The folder didn't exist, so Docker created it as root for the API's bind mount on the stack's first start. `container/setup.sh` now makes it as the service user, and the step fixes the owner on installs that already have a root-owned one.
2. **A fresh install's image was stamped `dev`:** `git describe` ran as root on the service user's checkout and git refused it ("dubious ownership"). `repo_version` passes `-c safe.directory=<repo>`.
3. **Noise, not fixed yet:** every audit event sent over TLS makes the collector log "unexpected eof while reading", because the sender opens and closes one TLS connection per event. Nothing is lost. A persistent connection in the sender would remove it (backlog).

## RHEL-family KVM hosts (Y2b, 2026-10-13)

1. **Prepare stopped at "sudo: tar: command not found"** on a minimal Rocky 9 image. Prepare now installs `tar` (dnf or apt) before copying the installer.
2. **Avoided in advance:** `platform.freedesktop_os_release()` is Python 3.10+, and RHEL 9's `python3` is 3.9, so the installer would have failed its OS check there; ansible-core 2.21 also needs Python 3.12+. The installer reads `/etc/os-release` itself, keeps to 3.9 syntax (tested), and builds the Ansible venv with `python3.12` on 9.x.
3. **Lab limit:** registering the Rocky test host hit `LABAPE_MAX_KVM_HOSTS` (4); the disabled `kvmtest1` record (its VM destroyed) was renamed and reused rather than raising the limit.

## Primary file host (Y3a, 2026-10-13)

1. **A deploy on the Rocky host failed after cloning the VM:** `discover_dhcp_ips.py` stopped with "unsupported operand type(s) for |: 'type' and 'NoneType'". Jobs on a remote host run `scripts/` with that host's `python3`, 3.9 on RHEL 9, where `str | None` in a signature needs `from __future__ import annotations`. Added to the two scripts that use it; a test keeps `scripts/` parsing as 3.9 and checks the import.
2. **A new bridge on rkvm1 came up without its port:** NetworkManager had made an automatic "Wired connection 1" on the new NIC, and `nmcli con up <bridge>` doesn't bring the port connection up (autoconnect-slaves is off). The installer's `Net.Bridges` now runs `nmcli con up <bridge>-port` too.

## ARM stack host (Raspberry Pi 5, 2026-10-14)

1. **A destroy on a prepared KVM host failed:** "sudo: a password is required" from `safe-undefine.sh`, which removed the VM's disk with `sudo -n rm`; hosts LABaPe prepares give the service user no sudo rule. The VM folder is the service user's, so a plain `rm` works: tried first now.
2. **Raspberry Pi OS lets only `AllowSSH` members sign in over SSH** (`AllowGroups` in sshd); the user added `localadmin01` by hand. Set up access now joins the first `AllowGroups` group.
3. **The Pi ran Debian 12, not 13, with Docker CE from Docker's repository:** Debian's `docker.io` would have conflicted (an existing `docker compose` is now used as is), and ansible-core 2.21 needs Python 3.12 (2.19 is installed on 3.11).
4. **Uploads on the Pi's stack stayed on the Pi:** no primary file host existed (a fresh database starts at the latest schema, and bootstrap registered garagepc directly), so the Files page used local paths. The worker and bootstrap now make sure there's one.
5. **Firefox: `SSL_ERROR_INTERNAL_ERROR_ALERT` on the Pi's site:** the browser opened it by DNS name (`director.jlm.abq`) and sent that name; Caddy had a certificate only for the address it was installed with, so it answered with an internal_error alert (reproduced with `openssl s_client -servername`). The Pi now uses the name; the procedure is in deploy/README.md.
6. **After the name change, Authentik refused the redirect URI (400):** the blueprint creates the LABaPe provider with `state: created` (so a rotated client secret isn't reset), which also means a new `LABAPE_HOSTNAME` never reaches its redirect URI; and `deploy.sh` only wrote `LABAPE_HOSTNAME` into its `.env` the first time. It now updates both.

## Stack monitoring (M1, 2026-10-14)

1. **Conjur crash-looping on the Pi although the installer had parked it:** Compose *merges* a service's `profiles` with the override's, so `labape-conjur` had both `stores` and `off`, and the `stores` profile (COMPOSE_PROFILES in `.env`) started it on the next `compose up`; its amd64 image restarted forever on arm64. The installer's override now writes `profiles: !override ["off"]`; the stale containers were removed.
2. **First alerts were mostly noise:** exited containers that aren't LABaPe's (other projects on the same Docker) and "certificate expires within 7 days" for the 24-hour web certificates Caddy renews by itself. Only LABaPe's compose projects count now, and certificates alert below a quarter of their lifetime (or 7 days, whichever is less).

## Alert handling (M2, 2026-10-14)

1. **The kept-open syslog connection reconnected on every event over TLS (fine over TCP):** `SSLContext.wrap_socket(raw)` *detaches* `raw` (its file descriptor moves to the TLS socket), so the liveness check's `select([raw], ...)` raised and every check said "closed". Select on, and close, the TLS socket; `raw.close()` is then a no-op. The unit test only used plain TCP, so a TLS variant with a throwaway certificate was added.

## Full-stack backup (B1, 2026-10-14)

1. **The archive check said "empty file" and every file was missing:** `cmd | python3 - args <<'PY'` gives Python the here-document as its program *on stdin*, so the piped archive never reached it (and the unsealer died with a broken pipe). The checker is written to a file in the work folder and run as `python3 check.py`.
2. **`mkdir /data/backups`: permission denied:** the data root is root's and the service user has no passwordless sudo. It is in the `docker` group, so the script makes the folder in a root container with the parent mounted and chowns it to the service user.
3. **On the Pi (installed with `sudo install-labape.py`) the backup stopped at Authentik's `.env`, and Authentik's database was silently left out:** the installer writes that `.env` and its saved answers as root, 0600, so `cp` failed, and `docker compose ps` in Authentik's folder can't interpolate its compose file without the `.env`, so the "is it running" test was false. The script now reads files it can't read through a root container, finds Authentik's PostgreSQL by its compose labels, and a part that's set up but missing (Authentik with no running database) fails the archive's check instead of passing quietly.

## Install from a backup (B2, 2026-10-14)

1. **A restore drill's install stopped at Stack.Up (no /api/health for 3 minutes):** Caddy gets the web certificate from the platform CA over ACME, and the CA checks the http-01 challenge by resolving the web address, which DNS still sends to the real Pi; containers don't read the VM's `/etc/hosts`. A drill (`--restore-drill`) now adds `extra_hosts: [<web address>:host-gateway]` to the CA in the installer's `compose.override.yaml`. A real restore doesn't need it: DNS points at the new machine.
2. **Stack.Stores failed on a fresh OpenBao with HTTP 500, "cannot write to readonly storage":** with raft storage the node needs a moment after the unseal to become active, and `stores.sh` enabled the first mount straight away (the Pi's install was lucky). `unseal()` now waits until `sys/health` answers 200 (active), up to 2 minutes.

## VM snapshots (V1, 2026-10-14)

1. **The snapshot list stayed empty in the web interface ("the VM isn't on its KVM host"):** the API container has no libvirt socket and no SSH key to the hosts; only the worker does. The worker now reads the list back after every snapshot job (and on Refresh) into `vm_snapshots`, and the API serves that.
2. **`virsh snapshot-dumpxml … --no-domain`: "doesn't support option --no-domain"** (libvirt 11.3): dropped; the full XML parses the same, reading only the snapshot's own top-level elements.
3. **Destroying an environment with snapshots failed: "cannot delete inactive domain with 2 snapshots".** `safe_undefine` adds `--snapshots-metadata`.


## Hosts never sleep and one environment over two hosts (P1b, 2026-10-14)

1. **kvm1 stopped answering 15 minutes after a reboot:** Debian 13 with GNOME; the GDM login screen suspends the machine after 15 idle minutes on AC power, VMs and the web stack with it (`sleep.target` active 07:25-08:14). Nothing masked the sleep targets. The installer's `Prereq.NoSleep` and the access-account setup now mask them, and the host page warns while one can still be reached (PR #98). A `systemd-inhibit` as the service user is refused by polkit ("Interactive authentication required"), so only root can fix it.
2. **Prepare on a Debian cloud image (the nested host `nkvm1`) failed at Tools.Ansible, "No matching distribution found for ansible-core":** installing `network-manager` left `/etc/resolv.conf` as "# Generated by NetworkManager" with no nameserver; the management NIC is ifupdown/cloud-init's and NetworkManager doesn't manage it. `Prereq.Packages` now writes `/etc/NetworkManager/conf.d/90-labape-dns.conf` (`dns=none`) before installing NetworkManager on a host that had none, and puts the old `resolv.conf` back if it lost its nameservers.
3. **A spread deploy's second part failed, "duplicate key value violates unique constraint templates_kvm_host_id_name_key":** the reused host record still had template rows (not present) from before; `filedist.ensure_template` only looked for present rows and inserted another. It now reuses the host's row.
4. **The second part then failed with "Cannot get interface MTU on 'br1'":** the reused host record still carried `lab-vlan48` on `br1` (the old host's bridge); Prepare with typed-in networks doesn't change a host's network attachments. Fixed on the record (`hosts.py attach 2 lab-vlan48 br-lab`); a reused record needs its attachments checked.

## Sign-on between linked stacks (F1, 2026-10-14)

1. **The linked stack's Authentik answered the source's authorize with "The request is otherwise malformed"** (its log: "Invalid grant_type for provider: authorization_code"): Authentik 2026.8 providers carry `grant_types`, and one made in code starts with none. `sso.py` copies the LABaPe provider's (`authorization_code`, `refresh_token`).
2. **On the Pi, the agent couldn't run Authentik's compose ("open tools/authentik-test/.env: permission denied")**, and its full-stack backup had failed for the same reason: the installer ran `deploy.sh` as root, which left `.env` root-owned 0600, while the agent runs as the service user. `deploy.sh` now hands `.env` and `trust/` to the checkout's owner when run as root; existing stacks: `chown` it once (admin guide §9).
3. **A test sign-in through the source left a user without its source connection, and the next try failed with a duplicate user name:** the flow executor answers 302 to itself after each stage that needs no input, and the test helper took the first 302 for the end of the flow, leaving before the stage that records the connection. `live/linked_login.py` follows the executor's own redirects. (A browser does this itself.)
4. **kvm1's agent ran an old `sso.py`:** the agent runs the scripts from the stack's checkout, which `deploy-web.sh` had filled before the fix; the provider it made had no grant types. Re-deploying the tree and turning sign-on off and on again on the other side remade it.

## Secret health (S1, 2026-10-14)

1. **Recovering the worker's key on the nested host failed: the access account's SSH was dropped right after the check ("kex_exchange_identification: Connection reset", sshd: "drop connection ... penalty: failed authentication").** OpenSSH 10 (Debian 13) has per-source penalties: a refused key login makes sshd drop every connection from that address for a while, the access account's too, since both come from the stack's address. The check now treats a dropped connection as "can't tell yet" and tries once more after 20 s; recovery uses the hosts the check found refusing (no new probes) and retries the access account's connection after a pause.

## Recovery pairs (A1, 2026-10-14)

1. **The domain's labape-admin2 was created and its password set, but WinRM refused `LAB\labape-admin2`:** the inventory signs in with WinRM Basic authentication, which takes no `DOMAIN\user` form. On a domain controller the plain name is the domain account (as `Administrator` is), and the domain's second admin only signs in on DCs, so it uses the plain name.
2. **A deploy took the lab's worker down for about ten minutes:** a docstring containing a backslash followed by `u` (from `DOMAIN\user`) is an invalid escape in Python source, and the worker crash-looped on import; deploy-web.sh's health check only asks the API, which doesn't import that module at start. Run the tests (at least `ast.parse`) before deploying.

## A password of its own per VM (A2, 2026-10-14)

1. **The tasks after the Administrator change were skipped:** the change sat in a block whose `when` included `labape_admin_password != ansible_password`. A block's `when` is checked again before each of its tasks, and the `set_fact` of `ansible_password` inside it made the condition false for the rest. The decision is now a fact set once, at the start (`playbooks/tasks/labape_admin_password.yml`).
2. **The detached (async) Administrator change failed on l2win1 in every deploy, so the next sign-in with the new password was refused:** the VM's `%USERPROFILE%\.ansible_async` results showed `win_user` failing with `retrieving member "Create": Unknown error (0x80005000)` (it couldn't find Administrator, so it tried to create it), then `Set-LocalUser` with `CouldNotAutoloadMatchingModule`, then ADSI `SetPassword` with 0x80005000 again, although `COMPUTERNAME` and `PSModulePath` were set. The Security log (4724) confirmed that no reset happened. `win_powershell` had reported the `Set-LocalUser` run as changed, not failed: a non-terminating error doesn't fail it without `error_action: stop`. Reproduced outside a deploy with a throwaway account: a detached process that touches the account database a few seconds after it starts fails once the WinRM shell that started it has closed. A read at the very start still works, which is why rotation's detached `win_user` had got through before (it binds in its first second). Changing the password in the same shell works: the VM takes it at once, and only the task's reply is refused (a task failure, not unreachable). The deploy (`playbooks/tasks/labape_admin_password.yml`) and rotation (`vmaccess._set_password`) now do that, ignore the reply, and let the sign-in with the new password decide. If it never works, the deploy goes back to the old password and fails with the change's own error. `tools/helpers/live/win_probe.sh` shows which stored password a VM takes and its recent async results.

## People in OpenBao (V1b, 2026-10-14)

1. **After `LABAPE_OPENBAO_BIND=172.21.20.11`, `stores.sh setup` stopped with "OpenBao isn't answering on https://127.0.0.1:8200", and OpenBao, just recreated, stayed sealed for about two minutes:** publishing the port on one host address replaces the loopback publish, which `stores.sh`, the update agent and the command line use. Bound to `0.0.0.0` instead; `stores.sh` now refuses any other single address for `LABAPE_OPENBAO_BIND` and `LABAPE_STORES_BIND`.
2. **LABaPe's policy allowed `"policies" = ["labape-env-*"]` on groups, yet OpenBao denied every group update that carried `policies`; as a string (`"labape-env-x"`) it passed, and so did `"labape-env-x,labape-agent"`:** OpenBao compares an `allowed_parameters` glob only with a string value, never with each item of a list, and a comma-separated string counts as one string. So the glob can't keep LABaPe to its own policies. The policies and their attachment moved to `stores.sh people-policies` (root token, fixed template, run by the update agent); LABaPe's policy has no policy rights at all.
3. **OpenBao refused the OIDC sign-in: "id token issued by a different provider, expected .../application/o/labape/ got .../application/o/labape-openbao/":** Authentik gives each application its own issuer. `stores.sh` now points OpenBao's discovery at the `labape-openbao` application's issuer.
4. **Opening OpenBao's UI asked the user for a smart card:** OpenBao's TLS listener requests a client certificate by default (optional, not required), and Windows browsers then offer the certificates they have, smart cards included. `tls_disable_client_certs = true` on the listener; V2's certificate sign-in for VMs will need a listener of its own.
5. **The "LABaPe: OpenBao" tile in Authentik went to `https://localhost:8200`:** with no launch URL, Authentik uses the first redirect URI, and the list started with `localhost`. `sso.py client_add` now sets the application's launch URL (OpenBao's OIDC sign-in at `LABAPE_HOSTNAME`), and the redirects list `LABAPE_HOSTNAME` first.
6. **OpenBao's sign-in page asked for a namespace and a token, with no OIDC choice:** the UI lists only auth mounts tuned `listing_visibility = "unauth"`; otherwise it shows Token (and an "Other" list) and `?with=oidc/` selects nothing. `stores.sh` now tunes `auth/oidc` that way. The Namespace field stays; leave it empty.

## Access as an account (E2, E3, 2026-10-14)

1. **SSH as domain user `jesse` to `l2lin1` failed ("Failed password for invalid user jesse"):** LABaPe sent the bare name. sssd uses fully qualified names (`jesse@labape.test`), and the domain's name isn't on each host in the stored inventory but in its `all: vars:` (`domain_name`, `netbios_name`). `remote._as_account` now reads them there.
2. **RDP to a Linux VM through xrdp as a domain account: authentication succeeded, then "pam_sss(xrdp-sesman:account): Access denied ... Permission denied", while SSH worked:** sssd's AD access control (GPO) maps known PAM services to logon rights (sshd is remote interactive) and denies the ones it doesn't know. `linux_remote_desktop` adds `ad_gpo_map_remote_interactive = +xrdp-sesman` on domain-joined VMs and restarts sssd.

## The mail server (M1, 2026-10-14)

1. **Mailpit's release didn't download on a lab VM ("Request failed: <urlopen error timed out>"):** from the lab, GitHub's `releases/latest/download` redirect alone took 5.5 s and the whole download about 11 s, over `unarchive`'s 10-second fetch timeout. The role downloads with `get_url` (`timeout: 120`, three tries), then unpacks the local file.
2. **Then "Unable to find required 'gtar' or 'tar' binary":** the minimal Rocky image has no `tar`. The role installs it first.

## VMs reading their secrets (V2, 2026-10-15)

1. **The Windows helper didn't install ("Destination directory ... LabapeSecret ... does not exist"):** `win_copy` to a file path doesn't create its folder. The role creates `C:\Program Files\WindowsPowerShell\Modules\LabapeSecret` first.
2. **`sudo labape-secret get ...` said "command not found" on Rocky:** sudo's `secure_path` there is `/sbin:/bin:/usr/sbin:/usr/bin`, without `/usr/local/bin`. The role links `/usr/bin/labape-secret` to it.

## Updating a Pi install (2026-10-15)

2. **v0.3.0 -> v0.5.0 failed its health checks and the rollback failed too (worker restarting, API answering 503 to the OpenBao login):** the new compose file recreated `labape-openbao`, and a recreated OpenBao is sealed. Only `stores.sh unseal` (the boot unit) unseals it, and the update agent never ran it. The database restore had worked (0028 -> 0021). Recovered by hand with `sudo -u labape sh -c 'cd /opt/LABaPe/container/stores && ./stores.sh unseal'` and `labape maintenance off`. The agent's `up()` now unseals; the rollback uses the same `up()`. OZ didn't show it because its OpenBao wasn't recreated by that update. A checkout's agent is a copy (`~/.local/libexec/labape-update.sh`): it needs reinstalling (`deploy/update-agent/install.sh`) before the update that fixes it.

1. **Update failed at "checking": "the checkout at /opt/LABaPe has local changes":** `git status --porcelain` listed the installer's untracked `container/compose.override.yaml` (and a `.env.bak-*`). OZ never showed it because its stack has no override file. The files are git-ignored now and the agent uses `--untracked-files=no`; a checkout that predates this needs the two names in `.git/info/exclude` once.

3. **A rollback from v0.8.0 to v0.7.0 failed at the restore and left the Pi stopped in maintenance (2026-11-12):** `pg_restore --clean` drops only what the dump holds, so `host_containers` and `container_samples` (added by 0039-0045, absent from the dump) blocked `DROP CONSTRAINT kvm_hosts_pkey`. `--single-transaction` rolled the restore back, so the database stayed at 0045; the agent had already stopped the API and worker and checked out v0.7.0. Recovered by hand by checking out v0.8.0 and `compose up -d`. `restore_database` now pipes `pg_restore -f -` into `psql --single-transaction` after `DROP SCHEMA public CASCADE`; the rollback button asks first. Separately `container/caddy/web-tls.sh` had lost its executable bit on the Pi (mode 644), so `labape-web-tls.service` failed nightly with 203/EXEC.

## The stack's mail server (2026-10-15)

1. **The API couldn't write Mailpit's options ("/var/lib/labape-mailpit: no such file") although the volume was listed in the compose file:** `labape-api` and `labape-worker` each define their own `volumes:` list, which replaces the shared one from the YAML anchor (a merge doesn't merge lists). The mount is on `labape-api` itself.
2. **A new Caddy route did nothing: signed out, `/mail/` answered 200 with LABaPe's web page instead of 401:** the Caddyfile is a bind-mounted single file. `tar` (deploy-web) and `git` (the update agent) replace a file with a new one, so the container kept the old inode: its copy didn't have the route, and `caddy reload` re-reads that same old copy. `up -d` doesn't recreate a container whose own configuration didn't change. Both now compare the file the container sees with the repository's and recreate Caddy when they differ.
3. **Settings → Email wasn't pointed at Mailpit on a stack where nobody had set it up:** the first rule was "no saved row". A stack can have a saved row of defaults (something else saved the settings page), so "never set up" now means off with no server named.

## Kerberos sign-on proof (2026-10-16)

1. **Kerberos refused every ticket ("Clock skew too great") although the keytab and SPN were right:** libvirt gives Windows guests a `localtime` clock (the host's, Pacific) while the answer files set the guests' time zone to UTC, so every Windows VM runs 7 hours behind real time. Windows-to-Windows sign-in agrees with itself, so nothing showed until Authentik (a Linux container with the right UTC) checked a ticket. Open: fix it in the VM module (`virt-install --clock offset=utc`, so the zone UTC is right) or by setting the guests' zone. For the proof `l2dc1` and `l2win1` got `Set-TimeZone Pacific` and a `Set-Date` to the real time (`tools/helpers/live/krb_fix_clock.ps1`).
2. **`ktpass -setupn` rewrites the service account's UPN to the SPN** and every later run keeps it, so the keytab's key and AD's key can differ in salt ("found in keytab but cannot decrypt ticket"). Run `ktpass` with `-mapOp set` and no `-setupn`, and reset the account's UPN to `<name>@<domain>` first (`krb_dc_setup.ps1`). `ktpass` writes its success line to stderr, so a script with `$ErrorActionPreference = 'Stop'` dies on it: relax it around the call.
3. **Testing a sign-in as an AD user over WinRM:** `Start-Process -Credential` fails with 0xC0000142 (no desktop); a scheduled task registered with the user's name and password and started at once works and gets a real Kerberos logon (`krb_negotiate.py`).

## Signing in to a domain member's local account (2026-10-16)

1. **Direct RDP to `l2win1` failed and the log (Security 4625) showed the attempts as `TARA\windows_admin`, `TARA\domain_admin`, `TARA\administrator`:** the Secrets page listed only the secret names, so the secret's name (`windows_admin`) was typed as the user name, and a bare `Administrator` is completed with the client's own domain (`TARA`) instead of the VM. The user name to type is `COMPUTER\Administrator` (or `.\Administrator`); on a domain controller the local Administrator is the domain's, so `DOMAIN\Administrator`. The page now shows it (**Sign in as**), the .rdp file and the credentials sheet say it. The browser path was never affected: guacd sends the user and an empty domain and Windows resolved it to the local account (4624 type 10 as `L2WIN1\Administrator`).
2. **Browser RDP to `l2win1` showed a blank window although it signed in:** the session reconnected to the account's existing disconnected session (`Session reconnection succeeded`, session 2, explorer running) and guacd streamed pictures (about 80 KB in 12 s), so the protocol side was not blank. Not reproduced without a browser. The page now asks for its size again once connected (so Windows repaints) and scales a reconnected session that is bigger than the window; if it still happens, turn on session recording (Settings → Remote) and note the browser's console messages.

## Follow-ups from the 2026-10-16 handoff (2026-10-17)

1. **OZ's OIDC client secret showed Health "not in use" although sign-in is through OIDC:** it rotates every 24 h, and a secret rotating daily gets no scheduled check (question 161: its rotation proves it), which `due()` records as `none`; the Secrets page then labelled every `none` "not in use". The chip now says **by rotation** when `check_every_hours` is null and keeps "not in use" for a check that found nothing to check. The same rule hid a gap: a rotation that needs an elevated account none is chosen for is only a reminder, yet it still counted as "rotates daily", so on a stack without one (Director) the OIDC client secret was never rotated *and* never checked. `check_interval` now treats such a reminder as not rotated by LABaPe: checked weekly.
2. **akadmin's first password stayed in `tools/authentik-test/.env` after a fresh install:** `deploy.sh` stores it, but the installer runs it in `Stack.Auth`, before `Stack.Up`. New step `Stack.AuthentikAdmin` after `Stack.Up` (design §54.3); `--keep-existing` stops it from overwriting a rotated password.
3. **Browser click-through without the lab:** the Admin page popups (Stack section), Drive Pools (mdadm and a resilvering ZFS pool; Check and Take out confirmed through their dialogs), the Update and Reboot dialogs and the Deleted hosts list (Restore through its confirmation) were driven in Chromium against the real API on SQLite with seeded hosts and SSH replaced by a stub: no page errors, every dialog opened, the right commands were sent. On SQLite a deleted host's "Deleted" time shows 7 h off in a non-UTC browser (SQLite drops the timezone of `deleted_at`); PostgreSQL keeps it, so the stack is not affected.

**Sign-in on `oz.jlm.abq` failed with Authentik's "redirect_uri_no_match" (400), while the IP address worked (2026-10-17):** `LABAPE_ALT_NAMES` held `OZ.jlm.abq`, and `sync-redirects.sh` registered `https://OZ.jlm.abq/api/auth/oidc/callback` as typed. Browsers lowercase the host, and Authentik matches redirect URIs strictly, so the lowercase address the app sends never matched. `sync-redirects.sh` now lowercases each name; re-ran it on the lab stack and the authorize request on `oz.jlm.abq` reaches the sign-in flow.

**Opening an SSH/RDP session on `oz.jlm.abq` gave "Cross-origin request refused" (2026-10-17):** the same-origin check on writes (`main.py`) and the Guacamole tunnel's origin check (`api/remote.py`) compared the browser's Origin with the one `public_url` origin, so a page served on any other name of the stack (`LABAPE_ALT_NAMES`) was refused even though sign-in worked there. Both now also accept the public URL's scheme and port on any of the stack's names (`oidc.is_own_origin`); other hosts, schemes and ports are still refused. Deployed to the lab stack; the write check was confirmed with curl (oz.jlm.abq and the IP 200, a foreign origin 403).

**The MCP session tools failed with "missing argument(s): session_id" from Claude Cowork (2026-10-19):** `open_session` worked and `get_job` passed its `job_id`, but every `session_input` / `session_output` / `close_session` call arrived without `session_id`: the Claude desktop app's local-MCP bridge drops an argument by that name. The tools now take `session` (and still accept `session_id`). The stdio server runs from the Windows checkout, so restart the desktop app to load a change.

**Drive Pools offered a ZFS disk's partition 9 as a free drive (2026-10-19):** live test on `nkvm1` (test disks `nkvm1-pooltest1-7.qcow2`, pools `md100`, `pooltest`, `pooltestvg`). ZFS on a whole disk makes a data partition (1, `zfs_member`) and an empty 8 MB partition 9; `unused_disks` checked each partition on its own, so `/dev/vdd9` and the like were offered for Add. A partition is now free only when nothing else on its disk is in use. Every pool action worked otherwise.

**Playing an API console session's recording failed with "can't access property 'size', A is undefined" (2026-10-19):** the session log showed **Play** for every session with a recording, and the player (Guacamole's `SessionRecording`) was handed the text transcript an API console session writes (design §59.3). The list now says which kind each recording is (`recording_kind`: `video` or `text`); **Play** is offered for `video` only and **Download** for both.

**`run_command` as a domain account was refused by WinRM (2026-10-19):** on `lab2`, `account/jesse` and `domain_admin` got "the specified credentials were rejected by the server" on `l2dc1` and `l2win1`, while the VM's local `windows_admin` worked and `account/jesse` signed in to `l2lin1` over SSH. The Security log on `l2win1` (event 4625) showed the user name `LABAPE\Administrator` with the domain `L2WIN1`: `vmexec._run_windows` used the inventory's `ansible_winrm_transport`, which is `basic` (generate-inventory.py), and WinRM's Basic authentication takes local accounts only. A login with a domain (`DOMAIN\user` or `user@domain`) now uses NTLM.

## Manual checks of v0.5.5, first run (2026-10-20)

Checks 1-5 of [Testing_Manual-Checks-v0.5.5.md](Testing_Manual-Checks-v0.5.5.md) were run in a browser; what the tester found, and what was done.

| Check | Finding | Cause and result |
|---|---|---|
| 1 | Revoked tokens stay on the Tokens list for ever. | They were never hidden or removed. The list now hides revoked and expired tokens unless **Show revoked and expired** is ticked, and the daily history purge removes them after Settings → History → *Revoked and expired tokens (days)* (default 30). |
| 2 | **Save as Published** on a published package accepted a draft item. | Only changing the status checked the members. Saving a published package now checks them too ("Publish application X first..."); a draft package may still hold drafts. |
| 3 (3.5) | The group-name check was not applied while typing. | The form checked only when **Create** was pressed. The form now checks edited fields as they are typed, and also flags two group names that differ only in case. |
| 3 (3.7) | The Windows 11 64 GB disk message appeared only on Create. | Same cause and fix; changing the OS re-checks the disk. |
| 3 | The host-load bars (VM storage and others) sat at different heights when a caption wrapped. | The bars were top-aligned in a wrapping row. They now line up at the bottom. |
| 4 (4.3) | The accounts dialog showed `linux_server` / `windows_server`, not machine names. | Accounts are bound to roles. The dialog and the account chips now show the VM names beside each role; binding to individual VMs is a question (D186). |
| 5 | A filter drop-down needed the **Filter** button. | Drop-down choices (every `SelectFilter`, and Syslog's facility and severity) now apply at once; typed text still waits for Filter or Enter. |
| 3 | No way to choose domain member or standalone; no draft or duplicate for environments; no way to add a host to an environment. | Feature requests, not defects: questions D184, D185 and D187. |

## Browser run of the fixes (lab-exchange requests 03-09, 2026-10-21)

The browser agent re-ran the manual checks against the build with the fixes (`v0.5.5-2-ge564ffe-dirty`): requests 03 (sign-in, version), 04 (tokens), 07 (accounts), 08 (filters) and 09 (stack health) passed in full; 06 (New environment form) passed except 06.5; 05 (catalog package) stopped at 05.7 because the request reused `zz-test-pkg`, a name still held by the package retired on 2026-10-20 (a retired item keeps its name); it is rerun as request 10. What the run found, and what was done:

| Where | Finding | Cause and result |
|---|---|---|
| 06.5 | Two groups `Web` and `web`: the message under the second name was "The VM name web1 is used twice." instead of the group-name message. | Both checks wrote the same field and the later one won. The group-name duplicate is the cause, so it now takes precedence. |
| 06 | Changing the OS from `rocky9` to `windows_server_2022` left **Role** at `linux_server`, with no message. | The Role box was not tied to the OS. It now offers only the roles of the group's OS family, and an OS change keeps a fitting role or picks `linux_server` / `windows_server`. |
| 06 | A catalog option already chosen was still listed in its box. | The boxes now hide the chosen options. |
| 07 | Unticking the only Linux host hid the sudo checkbox but kept the flag, so Save was refused for something the user could not see; the message said "account 3". | The flag is cleared when no Linux host is left, and the message names the account ("account 3 (zzsudo)"). |
| 04 | The token dialog's environment list offered destroyed environments; an invalid limit was reported as "Rate per minute" while the box says "Calls per minute"; the History intro did not mention tokens. | Destroyed environments are left out; the error labels match the boxes (Calls per minute, Session minutes, Output KB); the intro mentions revoked and expired tokens. |
| 08 | On Syslog a drop-down change sent the same request twice. | Not changed (harmless); noted. |
| 05, 06 | The published package `winiis` lists "linux, windows" although its name suggests Windows only. | By design: a package is offered for an OS when any member fits (design §60); the name is just a name. Its Windows-only members are skipped on Linux. |
| 09 | Three rotations past their Next date with status ok (Platform CA key password, Master key, PostgreSQL password, all "/ restart"); `kvm1: /dev/sdc` shows 76 reallocated and 3960 pending sectors (open since 2026-10-14). | Not LABaPe defects. The rotations probably wait for a restart window; the disk is failing and should be replaced. For the user. |

## Playwright run of the browser checks (2026-10-21)

First run of `web/e2e/` against OZ: the failures were wrong selectors and stale expectations in the specs, fixed there (see the README). One finding in the app: **Rotate overdue now lists less than the Secrets warning**. The warning counts every enabled automatic policy past due; the plan skips secrets of environments that are not deployed, ones that need an elevated account not yet set, and external stores that are not ready. With three destroyed-environment secrets overdue the dialog said "Nothing is overdue any more" and the button read "Rotate 0 now". **Fixed 2026-10-21**: `rotation.rotatable()` is now the one rule; `due()` uses it and the secrets API returns `rotatable`, which the page's `overdue` filter requires.

## Certificate attributes: run live, three bugs fixed (2026-10-22)

Run on OZ's step-ca 0.30.2. Found: (1) the flag is `--x509-template`, not `--x509-template-file`; (2) the script is not executable in the CA container, so run it as `bash /labape/enable-attributes.sh`; (3) `step ca sign --set-file` data reaches the template as `.Insecure.User`, not `.Token`, so the first template was ignored. The after-signing check did its job: the certificate was revoked with "The CA did not apply ...". With the fix a request for Client authentication, Code signing and Signing came out with exactly those usages, and a plain request still gets the server and client defaults. Not re-tested: an RSA key from a customer CSR (the template picks keyEncipherment for RSA keys).

## Linked stacks' templates and files: not yet run between two stacks (2026-10-22)

Partly run live 2026-10-22 (OZ and the Director): the peer listing works; a copy of a file or template OZ already has is refused cleanly (file: job fails with "already exists; delete it first"; template: "not copying it"). A real file copy ran later the same day (`node-v24.22.1-x64.msi`, 32 MB, SHA-256 matched). **Still never run:** a cancelled and resumed copy, a template download, and the deploy-time copy.

Covered by unit tests only (design §66): the peer listing and download with Range, the `linked.copy` job and the deploy-time copy with a fake fetch. To try it for real: with two linked stacks, open Files → Linked stacks on one, **Copy here** an ISO and a template, watch the job log (a resumed copy after cancelling mid-way too), then create an environment whose group picks the other stack's template and check that the deploy log says "template ... comes from the linked stack".

## Session recordings did not play (2026-10-22)

Session 143 (RDP) downloaded but Play showed an empty player ("Cannot read properties of undefined (reading 'size')"). Two causes: guacamole-common-js 1.5.0 never stores a Blob given to `SessionRecording` (`parseBlob` reads an unset `recordingBlob`), so the player now streams the recording through a `StaticHTTPTunnel`; and the dialog's content mounts after the effect runs, so the display element is attached from a callback ref. Checked in headless Chromium against OZ: the desktop, PowerShell and Notepad of session 143 draw and seek. Playing a recording is still one audited GET.

## Live run of the open tests (2026-10-23)

OZ redeployed from clean `main` (v0.5.7-16-ge4192ee). Playwright (`web/e2e`, against OZ): 42 passed, 5 skipped (the `test:writes` ones and the ones waiting on overdue secrets), none failed.

- **Clipboard in browser sessions (headless Chromium, `l2lin1` SSH and `l2win1` RDP):** both directions work. Remote to browser: a drag-selection in the SSH terminal and Ctrl+C in Notepad over RDP land on the browser clipboard. Browser to remote: the Paste button, then Ctrl+Shift+V (or a middle click) in the SSH terminal, Ctrl+V over RDP. The terminal does not paste on Ctrl+V or Shift+Insert. The Windows search box does not copy.
- **Standalone group, narrowed account, Add host (throwaway `zz-t1`, two Debian VMs, destroyed afterwards):** the domain-join plays skipped every task; the local account `zztest` narrowed to `zzsa1` was created there only (`Ensure local users exist` changed `zzsa1`, skipped `zzsa2`); Add host created one VM (6 resources added, nothing changed on the others).
- **Open finding: a VM missed by the scheduled VM-key rotation.** The rotation (job 434) ran while `zz-t1` was still deploying, so it updated `nestkvm`, `syslog1`, `lab2` and `agent1` but not `zz-t1`: `zzsa1` and `zzsa2` kept the previous bootstrap key. Ansible still reached them (the runner keeps the previous keys), but the VM account page (`vmadmin._linux_ssh`, current key only) failed with `Permission denied (publickey,password)` for them, while `zzsa3` (cloned after the rotation) read fine. Until the next rotation catches it, account and console reads fail on such VMs. Not fixed yet; options: make `vmadmin` try the previous keys, and have the rotation wait for, or re-check, environments that were deploying.
- **Linked copy of a second file (later the same day):** `gpg4win-5.1.1.exe` (42.8 MB) from the Director to OZ ran for real: download over the link, SHA-256 matched, saved on the primary file host. At 80 MB/s it finishes before a cancel can land, so a resumed copy still needs a slower link or a bigger file.
- **Resumed linked copy, run for real (afternoon):** an 8.15 GB ISO from the Director was cancelled at 22%; the log said the partial file was kept; the next copy said "resuming at 3.5 GB", finished at 97 MB/s, matched its SHA-256 and was then refused because OZ already held the same content under another name ("not kept"). The cancelled copy was recorded `failed` (exit 130), not `cancelled`: `_finish` read a stale `cancel_requested` for in-process jobs; fixed (`db.refresh`) with a test.
- **Plain `ca_requester` (throwaway Authentik user `zz-requester`, deleted afterwards):** its token carries only `ca_requester`. It can request certificates for allowed names, with attributes; it cannot list `scope=all`, read the CA details, edit settings or revoke (all 403); a name outside the allowed ones is refused (422). The five missing groups (`labape-auditors`, `labape-console`, `labape-ca-admins`, `labape-ca-requesters`, `labape-ca-auditors`) were created in Authentik (names only; no members).
- **Still not run:** a template download from a linked stack and the deploy-time copy of a linked template (the Director has no template OZ lacks); Rotate overdue now (nothing overdue on OZ).
## A VM that was deploying during a key rotation: fixed (2026-10-23)

Found live with `zz-t1` (see the 2026-10-23 live run): the rotation only visits deployed environments, so a VM still deploying kept the previous key. Fixed two ways: the rotation first waits (up to 30 minutes, logging it) for deploys to finish (`engine_secrets._wait_for_deploys`), and `vmadmin.vm_key_text` (used by the VM account page and by browser SSH to a VM) logs in with the current key and, when only that key is refused, uses an earlier one to add the current key to the VM. A VM that is unreachable, or refuses for another reason, is not retried with old keys.

## Deleting a template failed on Postgres (2026-10-23)

With template versions (design §71) `DELETE /api/env-templates/{id}` returned 500 on the lab's Postgres: `env_template_versions` has a foreign key to the template and the unit of work deleted the template first (the two tables have no ORM relationship, so it does not order them). SQLite in the tests does not enforce foreign keys, so the tests passed. Fixed by deleting the versions with a statement that runs before the template's delete. Lesson: a delete that touches two tables needs a check on Postgres (a browser or API run on the lab), not only the SQLite suite.

## The store Fix "give LABaPe a new login" stopped at an orphaned command-line vault (2026-10-23)

Tried live on OZ (the Fix dialog's *Give LABaPe a new login* = the update agent's `stores_setup` = `container/stores/stores.sh setup`). The first run ended `curl: (22) ... 400` at a step the agent's one-line message did not name (a repeat got past it, so it was not repeatable on the second run; the Authentik step is the likeliest). The repeat went all the way to `check_cli` and stopped there: **the command line's vault on the host (`~/LABaPe/secrets.vault.yml`) opens with neither the store's current vault password nor any of the 7 previous ones**, and the CLI's own password file (`~/.labape-vault-pass`) is gone (only a backup from 2026-10-12 remains). The vault was last re-keyed on 2026-10-14; the worker has rotated the password more than the store keeps since, so `store_get.py vault-pass` had nothing to try. The web side was never affected (the engine reads its own copy in the store), but every refresh would fail at the end.

Fixed: (1) `check_cli` is a warning, not a stop, when the update agent runs setup (`LABAPE_STORES_CLI_CHECK=warn`); the run ends with a `warning:` line that gives the rebuild command; an install by hand still stops. (2) `store_get.py vault-pass --rebuild` keeps the old file as `<file>.bak-orphaned-<time>` and writes the store's current vault in its place (it is encrypted with the current password; the engine keeps it up to date), putting everything back if that does not open. Lesson: a refresh that re-runs a whole provisioning script needs every check at its end to be able to warn; and the kept history of vault passwords only protects a copy that is used more often than it is rotated. A third change: OpenBao's `labape-cli` policy lets the command line read the engine's vault (Conjur's policy already did), without which `--rebuild` got a 403. **Run live on OZ:** the Fix completed with the warning and its command; after the policy was applied (another Fix run), `--rebuild` replaced the vault (old one kept as `secrets.vault.yml.bak-orphaned-<time>`); the next Fix run ended with the plain "ready" line and every check green. Also run live the same session: a Conjur restart through the agent (succeeded). Also: `stores.sh setup` is a full re-run (pulls images, starts the stores, reconfigures OpenBao, people, VM sign-in, Conjur, LABaPe's logins), so the Fix dialog's wording "a new login" understates it: it says so now.

## Director: a new environment and a template build both failed for want of an ISO (2026-10-23)

On the Director (v0.6.0, KVM host `garagepc`) an environment built from an ISO failed with virt-install's `Must specify storage creation parameters for non-existent path '/data/OS_Images/Rocky-9-x86_64-minimal.iso'` after the VM was created and left running, and a Rocky 9 template build said `no ISO for "rocky9": add it to os_iso_paths in .../environment.yml`. Both are one cause: the Director's Files has no Rocky ISO (only Windows Server 2025), so no library file matched `rocky9` and the jobs fell back to a default path that does not exist on the host. OZ has `Linux_Rocky-9.8-x86_64-minimal.iso` tagged `rocky9`, default: the way to get it onto the Director is Files → Linked stacks → Copy here (which also exercises the linked copy of a large file). Changes: `create-iso-direct.sh` checks the ISO exists (for a libvirt on the same machine) before it creates anything and says what to do; `build-template.sh` words its missing-ISO message for the web interface first. Lesson: a message that names a host file (`os_iso_paths`) is the wrong help for someone using the web interface.

## Converting a VM to a template on a remote host: "no such identity ... jobs/111/.labape-remote/ssh-key" (2026-10-23)

1. **Symptom:** on garagepc a deploy worked, but `template.promote` (job 112) was unreachable: ssh looked for the key in deploy job 111's folder.
2. **Cause:** the inventory stored after a deploy names the SSH key path of the job that made it. On a remote host that is the job's own folder, `~/.labape/jobs/<id>/.labape-remote/ssh-key`, removed when the job ends. Promote restores the stored inventory unchanged. A host run locally keeps one fixed key path, so only remote hosts broke.
3. **Fix:** promote on a remote host rewrites `ansible_ssh_private_key_file` in the restored inventory to `{{ lookup('env', 'LABAPE_SSH_PRIVATE_KEY_PATH') }}`, which the running job sets to its own key (`runner.current_key_in_inventory`). Not yet tried live on garagepc. The other users of the stored inventory are fine: the stack's own code (key rotation, exec, sessions, passwords) takes the key from the secrets store, not the inventory's path, and every other job on a remote host (deploy, refresh addresses, template refresh, destroy) writes a fresh inventory with its own key path first. Promote was the only job that restored it unchanged.

## A failing drive wasn't flagged on Drives and volumes (2026-10-23)

1. **Symptom:** `kvm1: /dev/sdc` showed on the Dashboard section and the alerts, but the Drives and volumes page listed it like any other: its Health chip said `passed`, and the reallocated and pending counts were plain text.
2. **Cause:** that page only coloured the Health chip for SMART's overall `FAILED`; a drive that still passes but has reallocated or pending sectors (or wear over 80%) was only a warning on the other screens.
3. **Fix:** the page uses the same warnings: an alert per drive on top (with the Drive details link), a tinted row with a FAILING or warning chip in the disks and in the SMART table, a "check it" chip beside a passed health, and the reallocated, pending and wear cells in warning colour.

## Review: tokens outlive their owner, break-glass sessions outlive `revoke` (2026-10-23)

Found by the project review ([Planning_Project-Review-2026-10-23.md](Planning_Project-Review-2026-10-23.md) items 1 and 2); decisions are questions 196 and 197.

- **Tokens:** roles came from the groups saved at the last sign-in, so a person removed from Authentik kept a working personal token for up to 365 days. Fix: `userstatus.py` (a sweep in the worker, every 15 minutes; migration 0036 adds `users.disabled_at` and `disabled_reason`); `_token_principal` and `current_principal` refuse a disabled user; the OIDC callback clears the sweep's mark (not an admin's). Needs the Directory settings' API token to be able to read users: without it the sweep does nothing. Not yet run against the real Authentik: unit tests fake the lookup.
- **Break-glass:** `revoke_all` only touched unused credentials, and a session was a signed cookie. Fix: the session keeps the credential's id (`bgid`) and `current_principal` checks it is unrevoked; `revoke_all` revokes used ones too. A break-glass session opened before the upgrade has no id and is refused.

## Review: VM SSH and WinRM sent passwords to whatever answered (2026-10-23)

Project review item 3, question 198. `vmexec`/`vmadmin` ran ssh with `StrictHostKeyChecking=no` and `UserKnownHostsFile=/dev/null`, and WinRM with `server_cert_validation="ignore"`.

- **Fix:** `engine/vmidentity.py` and the `vm_identities` table (migration 0037). SSH: the recorded keys go into a temp known_hosts file and ssh runs `StrictHostKeyChecking=yes`; with no record it runs `accept-new` and the keys it learned are stored afterwards. WinRM: pywinrm's session gets an adapter with urllib3 `assert_fingerprint` for the recorded SHA-256 (the listener's certificate is self-signed with the computer name, so a normal name check can't work). Browser SSH gets guacd's `host-key`. The record is made after a deploy (`_record_identities`), forgotten when a deploy starts and removed on destroy.
- **Not covered:** Ansible during a deploy (`host_key_checking = False`, `server_cert_validation: ignore`), RDP (`ignore-cert`), and KVM host SSH (already `accept-new` with the worker's known_hosts). A remote KVM host's VMs are learned at first use (the scan can't tunnel).
- **Not run for real:** guacd's `host-key` format (one `address type key` line) has not been tried in a browser session; a failure there shows as the SSH session not opening. The check against a real VM and a real rebuilt VM is also still to do.

## Review: download addresses, grants by name, sharing, Users (2026-10-23)

Questions 199-202 ([Planning_Project-Review-2026-10-23.md](Planning_Project-Review-2026-10-23.md) items 5, 7, 15, 16), built on the recommended answers.

- **199:** `engine/downloads.py` `_blocked`. The tests' local file server needs `downloads.ALLOW_LOOPBACK` (the `server` fixture sets it). The container network is guessed from the API container's own address, so on a stack with an unusual network size it may cover too little or too much; the lab's other networks stay open on purpose.
- **200:** `Principal.subject`, `security.adopt_subject` (at sign-in), `permissions._principal_filter`, `resolve_roles(..., subject)`. A Principal built without a subject (tests, overrides) falls back to name matching. Break-glass is unaffected (admin by session).
- **201/202:** `api/env_sharing.py`, `api/users.py`, `web/src/components/Sharing.tsx`, `web/src/pages/Users.tsx`. Hand over deletes or demotes the old owner rows without breaking the grants' uniqueness. Not tried in a browser yet (the web type-check and build pass).

## Live run of the review's decisions (2026-10-24, OZ with the tree of PR #255)

Deployed with `deploy-web.sh`; migrations through 0038 applied on Postgres. Scripts: `tools/helpers/live/review_checks.py` and the others listed in the helpers README; browser checks: `web/e2e/tests/review-ui.spec.ts` (full suite 49 passed, 7 skipped). Test environments `zz-rv1` (Debian) and `zz-rv2` (Windows Server 2022 core) were deployed and destroyed.

| What | Result |
|---|---|
| 199 Download from URL | Refused: `127.0.0.1`, `localhost`, `[::1]`, `labape-openbao`, `169.254.169.254`; a 10.x address passes the check |
| 197 Break-glass | Sign in works; after `revoke` the open session gets 401 and the credential can't be reused |
| 202 Users page | List, search, disable (viewer's session 401 at once, sign-in refused), enable, own account refused (409); page and Admin menu in the browser |
| 201 Sharing | Share, viewer sees it, viewer can't open the sharing page (403), unshare, hand over to another user and back; Sharing panel in the browser |
| 196 Provider check | **Found:** the Directory token (role "view groups") got 403 on `/core/users/`, so the check was inert (it logs and changes nothing). Fixed: the Fix and the test blueprint now give the role `authentik_core.view_user`; the lab's blueprint was re-applied. After that: real accounts `active`, a made-up name `gone`; the sweep disabled a throwaway account that owned a token and the token returned 401 |
| 198 SSH | Deploy recorded the VM's keys; a command with the right record runs, with a wrong record it is refused with the hint, after `forget` it is learned again |
| 198 WinRM | Same on Windows Server 2022: right fingerprint runs, wrong one refused, forgotten one learned again (and equal to the deploy's) |
| 198 Browser SSH | **Found:** guacd reads exactly one known_hosts entry (several lines all fail) and negotiates ECDSA first; sending the ed25519 line or all lines was refused. Now `_vm_host_keys` sends the one entry guacd negotiates (ECDSA, ed25519, RSA). With the right key the session connects; with a corrupted ECDSA key guacd aborts it |
| Security headers | **Found:** the lab uses `Caddyfile.labape-ca`/`.names`, not `Caddyfile`; the headers were added to all three. Live: HSTS, nosniff, Referrer-Policy and frame-ancestors present, and the whole browser suite (including Mail and remote sessions) still passes |
| Records after a destroy | **Found:** a key learned at first use belonged to no environment, so a destroy left it behind. Fixed: such records are linked to the environment when a command runs, and a deploy or destroy clears an environment's records and those of the addresses it held |

Not tried: Ansible's deploy-time connections (unchanged), RDP, an environment on a remote KVM host, a rebuilt VM under the same address outside LABaPe.

## OZ hung on reboot: `/data` could not be unmounted, and its RAID10 had run degraded (2026-11-06)

1. **Symptom:** a reboot of OZ stopped at 09:14:47 and sat there for 18 minutes until a power cycle. The journal of that shutdown says `Unmounting data.mount - /data...`, `data.mount: Mount process exited, code=exited, status=32` and `Failed unmounting data.mount - /data`. umount's status 32 means the mount was busy: libvirt guests and Docker (disks and ISOs under `/data`) were still running when systemd tried to unmount. `syslog` stops at `plymouth-reboot.service`, so the stop order is read from the journal, not proven.
2. **After the boot:** `/data` mounted clean (XFS "Ending clean mount"); the fstab line has `nofail`, so a missing `/data` would not have blocked boot. No unit failed.
3. **Found while reading the logs:** `/data` is `md10`, a 4-disk RAID10 (`[U_UU]`, 3 of 4). On 2026-11-02 the drive on port 0:0:1:0 (then `sdc`, now `sdd`, serial `P8G8JSPR`) logged medium errors during a rebuild, was failed out at 12:06, and `smartd` reported rising reallocated and pending sectors. The kernel names move between boots; the serial identifies it. With one slot missing, the member beside it in the mirror pair (`sdb`) holds the only copy of that half.
4. **Why nobody knew:** `mdadm` tried to mail the alerts and `/usr/sbin/sendmail` does not exist on OZ (`sh: 1: /usr/sbin/sendmail: not found`).
5. **Done:** (a) `Prereq.AlertMail` installs `msmtp-mta` and points it at the stack's Mailpit (its SMTP port is now published on `LABAPE_MAIL_BIND`; Prepare passes a KVM host the stack's address); (b) Drive Pools names the missing drive: member serials, the empty slot (`mdadm --detail` "removed"), drives that carry the array's label but are not in it, and the member holding the only copy (`hostpools._md_missing`, tests in `test_d1_pools.py`); (c) the installer's `Prereq.RaidAlerts` step (deploy/labape_deploy/steps.py) writes array events to syslog through a `PROGRAM` line; with another `PROGRAM` already in `mdadm.conf` it asks first (answer `ReplaceRaidProgram`, default keep). Tests in `app/tests/test_y2_installer.py`. Not yet run on OZ: run the installer's step there, or add the line by hand.
6. **For the user (not done):** back up the VM disks off the array, replace the failing drive, rebuild, and avoid reboots until then. A reboot or shutdown should stop libvirt guests and Docker first (check which holds `/data`, `lsof +f -- /data` before shutting down); the exact holder was not seen.
7. **Applying it on OZ (2026-11-06):** (a) `apt-get install msmtp-mta` also finished a kernel upgrade (6.12.115) that was waiting half-installed, and its NVIDIA DKMS build failed: NVIDIA's runfile left `/usr/src/nvidia-580.159.04/pahole.sh` without the execute bit (`pahole.sh: Permission denied`, make Error 126). `chmod +x` on it and `dpkg --configure -a` fixed it; until then the new kernel had no initrd, so no reboot. Lesson: check `dpkg --audit` before an apt install on a host. (b) The alert script was copied without `chmod 755`, so mdadm could not run it; `cp --preserve=mode` keeps whatever the source had. (c) Mailpit refused the recipient `root` (`553 5.1.3 not a valid RFC 5321 address`), the name mdadm and smartd mail to. `Prereq.AlertMail` now writes `/etc/msmtp-aliases` (`default: root@<host>`) and msmtp reads it. (d) The stack's clone is `/home/AutomationUser/LABaPe-web`, not the admin's home.
8. **The failed-out drive looked fine on Drives and volumes:** that page tints a drive only for a warning that names its device, and the pool warning named none. A drive that carries an array's label but is not in it now gets its own warning (`hostpools.warnings`, `disk` = the whole disk), so its row is flagged and links to its details.

## ACME certificates from the platform CA were good for one day (2026-11-21)

1. **Symptom:** Home Assistant's Let's Encrypt add-on (HTTP verification, pointed at the stack's CA) got a certificate valid 24 hours (Not Before 02:10:20, Not After 02:11:20 the next day).
2. **Cause:** `container/ca/init.sh` ran `step ca provisioner update labape-runner --x509-default-dur 720h --x509-max-dur 2160h` but nothing for the `acme` provisioner, so its `claims` were `null` in `ca.json` and step-ca's defaults applied (default 24 hours, maximum 24 hours). ACME clients can't request a lifetime (certbot sends none), so they get the default.
3. **Fix:** on every start, when `acme` has no `defaultTLSCertDuration`, `init.sh` sets default and maximum to 2160h (90 days). Checked live on OZ: the claims went from `null` to 2160h and the CA restarted healthy. A client renews when the certificate is due (certbot: 30 days left), so Home Assistant gets a long certificate the next time its add-on runs. Caddy's certificate for the web interface follows at its next renewal.
4. **To change the lifetime:** `docker compose exec labape-ca step ca provisioner update acme --x509-default-dur <d> --x509-max-dur <d>` and restart the CA; the start-up check leaves a value that is already set alone.
5. **The setting and the list (2026-11-22, same day):** the lifetime is now `acme_default_days`/`acme_max_days` in the Certificates settings, applied by the agent's `ca_lifetime` action. The Certificates list never showed this certificate because the register is LABaPe's own and an ACME client asks the CA directly; step-ca has no list call and its Badger file is locked while it runs. The CA's database is now `stepca` in the stack's PostgreSQL (probed first on OZ with a throwaway CA: `x509_certs` holds serial and DER, `x509_certs_data` the provisioner), and `certs.sync_from_ca` copies new rows into the register. Checked live on OZ: a certificate issued straight from the CA appeared with source `ca`, a second sync added nothing. **Cost of the switch:** the CA's ACME accounts and earlier serials aren't carried over (a copy from Badger would need a Go build step): ACME clients register again; the Home Assistant add-on keeps a rejected account in `/data/letsencrypt/accounts` until it is deleted. **Gotcha found on OZ:** `secrets/` in the checkout is stale after the secrets moved to OpenBao; the real files are in `LABAPE_SECRETS_DIR` (`.env`).


## A failed rotation marked the environment failed, and rotation then refused it forever (2026-12-15)

**Seen on OZ:** `lab2` showed *failed*, its power actions were refused ("Only a deployed environment's VMs can be started or stopped") and the Jobs list held about 500 failed `secret.rotate` jobs, one batch an hour, each ending "rotation failed, the old secret stays: the environment isn't deployed". The last deploy (#238) had succeeded. **Cause:** `runner._finish` set an environment's status to *failed* when **any** job linked to it failed, so a rotation that failed (here because `l2dc1` and `l2win1` accepted neither the old nor the new password after early November) failed the environment; rotation only runs on a *deployed* environment, so every retry failed at once and re-marked it. Stale-job recovery did the same for any job type. **Fix:** only `environment.deploy` and `environment.destroy` (`runner.STATUS_JOBS`) change an environment's status when they fail; a failed rotation, power, account or add-hosts job leaves it as it was. Test: `test_env_status_jobs.py`. **On OZ:** the status was set back to *deployed* in the database after the fix was deployed, the three VMs were started, and the four rotations retry within the hour. **Still open for lab2:** the `domain_admin` (on `l2dc1`) and `windows_admin` (on `l2win1`) rotations failed with "neither the old nor the new password signs in": the password in the store and the one on the VM have drifted apart, and the attempted one is in the secret store under `rotation-candidate`; it has to be reconciled by hand or with the recovery account.

## Retry loops and misleading failures around rotation (2026-12-15, the review that followed the entry above)

Looking for more problems of the same kind in `lab2`'s history and the code, with a novice's lab in mind (VMs get switched off; domain controllers boot slowly; test accounts get deleted):

1. **A fixed hourly retry forever.** A failed rotation was retried every hour with no limit, each try sending a (possibly wrong) password to the VM and leaving a failed job. Now the delay doubles: 1, 2, 4, 8, 16 hours, then a day (`rotation.retry_delay`, the count is in the policy's params and a success resets it).
2. **Rotation of VMs that are switched off.** Switching a lab off for a while is normal, yet every rotation then failed with "check by hand: neither the old nor the new password signs in", which reads like a broken password. Now a rotation or a secret check whose environment's VMs are all off (fresh host stats) isn't started; the policy says "waiting: the environment's VMs are off" and rotates once they are on (`rotation.env_vms_off`).
3. **A refusal during start-up counted as a refusal.** A domain controller (or a VM) that is still starting rejects logins for a while; the secret check called that "refuses the stored password" and went on to *recover* (reset) it. Now a refusal is looked at once more a minute later before it counts (`secret_health.RECHECK_SECONDS`).
4. **Deleted accounts rotated for ever.** A policy for an environment account that had been removed failed hourly with "isn't one of the environment's accounts any more" (`lab2` had `zzsudo`). Such a policy is no longer rotatable.
5. **A failed environment couldn't be powered.** The Power actions required *deployed*; a *failed* environment's VMs exist, and starting them is how you look at what went wrong. They are allowed for *deployed* and *failed*.
6. **Leases:** the lease tick only looks at *deployed* environments, so the status flip above would also have kept an expired lab running for ever; fixed by the entry above.

Checked and left alone: the other scheduled jobs (template sync, backups, update check) mark the attempt before they run, so a failure isn't requeued every minute; the secret checks run every 42 hours.

**Follow-up the same day:** (7) A rotation or check held back because the VMs are off now shows as **waiting** (a warning chip on the Secrets page, the environment's password panel and the secret's page) instead of ok or failed, and the note clears itself once the VMs are on (`rotation.shown_status`). (8) `agent1` and `krbwin11` on OZ had been marked *failed* by the first rule although their last deploy succeeded: `runner.repair_failed_status` puts an environment whose latest deploy or destroy job was a successful deploy back to *deployed* (the worker runs it every loop). (9) A failed account rotation now says why (the first part of Ansible's error per VM); on OZ it showed that `deskuser` can't be set on `l2lin1` because **LABaPe's SSH key is no longer accepted there** (`Permission denied (publickey...)`): the VM was off through several key rotations, and keys older than the seven kept are removed from VMs that were on. Still open on lab2: `l2lin1` needs its LABaPe key put back by hand (console or its other admin), after which `deskuser` rotates by itself.

## A Linux VM that lost LABaPe's SSH key (2026-12-15)

Account rotation on a Linux VM now notices `Permission denied (publickey` and puts the key back through the guest agent's `guest-ssh-add-authorized-keys` (guest-exec as a fallback for old agents), then retries once. Rocky's qemu-ga blocks `guest-exec` and `guest-file-*`, so the agent's own SSH commands are the only way in. Lab case, `l2lin1`: even that fails ("failed to create directory /home/labape/.ssh: File exists", and reading any user's authorized_keys is "Permission denied"): its `~/.ssh` is broken inside the guest (a file or wrong owner/SELinux context), which no agent command can fix. It needs the console (or a rebuild). The API container has no libvirt socket, so the restore only runs in the worker (account rotation), not as an API endpoint.

## The Director's update agent was eight releases old (2026-12-15)

The Director (pi1) took updates from v0.8.0 to v0.8.4, yet its API and worker still ran as root and its rollback had failed in November. Cause: the update agent is a copy in `~/.local/libexec`, installed once (2026-10-15), and nothing ever refreshed it, so every update ran October's logic (no rollback fix, no non-root switch, none of the later actions). OZ never showed it because `deploy-web.sh` reinstalls the agent. Fix: the agent now replaces its own copy after a successful update (the new file is moved into place, so the running one finishes); on the Pi the agent was reinstalled by hand (`deploy/update-agent/install.sh --repo /opt/LABaPe`) and the non-root ids written to `.env` (`LABAPE_UID=1005`, `LABAPE_GID=1010`, no extra groups: the Pi runs no VMs).

## A linked stack's backups failed with a permission error on OZ (2026-12-15)

The Director's nightly full backup to its linked stack (OZ) got a 500: `PermissionError` on `/data/backups/linked/.incoming/...part`. OZ's API runs as the service user since v0.8.3, but `/data/backups/linked` had been made by the root-era API (2026-10-13) and the entrypoint only chowns the folders on its list. Fix: `/data/backups/linked` is on the entrypoint's list now (once, with a marker); on OZ it was chowned by hand. Other folders a root API once created under a bind mount can show the same: the second step failed the same way (`backup.store_linked` into the primary's file cache, `/data/VMs/LABaPe/.labape-files`, root-owned since October); that folder is on the list too, and the failed job was retried (`tools/helpers/live/job_retry.py`). A custom VM folder isn't covered: chown its `.labape-files` by hand.

**Scan and the general fix (2026-12-15, same day).** On OZ the root-era leftovers under `/data` that the non-root worker or API writes were: `OS_Images/.downloads`, `installers` (also its contents: the catalog's update check downloads installers there) and `files`, with their `.downloads` and `.uploads`, `VMs/LABaPe/packer-build`, `VMs/LABaPe/.labape-files`, `backups` and `backups/linked`, and the root-owned `templates/*.json` metadata. The container entrypoint now hands exactly those names (only what root owns, never the ISOs, software or git trees) to the service user **at every start**, so every update catches them; the `labape-data` volume had none. A custom VM folder outside the data root isn't covered.

## The Director's host logs went to another stack (2026-12-16)

**Symptom:** the Director's own syslog collector held its containers' logs (via Docker's log driver) but none of the host's (sshd, systemd). **Cause:** the Pi is a registered host in two stacks (the Director's own and OZ's, which watches it). Log forwarding wrote one fixed file (`/etc/rsyslog.d/90-labape-forward.conf`) and certificate folder, so the stack that applied last owned them: OZ's, pointing at OZ's collector. **Fix:** per-stack names (`...-forward-<web name>.conf`, `labape-tls-<web name>/`, queue `labape_forward_<web name>`); an older untagged file is removed only when its target is the same stack's collector. **Gotcha:** anything LABaPe writes to a host under a fixed name is shared by every stack that manages the host; the SMART/mail steps (`Prereq.*`) still are (the last stack's mail address wins). The same release made the Web proxy page ask the agent to read Caddy when it has never been read, and added Set up Forgejo to Admin -> Forgejo.

## An NVMe drive that was never self-tested (2026-12-16)

**Symptom:** the Pi's NVMe (Samsung MZ9LQ256HBJD) had no self-test entries and the Self-tests page showed "no self-test log (NVMe or not read)". **Cause:** Debian 12 ships smartmontools 7.3, whose `smartctl -t short` and `-l selftest` print nothing for NVMe and whose `smartd -s` skips the drive; 7.4 added NVMe self-tests (bookworm-backports has 7.4-2). **Fix:** the collector reads `nvme_self_test_log` and each drive's `smartctl` version; `disk_warnings` warns for an NVMe drive on smartctl older than 7.4; `Prereq.SmartTests` installs 7.4 from backports when `SmartctlBackports` is true. **Gotcha:** installing it over SSH without `-o Dpkg::Options::=--force-confold` stops at a conffile prompt for `/etc/smartd.conf` (LABaPe's block lives there) and leaves dpkg half-configured: finish with `dpkg --configure --force-confold -a`. Done by hand on the Pi on 2026-12-16; a short self-test then completed without error.

## Mailbox server and the address sync (2026-12-17)

- **Stalwart refused `jlm.abq`** (`Invalid default domain`, `Invalid server hostname`): it takes only domains whose last label is a registered TLD or one of `.local`, `.lan`, `.internal`, `.test`, `.example`, `.corp`. `x:Bootstrap/set` is not undone by a later failure: a first attempt with a valid domain (`jlm.example`) made the server's permanent administrator with the wrong domain, and the data volumes had to be removed to start again.
- **`x:Bootstrap/set` didn't open the mail ports** until the container was restarted; the permanent administrator's login also fails until then. LABaPe queues one restart after a successful bootstrap.
- **A certificate imported with `x:Certificate/set` wasn't served** until the `ReloadTlsCertificates` action ran (or a restart); `subjectAlternativeNames`, dates and issuer are server-set from the PEM and a create that sends them fails.
- **Every message from an unauthenticated sender went to Junk** until the spam filter was switched off (`x:SpamSettings` `enable: false`, then the `ReloadSettings` action).
- **The Authentik address sync did nothing for real users:** the elevated account `authentik-rotator` lists only `akadmin` (object-level permission), so the lookup found no account and the message said so wrongly. Question 256.
- A lab host's `deploy-web.sh` doesn't reinstall the update agent: run `~/LABaPe-web/deploy/update-agent/install.sh --repo ~/LABaPe-web` after changing `labape-update.sh`, or a new action fails as *the checkout has local changes*.

- **A user's forward never took effect, and could delete other users' forwards (found live 2026-12-17, relay run).** **Symptom:** with a forward-to address set, mail to the user reached the INBOX only; the Sieve script was missing after every sync. **Cause:** `x:SieveUserScript` is the server's list of *global* Sieve scripts (its schema says "global Sieve scripts that can be imported by users"), so the account id was ignored: a `get` returned every account's scripts, and the pass for the `postmaster` account saw the forward, judged that account shouldn't have one and destroyed it (the unit tests' fake scoped scripts per account, so they passed). **Fix:** forwards are the user's own JMAP `SieveScript` objects (`urn:ietf:params:jmap:sieve`; the text is uploaded as a blob, the script is named `labape-forward-<hash of the address>` and activated, the old one destroyed once the new one is active), and the fake now lists per account only for `SieveScript` while a test pins that repeated syncs write nothing.
- **Address sync: a user list from an account with no grants is 403, not empty (found live 2026-12-17).** The narrow `authentik-mailer` account (question 256) may not even list users until one is granted, so the sync read the 403 as an error. A 403 listing now means "not granted yet": akadmin grants *view* and *change* on that one user and the list is read again.
