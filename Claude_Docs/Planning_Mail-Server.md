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
