# LABaPe: Claude Code project notes

LABaPe automates end-to-end provisioning and configuration of ephemeral,
self-hosted lab/test environments (mixed Windows + Linux servers and
workstations) on libvirt/KVM (Hyper-V support was dropped, question 175), using OpenTofu to provision
infrastructure and Ansible to configure the OS, join Active Directory, and
install software. It's a polyglot repo — OpenTofu/HCL, Bash, Python helpers,
Ansible YAML/Jinja2, and some PowerShell — not a single-language target.

## Folder map
- `README.md` — overview: milestone status, quickstart, known gaps. Start here.
- `Claude_Docs/Design_System-Overview.md` (~870 lines, §1-§20) — architecture, backends, OS support, credentials, networking, testing, milestones. Grep for `^## ` for a section, read that range only.
- `Claude_Docs/` — everything else Claude works from (see Documentation layout below).
- `User_Docs/` — end-user guides: the web interface (users, admins), the command line, and OpenTofu/Ansible install (with WSL variants).
- `HANDOFF.local.md` — session-scratch handoff notes, gitignored (`*.local.md`). Treat as ephemeral, not a source of truth.
- `Live-Testing.local.md` — gitignored; live-lab connection details, read only for live-testing tasks.
- `secrets.vault.example.yml` — template shape only; the real `secrets.vault.yml` is gitignored and never committed.
- `tofu/` — OpenTofu: `backends/libvirt`, `modules/{vm,network}/libvirt` (the Hyper-V directories were removed on 2026-11-12, question 218), `environments/*.tfvars.example`. Real `.tfvars`/`environment.yml`/state are gitignored.
- `ansible/` — `playbooks/site.yml`, `roles/`, `package_catalog.yml` (committed catalog); real per-run manifests are gitignored.
- `packer/{windows,linux}/` — base-image templates (Claude_Docs/Design_Base-Images.md).
- `iso/answer-files/` — unattended-install answer files shared by Packer/direct-ISO-boot/template promotion.
- `scripts/` — `deploy.sh`/`destroy.sh` (entry points), `bootstrap-secrets.sh`, `check-network.sh`, `generate-inventory.py`, `lib/`, `test/` (see Tests below).
- `app/` — web interface backend (Python package `app/labape/`: FastAPI API, auth provider plugins, job runner in `engine/runner.py`, `cli.py`), tests in `app/tests/`.
- `web/` — React + TypeScript + Vite + MUI single-page app; `package-lock.json` committed, `node_modules/`/`dist/` gitignored.
- `deploy/` — from-scratch installer: `install-labape.py` (entry, step table) and `labape_deploy/` (answers, state, steps); `update-agent/` (the host-side update and rotation agent, a user systemd unit), `labape-rollback.sh`, `allowed_signers` (release signers). `state/`, `logs/` and `answers.*.json` (except `answers.sample.json`) are gitignored; the answers files never hold secrets.
- `skills/labape/` — `SKILL.md`, the Claude skill that goes with the MCP server (how an AI should use LABaPe's tools and certificates); keep it in step with `app/labape/mcp.py` and its roles.
- `container/` — Dockerfile, compose.yaml, Caddyfile, Quadlet units, `setup.sh`, `ca/` (platform CA scripts), README. Generated `.env`, `secrets/`, `config/`, `engine-secrets/`, `update/` are gitignored; never read or commit them.
- `tools/authentik-test/` — throwaway Authentik (compose + blueprint) for testing sign-in; its `.env` holds generated secrets, gitignored.
- The throwaway test stores (`tools/secrets-test/`) were retired on 2026-10-12: the stack's own OpenBao and Conjur (`container/stores/`, design §26) replaced them.
- `tools/helpers/` — helper scripts used more than once (shipping a change, deploying a working tree to the lab stack, live tests); see its README. Put any reused helper here, never lab details: they come from environment variables.
- `software-store/` — gitignored except `.gitkeep`; local installer binaries, don't read or commit.
- Code files stay under ~1,000 lines (largest now: `app/labape/engine/hostadmin.py`, ~995; `runner.py` and `api/environments.py` were split on 2026-11-12 into `runner_prepare.py` and `environments_vms.py`, the installer's `steps.py` into `steps_base.py` and `steps_stack.py`). `Planning_Web-Interface-Design.md` (~1,050) is over; grep for a section and read that range.

## Tests
- `scripts/test/run-all.sh` — runs every check (tools/collections installed, Ansible syntax, `tofu validate`, libvirt/WinRM connectivity, vault+SSH key consistency), prints a PASS/FAIL summary.
- Individual checks: `scripts/test/test-opentofu-config.sh`, `scripts/test/test-ansible-playbook-syntax.sh`, `python3 scripts/test/test-winrm-connectivity.py`.
- Web backend: `pip install -e app pytest` in a venv, then `python -m pytest app/tests` (SQLite, no services needed). Web UI type-check/build: `npm ci && npm run build` in `web/` (no Node on the Windows box; build in a `node:22` container on the lab host).
- Browser tests: `web/e2e/` (Playwright, against a live stack; Node on the Windows box works, or the Playwright container; see its README). `LABAPE_URL=... npm run test` after `npm run login`; `npm run test:writes` also creates `zz-` catalog items.
- Redirect test output to a file and read only the summary or failures. Don't stream full test output into the conversation.
<!-- TODO: pytest covers only the web backend (app/tests); no Molecule for roles yet. tflint/ansible-lint/Molecule are Claude_Docs/Design_System-Overview.md §16 goals, not implemented. -->

## Code rules (details in the linked sections, not repeated here)
- Backend implementations (`tofu/modules/{vm,network}/*`) must expose identical inputs/outputs so environments stay backend-agnostic — Claude_Docs/Design_System-Overview.md §6.1/§6.2.
- A module `source` must be a literal string — no dynamic backend selection — Claude_Docs/Design_System-Overview.md §6.3.
- Multi-role hosts need an explicit `group_names` union; Ansible doesn't merge `group_vars` lists by default — Claude_Docs/Design_Software-Manifest.md.
- Domain-join credential format is platform-specific (bare username on Linux, `DOMAIN\user` on Windows) — Claude_Docs/Design_System-Overview.md §8.
- Validate before assuming it works: `tofu validate`, `ansible-lint`, `scripts/test/run-all.sh` — Claude_Docs/Reference_Validate-Setup.md.

## Documentation layout
- `README.md` (root): an **overview only**. It covers purpose, requirements, a quick start and a short status/feature list, and links to `User_Docs/` and `Claude_Docs/` for everything else. Put detail in a doc and link to it rather than adding it to the README.
- `Claude_Docs/` holds every doc Claude creates or works from, named `<Stage>_<Topic-With-Hyphens>.md`. Current files:
  - `Design_System-Overview.md`: the numbered-section (§1-§20) architecture/design hub — other docs and code comments cite it by section number (e.g. `§8`, `§13`). Keep current; keep the section numbers stable since so much else points at them.
  - `Design_Base-Images.md`, `Design_Directory-Objects.md`, `Design_Software-Manifest.md`: detail docs for the matching `Design_System-Overview.md` sections.
  - `Reference_Credentials.md`, `Reference_Networking.md`, `Reference_Validate-Setup.md`: interface contracts / stable checklists.
  - `Reference_SBOM.md` (and `sbom/labape.cdx.json`): every package, tool and image LABaPe uses, with versions and licenses. Generated: after changing a dependency (pyproject, package-lock, Dockerfile, compose, `deploy/labape_deploy/steps_base.py`) run `python tools/helpers/sbom.py`; for new Python or image versions run `tools/helpers/sbom_snapshot.py` first (needs `LABAPE_LAB_SSH`). A test fails when it is stale, and `release.sh` regenerates it at every release (design §51). Python dependencies are locked in `container/requirements.txt` (hashes; `tools/helpers/lock-python.sh`): change `app/pyproject.toml` or `container/requirements.in`, then re-lock; a test fails when a dependency isn't locked.
  - `Reference_Backend-Parity.md`: libvirt vs Hyper-V feature/interface matrix (historical: Hyper-V will be dropped, so the gaps stay open).
  - `Reference_Secrets-Backend-Requirements.md`: what a secret store and its LABaPe provider must offer (interface, paths, TLS, least privilege, rotation, failures, tests).
  - `Planning_Certificate-Authority.md`, `Planning_Environment-Templates.md`: proposals for the `certificate_authority` role and environment templates, not built yet (Design_System-Overview.md §19/§20). The web stack's own platform CA is built (Planning_Web-Interface-Design.md §22.5).
  - `Planning_User-Docs-Backlog.md`: one line per user-visible change not yet covered in `User_Docs/`.
  - `Planning_Backlog.md`: agreed but deferred work (Kerberos and MCP leftovers, `.docx` guides, DNS and Forgejo remainders; built items are removed), one line each with a pointer to the detail.
  - `Planning_Lists-Secrets-Settings.md`: the round of 2026-10-14 (paging and exports, filters, a stack's names and SANs, secret health, sections for Secrets and Settings), batch by batch.
  - `Planning_Handoff-2026-12-15.md` (the Forgejo session F1-F5; read first) builds on `Planning_Handoff-2026-11-12.md` (and the older `-10-24`, `-23`, `-22`, `-21`, `-19`, `-16` and `-15` it builds on): where LABaPe stands (v0.8.0 released 2026-11-12: the OZ disk and notification work, Containers, WinRM and host-key checks, the file splits and the Hyper-V removal; since then only this handoff), what's left, the lab's state and the gotchas; read them first when resuming.
  - `Planning_Disk-Health-Notifications.md`: plan after OZ's failed-out drive: scheduled SMART self-tests (S1), a Notifications page with channels and rules (N1), an alert-path heartbeat and digest (N2), a guided drive replacement (R1), container extras (C4); questions 208-214.
  - `Planning_Next-Round-2026-11-08.md`: the round after the disk plan: container history charts and rootless Podman, a manual-check list for OZ, then the open queue (small review items, WinRM certificate, Ansible host-key checks, remote sessions on disable, Hyper-V remnants); questions 215-220.
  - `Planning_WinRM-And-Host-Keys.md`: plan for binding the WinRM listener to the platform-CA certificate (B2) and strict host-key checks in Ansible's later runs (B3); questions 222-226.
  - `Planning_SMART-Self-Test-Schedule.md`: plan to show, adjust and disable the SMART self-test schedule (a stack default and per-host overrides, which drives, a warning that knows what is scheduled, read from the host's `smartd.conf`; a fleet page and a host panel; batches T1-T4); questions 230-236.
  - `Planning_Mail-Server.md`: plan for a mailbox server (Stalwart) beside Mailpit: a mailbox per user, forwarding and catch-all in the server (batches M2a-M2d); questions 253-254 (answered); not built.
  - `Planning_User-Email.md`: plan for the internal email domain, editable user addresses and selective forwarding (batches U1-U4, M2); questions 245-248; not built.
  - `Planning_Forgejo.md`: plan for Forgejo in the stack (OIDC through the stack's provider, the platform CA's certificate, SSH on 2222, on by default, a Caddy management page; batches F1-F5); decisions in §1, questions 237-244; not built.
  - `Planning_Root-Image.md`: plan for running the API and worker containers as the service user instead of root (uid and groups from `.env`, a passwd entry, a one-time volume `chown` by the update agent); built in v0.8.3, the hardening (read-only root, `cap_drop`) is not; questions 227-228.
  - `Planning_Container-Management.md`: plan for a Containers page on any Docker or Podman host (Stack and KVM hosts): read first (C1), guarded actions (C2) and clean-up (C3); the Stack's own containers stay read-only; questions 203-207.
  - `Planning_Access-Mail-Updates-Files.md`: the next round's list (2026-10-14): Secrets paging, connecting as an account, a lab mail server, Catalog → Updates, new packages, files per KVM host, monitoring tools; questions 167-173.
  - `Reference_Console-API-And-MCP.md`: how another AI or script gets a token and uses the console API (commands, text sessions) and the MCP server.
  - `Planning_Rotation-Hosts-Disks-CA.md`: plan for overdue-rotation handling (a bulk rotate), adding a host to an environment, disk details with SMART history and a link from the alert, and a Certificates page for the platform CA with two new roles (batches R2, E2, H3, C2, all built 2026-10-21; questions 187-195, answered).
  - `Planning_AI-Console-And-MCP.md`: plan for letting other AIs run commands and open text sessions on VMs and manage environments through the API, plus an MCP server (batches X1-X4, questions 176-183, all answered).
  - `Planning_Operations-And-Admin-UI.md`: plan for VM power and boot order, the Admin area, filters, KVM host and VM details pages, browser SSH/RDP and consoles (batches O1-O6, questions 107-120).
  - `Archive_Planning_Stack-Syslog-Installer-File-Host.md`: built (design §29.1-§29.6); the plan for the stack's syslog collector and Syslog tab, the installer's ask-first answer file and service choices, and the primary file host (batches Y1-Y3, questions 121-141).
  - `Planning_Project-Review-2026-10-23.md`: the security, code, features, tooltips and guides review after #249, with what is done, decided (questions 196-198) and open (199-202).
  - `Planning_Web-Interface-Options.md`: M10 web interface decisions (custom app, Authentik, containers, remote libvirt) and the options considered.
  - `Planning_Questions.md`: numbered open questions awaiting decisions (answer by number). Numbers are plain in the files and never reset (next: 249); in chat they appear with a D prefix (D174) so they don't collide with the chat's own Q/A numbers.
  - Letter codes in the planning docs (`O1`-`O6`, `Y3b`, `S4`, `P1`, `D1`, `H2`, ...) are **batch codes**, not the kind labels of the user-level numbering rules (D# decision, P# proposal, Q# question): `D1` is the Drive Pools batch and `P1` a paging or placement batch. On screen, name the doc with a batch code ("Backlog D1", "Operations round P1"), and never write a bare D-number for one, since D174 means question 174. No LABaPe doc uses kind labels yet; a new one that does names them in its header.
  - `Planning_Web-Interface-Design.md`: M10 design and as-built record (components, data model, permissions, job runner, deployment, build phases 10a-10h; §19-§24 cover what's built, through secret rotation).
  - `Testing_Manual-Checks-v0.5.5.md`: step-by-step manual checks for the pages and procedures only a person can do (tokens page, package picker, New environment form, Delete, Desktop and MCP, Director update, Kerberos click-through), with a results table.
  - `Testing_Manual-Checks-Disk-Notifications.md`: step-by-step lab checks for the 2026-11 disk, notification and container work (installer steps on OZ, self-tests, heartbeat, rules, containers, drive replacement, disabling a user), with a results table.
  - `Testing_Troubleshooting-Log.md`: open findings and blow-by-blow bug history from M10 on, filed by topic. When it grows past ~500 lines, move fully closed sections into an `Archive_Testing_...` file, as was done for M1-M6.
  - `Archive_<OriginalStage>_<Topic>.md`: finished or superseded material. **Don't read `Archive_*` unless the user asks or the task needs history.** Current: `Archive_Testing_Troubleshooting-Log-M1-M6.md` (closed M1-M6 troubleshooting history).
- `CHANGELOG.md` (root): release history, `[Unreleased]` at the top. Kept at the root (GitHub/tooling convention). A release is a `vX.Y.Z` tag plus a GitHub release; the image is stamped with `git describe --tags`, and the web dashboard compares it with the latest release.
- `User_Docs/`: end-user guides. `Web-Interface-Guide.md` (everyone who signs in), `Web-Interface-Admin.md` (admins), `Command-Line.md` (scripts without the web interface), and `Install-OpenTofu.md`/`Install-Ansible.md` with WSL variants. New user-visible changes go to the backlog; the guides are updated from it when a release is made.
- `Published_Docs/`: `.docx` deliverables for end users, refreshed from `User_Docs/` and `Claude_Docs/` when a release is made. None exist yet.
- When you make a user-visible change, add one line for it to `Claude_Docs/Planning_User-Docs-Backlog.md` (create it if it doesn't exist yet). Don't edit `User_Docs/` for each change: as long as the backlog tracks it, the guides (and the `.docx` files in `Published_Docs/`) are brought up to date when a release is made, and the backlog lines they cover are removed then. The README carries no counts (tests, endpoints, roles) that each change would have to update.
- Rename docs with `git mv`, and update every link to them in the same change.
- If a doc is large, find the target with grep and read a narrow range. Keep table rows to one or two sentences.
- Docs with very long table lines (`Testing_Troubleshooting-Log.md`, `Planning_Questions.md`, `Planning_Web-Interface-Design.md`): find the target with grep, then read a narrow range or edit by a unique anchor with the Edit tool. Don't grep them without `| cut -c1-200`.

## Docs: what to update for each kind of change
| Change | Update |
|---|---|
| New feature | `Claude_Docs/Design_System-Overview.md` (relevant §) + matching `Design_*`/`Reference_*` detail doc; update README Status if it changes what works end-to-end; add a line to `Claude_Docs/Planning_User-Docs-Backlog.md` if user-visible |
| Bug fix | `Claude_Docs/Testing_Troubleshooting-Log.md`; update README Known Gaps if applicable |
| Design decision | `Claude_Docs/Design_System-Overview.md`, relevant section, or §17 Open Questions |
| New gotcha | `Claude_Docs/Testing_Troubleshooting-Log.md`, cross-link from README Known Gaps if user-facing |

## File edits
- The Windows checkout is CRLF (`core.autocrlf=true`), except `*.sh` and `*.py`, which `.gitattributes` keeps LF. Don't use `sed -i` on tracked files; edit with the Edit tool or a Python read-modify-write that keeps each file's line endings.

## Session habits (token cost)
- A release includes the handoff: update `Claude_Docs/Planning_Handoff-<date>.md` (state, what's left, lab state, gotchas) before `release.sh`, which refuses an unchanged one and stamps its `**Latest release:**` line.
- One work item per session: when it's committed, suggest `/clear` and bring the handoff (`Claude_Docs/Planning_Handoff-<date>.md`) up to date: where things stand (branches, PRs, test status, highest question number), what's left as a numbered queue, the lab's state and new gotchas.
- Keep subagent jobs small (2 or 3 files each). For mechanical work such as one test per file, pass `model: "sonnet"` or `"haiku"`.
- For "verify the docs are updated", use a subagent to diff the branch against the docs checklist above and report the gaps only.

## Git
- Don't work directly on `main`. Create a topic branch named `YYYY-MM-DD-<topic>` and open a PR into `main` with `gh`.
- Commit, push, open a PR or merge only when asked. "Commit and push" means both.

## Live testing
- Lab environment details are in `Live-Testing.local.md` in the project root. That file is gitignored. **Read it only when a task involves live testing.** Never copy its contents into tracked files, commit messages or PR descriptions.
- If `Live-Testing.local.md` is missing, ask for the details. Don't guess.
- Never write secrets into any file, log or commit message, including `Live-Testing.local.md`. That file names *where* the credentials live, not the credentials themselves.
- When an example, doc or test needs a password placeholder, use `ThisIsMy_FAKE_Password6!`. It's obviously fake, and it satisfies typical complexity rules.
