# Backlog

> **Stage: Planning.** Work that's agreed but deferred, so it isn't lost. Each line says where the
> detail is. Move a line into a plan (and out of here) when the work is picked up. User-visible
> changes waiting for user docs have their own list: [Planning_User-Docs-Backlog.md](Planning_User-Docs-Backlog.md).
> Reviewed 2026-12-15: everything built was removed (the 2026-10 order of work, the operations round, rotation/hosts/disks/CA, the browser tests, release v0.3.0); history is in the design doc's sections, the handoffs and the CHANGELOG.

| Item | What is left | Detail |
|---|---|---|
| Kerberos sign-on | Built 2026-10-16 (design §58). Left: the click-through from `l2win1` (a person's check), and an installer step or Settings page for the domain side (today a manual recipe). | [Testing_Manual-Checks-v0.5.5.md](Testing_Manual-Checks-v0.5.5.md) §10 |
| AI console access and MCP | Built 2026-10-17 (design §59). Left: sessions through a remote KVM host, environment accounts and host consoles are untried live; check that the `labape-console` Authentik group exists on the lab's Authentik (`tools/helpers/authentik_groups.py` creates it). | [Planning_AI-Console-And-MCP.md](Planning_AI-Console-And-MCP.md) |
| Published `.docx` guides | Wait until the user says so (question 24); `release.sh --docx` makes them from `User_Docs/` with pandoc. | |
| Drive Pools (design §53.4) | Left for later: create, destroy, grow and re-level a pool, and a state-change history. | |
| Internal DNS (design §92) | Left: names for DHCP VMs' addresses, a monitoring row. | [Planning_Internal-DNS.md](Planning_Internal-DNS.md) |
| Forgejo (design §85-§91) | Left: pulling environment content (roles, catalog overrides) from a repository into a deploy, container CI jobs, Quadlet units, rotating the OIDC secret from the Secrets page, the backup and restore drill. | [Planning_Forgejo.md](Planning_Forgejo.md); [Planning_Handoff-2026-12-15.md](Planning_Handoff-2026-12-15.md) |
| Pages not seen in a browser | Admin -> DNS, Forgejo, Web proxy and the Source section of an environment (type-checked only). | [Planning_Handoff-2026-12-15.md](Planning_Handoff-2026-12-15.md) §2 |
