# Backlog

> **Stage: Planning.** Work that's agreed but deferred, so it isn't lost. Each line says where the
> detail is. Move a line into a plan (and out of here) when the work is picked up. User-visible
> changes waiting for user docs have their own list: [Planning_User-Docs-Backlog.md](Planning_User-Docs-Backlog.md).
> Reviewed 2026-12-15: everything built was removed (the 2026-10 order of work, the operations round, rotation/hosts/disks/CA, the browser tests, release v0.3.0); history is in the design doc's sections, the handoffs and the CHANGELOG.

| Item | What is left | Detail |
|---|---|---|
| Kerberos sign-on | Built 2026-10-16 (design §58). Left: the click-through from `l2win1` (a person's check), and an installer step or Settings page for the domain side (today a manual recipe). | [Testing_Manual-Checks-v0.5.5.md](Testing_Manual-Checks-v0.5.5.md) §10 |
| AI console access and MCP | Built 2026-10-17 (design §59). Left: sessions through a remote KVM host, environment accounts and host consoles are untried live; check that the `labape-console` Authentik group exists on the lab's Authentik (`tools/helpers/authentik_groups.py` creates it). | [Planning_AI-Console-And-MCP.md](Planning_AI-Console-And-MCP.md) |
| Container hardening | The API and worker run as the service user (built v0.8.3, [Planning_Root-Image.md](Planning_Root-Image.md)). Left: read-only root, `cap_drop`, `no-new-privileges`, after checking a real deploy and a Packer build as that user and an agent rollback on an existing install. The Director (pi1, v0.8.4) still runs its API and worker as root (`LABAPE_UID` blank in its `.env`; its `labape` user is in `docker` only, libvirtd is off there): turning it on is a decision, not a fix. | [Planning_Handoff-2026-11-12.md](Planning_Handoff-2026-11-12.md) §3.7 |
| Manual checks on OZ | A person's checks: [Testing_Manual-Checks-Disk-Notifications.md](Testing_Manual-Checks-Disk-Notifications.md) §1 (sudo, smartctl, smartd mail, `scterc`, mail on pi1 and garagepc) with its results table; the self-test pages on a Pi after v0.8.2 and NVMe self-tests in smartd; the rest of the ACME checks (a real issuance, `stepca` backup and restore, the Podman/Quadlet install; the Pi's CA is on PostgreSQL, checked 2026-12-15); the Director's Fix; the garagepc folder check. (OZ's `md10` is healthy again, 4 of 4; the old `debian13-linktest` template is gone.) | [Planning_Handoff-2026-11-12.md](Planning_Handoff-2026-11-12.md) §3.2, 3.6, 3.8, 3.9 |
| Later, not planned | Actions on rootless Podman containers (question 216); a real ntfy or webhook on a notification rule (and Teams); per-host staggering of long self-tests; NVMe self-tests; a check that a Podman host has `skopeo`. | [Planning_Handoff-2026-11-12.md](Planning_Handoff-2026-11-12.md) §3.5 |
| Published `.docx` guides | Wait until the user says so (question 24); `release.sh --docx` makes them from `User_Docs/` with pandoc. | |
| Drive Pools (design §53.4) | Left for later: create, destroy, grow and re-level a pool, and a state-change history. | |
| Internal DNS (design §92) | Left: names for DHCP VMs' addresses, a monitoring row. | [Planning_Internal-DNS.md](Planning_Internal-DNS.md) |
| Forgejo (design §85-§91) | Left: pulling environment content (roles, catalog overrides) from a repository into a deploy, container CI jobs, Quadlet units, rotating the OIDC secret from the Secrets page, the backup and restore drill. | [Planning_Forgejo.md](Planning_Forgejo.md); [Planning_Handoff-2026-12-15.md](Planning_Handoff-2026-12-15.md) |
| Pages not seen in a browser | Admin -> DNS, Forgejo, Web proxy and the Source section of an environment (type-checked only). | [Planning_Handoff-2026-12-15.md](Planning_Handoff-2026-12-15.md) §2 |
