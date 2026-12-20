# Plan: a mailbox server beside Mailpit (M2)

> **Stage: Planning.** Not built. Follows [Planning_User-Email.md](Planning_User-Email.md) §4 (the candidates) and §7 (U3, the forwarder this would replace). Written 2026-12-16.

## 1. Why

Mailpit is one shared inbox with no accounts. LABaPe now gives every user an internal address (U1), a forward switch (U2) and a forward-to address (U3, a worker loop that re-sends from Mailpit). A mailbox server would give each user a real mailbox, read with any mail client, and let the server do the forwarding.

## 2. Choice: Stalwart first

Checked 2026-12-16 from the project's pages (not yet from a running copy):

- AGPL-3.0 core, container image `stalwartlabs/stalwart` (the older `stalwartlabs/mail-server` repository is archived); the current line is v0.16. Some features sit under a separate commercial Enterprise licence: **which ones LABaPe needs must be checked before building** (OIDC sign-in is reported as open-sourced since 0.11.5).
- SMTP, IMAP, JMAP and a web admin in one container; internal, LDAP, SQL or OIDC directories. 0.16 changed external-directory filters to match the full email address.
- The others (docker-mailserver, Mailcow, Mailu) are heavier or have no admin UI; they stay as fallbacks if Stalwart's licence or API doesn't fit.

## 3. Shape

1. **A compose service** `labape-mail` in the stack (profile `mailbox`, off by default), data in a named volume, the platform CA's certificate for IMAPS and submission, ports bound like Mailpit's (`LABAPE_MAIL_BIND`), a Caddy page for its admin UI (the Web proxy mechanism, design §88).
2. **Mailboxes from the user list.** A worker job creates, renames and disables a mailbox per LABaPe user, using the stack's internal domain (`stack_mail.default_address`) and the user's address; passwords come from Authentik through OIDC or an app password LABaPe sets and shows once. Stalwart's management API does the work (to be confirmed against the running version).
3. **Forwarding moves into the server.** `users.forward_to` becomes a Stalwart sieve rule or alias; `mailforward.py` stays for Mailpit-only stacks and skips users the server handles.
4. **Catch-all.** Mail to an unknown address in the internal domain lands in an admin mailbox so nothing is lost.
5. **LABaPe's own mail** keeps going to Mailpit by default (test inbox); Admin -> Mail gets a switch to send it to the mailbox server instead (the hosts' Prereq.AlertMail target follows).
6. **Backup, restore and update:** the volume joins the stack backup; the update agent pulls the image like Forgejo's (a pinned tag, recorded in the SBOM).

## 4. Batches

| Batch | What |
|---|---|
| M2a | Run Stalwart on OZ by hand, read its management API and licence, and settle the points marked "to be confirmed" here; write the answers into this file |
| M2b | Compose service, certificate, Caddy page, installer answer, dashboard row, backup |
| M2c | Mailbox sync from the user list, the Mail page section, per-user password handling |
| M2d | Forwarding and catch-all in the server; the switch for LABaPe's own mail |

## 5. Questions

Questions 248 (beside Mailpit), 253 and 254 are answered. Numbers are in [Planning_Questions.md](Planning_Questions.md).

- Q253 (answered 2026-12-17): mailbox sign-in is **OIDC through Authentik**. M2a must confirm the licence allows it; if it doesn't, come back to the user rather than falling back silently.
- Q254 (answered 2026-12-17): **internal only**, no MX; outside delivery stays U3's forwarding through Settings -> Email.

## 6. M2a results (2026-12-17, run by hand on OZ: `stalwartlabs/stalwart` v1.3.1)

The line moved on since §2 was written (v0.16 is now **v1.3**); the facts below are from a running copy.

- **Licence:** AGPL-3.0 core. Fields and objects needing the commercial Enterprise licence are flagged `enterprise` in the server's schema: SCIM provisioning, tenants, spam AI, metrics/tracing stores, alerts, archiving. **Everything LABaPe uses (domains, accounts, aliases, catch-all, sieve, app passwords, the OIDC directory, certificates) is not flagged.**
- **Start-up:** no config file means *bootstrap mode*: only port 8080 (`http-recovery`) is open and a temporary `admin` password is printed once in the log, or fixed with `STALWART_RECOVERY_ADMIN=admin:<password>`. Stalwart writes `/etc/stalwart/config.json` (a data-store pointer only; settings live in the data store), so **both `/etc/stalwart` and `/var/lib/stalwart` must be volumes**. The image runs as user `stalwart`.
- **Management is JMAP**, not a REST API: `POST /jmap/` with `using: ["urn:ietf:params:jmap:core", "urn:stalwart:jmap"]`, HTTP Basic auth, and objects named `x:<Type>` (`x:Bootstrap`, `x:Domain`, `x:Account`, `x:NetworkListener`, `x:SieveUserScript`, `x:AppPassword`, `x:Certificate`, `x:Directory`, ...), the schema at `GET /api/schema` (gzip). The account id for management calls is the one in `/jmap/session`; per-user objects (sieve scripts, app passwords) take the **user's** account id.
- **Headless setup works:** `x:Bootstrap/set` on id `singleton` with `defaultHostname`, `defaultDomain`, `requestTlsCertificate: false`, `generateDkimKeys: false` creates the domain and a **permanent administrator `admin@<domain>` whose generated secret is returned once in that response**. Keep it in LABaPe's secret store.
- **Accounts:** `x:Account/set` create `{"@type":"User","name":"alice","domainId":...,"credentials":{"0":{"@type":"Password","secret":...}},"aliases":{"0":{"name":"al","domainId":...,"enable":true}}}` (maps, not lists; `credentialId` is server-set). IMAPS login with that password worked.
- **App passwords** are `x:AppPassword/set` with the user's account id and only a `description`: the **secret is generated by the server and returned once** (`app_...`). This is the "show once" of §3.2.
- **Catch-all:** `x:Domain/set` `catchAllAddress`. Tested: an unknown address and an alias both landed in the target account. **Mail from an unauthenticated test sender went to the Junk folder** (spam filter); LABaPe's own mail through this server will need the same look in M2d.
- **Forwarding:** the user's own JMAP `SieveScript` (blob upload, then `SieveScript/set` with `onSuccessActivateScript`) with `require ["copy"]; redirect :copy "x@y";` moves forwarding into the server. (`x:SieveUserScript` is the list of *global* scripts and ignores the account: not for this.)
- **OIDC (Q253):** `x:Directory` has an `Oidc` variant (`issuerUrl`, `claimUsername`, `claimGroups`, `usernameDomain`, `acceptedAudiences`); it **validates OAuth access tokens** presented by clients (OAUTHBEARER), it is not a password check. A mail client that can't do OAuth needs an app password, so M2c issues both: OIDC for clients that support it, app passwords for the rest. The OIDC directory is built after the base works (M2c follow-up), because it needs an Authentik provider.
- **Listeners** defaults: 25 smtp, 465 submissions (implicit TLS), 993 imaps, 995 pop3s, 4190 sieve, 443 https, 8080 http. No plain 143/587.
- **Not run:** DKIM/DNS records (internal only, Q254), TLS import (`x:Certificate/set` takes PEM; LABaPe signs with the platform CA, as for the syslog collector).

## 7. Status (2026-12-17)

| Batch | State |
|---|---|
| M2a | Done: section 6 above. |
| M2b | Built: compose service, certificate from the platform CA, the agent's `mailbox` action, Admin -> Mail -> Mailboxes. The backup and restore carry the two volumes (built 2026-12-18, not run). **Not built:** a Caddy page for Stalwart's own admin UI (its port 8080 stays inside the stack; add it as a Web proxy site if wanted), a dashboard row, the SBOM's image digest and the `Quadlet` unit. |
| M2c | Built: accounts from the user list, app passwords (shown once). **Dropped 2026-12-18 (user's decision):** the OIDC directory. It only validates OAuth tokens a client presents, few mail clients can do that against a custom provider, and app passwords cover every client; a disabled user's app passwords are already removed at each sync. Revisit only if someone needs OAuth mail clients. (The installer answer is built 2026-12-18: `InstallMailbox`, step `Stack.Mailbox`, `labape mailbox-enable`; not run on a real install.) (The page for every user is built 2026-12-18: user menu -> My mailbox, `web/src/pages/MyMailbox.tsx`; type-checked and built, not seen in a browser.) (Renaming is built 2026-12-18: the sync keeps `owners`, user id -> account name, and renames the account when the address changes; a refused rename falls back to a new account. **Seen live on OZ 2026-12-18:** Stalwart v1.3.1 accepts the name update; the account kept its id and mail, IMAPS login worked under the new name, and renaming back worked.) (Also seen live: a message submitted on 465 and read back on 993 in a local `jlm.lan` mailbox, and a notification channel's test mail from `labape@jlm.lan` landing in one; `tools/helpers/live/mailbox_check.py`. **Still not seen:** a real alert or digest through the new path (a rule ignores alerts announced before it was made, so one needs a new alert), a real mail client, a real outside relay.) |
| M2d | Built: the Sieve forward and the catch-all (`postmaster`). The outgoing relay is built (question 257, answered yes): mail for outside addresses goes through Settings -> Email (a `labape-relay` route and the outbound route expression, rewritten only when those settings change). Checked live on OZ (2026-12-17): a forward to an outside address went out through the relay to the Email-settings server (Mailpit in the lab). The switch for LABaPe's own mail is built (question 257): a `labape` account with a server-made app password, SMTP over implicit TLS on 465 to `labape-mailbox` (its name is in the certificate), used by alerts, job, lease and channel emails; Settings -> Email, its test buttons and the copier keep the real settings. |
| Gotchas | Stalwart stays in bootstrap mode until restarted after `x:Bootstrap/set`; certificates and spam-filter changes need the `ReloadTlsCertificates` and `ReloadSettings` actions; a certificate's names and dates come from its PEM, so a renewal replaces it; a domain needs a known TLD (question 255). Questions 255-257 are open. |

Server name (2026-12-19): changeable after set-up (`mailbox.set_hostname`, `PUT /api/admin/mailbox/hostname`); the next pass issues a certificate for the new name and drops this server's older ones. **Seen live on OZ:** `mail2.jlm.lan` then back to `mail.jlm.lan`, the certificate on 993 followed each time. The name also has a web page: a browser sent to it is redirected to `/mailbox` (Caddy, `LABAPE_MAILBOX_HOSTNAME`, the web certificate carries it; agent action `mailbox` `name`; **seen live on OZ**: the certificate on 443 lists `mail.jlm.lan` and the redirect answers 302; the redirect goes to the stack's `LABAPE_HOSTNAME`, which on OZ is its IP). It is left in place when the server is turned off. Stalwart's own `defaultHostname` (set at bootstrap, used for its greeting) is not changed. The limit of 5 app passwords per user is handled 2026-12-19: the My mailbox page lists and removes them (seen live on OZ through the admin routes).
